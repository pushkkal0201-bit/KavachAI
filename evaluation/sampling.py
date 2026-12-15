import hashlib
import re
import unicodedata


def text_key(text):
    normalized = re.sub(r'\s+', ' ', unicodedata.normalize('NFKC', text).casefold()).strip()
    return hashlib.sha256(normalized.encode()).hexdigest()


def balanced_training(rows, excluded, negative_count, positive_count):
    """Collect deterministic class quotas without mutating caller's exclusion set."""
    if negative_count < 1 or positive_count < 1:
        raise ValueError('Both class quotas must be positive')
    seen = set(excluded)
    remaining = {0: negative_count, 1: positive_count}
    result = []
    for text, toxicity in rows:
        if not isinstance(text, str) or not text.strip() or not 0 <= toxicity <= 1:
            continue
        label = int(toxicity >= .5)
        if remaining[label] == 0:
            continue
        key = text_key(text)
        if key in seen:
            continue
        seen.add(key)
        result.append((text, label, key))
        remaining[label] -= 1
        if not any(remaining.values()):
            return result
    raise ValueError('Insufficient unique training examples for requested quotas')
