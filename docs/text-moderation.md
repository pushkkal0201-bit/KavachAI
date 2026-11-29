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

Use the exact model output label names; only list risk labels, not benign labels. The policy evaluator treats scores at or above block as BLOCK candidates and scores at or above review as REVIEW candidates. All configured risk labels must be present for an ALLOW candidate. The local service keeps these candidates in REVIEW pending an enforcement approval workflow. Choose thresholds with representative held-out data, check false positives/negatives and document the model revision. Treat unspecified risks as out of scope.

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

## Context, alternate runtime and evaluation

Install `p0/requirements-language.txt` for local language detection.
`POST /v1/moderate/context` accepts a target `text` and up to four preceding
`context` strings. `KAVACH_MODEL_LANGUAGE` identifies the configured route
(default `en`). Optionally set `KAVACH_LANGUAGE_MODELS_PATH` to a JSON object
with up to four ISO 639-1 codes mapped to separate local Transformers model
directories. These are additional advisory routes. Unknown and unconfigured languages receive REVIEW.
By default, adjacent messages contribute contact-information signals. Set
`score_context: true` to request separate language-routed scores and status
for each prior message in input order. The target keeps its own scores. This
runs up to five independent classifications within the request's existing
inference deadline and keeps the overall assessment advisory. Joint
conversation-model inference remains open.
This interface uses the same bounded executor as ordinary moderation.

For ONNX, install `p0/requirements-onnx.txt` and point `KAVACH_ONNX_GRAPH` and
`KAVACH_MODEL_PATH` at a locally sourced classifier graph and tokenizer/config
directory. Set `KAVACH_ONNX_ACTIVATION` to `sigmoid` for independent scores
or `softmax` for exclusive labels as documented by the exporter. The graph
must accept dynamic-length int64 token inputs and expose a single batch of
class logits. The adapter runs on CPU and routes to REVIEW. Export parity and
candidate dataset performance require validation for each checkpoint.

From `p0`, run `python evaluation.py DATASET.json MODEL_DIRECTORY MODEL_REVISION`
with the optional local Transformers dependencies. Dataset schema version 1
requires `version`, `source`, `license`, `kind` (`synthetic` or
`representative`), `categories` and a `samples` array containing `text`,
`split` (`validation` or `test`), and complete boolean `labels` per sample.
The report identifies the exact dataset bytes by SHA-256 and the supplied model
revision. Calibration uses validation rows only, and reports held-out counts,
precision and recall. Missing scores and unsupported thresholds are explicit.
Candidate thresholds are advisory and the CLI does not write a deployable
policy. Use pinned dependencies and identical model bytes for repeat runs.

The English SMS spam candidate
[`mrm8488/bert-tiny-finetuned-sms-spam-detection`](https://huggingface.co/mrm8488/bert-tiny-finetuned-sms-spam-detection/tree/012e2681d92fa3f9be2ea08bd31cfa1db14599d2)
publishes safetensors and names the SMS Spam dataset. Its model card does not
declare a checkpoint license, so the artifact is excluded from integration.
The existing toxic-bert insult output covers a subset of harassment signals
and has no validated harassment category.

`POST /v1/reviews` accepts a UUID `content_ref` and a category of
`moderation`, `guardrail`, `privacy` or `appeal`. The client retains the
content and its mapping to the UUID. `GET /v1/reviews` returns up to 100 open
records in arrival order. `GET /v1/reviews/{id}` retrieves a record.
`POST /v1/reviews/{id}/resolve` records `approved` or `rejected`.
The existing shared API key protects the routes. Reviewer identity, tenant
isolation and retention controls are pending.


The harassment candidate [KoalaAI/Text-Moderation](https://huggingface.co/KoalaAI/Text-Moderation/tree/838ade0edb66dcffc5532d08ff6ed5c899abfb5c)
publishes safetensors and ONNX variants and uses an OpenRAIL license.
It is a candidate for license-condition and label-mapping review. This project
has no validated results for its harassment signals and does not ship it.

## Reproduce CPU checkpoint parity

Download `config.json`, `vocab.txt`, `tokenizer_config.json`,
`special_tokens_map.json` and `model.safetensors` from the pinned
`unitary/toxic-bert` revision above into a dedicated local directory.
For the weights, append `?download=true` to the revision-specific download URL
if the download returns a partial file. The parity command verifies the full
weights SHA-256 before loading and exports to a new ONNX file. Allow disk space
for both the checkpoint and export, roughly 0.9 GB combined.

From `p0`, in a dedicated environment, install the base and ONNX requirements
plus CPU PyTorch and the ONNX exporter dependency.

```sh
python -m pip install -r requirements.txt -r requirements-onnx.txt onnx==1.23.2 onnxruntime==1.32.0
python -m pip install torch==2.8.0 --index-url https://download.pytorch.org/whl/cpu
python checkpoint_parity.py /path/to/local/snapshot /path/to/new/model.onnx > parity.json
```

The command compares the existing CPU Transformers and ONNX adapters with
five benign inputs and checks every expected label against an absolute
tolerance of 0.00001. It exits unsuccessfully on missing labels, invalid
scores, a digest mismatch or a tolerance failure. The measured maximum
difference was about 1.28e-9. The evidence covers numerical parity on the
included inputs. Representative accuracy, Hindi support and deployment
approval remain open. [Measured JSON report](evidence/toxic-bert-cpu-parity.json)

### Pin a primary model at startup

Set `KAVACH_MODEL_SHA256` to the trusted lowercase SHA-256 of the configured
primary `model.safetensors` file or the file named by `KAVACH_ONNX_GRAPH`.
With this setting, an unreadable or mismatched file leaves the primary model
unavailable and moderation falls back to REVIEW. The digest also scopes the
Redis cache namespace when a model version and cache are configured.
Transformers digest pinning currently supports a single weights file. Pinning
covers the selected file only. Store tokenizer and configuration files, any
external ONNX data, and supplementary language routes in trusted read-only
directories. Existing configurations can omit the digest.
