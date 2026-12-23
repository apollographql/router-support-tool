# Deployment — Apollo Operator

This document specifies how a customer running routers through the [Apollo GraphOS Operator](https://github.com/apollographql/operator) requests an on-demand collection of a support bundle ([`specs/trigger/flare.md`](../trigger/flare.md)). Collection runs as it does in `mode: job` ([`specs/deployment/on-demand-collection.md`](on-demand-collection.md)), the same Job image collects the base spec ([`specs/collection/base_spec.md`](../collection/base_spec.md)) and the bundle lands in customer-provided object storage ([`specs/storage/object_storage.md`](../storage/object_storage.md)). This file only includes details that are specific to Operator-managed routers.

## Configuring diagnostics on the `Supergraph`

Support bundle collection is configured on the `Supergraph` resource in `spec.diagnostics`. The configuration describes how every collection from that `Supergraph` runs. It does not cause a collection by itself (see [Collecting a support bundle](#collecting-a-support-bundle)).

```yaml
apiVersion: apollographql.com/v1alpha4
kind: Supergraph
metadata:
  name: my-supergraph
  namespace: apollo
spec:
  # ... the router's existing configuration ...
  diagnostics:
    storage:
      provider: s3
      bucket: my-router-diagnostics
      prefix: router-bundles/
      s3:
        region: us-east-1
      existingSecret: ""
    logs:
      maxAge: 2h
      maxLines: 10000
    ttlSecondsAfterFinished: 3600
    activeDeadlineSeconds: 600
    job:
      podAnnotations: {}
      podLabels: {}
```

Each field mirrors a `router-diagnostics-chart` value with the same meaning and default. Fields map to the chart value of the same name under `job.`, so `storage` maps to `job.storage`. The one exception is `logs`, which maps to the chart's top-level `logs`.

Storage credentials come from `spec.diagnostics.storage.existingSecret`, or from annotations on the `router-diagnostics` ServiceAccount set through `diagnostics.serviceAccount.annotations` in the Operator's Helm values (see [Permissions](#permissions)). See `specs/storage/object_storage.md` → Credentials.

## Collecting a support bundle

A support bundle collection is triggered by setting the `apollographql.com/collect-diagnostics` annotation in the `Supergraph`'s `metadata.annotations`. Each distinct value of the annotation triggers at most one collection: if a newer value arrives while a collection is running, only the newest is collected (see [Monitoring the Job](#monitoring-the-job)). A value that is superseded is never collected and never appears in `status.diagnostics`. The Operator records the last value it handled in `status.diagnostics.trigger` and `status.diagnostics` holds only the most recent trigger. It does not re-collect when the router, the `Supergraph` or the Operator restarts, when the annotation is re-applied with the same value, or if the Job is later deleted.

Since the annotation is the trigger, set it with `kubectl annotate`, rather than keeping it in a manifest that is re-applied. A `Supergraph` that is deleted and recreated with the annotation still set loses its `status`, and therefore, the Operator treats the value as new and collects once more.

Collecting a support bundle never rolls the router's pods. Neither editing `spec.diagnostics` nor setting the trigger annotation changes the router's Deployment or its pod template.

1. The cluster administrator enables diagnostics in the Operator's Helm values. Support bundle collection is off by default because it needs permissions the Operator does not otherwise hold.

   ```yaml
   # Operator Helm values
   diagnostics:
     enabled: true
   ```

   Setting `diagnostics.enabled` to `true` does three things:

   - It creates the `router-diagnostics` ServiceAccount and read-only ClusterRoles bound to it, in each namespace in `diagnostics.namespaces` (by default, the namespaces the Operator watches for `Supergraph`s). The Job runs as this ServiceAccount.
   - It gives the Operator permission to create and manage Jobs and to read ServiceAccounts in each namespace in `diagnostics.namespaces`.
   - It tells the Operator that diagnostics is enabled. The chart always creates the `apollo-operator-diagnostics-config` ConfigMap, a separate ConfigMap from the Operator's main config, and mounts it in the Operator's pod at `/diagnostics-config`. It holds a `diagnostics` section with `enabled`, which is `false` when diagnostics is not enabled. When `enabled` is `false`, the Operator does not create Jobs and a new annotation value is rejected with reason `DiagnosticsDisabled`.

   See [Permissions](#permissions) for more details.

   Enabling diagnostics does not restart the Operator. The diagnostics settings are in their own ConfigMap, separate from the Operator's main config, so changing them never restarts the Operator. It reads the file while it runs and picks up the change once Kubernetes has updated the file in its pod which can take up to about two minutes. A trigger set before then is rejected with reason `DiagnosticsDisabled` and is not retried. Therefore, we recommend waiting two minutes after enabling diagnostics before setting the annotation. The wait can be shortened by updating an annotation on the Operator's pod (see the [Kubernetes docs](https://kubernetes.io/docs/tasks/configure-pod-container/configure-pod-configmap/#mounted-configmaps-are-updated-automatically)).

2. The customer adds `spec.diagnostics` to the `Supergraph` once (see [Configuring diagnostics on the `Supergraph`](#configuring-diagnostics-on-the-supergraph)). A `Supergraph` without it is rejected with reason `DiagnosticsNotConfigured`.

3. The user sets the annotation to a value that has not been used before, for example a timestamp. If diagnostics was only just enabled, wait two minutes first (see step 1). Note: The user who requests a collection needs `patch` on the `Supergraph`.

   ```bash
   kubectl annotate supergraph my-supergraph -n apollo \
     apollographql.com/collect-diagnostics="$(date +%s)" --overwrite
   ```

4. When the Operator sees a new annotation value, it creates a Job in the `Supergraph`'s namespace. The Job is named `router-diagnostics-<supergraph>-<suffix>`. `<suffix>` is the first 8 hex characters of the SHA-256 of `<supergraph>/<annotation value>` and `<supergraph>` is the `Supergraph`'s `metadata.name` truncated to 35 characters, so the name never exceeds Kubernetes' 63-character limit. `status.diagnostics.jobName` reports the actual name. The Operator passes the Job the values the base spec needs as environment variables (see [How the Job is configured](#how-the-job-is-configured)).

5. The Job runs the `mode: job` image with a few additions (see [Job image](#job-image)). The Job's command renders `router-diagnostics-chart` to produce the SupportBundle spec. It then collects the spec, redacts it, and uploads the bundle (the same as in job mode).

6. The Operator reports the outcome in the `Supergraph`'s `status.diagnostics`.

To collect again, the user sets the annotation to a new value. To change how collections run, the user edits `spec.diagnostics` first.

### Cleanup

The Job is owned by the `Supergraph`. As with job mode, the Job and its pod are deleted `ttlSecondsAfterFinished` after completion. Deleting the `Supergraph` deletes its Jobs. The annotation and `status.diagnostics` stay on the `Supergraph` and are not cleared by the Operator.

## How the Job is configured

The Operator works out the values the base spec needs, the same ones a customer sets when installing `router-diagnostics-chart` (see [`specs/deployment/on-demand-collection.md`](on-demand-collection.md) → Chart values common to both modes). It reads them from the `Supergraph` resource and passes them to the Job as environment variables.

| `router-diagnostics-chart` value | Value for an Operator-managed router |
| --- | --- |
| `namespace` | The namespace of the `Supergraph` resource. |
| `selector` | `apollographql.com/supergraph=<Supergraph metadata.name>`. This matches what the Operator labels the router's pods and ConfigMaps with. |
| `metricsPort` | The `Supergraph`'s `spec.networking.metricsPort`. When it is unset the router's Prometheus exporter is disabled and the value is omitted. The `router-metrics` collector then scrapes no pods and records why (`specs/collection/base_spec.md` → Per-pod metrics collection). |
| `logs.*` | From `spec.diagnostics.logs` |
| `job.storage.*` | From `spec.diagnostics.storage` (`specs/storage/object_storage.md`) |
| `job.collectNodeMetrics` | Always `true` |
| `job.podAnnotations` | From `spec.diagnostics.job.podAnnotations`. The Operator sets them on the Job's pod, along with the two annotations `mode: job` adds by default to disable Istio and Linkerd sidecar injection. If the customer sets either of those two annotations, the customer's value is used. See `specs/deployment/on-demand-collection.md` → Service mesh environments. The chart uses them to compute `sidecar_injection_disabled` for `meta.json`. |
| `mode` | `operator` |
| `operator.supergraph` | The `Supergraph`'s `metadata.name` |
| `operator.metricsEnabled` | `true` when `spec.networking.metricsPort` is set, otherwise `false` |
| `operator.unrecognizedVariables` | Set by the Job, not the Operator. See [Environment variables](#environment-variables). |

### Environment variables

The `ROUTER_DIAGNOSTICS_*` variables are listed in `router-diagnostics-job-image/README.md`. Their names and meanings are a stable contract between the Operator and the Job image:

- Renaming or removing a variable, or adding a required one, is a breaking change.
- A new variable is optional, and when it is unset, the Job behaves as it did before the variable existed.

The Job warns about every `ROUTER_DIAGNOSTICS_*` variable with a non-empty value that it does not recognize, for example, one an Operator newer than the image passes. It prints one warning per variable to stderr, naming the variable and the version of the image's chart and records the variable's name in `meta.json` as `unrecognized_variables`. The Job ignores the variable and still collects and uploads the bundle. A recognized variable that does not apply, such as an S3 setting when the storage provider is `gcs`, is not reported.

The Operator sets `enableServiceLinks: false` on the Job's pod so Kubernetes does not inject `ROUTER_DIAGNOSTICS_*` variables for a Service whose name matches.

## Job image

The Operator runs job mode's image, `router-diagnostics-job-image`, with three additions so the Job can render the chart itself when it starts. The Operator sets the script as the Job's `command`.

- the `helm` binary
- a copy of `router-diagnostics-chart`
- a script that renders the chart with the values the Operator passes, then collects and uploads the bundle as job mode does.

The Job's image defaults to the `router-diagnostics-job-image` tag released with the Operator. To use a different image, for example, one mirrored to a private registry, set it in the Operator's Helm values:

```yaml
diagnostics:
  jobImage: "docker.io/apollograph/router-diagnostics:<version>"
```

The Operator creates the Job. The chart passes `diagnostics.jobImage` to the Operator in the same `apollo-operator-diagnostics-config` ConfigMap only when diagnostics is enabled and `jobImage` is set. An Operator whose diagnostics config omits it uses the `router-diagnostics-job-image` tag released with it.

A `diagnostics.jobImage` override should be the Operator's default image version or newer. An older image ignores variables it does not recognize (see [Environment variables](#environment-variables)).

## Permissions

To avoid giving the Job more access than it needs, the Job runs as a dedicated, read-only ServiceAccount named `router-diagnostics` in the `Supergraph`'s namespace. The Operator's Helm chart creates the ServiceAccount and its permissions when diagnostics is enabled:

```yaml
diagnostics:
  enabled: true
  namespaces: []        # defaults to config.controllers.supergraph.namespaces. Required when that is also empty (cluster-scoped Operator).
  serviceAccount:
    annotations: {}     # added to the router-diagnostics ServiceAccount for IRSA / Workload Identity. See specs/storage/object_storage.md → Credentials.
    imagePullSecrets: []  # names of existing docker-registry Secrets added to the router-diagnostics ServiceAccount so the Job can pull a diagnostics.jobImage from a private registry.
```

`diagnostics.namespaces` defaults to `config.controllers.supergraph.namespaces`. If both are empty (a cluster-scoped Operator), enabling diagnostics fails the chart render and asks for `diagnostics.namespaces`. If more than one Operator is installed in a cluster, their `diagnostics.namespaces` must not overlap. An overlap makes the second install fail.

When `diagnostics.enabled` is `true`, the chart creates a `router-diagnostics` ServiceAccount with `diagnostics.serviceAccount.annotations` and `diagnostics.serviceAccount.imagePullSecrets` in each namespace in `diagnostics.namespaces` and it creates three ClusterRoles. The chart does not create the pull Secrets: each one named in `imagePullSecrets` must already exist in every namespace in `diagnostics.namespaces`. `rbac.create` does not affect them. See the diagram below for how they are bound.

- The namespaced-reads role is granted to the `router-diagnostics` ServiceAccount. It covers the reads the base spec needs inside a router's namespace and is bound per namespace. See `specs/deployment/on-demand-collection.md` → Running under your own ServiceAccount. [1]
- The node-reads role is granted to the `router-diagnostics` ServiceAccount. It covers `list` on `nodes` and `get` on `nodes/stats`, which are cluster-scoped, so it needs a `ClusterRoleBinding`. See `specs/deployment/on-demand-collection.md` → Kubelet stats RBAC. [2]
- The Operator role is granted to the Operator's ServiceAccount in each namespace in `diagnostics.namespaces`. It lets the Operator create and manage Jobs and read ServiceAccounts: `get`, `list`, `watch`, `create` and `delete` on `jobs`, and `get` on `serviceaccounts`. This is the minimum the Operator needs. [3]

Each binding takes the name of the ClusterRole it grants, so a `ClusterRoleBinding`, which is cluster-wide, carries the operator namespace in its name and two Operators never collide.

```mermaid
flowchart TD
    SA["router-diagnostics ServiceAccount, one per namespace"]
    SA -->|bound by| RB["RoleBinding, one per namespace"]
    SA -->|bound by| CRB["ClusterRoleBinding, one covering every listed namespace"]
    RB -->|grants| NR["[1] ClusterRole apollo-operator-#lt;operator-namespace#gt;:diagnostics-namespace"]
    CRB -->|grants| NDR["[2] ClusterRole apollo-operator-#lt;operator-namespace#gt;:diagnostics-nodes"]
    NR -->|covers| NC["Inside each namespace: pods, logs, workloads"]
    NDR -->|covers| CC["Cluster-wide: list on nodes, get on nodes/stats"]
    OSA["Operator ServiceAccount"]
    OSA -->|bound by| OB["RoleBinding, one per namespace"]
    OB -->|grants| JR["[3] ClusterRole apollo-operator-#lt;operator-namespace#gt;:diagnostics-jobs"]
    JR -->|covers| JC["Inside each namespace: create and manage Jobs, read ServiceAccounts"]
```

## Monitoring the Job

The Operator reports progress in the `Supergraph`'s `status.diagnostics`. `status.diagnostics` describes the most recent trigger only.

| Field | Meaning |
| --- | --- |
| `trigger` | The annotation value this status describes |
| `jobName` | The Job the Operator created |
| `startTime`, `completionTime` | Job start time and completion time |
| `bundle.uri` | Where the bundle was uploaded (for example `s3://my-router-diagnostics/router-bundles/support-bundle-<timestamp>.tar.gz`). Set only when `Complete` is `True` |
| `conditions` | `Accepted`, `JobCreated` and `Complete`. Each has a `status`, a `reason`, and a `message`. See the table below for more details. |

The Job can be monitored by reading the conditions outlined below:

| Condition | `True` means | `False` means |
| --- | --- | --- |
| `Accepted` | Diagnostics is enabled and configured, and the ServiceAccount exists. | Diagnostics is not enabled in the Operator (reason `DiagnosticsDisabled`), the `Supergraph` has no `spec.diagnostics` (reason `DiagnosticsNotConfigured`), or the `router-diagnostics` ServiceAccount cannot be found or read in the namespace, for example because the namespace is not in `diagnostics.namespaces` (reason `ServiceAccountUnavailable`, with the API error in the `message`). No Job is created. |
| `JobCreated` | The Operator created the Job. | Creating the Job failed, for example because the API server is unavailable or a Job with that name already exists (reason `JobCreateFailed`, with the error in the `message`). |
| `Complete` | The Job completed and the upload exited successfully as defined by `specs/storage/object_storage.md`. | The Job or its upload failed, or the Job ran longer than `activeDeadlineSeconds` (reason `JobFailed`). The `message` carries the failure reason from the Job's pod. |

- A collection is finished when `Complete` is `True` or when `Accepted`, `JobCreated` or `Complete` is `False`.

- The Operator never retries a trigger, including one where creating the Job failed. To try again, the user sets the annotation to a new value.

### Example 1. Successful support bundle collection

```mermaid
stateDiagram-v2
    direction LR
    [*] --> Accepted: annotation set to a new value, Accepted=True
    Accepted --> JobCreated: Job created, JobCreated=True
    JobCreated --> Complete: Job completes and upload succeeds, Complete=True
    Complete --> [*]: bundle.uri set
```

### Example 2. No Job is created

No Job is created when the trigger is not accepted, or when creating the Job fails, for example, because the API server is unavailable.

```mermaid
stateDiagram-v2
    direction LR
    state check <<choice>>
    [*] --> check: annotation set to a new value
    check --> NotAccepted: Accepted=False, reason DiagnosticsDisabled, DiagnosticsNotConfigured or ServiceAccountUnavailable
    check --> Accepted: Accepted=True
    Accepted --> CreateFailed: Job creation fails, JobCreated=False, reason JobCreateFailed
    NotAccepted --> [*]: never retried
    CreateFailed --> [*]: never retried
```

### Example 3. The Job runs and fails to collect a support bundle

```mermaid
stateDiagram-v2
    direction LR
    [*] --> Accepted: annotation set to a new value, Accepted=True
    Accepted --> JobCreated: Job created, JobCreated=True
    JobCreated --> JobFailed: Job or upload fails, Complete=False, reason JobFailed
    JobFailed --> [*]: never retried
```

### Example 4. A trigger arrives while a collection is running
The Operator runs one collection per `Supergraph` at a time. A new annotation value that arrives while a collection is running waits for it to finish before collecting. If several values arrive, only the latest is collected. The values it replaces are never collected and never appear in `status.diagnostics`. While a value is waiting, the Operator emits an Event on the `Supergraph` saying which collection it is waiting for.

```mermaid
stateDiagram-v2
    direction LR
    [*] --> ARunning: annotation set to value A, Job created
    ARunning --> ARunning: annotation set to value B, waits and an Event is emitted
    ARunning --> AFinished: first collection completes or fails
    AFinished --> BRunning: Operator starts the collection for B, status.diagnostics.trigger=B
    BRunning --> [*]: second collection completes or fails
```

## What differs in the bundle

Below we outline the differences in the `meta.json` file found in a support bundle collected via the Operator:

- `meta.json` records `mode: operator` as the mode.

- `meta.json` has a `supergraph` field whose value is the name of the `Supergraph` collected. This field will only be present in bundles collected with the Operator.

- `meta.json` also contains a `metrics_enabled` field indicating whether the `Supergraph` configures a metrics port. This field will only be present in bundles collected with the Operator.

- `meta.json` has an `unrecognized_variables` field listing the names of the `ROUTER_DIAGNOSTICS_*` variables the Job did not recognize (see [Environment variables](#environment-variables)). It is an empty list when there are none. This field will only be present in bundles collected with the Operator.
