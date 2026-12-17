{{/*
"true" when support-bundle runs in a Job's pod (mode: job or operator), empty under mode: local.
*/}}
{{- define "router-diagnostics-chart.runsInJob" -}}
{{- if has .Values.mode (list "job" "operator") -}}
true
{{- end -}}
{{- end -}}

{{/*
mode: job's default pod annotations (disable Istio/Linkerd sidecar injection) — the
single source of truth for both templates below, so the disabling values only ever
need to be written in one place.
*/}}
{{- define "router-diagnostics-chart.jobPodAnnotationDefaults" -}}
sidecar.istio.io/inject: "false"
linkerd.io/inject: disabled
{{- end -}}

{{/*
The defaults above, merged with job.podAnnotations — values set there override these
defaults, which fill in anything left unset.
*/}}
{{- define "router-diagnostics-chart.jobPodAnnotations" -}}
{{- $defaults := include "router-diagnostics-chart.jobPodAnnotationDefaults" . | fromYaml }}
{{- $custom := .Values.job.podAnnotations | default dict }}
{{- merge (dict) $custom $defaults | toYaml }}
{{- end -}}

{{/*
Render-time fact for meta.json's sidecar_injection_disabled field: true only if both
default-disabling annotations are still in effect after the merge above. Overriding
either one back to enabled means injection is not fully disabled.
*/}}
{{- define "router-diagnostics-chart.sidecarInjectionDisabled" -}}
{{- $defaults := include "router-diagnostics-chart.jobPodAnnotationDefaults" . | fromYaml }}
{{- $merged := include "router-diagnostics-chart.jobPodAnnotations" . | fromYaml }}
{{- $istio := index $merged "sidecar.istio.io/inject" | toString }}
{{- $linkerd := index $merged "linkerd.io/inject" | toString }}
{{- if and (eq $istio (index $defaults "sidecar.istio.io/inject" | toString)) (eq $linkerd (index $defaults "linkerd.io/inject" | toString)) -}}
true
{{- else -}}
false
{{- end -}}
{{- end -}}

{{/*
job.storage has three credential paths: a customer-supplied existingSecret, a
static credential value templated into a chart-created Secret, or neither (IRSA/Workload
Identity via job.serviceAccount.annotations, resolved automatically at the API-call
level with no Secret at all). Setting both existingSecret and a static value at once is
most likely a mistake and will fail at `helm install`/`template`.
*/}}
{{- define "router-diagnostics-chart.storageCredentialCheck" -}}
{{- $hasStaticCreds := or (and .Values.job.storage.s3.accessKeyId .Values.job.storage.s3.secretAccessKey) .Values.job.storage.gcs.credentialsJson }}
{{- if and .Values.job.storage.existingSecret $hasStaticCreds }}
{{- fail "job.storage.existingSecret and a static job.storage.s3/gcs credential are mutually exclusive -- set at most one." }}
{{- end }}
{{- end -}}

{{/*
The Secret name job.yaml mounts credentials/headers from. Empty when neither an
existingSecret nor a static s3/gcs credential is set (the IRSA/Workload Identity path,
or provider: url with no existingSecret).
*/}}
{{- define "router-diagnostics-chart.storageSecretName" -}}
{{- include "router-diagnostics-chart.storageCredentialCheck" . -}}
{{- if .Values.job.storage.existingSecret -}}
{{- .Values.job.storage.existingSecret -}}
{{- else if or (and .Values.job.storage.s3.accessKeyId .Values.job.storage.s3.secretAccessKey) .Values.job.storage.gcs.credentialsJson -}}
router-diagnostics-storage-credentials
{{- end -}}
{{- end -}}

{{/*
Wraps a value in single quotes for the chart's shell commands, escaping any single
quote inside it. Helm's squote alone leaves an embedded ' unescaped, which would end the
quoted string early.
*/}}
{{- define "router-diagnostics-chart.shellQuote" -}}
{{- . | toString | replace "'" "'\\''" | squote -}}
{{- end -}}

{{/*
The ServiceAccount the Job's pod runs as: the chart-created router-diagnostics-job or
job.serviceAccount.name when job.serviceAccount.create is false. Rejects combinations
where one of the two values would have no effect.
*/}}
{{- define "router-diagnostics-chart.serviceAccountName" -}}
{{- if .Values.job.serviceAccount.create -}}
{{- if .Values.job.serviceAccount.name -}}
{{- fail "job.serviceAccount.name cannot be set while job.serviceAccount.create is true -- the chart creates its own ServiceAccount. Set job.serviceAccount.create=false to use yours." }}
{{- end -}}
router-diagnostics-job
{{- else -}}
{{- if not .Values.job.serviceAccount.name -}}
{{- fail "job.serviceAccount.name is required when job.serviceAccount.create is false." }}
{{- end -}}
{{- if .Values.job.serviceAccount.annotations -}}
{{- fail "job.serviceAccount.annotations cannot be set while job.serviceAccount.create is false -- the chart does not create the ServiceAccount. Put the annotations on your own ServiceAccount." }}
{{- end -}}
{{- .Values.job.serviceAccount.name -}}
{{- end -}}
{{- end -}}
