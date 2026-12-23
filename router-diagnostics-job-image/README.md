# router-diagnostics Job image

The container image the router support tool's `mode: job` runs bundling a pinned troubleshoot `support-bundle`
binary plus `aws-cli`/`gcloud`/`curl` for the object-storage upload paths and `kubectl`/`curl` for
the `router-metrics` collector which lists router pods and scrapes each one when collection runs.

For the Operator-managed routers, the image also bundles `helm`, a copy of `router-diagnostics-chart` at
`/opt/router-diagnostics-chart` (the same version as the image), and `/usr/local/bin/render-and-collect`.
The Operator sets `render-and-collect` as the Job's command. See [Apollo Operator](#apollo-operator).

## Apollo Operator

`render-and-collect` renders the chart from the environment variables below and then runs
`router-diagnostics-chart/files/collect-and-upload.sh`, the script `mode: job` runs, against the rendered spec.

The Operator sets these from the `Supergraph` (see `specs/deployment/operator.md` → How the Job is configured). A
missing or invalid variable fails the Job before anything is collected.

| Variable | Required | `router-diagnostics-chart` value | Meaning |
| --- | --- | --- | --- |
| `ROUTER_DIAGNOSTICS_NAMESPACE` | Yes | `namespace` | The `Supergraph`'s namespace where the router runs. |
| `ROUTER_DIAGNOSTICS_SELECTOR` | No | `selector` | Pod label selector for the router. The chart's default applies when empty. |
| `ROUTER_DIAGNOSTICS_SUPERGRAPH` | Yes | `operator.supergraph` | The name of the `Supergraph` collected. Recorded in `meta.json` as `supergraph`. |
| `ROUTER_DIAGNOSTICS_METRICS_PORT` | No | `metricsPort` | The router's Prometheus port, 1 to 65535. Leave unset when the exporter is disabled. When it is unset, `operator.metricsEnabled` is `false`, `meta.json` records `metrics_enabled: false`, and the `router-metrics` collector doesn't scrape any pods. |
| `ROUTER_DIAGNOSTICS_LOGS_MAX_AGE` | No | `logs.maxAge` | Only collect logs newer than this, for example, `2h`. |
| `ROUTER_DIAGNOSTICS_LOGS_MAX_LINES` | No | `logs.maxLines` | The most log lines to collect per container, a positive integer. |
| `ROUTER_DIAGNOSTICS_POD_ANNOTATIONS` | No | `job.podAnnotations` | JSON object of the annotations on the Job's pod. The chart uses it to compute `sidecar_injection_disabled` for `meta.json`. |
| `ROUTER_DIAGNOSTICS_STORAGE_PROVIDER` | Yes | `job.storage.provider` | `s3`, `gcs` or `url`. |
| `ROUTER_DIAGNOSTICS_STORAGE_BUCKET` | `s3` and `gcs` | `job.storage.bucket` | The bucket the bundle is uploaded to. |
| `ROUTER_DIAGNOSTICS_STORAGE_PREFIX` | No | `job.storage.prefix` | Key prefix for the uploaded object, for example `router-bundles/`. |
| `ROUTER_DIAGNOSTICS_STORAGE_S3_REGION` | No | `job.storage.s3.region` | The S3 region. |
| `ROUTER_DIAGNOSTICS_STORAGE_S3_ENDPOINT` | No | `job.storage.s3.endpoint` | A custom S3-compatible endpoint. |
| `ROUTER_DIAGNOSTICS_STORAGE_S3_FORCE_PATH_STYLE` | No | `job.storage.s3.forcePathStyle` | `true` or `false`. |
| `ROUTER_DIAGNOSTICS_STORAGE_GCS_PROJECT` | No | `job.storage.gcs.project` | The GCP project. |
| `ROUTER_DIAGNOSTICS_STORAGE_URL_ENDPOINT` | `url` | `job.storage.url.endpoint` | The URL the bundle is uploaded to. |
| `ROUTER_DIAGNOSTICS_STORAGE_URL_METHOD` | No | `job.storage.url.method` | `PUT` (the default) or `POST`. |
| `ROUTER_DIAGNOSTICS_STORAGE_URL_HEADERS` | No | `job.storage.url.headers` | JSON object of extra request headers. Headers mounted from a Secret at `/var/run/secrets/router-diagnostics-storage-headers` are sent too. |

These names and their meanings are a stable contract between the Operator and the image (see
`specs/deployment/operator.md` → Environment variables). Renaming or removing a variable, or adding a required one, is a
breaking change. A new variable is optional and the Job behaves as it did before when it is unset.

`render-and-collect` warns about every `ROUTER_DIAGNOSTICS_*` variable with a non-empty value that isn't in the table,
for example, one an Operator newer than the image passes. It prints one line per variable to stderr:

```
ROUTER_DIAGNOSTICS_X is not supported by this image (version 2.1.0) and was ignored
```

The version is the image's copy of `router-diagnostics-chart`. The unknown variable names are recorded in `meta.json` as
`unrecognized_variables`. Unknown variables are ignored and the Job still collects and uploads the bundle. A variable in the table that doesn't apply to
the storage provider, such as `ROUTER_DIAGNOSTICS_STORAGE_GCS_PROJECT` with `s3`, is not reported.

Storage credentials are not passed through these variables and are passed the same way as job mode: they come from the cloud CLIs'
own environment (`AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `GOOGLE_APPLICATION_CREDENTIALS`) or from the
`router-diagnostics` ServiceAccount's IRSA or Workload Identity annotations.

## Local build and test

Build from the repository root. The image copies `router-diagnostics-chart`.

```bash
docker build --platform linux/arm64 -f router-diagnostics-job-image/Dockerfile -t router-diagnostics-job-image:dev .
```

Use `linux/amd64` instead if your `kind` nodes are x86.

```bash
kind load docker-image router-diagnostics-job-image:dev --name <your-cluster>

helm upgrade --install router-diagnostics router-diagnostics-chart \
  --namespace <namespace> \
  --set namespace=<namespace> \
  --set mode=job \
  --set job.image.repository=router-diagnostics-job-image \
  --set job.image.tag=dev \
  --set job.image.pullPolicy=IfNotPresent \
  --set job.storage.provider=url \
  --set job.storage.url.endpoint=<your-upload-endpoint>
```

`job.storage.provider` is required for `mode: job`. `url` is the simplest option for a local test loop since it needs no cloud credentials, just an HTTP(S) endpoint to receive the upload. Go to `specs/storage/object_storage.md` for details.
