# Verification plan

This spec lays out how we validate the support tool's behavior. We do not restate what is collected or how sanitization works here (see`specs/collection/base_spec.md` and `specs/collection/data_sanitization/`). This document is about how we prove those specs behave as intended, against real clusters.

## What we're testing

### Deployment tiers

Two of the deployment tiers in `specs/deployment/on-demand-collection.md` are in scope for this plan: the official Apollo Helm chart and raw manifest/custom deployment.

### Collection modes

Both `mode: local` and `mode: job` (`specs/deployment/on-demand-collection.md`) need coverage, but not symmetrically:

- `mode: job` pins the troubleshoot.sh support-bundle version via the image tag, which makes it the reproducible path — prefer it as the default.

- `mode: local` needs its own dedicated pass, but not full re-coverage of everything in this plan. What's actually different in that mode is the customer's own `kubectl`-based invocation path and permissions.

### Router condition matrix
Each of these scenarios will be tested per deployment tier: the official Apollo Helm chart and raw manifest/custom deployment. See [Applying the router condition matrix to RTF](#applying-the-router-condition-matrix-to-rtf) for how we will test this.

|  | Scenario | What it validates |
| --- | --- | --- |
| 1 | **All routers healthy** | Bundle collects everything expected, redaction runs, `meta.json` is accurate. |
| 2 | **Some routers degraded** | The tool identifies and collects from the affected pods. Healthy neighbors show no behavioral impact from collection running against degraded pods. |
| 3 | **All routers degraded** | The "safe to run at any time" claim holds under genuine degradation. A bundle is still produced. |
| 4 | **Routers under-resourced** | The negligible-resource-consumption claim holds when collection runs against a container already near its cgroup limit. This is also where an in-container collector would do the most damage if one is ever proposed — this scenario is the standing regression check against that. |
| 5 | **Router recently restarted** | `logs` collector's previous-container request produces `<name>-previous.log` and startup-time errors are present in the bundle. |
| 6 | **OOM in progress**: the router container's memory usage is actively climbing toward its cgroup limit (not yet kernel-OOM-killed). | Validates that running collection **while** this is happening doesn't push it over the edge. |

### Collector attribution scenarios

These tests validate that an empty section is always attributable to a specific, named cause. Each of these scenarios will be tested per deployment tier: the official Apollo Helm chart and raw manifest/custom deployment. See [Applying the collector attribution scenarios to RTF](#applying-the-collector-attribution-scenarios-to-rtf) for how we test these.

|  | Scenario | What it validates |
| --- | --- | --- |
| 1 | **Metrics/observability not configured** | Router deployed with Prometheus scraping disabled. Confirms the bundle still collects, no per-pod metrics files are written, and `router-metrics`'s output names each pod plus the overall reason (`no pod responded on port <metricsPort> — prometheus may not be enabled`). |
| 2 | **RBAC permission declined for a collector** | Environment's ServiceAccount/Role deliberately omits a permission a collector needs (e.g. `nodes/stats` for the kubelet stats collector, or read access to the router's ConfigMap). The affected collector degrades to empty/an attributable error rather than crashing the whole bundle.
| 3 | **One router's metrics endpoint not responding** | One router's exporter is disabled while its neighbors stay healthy. Confirms the healthy pods still get their own `<pod-name>.txt` and the silent pod gets its own `metrics not collected for pod <pod-name>: no response on port <metricsPort>` line, so a single missing file is attributable to that pod. |
| 4 | **Selector matches no router pods** | The chart's `selector` doesn't match the router's pod labels, which is what an official-chart install with `router.nameOverride` (or an aliased release) looks like when `selector` is left at its default. Confirms `router-metrics`'s output says `no pods matched selector <selector> in namespace <namespace>`, naming the selector to fix, instead of an empty section. |

The expected line for every case is defined in `specs/collection/base_spec.md` → Per-pod metrics collection; the per-pod file layout is `specs/collection/output.md` → `router-metrics` layout.

### Redaction Verification

Redaction fails silently so every test run has to confirm the specific secret value is actually gone not just that a rule reported firing:

1. Prove each redactor fired and that the secret is gone from the artifact a customer would receive.

2. **Per-redactor verification:** see the table below and `specs/collection/data_sanitization/` for details. 

| Redactor | Required scenario (condensed from the redactor's own spec) |
| --- | --- |
| `jwt_and_auth_config.md` | Two non-`Authorization` JWKS fetch headers (block-style, single-entry flow, quoted), a hardcoded `aws_sig_v4` key pair, a `default_chain` block. Confirm all masked, while header names/JWKS URL/issuer/algorithms/`default_chain` profile survive. Also confirm the known gap: in a two-entry flow list, only the first value is masked. |
| `header_values.md` | All three of `insert.value`, `insert.default` (JSONPath deliberately unresolvable), and `propagate.default` (source header absent) set to distinct values. Confirm masking on both the `configMap`/`clusterResources` surface and the `helm` collector's output. |
| `operation_bodies.md` | Supergraph request/response logging enabled; run an operation with a sentinel value in variables and an escaped quote in the query string. Confirm the sentinel is absent, surrounding log fields (`level`, `target`, trace IDs) survive, and every line is still valid JSON. Repeat with `format: text` to observe the documented gap there. |
| `redis_credentials.md` | A URL-embedded credential in both `user:pass@` and pathless `:pass@` forms, `username`/`password` as separate fields (quoted in one cache block, unquoted in another), and at least one Redis-backed cache left unconfigured. Confirm masking on both surfaces and that the unconfigured cache's absence is attributable. |
| `response_cache_invalidation_key.md` | `response_cache` enabled with a `shared_key` sentinel in `subgraph.all.invalidation`, a quoted one in a per-subgraph override, one in flow style, one as the last line of `router.yaml` with no trailing newline, another subgraph with the key unset or `""`, and, on Router `v2.19.0`+, one in `connector.all.invalidation` and a quoted one in a connector source's override. Confirm every sentinel is absent, `enabled`/`indexes` survive, the unset subgraph is not mangled, and a positive `CharactersRemoved` is reported. Confirm the `last-applied-configuration` annotation. The scenario also searches the whole extracted bundle for the sentinels, not only the dedicated ConfigMap file, and `mise run test-shared-key-redactor` runs the rendered patterns over every shape without a cluster (including the raw quoted value, which a JSON-wrapped ConfigMap never holds). |
| `subgraph_urls.md` | `override_subgraph_url` set for two subgraphs (one quoted, one not) followed by a top-level key; a `supergraphFile` schema with `@join__graph` URLs and a connector `baseURL`; a `@link` directive. Confirm masking everywhere, the key after the block survives, and subgraph names/`@link` URL survive. |

### Chart rendering across tiers and modes

The `router-diagnostics` chart must render correctly (`helm template` succeeds, output is valid) for every deployment tier × collection mode combination in scope.

## How this gets tested

### RTF Orchestrator

Used for everything behavioral: the router condition matrix, redaction, and troubleshoot.sh version coverage above.

#### What "environment" means for us

Each scenario is a `K8sEnvironment` that RTF deploys. We start with all routers healthy, a router Deployment and its ConfigMap, matching the official Apollo Helm chart or raw-manifest tier (see [Deployment tiers](#deployment-tiers)). An environment for this tool needs:

- The healthy router Deployment and ConfigMap above.

- **The router Deployment labeled `rtf.io/log-collection: "true"`.** RTF pulls the raw container logs into its own `output/logs/` alongside the bundle.

- A router config (`router.yaml`) that exercises every custom redactor's trigger conditions. See [Redaction](#redaction) above.

Everything that makes a test case *not* healthy happens after that, from the Scenario (see below).

#### Applying the router condition matrix to RTF

The environment itself is the same across every test case, and so is the Scenario's `command`. What varies is the matrix's scenario value, passed into that same script via `env_vars` (e.g. `SCENARIO: "{{ scenario }}"`). The script branches internally on that value to put the environment into whatever shape the test case needs, then runs the actual collection/verification commands. "All routers healthy" is simply the no-op branch.

The environment does differ for the Routers under-resourced test case, where `resources.limits` will be set tight from the start. We can verify this by reading the kubelet stats (`node-metrics/*.json` under `mode: local`, `host-collectors/run-host/router-resource-usage/nodes/*.json` under `mode: job`) and the per-pod files under `host-collectors/run-host/router-metrics/pods/` (raw Prometheus text, one `<pod-name>.txt` per pod) against `resources.limits`. Note: the `pods/` files only appear if the router's Prometheus exporter is enabled in this scenario's config and its worth checking whether the router can prioritize serving `/metrics` even under memory pressure, so this signal doesn't just go dark exactly when it matters most.

#### Applying the collector attribution scenarios to RTF

These are also just matrix dimension values on the same templated manifests. Every `router-metrics` check reads `host-collectors/run-host/router-metrics/pods/<pod-name>.txt` for scraped pods and `host-collectors/run-host/router-metrics.txt` for the collector's own explanation lines. Either a pod has a file or that output has a line naming it.

- **Metrics/observability not configured** — the `all-metrics-misconfigured` condition overwrites every router's config with one that disables the Prometheus exporter, before collection runs.

- **One router's metrics endpoint not responding** — the `some-metrics-misconfigured` condition does the same to exactly one router, so exactly one pod has a `no response` line and the rest have files.

- **Selector matches no router pods** — the `selector-mismatch` condition installs the chart with `selector` unset so its default `app.kubernetes.io/name=router` misses the environment's `app: router` pods. `router-logs` and `configMap` share that selector, so the checks that read them are skipped. It asserts that each collector says why it collected nothing and writes no files.

- **Kubelet stats declined** — the `kubelet-declined` condition turns the kubelet read off at install.

- **Kubelet stats refused** — Once, in `healthy` on the newest Router 2 variant, the Job also runs under a ServiceAccount that has the namespaced grants but no cluster-scoped ones so the kubelet refuses its token. The kubelet stats collector says so for each node that runs a router pod and writes no stats, the other collectors still produce their output, and no token reaches the bundle.

- **Kubelet stats under `mode: job`** — In every variant the Job reads container memory and CPU from the kubelet. The bundle must contain every memory and CPU signal the spec documents for the router container. The Prometheus-sourced ones are expected only where the router serves them, so they are not checked in `all-metrics-misconfigured` or on routers older than the spec's minimum version. The stats cover only the router's pods, nothing is declined (except in `kubelet-declined`), and no token reaches the bundle. RTF runs the Job under the scenario's own ServiceAccount.

#### Redaction verification technique

- Point the spec's `redactUri` at a throwaway endpoint to get troubleshoot.sh's per-redactor report. Only set this for verification runs, never in the shipped spec. Reuse the same endpoint built for [bundle retrieval](#bundle-retrieval-in-rtf) rather than standing up a second one.

- Redaction is verified by sentinel-value absence: known secret values are placed in the router config, and verification asserts they are absent from the bundle while adjacent non-secret fields survive. The router Deployment is labeled `rtf.io/log-collection: "true"` so RTF also captures raw container logs alongside the bundle, but comparing pre- vs. post-redaction logs is not yet part of the automated check.

#### Collection mode and troubleshoot.sh version coverage in RTF

The floor and current-release versions are two separate environment variants, differing only in which `support-bundle` binary/image the environment stages.

#### Job image under test in RTF

The Job installs the image built from the commit under test, not `edge`, which only the default branch publishes. A change that touches both the image and the chart (such as the `kubectl` the `router-metrics` script needs) is therefore tested together on a PR. The workflow passes the commit SHA to the test plan as `job_image_tag`.

#### Bundle retrieval in RTF

Use the `job.storage.provider: url` option (see `specs/storage/object_storage.md`). We will drop a plain `http.server` script into the environment via a file provider, run it reachably from the Job, and point `job.storage.url.endpoint` at it. The Job pushes the bundle there directly once collection finishes (via PUT request). The Scenario knows the Job is done via `kubectl wait --for=condition=complete job/router-diagnostics-job-1`, then fetches the bundle from the server.

### Other CI checks

Used for structural checks that don't need a real cluster.

#### Chart rendering across tiers and modes

Running `helm template` with each tier's (official chart, raw-manifest) and mode's (`local`, `job`) actual values, and validating the output.

Rendering never contacts a cluster, which is what ArgoCD and similar GitOps tools do. So the rendered `mode: job` spec must still contain the `router-metrics` `run` collector, with `metricsPort` reaching its script, and no `http` collectors. Nothing about pods may be resolved at render time.

The script's explanation lines are checked the same way, without a cluster: the rendered script runs against stubbed `kubectl`/`curl` for each case in `specs/collection/base_spec.md` → Per-pod metrics collection, in both modes.

#### Chart unit tests

[helm-unittest](https://github.com/helm-unittest/helm-unittest) suites in `router-diagnostics-chart/tests/` assert on the rendered chart, covering what a successful `helm template` alone doesn't show. They run once per Helm major version in scope, the same matrix as chart rendering. Helm 4 verifies plugin signatures by default which a plugin installed from a git URL cannot satisfy. Therefore, the Helm 4 install passes `--verify=false`.

#### Spec linting across troubleshoot.sh versions

Run `support-bundle lint` against the rendered spec once per troubleshoot.sh version in scope — a matrix of pinned `support-bundle` binaries (the declared floor, a current release), each linting the same rendered spec.
