# P1: Text moderation

Requests are validated, checked for possible email and phone patterns, scored by an optional local classifier, then evaluated against model-specific risk thresholds. Possible personal data routes otherwise allowed content to review. These regex signals are incomplete and are not a privacy guarantee.

Policy schema (illustrative values only; do not deploy without calibration):

```json
{
  "calibrated": true,
  "labels": {
    "YOUR_MODEL_RISK_LABEL": {"review": 0.4, "block": 0.8}
  }
}
```

Use the exact model output label names; only list risk labels, not benign labels. A score at or above block routes to BLOCK; at or above review routes to REVIEW. All configured risk labels must be present before ALLOW. Choose thresholds with representative held-out data, check false positives/negatives and document the model revision. Treat unspecified risks as out of scope.

The operator must supply model and policy separately. Local model loading failures and malformed results fail to REVIEW. No raw request text is intentionally echoed in successful moderation responses or application metrics. Validation errors and infrastructure logs require separate review before processing sensitive data.

For Docker model support, build with `docker build --build-arg INSTALL_MODEL=true -t kavach-local .` from p0 and mount the model directory and policy file read-only, setting both environment paths inside the container. CPU dependencies can be large.

Use only synthetic benign examples during development. Remaining work: model-specific evaluation, adversarial robustness, authentication, rate limiting, resource limits and additional modalities.

An optional `label_map` object maps raw model labels to category names used
as keys in `labels`. Mapping collisions route to REVIEW. Each item is capped at
4,096 characters and sequences over the model token limit are rejected.
The default inference capacity is one worker and the response deadline is
five seconds. Set `KAVACH_INFERENCE_WORKERS` and `KAVACH_INFERENCE_TIMEOUT` to
adjust these limits. A timed-out job retains its slot until it finishes. The
worker thread cannot interrupt an already-running PyTorch operation. The
batch route processes at most 16 requests in order.

## Candidate model inventory

| Artifact | Publisher and license | Fit and limits |
| --- | --- | --- |
| `unitary/toxic-bert` at `4d6c22e74ba2fdd26bc4f7238f50766b045a0d94` | Unitary, Apache-2.0 | English BERT with independent scores for toxicity, severe toxicity, obscenity, threats, insults and identity hate. The published safetensors file is about 438 MB. The checkpoint accepts up to 512 tokens. Labels cover a subset of moderation needs and may reflect training-data bias. [Checkpoint](https://huggingface.co/unitary/toxic-bert/tree/4d6c22e74ba2fdd26bc4f7238f50766b045a0d94) |
| `unitary/multilingual-toxic-xlm-roberta` at `4ad6f5c104d9ce813a1a2f33cac0c5b579ef6ee5` | Unitary, Apache-2.0 | Published repository supplies PyTorch pickle weights, which this adapter does not load. Detoxify documents English, French, Spanish, Italian, Portuguese, Turkish and Russian for its multilingual variant. [Checkpoint](https://huggingface.co/unitary/multilingual-toxic-xlm-roberta/tree/4ad6f5c104d9ce813a1a2f33cac0c5b579ef6ee5) · [Detoxify](https://github.com/unitaryai/detoxify) |

To reproduce the English smoke test, obtain the safetensors, configuration and
tokenizer files from the pinned revision. Install a CPU build of PyTorch and
`requirements-model.txt`, set `KAVACH_MODEL_PATH` to the local snapshot and run
`python model_smoke.py` from `p0` with `KAVACH_POLICY_PATH` unset. Keep artifacts
outside Git and retain upstream attribution. The test checks output shape and
safe default routing with a benign example.

The observed SHA-256 of the English safetensors artifact was
`2c272885d24138df70bff1b3cd944a999bd6b41dad33209730aa8ba074f6ad09`.
The CPU smoke test used Python 3.12, PyTorch 2.15.0+cpu and Transformers 4.57.6.
It exercises inference and routing. Accuracy, subgroup performance, load
latency and deployment thresholds require separate evaluation.
