# Bundle Output Shape

What a produced bundle actually looks like once you extract it.

## The archive itself

`kubectl support-bundle` produces a single `support-bundle-<timestamp>.tar.gz`. Extracting it yields one top-level directory, named from the same timestamped basename as the archive. For example:

```
support-bundle-2026-08-11T14_23_00/
```

Everything below is relative to that one directory.

## Root-level files

Three files always land at the root, regardless of what the spec collects:

| File | Written by | Notes |
| --- | --- | --- |
| `version.yaml` | The engine itself, unconditionally | The troubleshoot.sh version that produced the bundle. |
| `analysis.json` | The engine, unconditionally | the support bundle runs analysis and writes this file on every collection, whether or not the spec declares any analyzers. |
| `meta.json` | Us, via the `data` collector | Not an engine file — see `specs/collection/meta_json.md` for what it holds and why. |

## A worked example

For a `mode: job` install in `production`:

```
support-bundle-2026-08-11T14_23_00/
├── version.yaml
├── analysis.json
├── meta.json
├── host-collectors/
│   └── run-host/
│       ├── router-metrics.txt                 # the collector's own output, including why any metrics are missing
│       ├── router-metrics-stderr.txt          # the script's stderr, only present if it wrote any
│       ├── router-metrics/
│       │   └── pods/
│       │       └── <router-pod-name>.txt
│       └── router-resource-usage/
│           └── nodes/
│               └── <node-name>.json
├── router-logs/
│   └── <router-pod-name>/
│       └── router.log -> ../../cluster-resources/pods/logs/production/<router-pod-name>/router.log
├── cluster-resources/
│   ├── pods/
│   │   ├── production.json
│   │   └── logs/production/<router-pod-name>/router.log         # the real file behind the symlink above
│   ├── configmaps/production.json
│   ├── events/production.json
│   ├── nodes.json
│   └── ...
└── configmaps/
    └── production/
        └── <configmap-name>.json
```

Notes: 
- If more than one ConfigMap matched the label selector in `production`, the last entry becomes multiple files — one per ConfigMap, named after that ConfigMap's own Kubernetes name, not a Helm release (a raw-manifest or custom deployment has no Helm release of the router at all; this only coincides with a release name on the official Apollo router Helm chart).

- Under `mode: local`, `node-metrics/<node-name>.json` is written for every node in the cluster and each file lists every pod on that node. `nodeMetrics` accepts only node names and node labels so the router's `selector` and `namespace` don't narrow it. Other workloads' pod names, namespaces and container CPU and memory figures are therefore in the bundle.

- Under `mode: local`, if a per-node request fails (for example without `nodes/proxy`), `execution-data/summary.txt` marks `node-metrics` failed and `collector-errors/node-metrics-error.json` names the endpoint. The docs and tests don't rely on its error text. If the `nodes` list is refused, the collector succeeds with no output and leaves no record. Neither case fails the run.

- `cluster-resources/configmaps/production.json` is `clusterResources`'s full, unfiltered sweep of every ConfigMap in the namespace (schema is found here). `configmaps/production/<configmap-name>.json` is the dedicated `configMap` collector's own output, one file per matched ConfigMap.

## `router-metrics` layout

`router-metrics` is a `hostCollectors.run` collector (`specs/collection/base_spec.md` → Per-pod metrics collection). troubleshoot.sh nests a host run collector's `outputDir` under `host-collectors/run-host/<collectorName>/`. This collector's `collectorName` is `router-metrics` and its `outputDir` is `pods`, so pods `router-7f8` and `router-9ad`, for example, land at:

```
host-collectors/run-host/
└── router-metrics/
    └── pods/
        ├── router-7f8.txt
        └── router-9ad.txt
```

Each file is that pod's raw `/metrics` response, in Prometheus text format. A pod with no file was not scraped; the collector's own output carries the line saying why (`specs/collection/base_spec.md` → Per-pod metrics collection lists each case). The script's stderr, such as `kubectl`'s own error when it can't list pods, is saved beside that output as `host-collectors/run-host/router-metrics-stderr.txt`, and only when the script wrote anything to stderr. There is no top-level `router-metrics-<pod-name>/` directory in either mode.

## `router-resource-usage` layout

Under `mode: job` and `mode: operator`, `router-resource-usage` is a `hostCollectors.run` collector (`specs/collection/base_spec.md` → Kubelet stats collection), so troubleshoot.sh nests its `outputDir` under `host-collectors/run-host/<collectorName>/`. Its `outputDir` is `nodes`:

```
host-collectors/run-host/
├── router-resource-usage.txt
├── router-resource-usage-stderr.txt
└── router-resource-usage/
    └── nodes/
        └── <node-name>.json
```

One file per node that runs a router pod. `<node-name>.json` is the kubelet's `/stats/summary` response reduced to the node-level figures and the router's pods. A node with no file was not read; `router-resource-usage.txt` carries the line saying why (`specs/collection/base_spec.md` → Kubelet stats collection lists each case). As with `router-metrics`, this path is pinned to the troubleshoot.sh version the chart bundles. Under `mode: local`, there is no such directory: the `nodeMetrics` collector writes `node-metrics/<node-name>.json` instead, with every pod on every node in the cluster.
