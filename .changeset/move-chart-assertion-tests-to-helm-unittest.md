---
category: test
breaking: false
---

Move the job.storage credential and job.serviceAccount tests to helm-unittest

The `job.storage` credential wiring and `job.serviceAccount` rendering tests now live in `router-diagnostics-chart/tests/` as helm-unittest suites, replacing the `test-storage-credentials` and `test-service-account` bash scripts.
