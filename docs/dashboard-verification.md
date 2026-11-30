# Dashboard implementation and verification

This inventory maps the master specification to the existing static
dashboard and its live API browser suite. Shared layout uses the Figma
Foundations & Components navigation, buttons, summary cards and semantic
colors. The reference contains these components and a dashboard specimen.
A dedicated design for Deployment Guardian is unavailable in that file.
The frontend uses the current HTML, JavaScript and CSS.

Responsive and accessibility observations are based on source inspection
unless the browser coverage column names a tested viewport. The shared
navigation and native inputs support keyboard operation. Dashboards with
long data use scrollable tables or preformatted output. Per-page zoom,
screen reader, keyboard-only and error recovery coverage is still open
where the table does not name it.

| Page | Connected functionality | Missing functions and API work | Browser and usability gaps |
| --- | --- | --- | --- |
| Command Center | Readiness, model availability, queue and review counts, recent passports and workspace links | Release and deployment status rollup, activity trends and request distribution | Desktop and mobile operational snapshot and recent passport |
| Moderation Activity | Persisted Decision Passport feed with cursor, modality, decision, policy, date and identifier filters, JSON page export | Unified feed for unpersisted moderation and standalone durable jobs | Desktop and mobile filter, export and Passport navigation |
| Text Playground | Text moderation, scores, advisory decision and ordered bounded batch submission | Comparison across versions | Desktop happy path; new batch desktop/mobile regression awaits CI. Transport failure coverage open |
| Image Playground | Upload, analyze and show dimensions and result | Observation history and native confidence/coverage view | Desktop upload. Verify mobile selector, large image and decode errors |
| Audio Playground | Upload, inspect, poll and cancel audio jobs | Transcript coverage and job history controls | Desktop workflow, pinned audio fixture locally. Verify cancellation and mobile file picker |
| Video Playground | Upload, inspect, poll and cancel video jobs | Timeline navigation, partial evidence explanation | Desktop workflow. Verify invalid media and mobile controls |
| LLM Guardrails Studio | Input/output event inspection and results | Pipeline management and approval controls for existing APIs | Desktop happy path. Add validation feedback and keyboard tests |
| Privacy Studio | Inspect, save, delete and page minimized summaries; display configured retention | Administrative retention changes remain operator-configured | Inventory/expiry regression and browser assertions await CI; role and failure coverage open |
| Human Review Queue | Pending list, status/category filters, cursor pagination, sort order, approve/reject with reason codes and attributed history | Richer review prioritization and assignment remain open | New concurrent conflict, tenant isolation and desktop/mobile browser regressions await CI |
| Decision Explorer | Decision creation and persisted list | Cross-page search, comparison and audit export endpoints | Desktop decision submission. Verify empty and error states on mobile |
| Safety Graph | Standalone and Passport views of stored graph, keyboard-expandable evidence and JSON export | Historical resource links from individual graph nodes | Desktop and mobile keyboard expansion and export, Passport replay |
| Policy Studio | List, save, activate, inspect approval and record a named independent decision | Rich policy history and optimistic activation controls | Desktop save/activate and desktop/mobile approval with role denial |
| Policy Simulation | Dedicated scenario comparison across two stored versions with weight differences, scores and priorities | Persisted scenario history and scenario library | Desktop and mobile against persisted policies |
| Model Registry | Artifact registration, card submission, lifecycle history, advisory approval, rejection/revocation controls, shadow statistics, model family/effective status filters and cursor pagination | Artifact inventory pagination and richer model comparison | Candidate submission, independent rejection and ML engineer denial. Advisory approval and revocation rely on API verification |
| Evaluation Laboratory | Submit synthetic input, register immutable metadata, page registered datasets, bind evaluation to matching digest and read saved history | Independent license review, representative execution workflow and richer calibration UI | Existing synthetic path; new registration and digest-binding regression pending CI |
| Model Arena | Compare persisted reports, metrics and language groups | Compatible model picker, uncertainty intervals and resource data where available | Desktop and mobile comparison. Add keyboard chart and inconclusive cases |
| Deployment Guardian | Create, inspect, show health and signed history, submit available transitions | Inline model selection and richer monitoring evidence | Desktop and mobile create/abort. Advisory lifecycle and role separation verified through API integration |
| System Observability | Prometheus link, runtime snapshot and drift reports | Deployment links, time-window controls and per-tenant dashboards | Desktop reads. Test missing metrics, time controls and accessible charts |
| Audit Timeline | Artifact, model, deployment, policy, identity and named review history with cursor, date and event filters and JSON page export | Policy activation events and dedicated audit export policy remain open | Desktop and mobile review and identity event rendering, scoped denial and expired-key responses. API covers signed and modified events |
| Developer Integrations | OpenAPI and SDK links, webhook configuration and worker status, minimized delivery history | Authorized destination changes and runtime dependency diagnostics | Desktop and mobile status and empty history. API verifies role-filtered history |
| Identity Center | Tenant overview, user search and pagination, activation, scoped key issue/rotation/revocation, role approvals, session inventory/termination, resource configuration and current utilization, audit navigation | Historical quota charts, broad storage accounting and administrative approvals beyond role changes; new webhook budget controls await browser CI | Desktop and mobile over HTTPS for user creation/search, key issue and rotate, independent approvals, session termination, budget changes, role denial and expiry. Cross-tenant browser coverage pending |
| Release Trust Center | Image-bound scanner findings, fix availability, runtime/SBOM inventory and fail-closed gate display | Artifact-bound signature, provenance and dependency audit ingestion, representative validation and authorization | Desktop and mobile with actual Foundation scanner evidence locally, synthetic fixture in CI |
| Settings | Theme control, current-role and scope inspection, HTTPS browser session creation, inspection, rotation and logout | External identity federation and additional account preferences | Desktop and mobile HTTPS session lifecycle and reload. API covers expiry and revocation |

The relevant browser coverage lives in
[`p0/browser_tests/test_operations.py`](../p0/browser_tests/test_operations.py).
Backend role coverage does not establish browser accessibility or responsive
behavior.
