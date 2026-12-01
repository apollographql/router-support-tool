---
category: feat
breaking: false
---

Add `job.activeDeadlineSeconds` to fail a hung `mode: job` collection

Defaults to `600` (10 minutes). Kubernetes terminates the Job's pod once the deadline passes and marks the Job
failed with reason `DeadlineExceeded` instead of letting it run forever. Existing installs get this deadline on
upgrade. If a collection takes longer than 10 minutes on your cluster, raise the value, since a deadline that is
too short stops the collection before its bundle is uploaded. Set `job.activeDeadlineSeconds=null` for no deadline.
