package kavach.priority

import rego.v1

contributions := {signal: object.get(input.weights, signal, 0) | some signal in input.signals}

score := sum([value | some _, value in contributions])

priority := "escalated" if score >= input.escalation_threshold
else := "standard"

result := {"decision": "REVIEW", "priority": priority, "score": score, "contributions": contributions}
