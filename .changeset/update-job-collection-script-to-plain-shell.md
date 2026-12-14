---
category: fix
breaking: false
---

Update Job mode collection script to a plain shell script.

The `mode: job` collection script is now plain shell and no longer rendered from a template. The router's
namespace reaches it as the `ROUTER_DIAGNOSTICS_NAMESPACE` environment variable and each `job.storage.url.headers`
entry reaches it as an argument.
