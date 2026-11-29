# PostgreSQL Kubernetes profile

This profile runs two HTTP pods and one durable worker against an external
PostgreSQL database. The worker has bounded scratch storage. The SQLite demo
manifest remains available at `deploy/kubernetes.yaml`.

Build the CPU service image from `p0` and use a pinned image reference in
`api.yaml`, `worker.yaml` and `migration-job.yaml`. The optional build arguments
`INSTALL_MEDIA=true` add FFmpeg, English Tesseract and faster-whisper,
`INSTALL_MODEL=true` adds the Transformers runtime, and
`INSTALL_SIGNING=true` adds Ed25519 support. Media and text checkpoints still
need separately mounted, operator-approved artifact directories.

Provision a secret named `kavachai-runtime` in the target namespace containing
`KAVACH_DATABASE_URL` and `API_KEY`. Configure the database through a
restricted PostgreSQL account using the appropriate transport security for
the environment. Supply Redis and its cache secret when using the optional
cache. Apply the migration once per release, before rolling out API and
worker pods.

```sh
migration=$(kubectl create -f deploy/postgres/migration-job.yaml -o name)
kubectl wait --for=condition=Complete --timeout=180s "$migration"
kubectl apply -k deploy/postgres
kubectl rollout status deployment/kavachai-api
kubectl rollout status deployment/kavachai-worker
```

The KEDA scaler is opt-in. Install the KEDA CRDs and configure
`kavachai-queue-scaler` with a restricted, read-only `postgres-url`. Apply
`worker-scaling.yaml` separately to scale from one to four workers based on
the count of active moderation jobs.

Back up PostgreSQL using a consistent database snapshot or `pg_dump -Fc`.
Treat backups as sensitive because they can include retained media and
transcripts. Restore with `pg_restore --exit-on-error` into a separate
database and check readiness, decision replay and worker recovery against
that copy before promoting a restore. Keep old signing public keys for
historical verification.

Kustomize rendered the manifests locally. PostgreSQL 17 ran schema migrations
and restored a synthetic decision from a custom-format backup into a fresh
database. Cluster rollout, pod disruption behavior and KEDA scaling still
require a target cluster.
