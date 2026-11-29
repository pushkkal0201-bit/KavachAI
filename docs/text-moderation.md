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
