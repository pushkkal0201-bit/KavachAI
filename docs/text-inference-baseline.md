# Text inference baseline

## Status and boundaries

The local CPU adapter uses independent sigmoid scores for a trusted, locally exported multilabel classifier. Both POST /v1/moderate and POST /v1/classify return a score mapping and calibrated=false. They always return REVIEW, including when inference fails or no model is configured. No automatic safety decision is authorized. Inputs are truncated to 512 tokens; this is not a comprehensive long-document safety check. Use only a trusted multilabel model and do not expose this unauthenticated prototype publicly.

The base Docker image does not include model weights or optional ML dependencies. For an isolated Python environment, install p0/requirements.txt and compatible CPU PyTorch, Transformers and safetensors; set KAVACH_MODEL_PATH to a local directory containing the exported tokenizer and safetensors model. The adapter does not download weights and requires no access token. A configured but invalid model fails application startup rather than silently advertising readiness. Model exports and credentials should not be committed.

## Colab experiment (2026-12-15)

Transcribed from the maintainer's provided notebook console report; original JSON not yet attached. The experiment used unitary/toxic-bert at revision 4d6c22e74ba2fdd26bc4f7238f50766b045a0d94 on Tesla T4, Python 3.13.18, PyTorch 2.14.1+cu130, Transformers 4.51.3. Four synthetic strings, five warmups and 30 measured calls per batch. Includes tokenization, inference and CPU transfer; not an HTTP load test.

| Batch | P50 (ms) | P95 (ms) | P99 (ms) | Texts/s |
|---|---:|---:|---:|---:|
| 1 | 7.7929 | 10.9719 | 16.1535 | 119.9262 |
| 4 | 16.9448 | 28.4863 | 32.0595 | 218.4483 |

Batch throughput improved about 1.82x on this small experiment. Dependency resolver warnings were present in Colab. This experiment does not establish accuracy, fairness, calibrated confidence, production latency, or the performance of the new CPU API. Pretrained model source: https://huggingface.co/unitary/toxic-bert .

## Next

Attach the original benchmark JSON, run the new backend with the exported model in a clean environment, and evaluate on documented held-out data with training overlap checked. Derive thresholds only from separate calibration data; report precision, recall, F1, review coverage and subgroup limitations before enabling automated decisions.
