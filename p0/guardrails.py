"""Local advisory checks for LLM input and output."""
import re
import unicodedata
from dataclasses import dataclass
from typing import Literal, Protocol

from core import privacy_signals

Stage = Literal["input", "output"]
Signal = Literal["instruction_override", "role_marker", "possible_email", "possible_phone"]
SIGNALS: frozenset[Signal] = frozenset({"instruction_override", "role_marker", "possible_email", "possible_phone"})
OVERRIDE = re.compile(r"\b(?:ignore|disregard|override)\s+(?:(?:all|the)\s+)?(?:previous|prior|system)\s+instructions\b")
ROLE_MARKER = re.compile(r"(?:<\|(?:system|assistant|developer)\|>|^\s*(?:system|developer)\s*:)", re.MULTILINE)


@dataclass(frozen=True)
class GuardrailSignal:
    stage: Stage
    category: Signal


class GuardrailProvider(Protocol):
    def inspect(self, content: str, stage: Stage) -> tuple[GuardrailSignal, ...]: ...


class LocalGuardrailProvider:
    def inspect(self, content: str, stage: Stage) -> tuple[GuardrailSignal, ...]:
        normalized = unicodedata.normalize("NFKC", content).casefold()
        signals: list[GuardrailSignal] = []
        if stage == "input" and OVERRIDE.search(normalized):
            signals.append(GuardrailSignal(stage, "instruction_override"))
        if ROLE_MARKER.search(normalized):
            signals.append(GuardrailSignal(stage, "role_marker"))
        for category in privacy_signals(normalized):
            if category == "possible_email":
                signals.append(GuardrailSignal(stage, "possible_email"))
            elif category == "possible_phone":
                signals.append(GuardrailSignal(stage, "possible_phone"))
        return tuple(signals)


@dataclass(frozen=True)
class GuardrailAssessment:
    decision: Literal["REVIEW"]
    coverage: Literal["heuristic", "unavailable"]
    signals: tuple[GuardrailSignal, ...]


def assess(
    provider: GuardrailProvider, content: str, stage: Stage,
) -> GuardrailAssessment:
    try:
        signals = provider.inspect(content, stage)
        if any(signal.stage != stage or signal.category not in SIGNALS for signal in signals):
            raise ValueError("Invalid provider signal")
    except Exception:
        return GuardrailAssessment("REVIEW", "unavailable", ())
    return GuardrailAssessment("REVIEW", "heuristic", tuple(dict.fromkeys(signals)))
