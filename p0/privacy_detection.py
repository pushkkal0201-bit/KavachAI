"""Local detectors with explicit coverage and original-text offsets."""

import ipaddress
import re
from collections.abc import Callable
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from config import Settings
from core import EMAIL, PHONE

Category = Literal["email", "phone", "ip_address", "payment_card", "iban", "person", "address", "credential"]
CARD = re.compile(r"(?<!\w)(?:[0-9][ -]?){12,18}[0-9](?!\w)")
IBAN = re.compile(r"(?<!\w)[A-Z]{2}[0-9]{2}(?: ?[A-Z0-9]{4}){2,7}(?: ?[A-Z0-9]{1,3})?(?!\w)")
IP = re.compile(r"(?<![\w:])[a-fA-F0-9:.]{2,45}(?![\w:])")
NAME = re.compile(r"(?im:^\s*(?:full )?name[ \t]*:[ \t]*)([^\W\d_]+(?:[ '-][^\W\d_]+){1,4})")
ADDRESS = re.compile(
    r"(?i:\b[0-9]{1,6}\s+[^\W\d_]+(?:[ \t'-][^\W\d_]+){0,5}"
    r"\s+(?:street|avenue|road|lane|boulevard|drive|court|way|st\.?|ave\.?|rd\.?|ln\.?)\b)",
)
CREDENTIAL = re.compile(
    r"(?i:\b(?:api[ _-]?key|access[ _-]?token|client[ _-]?secret|password)\s*[:=]\s*)"
    r"[\"']?([^\s\"'<>;,]{4,256})",
)
IBAN_LENGTHS = {"AT": 20, "BE": 16, "CH": 21, "DE": 22, "ES": 24, "FR": 27, "GB": 22,
                "IE": 22, "IT": 27, "NL": 18, "PL": 28, "PT": 25, "SA": 24}


class Entity(BaseModel):
    category: Category
    start: int = Field(ge=0)
    end: int = Field(gt=0)
    confidence: float = Field(ge=0, le=1, allow_inf_nan=False)
    detector: Literal["pattern", "validated_pattern", "spacy", "presidio"]


Recognizer = Callable[[str], list[Entity]]


def luhn(value: str) -> bool:
    digits = [int(char) for char in value if char.isascii() and char.isdecimal()]
    if len(set(digits)) <= 1:
        return False
    total = 0
    for index, digit in enumerate(reversed(digits)):
        term = digit * (2 if index % 2 else 1)
        total += term - 9 if term > 9 else term
    return total % 10 == 0


def valid_iban(value: str) -> bool:
    compact = value.replace(" ", "")
    if IBAN_LENGTHS.get(compact[:2]) != len(compact):
        return False
    rotated = compact[4:] + compact[:4]
    digits = "".join(str(ord(character) - 55) if character.isalpha() else character for character in rotated)
    return int(digits) % 97 == 1


def builtin(text: str) -> list[Entity]:
    candidates: list[Entity] = []
    patterns: list[tuple[Category, re.Pattern[str], int, float]] = [
        ("email", EMAIL, 0, 1), ("phone", PHONE, 0, 0.65), ("person", NAME, 1, 0.65),
        ("address", ADDRESS, 0, 0.65), ("credential", CREDENTIAL, 1, 0.9),
    ]
    for category, pattern, group, confidence in patterns:
        for match in pattern.finditer(text):
            start, end = match.span(group)
            if category == "phone":
                end = start + len(text[start:end].rstrip(" .-\t\r\n"))
            candidates.append(Entity(
                category=category, start=start, end=end, confidence=confidence, detector="pattern",
            ))
    for category, pattern, validate in (
        ("payment_card", CARD, luhn), ("iban", IBAN, valid_iban),
    ):
        for match in pattern.finditer(text):
            if validate(match.group()):
                candidates.append(Entity(
                    category=category, start=match.start(), end=match.end(),
                    confidence=0.95, detector="validated_pattern",
                ))
    for match in IP.finditer(text):
        value = match.group().strip(".")
        if "." not in value and ":" not in value:
            continue
        try:
            ipaddress.ip_address(value)
        except ValueError:
            continue
        start = match.start() + len(match.group()) - len(match.group().lstrip("."))
        candidates.append(Entity(category="ip_address", start=start, end=start + len(value),
                                 confidence=1, detector="validated_pattern"))
    return candidates


def non_overlapping(candidates: list[Entity], text_length: int, selected: set[Category]) -> list[Entity]:
    ordered = sorted(candidates, key=lambda item: (
        -int(item.category == "credential"), -item.confidence, -(item.end - item.start), item.start,
    ))
    result: list[Entity] = []
    occupied = bytearray(text_length)
    for item in ordered:
        if item.category not in selected or not 0 <= item.start < item.end <= text_length:
            continue
        if any(occupied[item.start:item.end]):
            continue
        result.append(item)
        occupied[item.start:item.end] = b"\x01" * (item.end - item.start)
    return sorted(result, key=lambda item: item.start)


def load_recognizer(settings: Settings) -> Recognizer | None:
    if not settings.privacy_ner_path:
        return None
    import spacy

    path = Path(settings.privacy_ner_path).resolve(strict=True)
    nlp = spacy.load(path)
    if settings.privacy_ner_provider == "spacy":
        def recognize(text: str) -> list[Entity]:
            return [Entity(category="person", start=item.start_char, end=item.end_char,
                           confidence=0.7, detector="spacy")
                    for item in nlp(text).ents if item.label_ in {"PERSON", "PER"}]
        return recognize

    from presidio_analyzer import AnalyzerEngine, RecognizerRegistry
    from presidio_analyzer.nlp_engine import SpacyNlpEngine

    engine = SpacyNlpEngine()
    language = settings.privacy_ner_language
    # Bind the already-loaded local pipeline so Presidio never downloads a model.
    setattr(engine, "nlp", {language: nlp})
    registry = RecognizerRegistry(supported_languages=[language])
    registry.add_nlp_recognizer(nlp_engine=engine)
    analyzer = AnalyzerEngine(nlp_engine=engine, registry=registry, supported_languages=[language])

    def recognize_presidio(text: str) -> list[Entity]:
        return [Entity(category="person", start=item.start, end=item.end,
                       confidence=item.score, detector="presidio")
                for item in analyzer.analyze(text=text, language=language, entities=["PERSON"])]

    return recognize_presidio
