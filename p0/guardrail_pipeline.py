"""Locally configured guardrail checks and durable tool approval events."""

import hashlib
import hmac
import json
import re
import unicodedata
from pathlib import Path
from time import time
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, JsonValue
from sqlalchemy import select, update

from artifacts import AuditKey
from config import Settings
from guardrails import LocalGuardrailProvider, Signal, Stage, assess
from privacy_detection import Category, builtin, non_overlapping
from privacy_engine import CATEGORIES
from reviews import Database
from storage import guardrail_events
from structured_output import OutputSchema, SchemaOutcome, parse_json

router = APIRouter(prefix="/v1/guardrails/events")
Token = Annotated[str, Field(pattern=r"^[a-zA-Z][a-zA-Z0-9_.-]{0,63}$")]
EventId = Annotated[str, Field(pattern=r"^[a-f0-9]{32}$")]
Text = Annotated[str, Field(min_length=1, max_length=4096)]
Phrase = Annotated[str, Field(min_length=1, max_length=100, pattern=r"\S")]
Approval = Literal["none", "pending", "approved", "denied", "consumed"]
STATE_TTL = 300
CITATION = re.compile(r"\[cite:([a-zA-Z][a-zA-Z0-9_.-]{0,63})\]")


class PolicyLayer(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Token
    blocked_topics: list[Phrase] = Field(default_factory=list, max_length=32)
    allowed_tools: list[Token] | None = Field(default=None, max_length=32)
    require_approval: list[Token] = Field(default_factory=list, max_length=32)
    sensitive_categories: list[Category] = Field(default_factory=list, max_length=8)


class EnterprisePolicy(BaseModel):
    model_config = ConfigDict(extra="forbid")
    layers: list[PolicyLayer] = Field(min_length=1, max_length=8)

    @classmethod
    def load(cls, file: Path) -> "EnterprisePolicy":
        with file.open("rb") as input_file:
            content = input_file.read(65537)
        if len(content) > 65536:
            raise ValueError("Guardrail policy file exceeds size limit")
        return cls.model_validate(parse_json(content))

    @property
    def version(self) -> str:
        return hashlib.sha256(self.model_dump_json().encode()).hexdigest()


class ToolCandidate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Token
    arguments: dict[str, JsonValue] = Field(default_factory=dict, max_length=32)
    approval_id: EventId | None = None


class CitationQuote(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source: Token
    quote: Annotated[str, Field(min_length=1, max_length=512, pattern=r"\S")]


class GuardrailInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    stage: Stage
    text: Text
    untrusted_context: list[Text] = Field(default_factory=list, max_length=4)
    citation_sources: dict[Token, Text] = Field(default_factory=dict, max_length=16)
    citation_quotes: list[CitationQuote] = Field(default_factory=list, max_length=16)
    tool: ToolCandidate | None = None


class GuardrailEvent(BaseModel):
    id: EventId
    created_at: float
    decision: Literal["REVIEW"] = "REVIEW"
    stage: Stage
    policy_version: str | None
    layers: list[Token]
    heuristic_signals: list[Signal]
    privacy_counts: dict[Category, int]
    schema_outcome: SchemaOutcome
    matched_topic_count: int
    untrusted_context_count: int
    cited_sources: int
    citation_issues: int
    tool_name: Token | None
    tool_permission: Literal["none", "denied", "approval_required", "authorized"]
    approval: Approval


class ApprovalDecision(BaseModel):
    approval: Literal["approved", "denied"]


def normalized(text: str) -> str:
    return unicodedata.normalize("NFKC", text).casefold()


def binding(candidate: ToolCandidate, inputs: dict, settings: Settings, version: str) -> str | None:
    if settings.audit_key is None:
        return None
    canonical = json.dumps(
        {"tool": candidate.name, "arguments": candidate.arguments, "policy": version, "inputs": inputs},
        allow_nan=False, sort_keys=True, separators=(",", ":"),
    )
    if len(canonical) > 51200:
        raise HTTPException(413, "Approval binding exceeds size limit")
    return hmac.new(settings.audit_key.get_secret_value().encode(), canonical.encode(), hashlib.sha256).hexdigest()


@router.post("", status_code=201)
def check(body: GuardrailInput, request: Request, engine: Database) -> GuardrailEvent:
    settings: Settings = request.app.state.settings
    policy: EnterprisePolicy | None = request.app.state.enterprise_guardrail_policy
    layers = policy.layers if policy else []
    version = policy.version if policy else None
    stage_schema: OutputSchema | None = (
        request.app.state.input_schema if body.stage == "input" else request.app.state.output_schema
    )
    schema_outcome: SchemaOutcome = stage_schema.assess(body.text) if stage_schema else "schema_unavailable"
    text = normalized(body.text)
    topics = {normalized(topic) for layer in layers for topic in layer.blocked_topics}
    matched = sum(topic in text for topic in topics)
    allowed_privacy = {category for layer in layers for category in layer.sensitive_categories} or CATEGORIES
    privacy: dict[Category, int] = {}
    if body.stage == "output":
        for entity in non_overlapping(builtin(body.text), len(body.text), allowed_privacy):
            privacy[entity.category] = privacy.get(entity.category, 0) + 1
    flags = set(assess(LocalGuardrailProvider(), body.text, body.stage).signals)
    for item in body.untrusted_context:
        flags.update(assess(LocalGuardrailProvider(), item, "input").signals)
    citations = CITATION.findall(body.text)
    references = set(citations)
    citation_issues = len(references - body.citation_sources.keys()) + body.text.count("[cite:") - len(citations)
    citation_issues += sum(
        quote.source not in references or quote.quote not in body.citation_sources.get(quote.source, "")
        for quote in body.citation_quotes
    )
    schema_configured = (
        settings.guardrail_input_schema_path if body.stage == "input" else settings.guardrail_output_schema_path
    )
    now = time()
    permission: Literal["none", "denied", "approval_required", "authorized"] = "none"
    approval: Approval = "none"
    digest = None
    with engine.begin() as conn:
        if body.tool:
            permission = "denied"
            allowlists = [layer.allowed_tools for layer in layers if layer.allowed_tools is not None]
            schema_failed = schema_configured and schema_outcome != "valid"
            allowed = (allowlists and all(body.tool.name in names for names in allowlists)
                       and not (matched or privacy or citation_issues or schema_failed or flags))
            if allowed and version:
                gated = any(body.tool.name in layer.require_approval for layer in layers)
                if gated:
                    try:
                        digest = binding(body.tool, body.model_dump(exclude={"tool"}), settings, version)
                    except ValueError:
                        raise HTTPException(422, "Invalid tool arguments") from None
                    permission = "approval_required"
                    if digest and body.tool.approval_id:
                        consumed = conn.execute(update(guardrail_events).where(
                            guardrail_events.c.id == body.tool.approval_id,
                            guardrail_events.c.binding == digest,
                            guardrail_events.c.approval == "approved",
                            guardrail_events.c.created_at > now - STATE_TTL,
                        ).values(approval="consumed"))
                        if consumed.rowcount == 1:
                            permission = "authorized"
                    elif digest:
                        approval = "pending"
                else:
                    permission = "authorized"
        record = GuardrailEvent(
            id=uuid4().hex, created_at=now, stage=body.stage, policy_version=version,
            layers=[layer.name for layer in layers], heuristic_signals=sorted({flag.category for flag in flags}),
            privacy_counts=privacy, schema_outcome=schema_outcome, matched_topic_count=matched,
            untrusted_context_count=len(body.untrusted_context), cited_sources=len(references),
            citation_issues=citation_issues, tool_name=body.tool.name if body.tool else None,
            tool_permission=permission, approval=approval,
        )
        conn.execute(guardrail_events.insert().values(
            id=record.id, created_at=now, approval=approval, binding=digest if approval == "pending" else None,
            report=record.model_dump(mode="json"),
        ))
    return record


@router.get("/{ident}")
def read_event(ident: EventId, engine: Database) -> GuardrailEvent:
    with engine.connect() as conn:
        row = conn.execute(select(guardrail_events.c.report, guardrail_events.c.approval).where(
            guardrail_events.c.id == ident,
        )).first()
    if row is None:
        raise HTTPException(404, "Guardrail event not found")
    return GuardrailEvent.model_validate({**row.report, "approval": row.approval})


@router.post("/{ident}/approval")
def approve(ident: EventId, body: ApprovalDecision, engine: Database, key: AuditKey) -> GuardrailEvent:
    with engine.begin() as conn:
        updated = conn.execute(update(guardrail_events).where(
            guardrail_events.c.id == ident, guardrail_events.c.approval == "pending",
            guardrail_events.c.created_at > time() - STATE_TTL,
        ).values(approval=body.approval))
        if updated.rowcount != 1:
            raise HTTPException(409, "Event has no pending approval")
    return read_event(ident, engine)
