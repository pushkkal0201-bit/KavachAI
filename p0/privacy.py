"""Local contact redaction using the existing moderation patterns."""
import re

from fastapi import APIRouter
from pydantic import BaseModel, Field

from core import EMAIL, PHONE

router = APIRouter(prefix="/v1/privacy")
CONTACT = re.compile(f"(?P<email>{EMAIL.pattern})|(?P<phone>{PHONE.pattern})")


class RedactionRequest(BaseModel):
    text: str = Field(min_length=1, max_length=4096)


class RedactionResponse(BaseModel):
    text: str
    counts: dict[str, int]


@router.post("/redact", response_model=RedactionResponse)
def redact(body: RedactionRequest) -> RedactionResponse:
    counts: dict[str, int] = {}

    def replace(match: re.Match[str]) -> str:
        category = match.lastgroup or "contact"
        counts[category] = counts.get(category, 0) + 1
        value = match.group()
        suffix = value[len(value.rstrip(" .-\t\r\n")):] if category == "phone" else ""
        return f"[{category.upper()}]{suffix}"

    return RedactionResponse(text=CONTACT.sub(replace, body.text), counts=counts)
