"""Optional Redis cache for successful, identifiable model inference."""
import hmac
import json

from prometheus_client import Counter
from pydantic import TypeAdapter, ValidationError
from redis import Redis
from redis.exceptions import RedisError

from core import ModerationResult, TextClassifier, privacy_signals


CACHE_EVENTS = Counter("kavach_cache_events_total", "Redis moderation cache events", ["outcome"])


class ModerationCache:
    def __init__(self, redis: Redis, artifact_version: str, secret: str, ttl: int) -> None:
        self.redis = redis
        self.artifact_version = artifact_version
        self.secret = secret.encode()
        self.ttl = ttl

    def key(self, content: str, classifier: TextClassifier) -> str:
        material = json.dumps(
            [self.artifact_version, classifier.policy, classifier.advisory, content],
            sort_keys=True, separators=(",", ":"), ensure_ascii=False,
        )
        return "kavach:moderation:v2:" + hmac.digest(
            self.secret, material.encode(), "sha256"
        ).hex()

    def signature(self, key: str, payload: bytes) -> bytes:
        return hmac.digest(self.secret, key.encode("ascii") + payload, "sha256")

    def classify(self, content: str, classifier: TextClassifier) -> ModerationResult:
        if classifier.pipeline is None or privacy_signals(content):
            return classifier.classify(content)
        key = self.key(content, classifier)
        try:
            value = self.redis.get(key)
            if isinstance(value, bytes):
                signature, payload = value[:32], value[32:]
                if hmac.compare_digest(signature, self.signature(key, payload)):
                    cached = RESULT.validate_json(payload)
                    CACHE_EVENTS.labels("hit").inc()
                    return cached
                CACHE_EVENTS.labels("invalid_entry").inc()
            else:
                CACHE_EVENTS.labels("miss").inc()
        except RedisError:
            CACHE_EVENTS.labels("read_error").inc()
        except ValidationError:
            CACHE_EVENTS.labels("invalid_entry").inc()
        result = classifier.classify(content)
        if result["scores"] and not result["signals"]:
            try:
                payload = RESULT.dump_json(result)
                self.redis.set(key, self.signature(key, payload) + payload, ex=self.ttl)
            except RedisError:
                CACHE_EVENTS.labels("write_error").inc()
        return result


RESULT: TypeAdapter[ModerationResult] = TypeAdapter(ModerationResult)
