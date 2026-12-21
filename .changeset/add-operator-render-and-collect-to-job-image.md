---
category: feat
breaking: false
---

Add `helm`, the chart, and a `render-and-collect` script to the Job image.

The Job image now includes `helm`, a copy of `router-diagnostics-chart` at the same version as the image, and
`/usr/local/bin/render-and-collect`. The Apollo Operator sets the script as its collection Job's command. It renders
the chart from `ROUTER_DIAGNOSTICS_*` environment variables, collects a bundle, and uploads it the way `mode: job`
does. `mode: job` installs are unchanged. The image is now built from the repository root.
