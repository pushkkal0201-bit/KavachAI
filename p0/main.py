from fastapi import FastAPI
from pydantic import BaseModel, Field
from prometheus_client import make_asgi_app

app = FastAPI(title="KavachAI")
app.mount("/metrics", make_asgi_app())

@app.get("/health")
def health():
    return {"status":"ok","service":"KavachAI"}

class Request(BaseModel):
    text: str = Field(min_length=1,max_length=4096)

@app.post("/v1/moderate")
def moderate(body: Request):
    return {"decision":"REVIEW","reason":"No validated classifier configured"}

from core import TextClassifier
classifier = TextClassifier()

@app.post("/v1/classify")
def classify(body: Request):
    return classifier.classify(body.text)

import os
from advanced import load_local_classifier

@app.on_event("startup")
def configure_classifier():
    global classifier
    path=os.getenv("KAVACH_MODEL_PATH")
    if path:
        classifier=TextClassifier(load_local_classifier(path))
