"""Advisory contextual moderation with explicit language routes."""
from typing import Protocol

from core import ModerationResult, TextClassifier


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


class TextRouter:
    def __init__(self, detector: LanguageDetector | None, routes: dict[str, TextClassifier]) -> None:
        self.detector = detector
        self.routes = routes

    def classify(self, content: str, context: list[str]) -> tuple[str | None, ModerationResult]:
        try:
            language = self.detector.detect(content) if self.detector else None
        except Exception:
            language = None
        classifier = self.routes.get(language) if language else None
        if classifier:
            result = classifier.classify(content)
            result["decision"] = "REVIEW"
            result["reason"] = "Contextual moderation requires validation"
            result["matched_labels"] = []
        else:
            result = TextClassifier.review(content, "No model route for detected language")
        for item in context:
            result["signals"].extend(
                TextClassifier.review(item, "")["signals"]
            )
        result["signals"] = sorted(set(result["signals"]))
        return language, result
