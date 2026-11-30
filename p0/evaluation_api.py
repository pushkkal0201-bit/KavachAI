"""Run bounded synthetic evaluations against the configured text classifier."""

import asyncio
import csv
import html
import io
import hashlib
import json
from time import perf_counter, time
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.engine import Engine

from config import Settings
from evaluation import Dataset, Sample, evaluate_dataset
from evaluation_comparison import compare_reports
from governor import Budget, QuotaExhausted
from inference import Inference, InferenceUnavailable
from reviews import Database
from storage import evaluation_runs

router = APIRouter(prefix="/v1/evaluations")
RunId = Annotated[str, Field(pattern=r"^[a-f0-9]{32}$")]


class SyntheticDataset(Dataset):
    kind: Literal["synthetic"]
    samples: list[Sample] = Field(min_length=2, max_length=32)


class EvaluationRun(BaseModel):
    id: RunId
    created_at: float
    elapsed_seconds: float
    sample_count: int
    model_sha256: str | None
    report: dict


def save_evaluation(engine: Engine, run: EvaluationRun) -> None:
    with engine.begin() as conn:
        conn.execute(evaluation_runs.insert().values(
            id=run.id, created_at=run.created_at, report=run.model_dump(mode="json"),
        ))


@router.post("", status_code=201)
async def run_evaluation(body: SyntheticDataset, request: Request, engine: Database) -> EvaluationRun:
    budget: Budget | None = getattr(request.state, "resource_budget", None)
    if budget is not None and len(body.samples) > budget.evaluation_samples:
        raise QuotaExhausted("evaluation_samples")
    settings: Settings = request.app.state.settings
    inference: Inference = request.app.state.inference
    version = settings.model_version or settings.model_sha256
    if inference.classifier.pipeline is None or not version:
        raise HTTPException(503, "A versioned text model is required for evaluation")
    canonical = json.dumps(body.model_dump(exclude_none=True), sort_keys=True, separators=(",", ":"))
    digest = hashlib.sha256(canonical.encode()).hexdigest()
    start = perf_counter()
    try:
        report = await inference.dispatch(lambda: evaluate_dataset(body, digest, inference.classifier, version))
    except InferenceUnavailable as exc:
        raise HTTPException(503, str(exc)) from None
    record = EvaluationRun(
        id=uuid4().hex, created_at=time(), elapsed_seconds=perf_counter() - start,
        sample_count=len(body.samples), model_sha256=settings.model_sha256, report=report,
    )
    await asyncio.to_thread(save_evaluation, engine, record)
    return record


@router.get("")
def list_evaluations(engine: Database) -> list[EvaluationRun]:
    with engine.connect() as conn:
        rows = conn.scalars(select(evaluation_runs.c.report).order_by(
            evaluation_runs.c.created_at.desc(), evaluation_runs.c.id.desc(),
        ).limit(25))
        return [EvaluationRun.model_validate(row) for row in rows]


@router.get("/{ident}")
def read_evaluation(ident: RunId, engine: Database) -> EvaluationRun:
    with engine.connect() as conn:
        row = conn.scalar(select(evaluation_runs.c.report).where(evaluation_runs.c.id == ident))
    if row is None:
        raise HTTPException(404, "Evaluation run not found")
    return EvaluationRun.model_validate(row)


@router.get("/{ident}/compare/{candidate}")
def compare_evaluations(ident: RunId, candidate: RunId, engine: Database) -> dict:
    baseline_run = read_evaluation(ident, engine)
    candidate_run = read_evaluation(candidate, engine)
    try:
        return compare_reports(baseline_run.report, candidate_run.report)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from None


@router.get("/{ident}/export/{file_format}")
def export_evaluation(ident: RunId, file_format: Literal["json", "csv", "md", "html"], engine: Database) -> Response:
    run = read_evaluation(ident, engine)
    fields = ["category", "validation_rows", "test_rows", "validation_missing", "test_missing",
              "review_precision", "review_recall", "review_f1", "block_precision", "block_recall", "block_f1",
              "auroc", "auprc_average_precision", "brier_score"]
    matrix = [fields]
    for label, summary in run.report["categories"].items():
        metrics = summary.get("held_out_metrics") or {}
        ranking = summary.get("held_out_ranking") or {}
        row = {"category": label, **summary, **ranking}
        for decision, scores in metrics.items():
            row.update({f"{decision}_{name}": value for name, value in scores.items()})
        matrix.append([str(row[field]) if row.get(field) is not None else "" for field in fields])

    headers = {"Content-Disposition": f'attachment; filename="kavach-evaluation-{ident}.{file_format}"'}
    if file_format == "json":
        return Response(run.model_dump_json(indent=2), media_type="application/json", headers=headers)
    if file_format == "csv":
        output = io.StringIO()
        safe_rows = [
            [f"'{cell}" if cell.startswith(("=", "+", "-", "@")) else cell for cell in row]
            for row in matrix
        ]
        csv.writer(output).writerows(safe_rows)
        return Response(output.getvalue(), media_type="text/csv", headers=headers)
    if file_format == "md":
        rows = [matrix[0], ["---"] * len(fields), *matrix[1:]]
        body = "# Held-out evaluation summary\n\n" + "\n".join(
            "| " + " | ".join(row) + " |" for row in rows
        )
        return Response(body, media_type="text/markdown", headers=headers)
    head = "".join(f'<th scope="col">{html.escape(cell)}</th>' for cell in fields)
    rows_html = "".join(
        "<tr>" + "".join(f"<td>{html.escape(cell)}</td>" for cell in row) + "</tr>" for row in matrix[1:]
    )
    body = (
        '<!doctype html><html lang="en"><meta charset="utf-8"><title>Held-out evaluation</title>'
        '<h1>Held-out evaluation summary</h1>'
        f'<table><thead><tr>{head}</tr></thead><tbody>{rows_html}</tbody></table></html>'
    )
    return Response(body, media_type="text/html", headers=headers)
