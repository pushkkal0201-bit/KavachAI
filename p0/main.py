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
