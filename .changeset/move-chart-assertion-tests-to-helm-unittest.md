---
category: test
breaking: false
---

Move chart assertion tests to helm-unittest

The `job.storage` credential wiring, `job.serviceAccount` rendering, and `metricsPort` tests now live in `router-diagnostics-chart/tests/` as helm-unittest suites. They replace the `test-storage-credentials` and `test-service-account` bash scripts and the `metricsPort` check inside `helm-lint`.
