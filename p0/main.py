import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from pydantic import BaseModel, Field
from prometheus_client import make_asgi_app

from advanced import load_local_classifier
from core import TextClassifier

classifier = TextClassifier()


@asynccontextmanager
async def lifespan(app):
    global classifier
    path = os.getenv("KAVACH_MODEL_PATH")
    classifier = TextClassifier(load_local_classifier(path) if path else None)
    try:
        yield
    finally:
        classifier = TextClassifier()


app = FastAPI(title="KavachAI", lifespan=lifespan)
app.mount("/metrics", make_asgi_app())


@app.get("/health")
def health():
    return {"status": "ok", "service": "KavachAI"}


class Request(BaseModel):
    text: str = Field(min_length=1, max_length=4096)


@app.post("/v1/moderate")
@app.post("/v1/classify")
def moderate(body: Request):
    return classifier.classify(body.text)


from fastapi import Header
from fastapi.responses import JSONResponse
from gateway import ChatRequest, Gateway


@app.post('/v1/chat/completions')
def chat_completions(body: ChatRequest, authorization: str | None = Header(default=None)):
    content, headers = Gateway(classifier).complete(body, authorization)
    return JSONResponse(content=content, headers=headers)
