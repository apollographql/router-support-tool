# router-diagnostics-chart

![Version: 2.0.0](https://img.shields.io/badge/Version-2.0.0-informational?style=flat-square) ![Type: application](https://img.shields.io/badge/Type-application-informational?style=flat-square) ![AppVersion: 1](https://img.shields.io/badge/AppVersion-1-informational?style=flat-square)

On-demand troubleshoot.sh support-bundle collection for Apollo Router.

## Values

| Key | Type | Default | Description |
|-----|------|---------|-------------|
| configMapName | string | `""` | Raw-manifest / custom deployments only. Name of the ConfigMap holding the router's rendered config. Defaults to label-based discovery (via `selector`). Leave unset when the router was deployed via the official Apollo Helm chart. |
| job | object | `{"activeDeadlineSeconds":600,"collectNodeMetrics":true,"image":{"pullPolicy":"IfNotPresent","repository":"apollograph/router-diagnostics","tag":"2.0.0"},"imagePullSecrets":[],"podAnnotations":{},"podLabels":{},"serviceAccount":{"annotations":{},"create":true,"name":""},"storage":{"bucket":"","existingSecret":"","gcs":{"credentialsJson":"","project":""},"prefix":"","provider":"","s3":{"accessKeyId":"","endpoint":"","forcePathStyle":false,"region":"","secretAccessKey":""},"url":{"endpoint":"","headers":{},"method":"PUT"}},"ttlSecondsAfterFinished":3600}` | mode: job only |
| job.activeDeadlineSeconds | int | `600` | Optional. Maximum seconds the Job may run before Kubernetes terminates its pod and marks the Job failed (reason `DeadlineExceeded`). A deadline that is too short kills a legitimate collection before its bundle is uploaded and no bundle is produced, raise it if your collection takes longer. Must be a positive integer. Set to `null` (`--set job.activeDeadlineSeconds=null`) to set no deadline. |
| job.collectNodeMetrics | bool | `true` | Optional. Set to false to skip creating the cluster-scoped ClusterRole and ClusterRoleBinding. Without them the Job cannot read container memory and CPU usage from the kubelet or collect node pressure conditions. Everything else is still collected. |
| job.image.repository | string | `"apollograph/router-diagnostics"` | The image bundling the support-bundle binary Apollo publishes, tagged to match this chart's own release version. The troubleshoot.sh version it bundles is a separate, independently-pinned detail — see a collected bundle's meta.json find out which one. Override only to pin an older release or point at a private mirror. |
| job.imagePullSecrets | list | `[]` | Optional. Names of existing image pull secrets to attach to the Job's pod, in the standard Kubernetes `imagePullSecrets` shape (e.g. `[{name: my-registry-secret}]`). Only needed if you've overridden `job.image.repository` to point at a private mirror. |
| job.podAnnotations | object | `{}` | Annotations merged onto the Job's pod template. Customer-supplied keys win over the defaults below (sidecar.istio.io/inject: "false", linkerd.io/inject: disabled) rather than replacing them wholesale. |
| job.podLabels | object | `{}` | Arbitrary labels merged onto the Job's pod template. |
| job.serviceAccount.annotations | object | `{}` | Merged onto the Job's ServiceAccount. Cannot be combined with `create: false`. Carries `eks.amazonaws.com/role-arn` for IRSA or `iam.gke.io/gcp-service-account` for Workload Identity, whichever matches `job.storage.provider` — the recommended credential path for `job.storage`, needing no Secret. See specs/storage/object_storage.md -> Credentials. |
| job.serviceAccount.create | bool | `true` | Whether the chart creates the Job's ServiceAccount (`router-diagnostics-job`) and the Role, RoleBinding, ClusterRole and ClusterRoleBinding that go with it. Set to `false` to run under your own ServiceAccount, named in `name`, which must hold the grants in specs/deployment/on-demand-collection.md -> Running under your own ServiceAccount. |
| job.serviceAccount.name | string | `""` | Name of an existing ServiceAccount in the release namespace for the Job's pod to run as. Required when `create` is `false` and must be unset when `create` is `true`. |
| job.storage.bucket | string | `""` | Required for `provider: s3`/`gcs`. Destination bucket for the uploaded bundle. |
| job.storage.existingSecret | string | `""` | Optional. Name of a Secret the customer creates themselves. For `provider: s3`, holds `AWS_ACCESS_KEY_ID`/`AWS_SECRET_ACCESS_KEY` keys; for `provider: gcs`, a GCP service-account JSON key; for `provider: url`, arbitrary keys, each becoming a header on the upload request (key = header name, value = header value). Mutually exclusive with the static `s3`/`gcs` credential values above — set at most one credential path. Not mutually exclusive with `url.headers` for `provider: url`; see specs/storage/object_storage.md -> Credentials. |
| job.storage.gcs.credentialsJson | string | `""` | Optional, not recommended. A GCP service-account JSON key, templated directly into the Job's container as a mounted file — visible in `helm get values` and git history if committed. Prefer `existingSecret` or Workload Identity (`job.serviceAccount.annotations`) instead. Set this via `-f values.yaml` or `--set-json`, never plain `--set` — Helm's `--set` parses commas and braces as its own list/map syntax and will silently mangle the JSON. |
| job.storage.gcs.project | string | `""` | Optional for `provider: gcs`. The GCP project `gcloud` bills API calls to. |
| job.storage.prefix | string | `""` | Optional, `provider: s3`/`gcs` only. Key prefix within the bucket, e.g. `router-bundles/`. |
| job.storage.provider | string | `""` | Required for `mode: job`. `s3` (AWS S3 or an S3-compatible store, e.g. MinIO/Ceph RGW, via `job.storage.s3`), `gcs`, or `url` (a plain HTTP(S) PUT/POST to an endpoint you control). |
| job.storage.s3.accessKeyId | string | `""` | Optional, not recommended. Static credential, templated directly into the Job's container — visible in `helm get values` and git history if committed. Prefer `existingSecret` or IRSA (`job.serviceAccount.annotations`) instead. |
| job.storage.s3.endpoint | string | `""` | Optional. Override for a non-AWS S3-compatible store (MinIO, Ceph RGW, etc). |
| job.storage.s3.forcePathStyle | bool | `false` | Optional. Most on-prem S3-compatible stores need this set true. |
| job.storage.s3.region | string | `""` | Required for `provider: s3` unless using an S3-compatible store where the region is implied by `endpoint`. |
| job.storage.s3.secretAccessKey | string | `""` | Optional, not recommended. See `accessKeyId` above for why. |
| job.storage.url.endpoint | string | `""` | Required for `provider: url`. The bare HTTP(S) endpoint the bundle is uploaded to. |
| job.storage.url.headers | object | `{}` | Optional for `provider: url`. Static headers templated directly into the upload request — visible in `helm get values` and git history if committed. Sent alongside (not instead of) any headers sourced from `existingSecret` below. See specs/storage/object_storage.md -> Credentials. |
| job.storage.url.method | string | `"PUT"` | Optional for `provider: url`. `PUT` or `POST`. |
| job.ttlSecondsAfterFinished | int | `3600` | Seconds after the Job finishes before Kubernetes garbage-collects it (and its pod). Keeps the cluster from accumulating a completed Job/pod per collection. |
| logs.maxAge | string | `""` | Optional. Maps to the `logs` collector's `limits.maxAge`, e.g. `2h`. Left unset, collection is uncapped by age. |
| logs.maxLines | string | `""` | Optional. Maps to `limits.maxLines`. Left unset, troubleshoot.sh's own default (10000) applies — this chart does not re-declare that default. |
| metricsPort | string | `""` | Optional. Port the router's metrics endpoint listens on. Defaults to `9090`. Only set this if your exporter uses a different port. |
| mode | string | `""` | Required. `local`, `job`, or `operator`. |
| namespace | string | `""` | Required. The router's namespace. Rendered into every collector that accepts a namespace, including `clusterResources.namespaces` as a single-element list. Never rely on the invoking kubectl context's default namespace. |
| operator | object | `{"metricsEnabled":false,"supergraph":"","unrecognizedVariables":[]}` | mode: operator only. Set by the Apollo Operator. |
| operator.metricsEnabled | bool | `false` | Whether the `Supergraph` configures a metrics port. Recorded in `meta.json` as `metrics_enabled`. |
| operator.supergraph | string | `""` | The name of the `Supergraph` collected, set by the Apollo Operator. Recorded in `meta.json` as `supergraph`. |
| operator.unrecognizedVariables | list | `[]` | The names of the `ROUTER_DIAGNOSTICS_*` environment variables the Job didn't recognize set by the Job. Recorded in `meta.json` as `unrecognized_variables`. |
| selector | string | `""` | Raw-manifest / custom deployments only. Pod label selector for the router, e.g. `app=my-router`. Defaults to the official chart's own `app.kubernetes.io/name=router` label — leave unset when the router was deployed via the official Apollo Helm chart. Also selects which pods the `router-metrics` collector scrapes. Set it on the official chart if the router's `app.kubernetes.io/name` label isn't `router` (for example, with `router.nameOverride` or an aliased install). |

----------------------------------------------
Autogenerated from chart metadata using [helm-docs v1.14.2](https://github.com/norwoodj/helm-docs/releases/v1.14.2)
