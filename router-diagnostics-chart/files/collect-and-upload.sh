set -eu

# ROUTER_DIAGNOSTICS_NAMESPACE is the router's namespace.
# mode: operator. render-and-collect (the Apollo Operator's Job) sets ROUTER_DIAGNOSTICS_SPEC_FILE
# to a spec it rendered, because no chart is installed in the cluster.
if [ -n "${ROUTER_DIAGNOSTICS_SPEC_FILE:-}" ]; then
  support-bundle "$ROUTER_DIAGNOSTICS_SPEC_FILE" --namespace "$ROUTER_DIAGNOSTICS_NAMESPACE" --auto-update=false --interactive=false
else
  # mode: job. The chart installed the spec as a ConfigMap and --load-cluster-specs finds it.
  support-bundle --load-cluster-specs --namespace "$ROUTER_DIAGNOSTICS_NAMESPACE" --auto-update=false --interactive=false
fi

# templates/job.yaml appends the arguments to the Job's command.
# The first is the storage provider. The rest are that provider's settings.
PROVIDER="${1:-}"
if [ -n "$PROVIDER" ]; then
  BUNDLE=$(ls -t support-bundle-*.tar.gz | head -n1)
  case "$PROVIDER" in
    s3)
      # Arguments: s3 <bucket> <prefix> <region> <endpoint> <forcePathStyle>
      BUCKET="$2"
      PREFIX="$3"
      REGION="$4"
      ENDPOINT="$5"
      FORCE_PATH_STYLE="$6"
      if [ "$FORCE_PATH_STYLE" = "true" ]; then
        mkdir -p /tmp/.aws-config
        printf '[default]\ns3 =\n    addressing_style = path\n' > /tmp/.aws-config/config
        export AWS_CONFIG_FILE=/tmp/.aws-config/config
      fi
      set -- aws s3 cp "$BUNDLE" "s3://$BUCKET/$PREFIX$BUNDLE"
      [ -n "$REGION" ] && set -- "$@" --region "$REGION"
      [ -n "$ENDPOINT" ] && set -- "$@" --endpoint-url "$ENDPOINT"
      "$@"
      ;;
    gcs)
      # Arguments: gcs <bucket> <prefix> <project>
      BUCKET="$2"
      PREFIX="$3"
      PROJECT="$4"
      # GOOGLE_APPLICATION_CREDENTIALS alone satisfies client-library ADC, but the gcloud
      # CLI binary itself still needs to be told where to find credentials.
      if [ -n "${GOOGLE_APPLICATION_CREDENTIALS:-}" ]; then
        export CLOUDSDK_AUTH_CREDENTIAL_FILE_OVERRIDE="$GOOGLE_APPLICATION_CREDENTIALS"
      fi
      set -- gcloud storage cp "$BUNDLE" "gs://$BUCKET/$PREFIX$BUNDLE"
      [ -n "$PROJECT" ] && set -- "$@" --project="$PROJECT"
      "$@"
      ;;
    url)
      # Arguments: url <endpoint> <method> [-H <header> ...], each header as "Name: value"
      ENDPOINT="$2"
      METHOD="$3"
      # What is left is curl's -H arguments for the headers from job.storage.url.headers.
      shift 3
      if [ -d /var/run/secrets/router-diagnostics-storage-headers ]; then
        for f in /var/run/secrets/router-diagnostics-storage-headers/*; do
          [ -f "$f" ] || continue
          set -- "$@" -H "$(basename "$f"): $(cat "$f")"
        done
      fi
      curl -sSf -X "$METHOD" -T "$BUNDLE" "$@" "$ENDPOINT"
      ;;
  esac
fi
