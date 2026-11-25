import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from prometheus_client import make_asgi_app
from pydantic import BaseModel, Field

from advanced import load_local_classifier
from core import TextClassifier
from intelligence import policy_decision
from runtime import configure_runtime

classifier = TextClassifier()


@asynccontextmanager
async def lifespan(app):
    global classifier
    path = os.getenv("KAVACH_MODEL_PATH")
    classifier = TextClassifier(load_local_classifier(path) if path else None)
    yield


app = FastAPI(title="KavachAI", lifespan=lifespan)
configure_runtime(app)
app.mount("/metrics", make_asgi_app())


@app.get("/health")
def health():
    return {"status": "ok", "service": "KavachAI"}


class Request(BaseModel):
    text: str = Field(min_length=1, max_length=4096)


@app.post("/v1/moderate")
def moderate(body: Request):
    result = classifier.classify(body.text)
    scores = {
        item["label"]: item["score"] for item in result.get("model_output", [])
    }
    return {
        "decision": policy_decision(scores, {}),
        "reason": result["reason"] if classifier.pipeline else "No validated classifier configured",
    }


@app.post("/v1/classify")
def classify(body: Request):
    return classifier.classify(body.text)
