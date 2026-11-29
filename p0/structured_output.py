"""Validate LLM output against operator-owned, local JSON schemas."""
import json
import math
from pathlib import Path
from typing import Literal

from jsonschema import Draft202012Validator
from referencing import Registry
from referencing.exceptions import Unresolvable

SchemaOutcome = Literal["valid", "invalid_json", "schema_mismatch", "schema_unavailable"]
MAX_SCHEMA_BYTES = 64 * 1024


def finite_float(value: str) -> float:
    parsed = float(value)
    if not math.isfinite(parsed):
        raise ValueError("JSON number must be finite")
    return parsed


def reject_constant(_: str) -> None:
    raise ValueError("Invalid JSON constant")


def unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON property")
        result[key] = value
    return result


def parse_json(content: str | bytes) -> object:
    return json.loads(
        content, object_pairs_hook=unique_object,
        parse_float=finite_float, parse_constant=reject_constant,
    )


class OutputSchema:
    def __init__(self, path: Path) -> None:
        with path.open("rb") as file:
            content = file.read(MAX_SCHEMA_BYTES + 1)
        if len(content) > MAX_SCHEMA_BYTES:
            raise ValueError("Output schema exceeds size limit")
        schema = parse_json(content)
        if not isinstance(schema, dict):
            raise ValueError("Output schema must be a JSON object")
        Draft202012Validator.check_schema(schema)
        # An empty registry resolves in-document references and never retrieves URLs.
        self.validator = Draft202012Validator(schema, registry=Registry())

    def assess(self, content: str) -> SchemaOutcome:
        try:
            instance = parse_json(content)
        except (ValueError, RecursionError):
            return "invalid_json"
        try:
            return "valid" if self.validator.is_valid(instance) else "schema_mismatch"
        except (Unresolvable, RecursionError):
            return "schema_unavailable"
