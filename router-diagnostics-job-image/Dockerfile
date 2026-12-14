# Published image for router-diagnostics's `mode: job` and for Jobs created by the Apollo Operator.
# Built from the repository root (`docker build -f router-diagnostics-job-image/Dockerfile .`)
# because it copies router-diagnostics-chart.
ARG GCLOUD_VERSION=584.0.0

FROM gcr.io/google.com/cloudsdktool/google-cloud-cli:${GCLOUD_VERSION}-alpine AS gcloud-sdk

FROM alpine:3.25

# renovate: datasource=repology depName=alpine_3_25/ca-certificates versioning=loose
ARG CA_CERTIFICATES_VERSION="20261020-r0"
# renovate: datasource=repology depName=alpine_3_25/aws-cli versioning=loose
ARG AWS_CLI_VERSION="2.40.2-r0"
# renovate: datasource=repology depName=alpine_3_25/curl versioning=loose
ARG CURL_VERSION="8.24.0-r0"
# renovate: datasource=repology depName=alpine_3_25/helm versioning=loose
ARG HELM_VERSION="3.19.0-r9"
# renovate: datasource=repology depName=alpine_3_25/kubectl versioning=loose
ARG KUBECTL_VERSION="1.37.4-r0"
# renovate: datasource=repology depName=alpine_3_25/python3 versioning=loose
ARG PYTHON3_VERSION="3.14.11-r0"
RUN apk add --no-cache \
    ca-certificates="${CA_CERTIFICATES_VERSION}" \
    aws-cli="${AWS_CLI_VERSION}" \
    curl="${CURL_VERSION}" \
    helm="${HELM_VERSION}" \
    kubectl="${KUBECTL_VERSION}" \
    python3="${PYTHON3_VERSION}"

COPY --from=gcloud-sdk /google-cloud-sdk /google-cloud-sdk
ENV PATH="/google-cloud-sdk/bin:$PATH"
# Prevent gcloud from trying to write logs back into the (read-only) container filesystem.
ENV CLOUDSDK_CORE_DISABLE_FILE_LOGGING=true

ARG SUPPORT_BUNDLE_VERSION="0.134.3"
ARG TARGETARCH
ADD https://github.com/replicatedhq/troubleshoot/releases/download/v${SUPPORT_BUNDLE_VERSION}/support-bundle_linux_${TARGETARCH}.tar.gz /tmp/sb.tar.gz
RUN tar xzf /tmp/sb.tar.gz -C /usr/local/bin support-bundle && \
    chmod +x /usr/local/bin/support-bundle && \
    rm /tmp/sb.tar.gz

# For the Apollo Operator, which sets render-and-collect as the Job's command.
# To ensure the chart version always matches the image version we use this copy of the chart.
COPY router-diagnostics-chart /opt/router-diagnostics-chart
COPY --chmod=755 router-diagnostics-job-image/render_and_collect.py /usr/local/bin/render-and-collect

# The Job template (router-diagnostics/templates/job.yaml) always overrides this with its own
# collect-and-upload command or render-and-collect for collection with the Apollo Operator. This ENTRYPOINT only
# matters for running the image directly.
ENTRYPOINT ["support-bundle"]
