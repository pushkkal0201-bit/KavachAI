# Evaluation provenance and comparison

Register an operator-reviewed local dataset without copying its text into the metadata registry:

```sh
cd p0
python dataset_registry.py /private/registry.sqlite /private/dataset.json /private/provenance.json
```

The provenance JSON requires source and license_url (credential-free HTTPS), revision, license, dataset_sha256, review_reference and intended_use (moderation_evaluation). The source and license must agree with the dataset metadata. The digest covers exact bytes, and subsequent registration cannot alter provenance for that digest. The review reference is an operator declaration; confirm license rights, collection consent, privacy, representativeness and annotation quality independently. Keep both dataset and metadata registry outside Git and restrict filesystem access.

Dataset samples can include a two- or three-letter lowercase language annotation, such as en or hi. Reports compute language-stratified held-out diagnostics with globally selected validation-only thresholds; no per-language threshold is fitted on the test split. Unknown language remains unannotated. Counts are reported, and small groups cannot support reliable conclusions. The evaluator does not infer demographic traits. Registration of representative datasets requires explicit language annotations. The existing HTTP evaluation endpoint remains synthetic-only.

Compare persisted reports with GET /v1/evaluations/{baseline}/compare/{candidate}. The reports must use the same digest, protocol and categories. Candidate-minus-baseline metric deltas account for whether lower or higher values are preferable. The default absolute regression tolerance is 0.02, not a statistical confidence interval. Missing metrics or incomplete coverage are inconclusive, not a pass. The comparison never grants approval or changes serving models. Version 1 reports can only be compared with other version 1 reports; new reports use version 2.

The benign synthetic examples test calculation and provenance plumbing, not actual moderation accuracy. Real English and Hindi checkpoint evaluation requires operator-reviewed labeled data and separate validation.
