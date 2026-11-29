"""Advisory contextual moderation with explicit language routes."""
from dataclasses import dataclass
from typing import Protocol

from core import ModerationResult, TextClassifier, privacy_signals


class LanguageDetector(Protocol):
    def detect(self, content: str) -> str | None: ...


class LinguaDetector:
    def __init__(self) -> None:
        from lingua import LanguageDetectorBuilder

        self.detector = (
            LanguageDetectorBuilder.from_all_languages()
            .with_low_accuracy_mode()
            .with_minimum_relative_distance(0.20)
            .build()
        )

    def detect(self, content: str) -> str | None:
        if sum(character.isalpha() for character in content) < 10:
            return None
        language = self.detector.detect_language_of(content)
        return language.iso_code_639_1.name.lower() if language else None


@dataclass(frozen=True)
class ContextMessage:
    language: str | None
    scores: dict[str, float]
    signals: list[str]
    reason: str


@dataclass(frozen=True)
class ContextAssessment:
    language: str | None
    moderation: ModerationResult
    context_messages: list[ContextMessage]


class TextRouter:
    def __init__(self, detector: LanguageDetector | None, routes: dict[str, TextClassifier]) -> None:
        self.detector = detector
        self.routes = routes

    def route(self, content: str) -> tuple[str | None, ModerationResult]:
        try:
            language = self.detector.detect(content) if self.detector else None
        except Exception:
            language = None
        classifier = self.routes.get(language) if language else None
        if classifier is None:
            return language, TextClassifier.review(content, "No model route for detected language")
        return language, classifier.classify(content)

    def classify(
        self, content: str, context: list[str], *, score_context: bool = False,
    ) -> ContextAssessment:
        language, result = self.route(content)
        if self.routes.get(language or ""):
            result["reason"] = "Contextual moderation requires validation"
        result["decision"] = "REVIEW"
        result["matched_labels"] = []
        messages = []
        signals = set(result["signals"])
        for item in context:
            if score_context:
                item_language, assessment = self.route(item)
                messages.append(ContextMessage(
                    item_language, assessment["scores"], assessment["signals"], assessment["reason"],
                ))
                signals.update(assessment["signals"])
            else:
                signals.update(privacy_signals(item))
        result["signals"] = sorted(signals)
        return ContextAssessment(language, result, messages)
