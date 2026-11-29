"""Read-only graph projection of persisted decision evidence and linked records."""

from typing import Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select

from authorization import Principal, permitted
from reviews import Database, resolution_event
from storage import policy_approvals, reviews
from unified import DecisionId, Passport, read_raw_decision, verify_record

router = APIRouter(prefix="/v1/decisions")
MetadataValue = str | int | float | bool | None


class GraphNode(BaseModel):
    id: str
    kind: Literal["decision", "evidence", "model_reference", "category", "policy", "review", "actor", "approval", "reviewer", "review_outcome", "deployment"]
    label: str
    origin: Literal["passport", "linked_record"] = "passport"
    attributes: dict[str, MetadataValue] = Field(default_factory=dict)


class GraphEdge(BaseModel):
    source: str
    target: str
    relation: str
    score: float | None = None


class DecisionGraph(BaseModel):
    schema_version: Literal[1] = 1
    decision_id: DecisionId
    signature_status: str
    nodes: list[GraphNode]
    edges: list[GraphEdge]


def can_read(principal: Principal | None, path: str) -> bool:
    return principal is None or permitted(principal.role, "GET", path)


@router.get("/{ident}/graph")
def read_graph(ident: DecisionId, request: Request, engine: Database) -> DecisionGraph:
    raw = read_raw_decision(ident, engine)
    verification = verify_record(ident, raw, request.app.state.decision_signer)
    if verification.status == "invalid":
        raise HTTPException(409, "Decision record integrity check failed")
    passport = Passport.model_validate(raw)
    principal: Principal | None = getattr(request.state, "principal", None)
    nodes = [GraphNode(
        id="decision", kind="decision", label=passport.assessment.decision,
        attributes={"id": ident, "created_at": passport.created_at},
    )]
    edges: list[GraphEdge] = []
    if passport.actor:
        nodes.append(GraphNode(id="actor", kind="actor", label="Request actor", attributes={
            "principal": passport.actor.principal, "role": passport.actor.role, "tenant": passport.actor.tenant,
        }))
        edges.append(GraphEdge(source="actor", target="decision", relation="submitted"))

    sources = {}
    model_nodes: dict[tuple[str, str], str] = {}
    for index, evidence in enumerate(passport.evidence):
        node_id = f"evidence-{index}"
        sources[evidence.source] = node_id
        nodes.append(GraphNode(id=node_id, kind="evidence", label=f"{evidence.source.capitalize()} evidence",
                               attributes={"coverage": evidence.coverage, "reference": evidence.reference}))
        edges.append(GraphEdge(source=node_id, target="decision", relation="informed"))
        for label, value in sorted(evidence.models.items()):
            reference = (label, value)
            if reference not in model_nodes:
                model_id = f"model-{len(model_nodes)}"
                model_nodes[reference] = model_id
                nodes.append(GraphNode(id=model_id, kind="model_reference", label="Recorded model reference",
                                       attributes={"type": label, "reference": value}))
            edges.append(GraphEdge(source=model_nodes[reference], target=node_id, relation="recorded_by"))

    if passport.text_deployment is not None and "text" in sources:
        deployment = passport.text_deployment
        nodes.append(GraphNode(
            id="text-deployment", kind="deployment", label="Text deployment revision",
            attributes=deployment.model_dump(),
        ))
        edges.append(GraphEdge(source="text-deployment", target=sources["text"], relation="provided_champion"))

    for index, (name, category) in enumerate(sorted(passport.assessment.categories.items())):
        node_id = f"category-{index}"
        nodes.append(GraphNode(id=node_id, kind="category", label=name, attributes={
            "weighted_score": category.score, "disagreement": category.disagreement,
        }))
        edges.append(GraphEdge(source=node_id, target="decision", relation="assessed_in"))
        for source, score in sorted(category.contributions.items()):
            if source in sources:
                edges.append(GraphEdge(source=sources[source], target=node_id, relation="contributed", score=score))

    with engine.connect() as conn:
        policy = passport.policy_snapshot
        if policy is not None:
            nodes.append(GraphNode(id="policy", kind="policy", label="Policy snapshot",
                                   attributes={"id": policy.id}))
            edges.append(GraphEdge(source="policy", target="decision", relation="applied_to"))
            if can_read(principal, f"/v1/policies/{policy.id}/approval"):
                approval = conn.execute(select(policy_approvals).where(
                    policy_approvals.c.policy_id == policy.id,
                )).mappings().first()
                # Keep current approvals created after this decision out of its history.
                if approval and approval["resolved_at"] <= passport.created_at:
                    nodes.append(GraphNode(id="approval", kind="approval", label="Policy approval record",
                                           origin="linked_record", attributes={
                        "status": approval["status"], "actor": approval["resolved_by"],
                        "resolved_at": approval["resolved_at"],
                    }))
                    edges.append(GraphEdge(source="approval", target="policy", relation="reviewed"))

        review = None
        if can_read(principal, f"/v1/reviews/{passport.review_id}"):
            review = conn.execute(select(reviews).where(
                reviews.c.id == passport.review_id,
                reviews.c.content_ref == str(UUID(hex=ident)),
            )).mappings().first()
        review_details: dict[str, MetadataValue] = {"id": passport.review_id}
        if review is not None:
            review_details.update(status=review["status"], resolved_at=review["resolved_at"])
            outcome = resolution_event(conn, passport.review_id, principal)
            if outcome is not None and outcome.decision_id == ident:
                nodes.append(GraphNode(id="review-outcome", kind="review_outcome", label="Review outcome",
                                       origin="linked_record", attributes={
                    "outcome": outcome.outcome, "reason_code": outcome.reason_code,
                    "occurred_at": outcome.occurred_at, "policy_id": outcome.policy_id,
                    "authorization": outcome.authorization,
                }))
                edges.append(GraphEdge(source="review", target="review-outcome", relation="resolved_as"))
                if outcome.actor is not None:
                    nodes.append(GraphNode(id="reviewer", kind="reviewer", label="Reviewer",
                                           origin="linked_record", attributes=outcome.actor.model_dump()))
                    edges.append(GraphEdge(source="reviewer", target="review-outcome", relation="recorded"))
        nodes.append(GraphNode(id="review", kind="review", label="Human review",
                               origin="linked_record" if review else "passport", attributes=review_details))
        edges.append(GraphEdge(source="decision", target="review", relation="routed_to"))

    return DecisionGraph(decision_id=ident, signature_status=verification.status, nodes=nodes, edges=edges)
