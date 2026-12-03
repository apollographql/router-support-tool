---
category: feat
breaking: true
---

Validate `router-diagnostics-chart` values with a `values.schema.json`

Helm now rejects values the chart does not define, values of the wrong type, and values outside an allowed set
on `helm lint`, `helm template`, `helm install` and `helm upgrade`. If an existing `helm upgrade` passes a
misspelled key or one that was never part of the chart, it now fails with the offending path: remove or correct it.
Numeric-looking strings, such as an image tag `2.0`, must be set with `--set-string` or quoted in a values file.
The map values `job.podAnnotations`, `job.podLabels`, `job.serviceAccount.annotations` and `job.storage.url.headers`
still accept any keys with string values.
