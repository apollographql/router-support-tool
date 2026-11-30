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

Each field has the same meaning and default as the `router-diagnostics-chart` value it mirrors.

Collecting a support bundle never rolls the router's pods. Neither editing `spec.diagnostics` nor setting the trigger annotation changes the router's Deployment or its pod template.

## Collecting a support bundle

A support bundle collection is triggered by setting the `apollographql.com/collect-diagnostics` annotation in the `Supergraph`'s `metadata.annotations`. This is not `spec.annotations`, which the Operator copies to the resources it creates. Each distinct value of the annotation triggers at most one collection: if a newer value arrives while a collection is running, only the newest is collected (see [Monitoring the Job](#monitoring-the-job)). A value that is superseded is never collected and never appears in `status.diagnostics`. To know which value a result belongs to, compare `status.diagnostics.trigger` with the annotation. The Operator records the last value it handled in `status.diagnostics.trigger`. It does not re-collect when the router, the `Supergraph` or the Operator restarts, when the annotation is re-applied with the same value, or if the Job is later deleted.

1. The cluster administrator enables diagnostics in the Operator's Helm values. Support bundle collection is off by default because it needs permissions the Operator does not otherwise hold.

   ```yaml
   # Operator Helm values
   diagnostics:
     enabled: true
   ```

   Setting `diagnostics.enabled` to `true` does three things:

   - It creates the `router-diagnostics` ServiceAccount and read-only ClusterRoles bound to it, in each namespace in `diagnostics.namespaces` (by default, the namespaces the Operator watches for `Supergraph`s). The Job runs as this ServiceAccount.
   - It gives the Operator permission to create and manage Jobs in each of those namespaces.
   - It tells the Operator that diagnostics is enabled. While it is `false`, the Operator does not create Jobs and a new annotation value is rejected with reason `DiagnosticsDisabled`.

   See [Permissions](#permissions) for more details.

2. The customer adds `spec.diagnostics` to the `Supergraph` once (see [Configuring diagnostics on the `Supergraph`](#configuring-diagnostics-on-the-supergraph)). A `Supergraph` without it is rejected with reason `DiagnosticsNotConfigured`.

3. The user sets the annotation to a value that has not been used before, for example a timestamp. Note: The user who requests a collection needs `patch` on the `Supergraph`.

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
| `metricsPort` | The `Supergraph`'s `spec.networking.metricsPort`. When it is unset the router's Prometheus exporter is disabled and the value is omitted. |
| `logs.*` | From `spec.diagnostics.logs` |
| `job.storage.*` | From `spec.diagnostics.storage` (`specs/storage/object_storage.md`) |
| `job.collectNodeMetrics` | Always `true` |
| `job.podAnnotations` | From `spec.diagnostics.job.podAnnotations`. The Operator also sets them on the Job's pod. The chart uses them to compute `sidecar_injection_disabled` for `meta.json`. |
| `mode` | `operator` |
| `supergraph` | The `Supergraph`'s `metadata.name` |
| `metrics_enabled` | `true` when `spec.networking.metricsPort` is set, otherwise `false` |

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

## Permissions

To avoid giving the Job more access than it needs, the Job runs as a dedicated, read-only ServiceAccount named `router-diagnostics` in the `Supergraph`'s namespace, not as the Operator's own ServiceAccount. The Operator's Helm chart creates the ServiceAccount and its permissions when diagnostics is enabled:

```yaml
diagnostics:
  enabled: true
  namespaces: []        # defaults to config.controllers.supergraph.namespaces. Required when that is also empty (cluster-scoped Operator).
  serviceAccount:
    annotations: {}     # added to the router-diagnostics ServiceAccount for IRSA / Workload Identity. See specs/storage/object_storage.md → Credentials.
rbac:
  create: true          # existing Operator chart value. Set to false for a second Operator install to reuse the first install's ClusterRoles.
```

The `router-diagnostics` ServiceAccount is granted two ClusterRoles. One covers objects inside a router's namespace and is bound per namespace. The other covers cluster-scoped node reads and needs a `ClusterRoleBinding`.

```mermaid
flowchart TD
    SA["router-diagnostics ServiceAccount, one per namespace"]
    SA -->|bound by| RB["RoleBinding, one per namespace"]
    SA -->|bound by| CRB["ClusterRoleBinding, one covering every listed namespace"]
    RB -->|grants| NR["ClusterRole: namespaced reads"]
    CRB -->|grants| NDR["ClusterRole: node reads"]
    NR -->|covers| NC["Inside each namespace: pods, logs, workloads"]
    NDR -->|covers| CC["Cluster-wide: list on nodes, get on nodes/stats"]
```

When `diagnostics.enabled` is `true`, the chart:

- Creates the two `ClusterRole`s shown above. One holds the namespaced read permissions the base spec needs (`specs/deployment/on-demand-collection.md` → Running under your own ServiceAccount). The other holds the cluster-scoped node reads, `list` on `nodes` and `get` on `nodes/stats` (`specs/deployment/on-demand-collection.md` → Kubelet stats RBAC).

- Creates the `router-diagnostics` ServiceAccount with `diagnostics.serviceAccount.annotations` and binds the namespaced `ClusterRole` to it with a `RoleBinding` in each namespace in `diagnostics.namespaces`. The node `ClusterRole` is bound with one `ClusterRoleBinding` whose subjects are the ServiceAccount in each of those namespaces because a `RoleBinding` cannot grant cluster-scoped resources. When `diagnostics.namespaces` is empty it uses `config.controllers.supergraph.namespaces`. If both are empty, which means the Operator is cluster-scoped, enabling diagnostics fails the chart render with an error asking for `diagnostics.namespaces`. The ServiceAccount is namespaced and the chart cannot know which namespaces need one. Installs that do not enable diagnostics are unaffected.

- Lets the Operator run collections in each namespace in `diagnostics.namespaces`. In each, the chart creates a `RoleBinding` for the Operator. It allows `create`, `get`, `list`, `watch` and `delete` on Jobs and read access to ServiceAccounts. A `Supergraph` in any other namespace has no `router-diagnostics` ServiceAccount and the Operator can neither create Jobs nor read ServiceAccounts there. Its trigger is rejected with reason `ServiceAccountNotFound`.

- Skips creating the ClusterRoles when `rbac.create` is `false`. ClusterRoles are cluster-wide, therefore, a second Operator install in the same cluster sets this to reuse the first install's. This requires the first install to have enabled diagnostics.

- Creates the ServiceAccounts, the `RoleBinding`s and the node `ClusterRoleBinding` for each install, regardless of what `rbac.create` is. Operator installs in the same cluster therefore need disjoint `diagnostics.namespaces`. An overlapping namespace makes the second install fail.

Storage credentials are provided as in job mode through `diagnostics.storage.existingSecret` or through the ServiceAccount annotations above.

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
| `Accepted` | Diagnostics is enabled and configured, and the ServiceAccount exists. | Diagnostics is not enabled in the Operator (reason `DiagnosticsDisabled`), the `Supergraph` has no `spec.diagnostics` (reason `DiagnosticsNotConfigured`), or the `router-diagnostics` ServiceAccount cannot be found or read in the namespace (reason `ServiceAccountNotFound`, with the API error in the `message`). No Job is created. |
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
    [*] --> NotAccepted: annotation set to a new value, Accepted=False, reason DiagnosticsDisabled, DiagnosticsNotConfigured or ServiceAccountNotFound
    [*] --> Accepted: annotation set to a new value, Accepted=True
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
