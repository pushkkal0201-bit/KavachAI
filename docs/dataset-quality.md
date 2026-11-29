# Offline dataset quality review

Install the separate Cleanlab profile from `p0`.

```sh
python -m pip install -r requirements.txt -r requirements-quality.txt
python dataset_quality.py /private/oof-observations.json /private/new-audit.json
```

The input schema has version 1, a dataset SHA-256, a model revision, a
prediction-manifest SHA-256 and a prediction method of `out_of_fold`. Every row
has an opaque ID, split, fold, Boolean label and positive-class probability.
Review rows can include a content digest and up to eight numerical features.
Use predictions from models that excluded the scored example from training.
The tool checks the fold count and minimum label support. The operator
verifies the actual training isolation and records it in the prediction
manifest.

Cleanlab ranks suspected binary label issues. Optional digests identify
exact duplicates. Optional numeric features flag observations outside three
interquartile ranges from the nearest quartile. The tool skips held-out
rows and exports aggregate counts and opaque references. Reviewers decide
which suggestions are justified.

Create a separate review JSON with schema version 1, the exact
`audit_sha256`, an opaque `reviewer` identifier and `decisions` entries
containing the candidate `id` and an `accept` or `reject` action. Run the
command with the same input, a new output path and `--review review.json`.
The result records the parent audit hash and accepted correction proposals.
Source labels remain unchanged. Existing output files are protected from
overwrite. The native moderation and evaluation services remain independent.

The optional [Cleanlab v2.9.0 package](https://github.com/cleanlab/cleanlab/blob/v2.9.0/LICENSE)
uses Apache-2.0. Retain its applicable license and notices when
redistributing. The integration test uses benign synthetic predictions.
