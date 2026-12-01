---
category: test
breaking: false
---

Move the job.storage credential tests to helm-unittest

The `job.storage` credential tests now live in `router-diagnostics-chart/tests/` as a helm-unittest suite replacing the `test-storage-credentials` bash script.
