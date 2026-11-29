"""Optional Redis cache for successful, identifiable model inference."""
import hmac
import json

from pydantic import TypeAdapter, ValidationError
from redis import Redis
from redis.exceptions import RedisError

from core import ModerationResult, TextClassifier, privacy_signals


class ModerationCache:
    def __init__(self, redis: Redis, artifact_version: str, secret: str, ttl: int) -> None:
        self.redis = redis
        self.artifact_version = artifact_version
        self.secret = secret.encode()
        self.ttl = ttl

    def key(self, content: str, classifier: TextClassifier) -> str:
        material = json.dumps(
            [self.artifact_version, classifier.policy, content],
            sort_keys=True, separators=(",", ":"), ensure_ascii=False,
        )
        return "kavach:moderation:v1:" + hmac.digest(
            self.secret, material.encode(), "sha256"
        ).hex()

    def classify(self, content: str, classifier: TextClassifier) -> ModerationResult:
        if classifier.pipeline is None or privacy_signals(content):
            return classifier.classify(content)
        key = self.key(content, classifier)
        try:
            value = self.redis.get(key)
            if isinstance(value, bytes):
                return RESULT.validate_json(value)
        except (RedisError, ValidationError):
            pass
        result = classifier.classify(content)
        if result["scores"] and not result["signals"]:
            try:
                self.redis.set(key, RESULT.dump_json(result), ex=self.ttl)
            except RedisError:
                pass
        return result


RESULT: TypeAdapter[ModerationResult] = TypeAdapter(ModerationResult)
