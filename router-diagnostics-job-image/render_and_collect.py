#!/usr/bin/env python3
"""Collect a support bundle for the Apollo Operator.

Renders router-diagnostics-chart from the ROUTER_DIAGNOSTICS_* environment variables listed in the
README, and then runs router-diagnostics-chart/files/collect-and-upload.sh, the script `mode: job`
runs, against the rendered spec.
"""
import glob
import json
import os
import re
import subprocess
import sys
import tempfile
from dataclasses import dataclass

PREFIX = "ROUTER_DIAGNOSTICS_"
CHART_DIR = "/opt/router-diagnostics-chart"

# Every ROUTER_DIAGNOSTICS_* variable the script reads without the prefix.
# These names are a stable contract with the Apollo Operator.
# See specs/deployment/operator.md -> Environment variables.
SUPPORTED_VARIABLES = frozenset({
    "NAMESPACE",
    "SELECTOR",
    "SUPERGRAPH",
    "METRICS_PORT",
    "LOGS_MAX_AGE",
    "LOGS_MAX_LINES",
    "POD_ANNOTATIONS",
    "STORAGE_PROVIDER",
    "STORAGE_BUCKET",
    "STORAGE_PREFIX",
    "STORAGE_S3_REGION",
    "STORAGE_S3_ENDPOINT",
    "STORAGE_S3_FORCE_PATH_STYLE",
    "STORAGE_GCS_PROJECT",
    "STORAGE_URL_ENDPOINT",
    "STORAGE_URL_METHOD",
    "STORAGE_URL_HEADERS",
})

# Set by main() for collect-and-upload.sh, not passed by the Operator, so never reported as unrecognized.
SPEC_FILE_VAR = PREFIX + "SPEC_FILE"


def chart_version(chart_dir):
    """The chart's version as helm reads it from Chart.yaml.
    This is the same value meta.json records as the version."""
    shown = subprocess.run(["helm", "show", "chart", chart_dir], stdout=subprocess.PIPE, text=True)
    for line in shown.stdout.splitlines():
        if line.startswith("version: "):
            return line.removeprefix("version: ")
    return "unknown"

class SpecBuildError(Exception):
    """The spec could not be built. messages has one message for each problem."""

    def __init__(self, messages):
        super().__init__("\n".join(messages))
        self.messages = messages

@dataclass
class BuiltSpec:
    path: str
    values: dict

class SpecBuilder:
    """
    Builds the chart's base spec from the given set of environment variables: validates them, turns
    them into chart values, and renders the spec with helm into a file in work_dir.
    """
    PROVIDERS = ("s3", "gcs", "url")
    REQUIRED_VALUE_MESSAGE = "Value is required."
    HELM_ERROR_MESSAGE = "Helm could not render router-diagnostics-chart with the given values."

    def __init__(self, env, chart_dir, work_dir):
        self.env = dict(os.environ if env is None else env)
        self.chart_dir = chart_dir
        self.work_dir = work_dir
        self.errors = []

    def add_error(self, name, message):
        self.errors.append(f"{PREFIX}{name}: {message}")

    def var(self, name):
        # Returns the env var corresponding to the given name.
        if name not in SUPPORTED_VARIABLES:
            raise KeyError(f"{PREFIX}{name} is not in SUPPORTED_VARIABLES")
        return self.env.get(PREFIX + name, "")

    def unrecognized_variables(self):
        """The names of the non-empty ROUTER_DIAGNOSTICS_* variables this script does not support.
        Only names are returned. 
        """
        return [
            name for name, value in self.env.items()
            if name.startswith(PREFIX)
            and value
            and name != SPEC_FILE_VAR
            and name[len(PREFIX):] not in SUPPORTED_VARIABLES
        ]

    def required_value(self, name):
        value = self.var(name)
        if not value:
            self.add_error(name, self.REQUIRED_VALUE_MESSAGE)
        return value
    
    def json_object(self, name):
        raw = self.var(name)
        if not raw:
            return {}
        try:
            value = json.loads(raw)
        except ValueError:
            value = None
        if not isinstance(value, dict) or not all(isinstance(v, str) for v in value.values()):
            self.add_error(name, "Must be a JSON object whose values are strings.")
            return {}
        return value

    def validate_and_add_port_and_metrics_enabled(self):
        port = self.var("METRICS_PORT")
        if port:
            if re.fullmatch(r"[0-9]+", port) and 1 <= int(port) <= 65535:
                self.values["metricsPort"] = port
                # The Operator only passes a port when the Supergraph configures one.
                # A port means metrics are enabled.
                self.values["operator"]["metricsEnabled"] = True
            else:
                self.add_error("METRICS_PORT", "Must be a port number from 1 to 65535.")

    def validate_and_add_max_log_lines(self):
        max_log_lines = self.var("LOGS_MAX_LINES")
        if max_log_lines:
            if re.fullmatch(r"[1-9][0-9]*", max_log_lines):
                self.values["logs"]["maxLines"] = max_log_lines
            else:
                self.add_error("LOGS_MAX_LINES", "Must be a positive integer.")

    def validate_and_add_storage(self):
        provider = self.required_value("STORAGE_PROVIDER")
        self.storage["provider"] = provider
        if provider and provider not in self.PROVIDERS:
            self.add_error("STORAGE_PROVIDER", "Must be one of s3, gcs or url.")
        if provider in ("s3", "gcs"):
            self.storage["bucket"] = self.required_value("STORAGE_BUCKET")
            self.storage["prefix"] = self.var("STORAGE_PREFIX")
        if provider == "s3":
            force_path_style = self.var("STORAGE_S3_FORCE_PATH_STYLE")
            if force_path_style not in ("", "true", "false"):
                self.add_error("STORAGE_S3_FORCE_PATH_STYLE", "Value must be true or false.")
            self.storage["s3"] = {
                "region": self.var("STORAGE_S3_REGION"),
                "endpoint": self.var("STORAGE_S3_ENDPOINT"),
                "forcePathStyle": force_path_style == "true",
            }
        elif provider == "gcs":
            self.storage["gcs"] = {"project": self.var("STORAGE_GCS_PROJECT")}
        elif provider == "url":
            method = self.var("STORAGE_URL_METHOD") or "PUT"
            if method not in ("PUT", "POST"):
                self.add_error("STORAGE_URL_METHOD", "Value must be PUT or POST.")
            self.storage["url"] = {
                "endpoint": self.required_value("STORAGE_URL_ENDPOINT"),
                "method": method,
                "headers": self.json_object("STORAGE_URL_HEADERS"),
            }

    def chart_values(self):
        """Return (chart values, errors) for the ROUTER_DIAGNOSTICS_* variables. Does no file or helm work.

        Every error names the variable at fault, and the values are only usable when there are no errors.
        """
        self.errors = []
        self.storage = {}
        self.values = {
            "mode": "operator",
            "namespace": self.required_value("NAMESPACE"),
            "selector": self.var("SELECTOR"),
            "logs": {"maxAge": self.var("LOGS_MAX_AGE"), "maxLines": ""},
            "operator": {
                "supergraph": self.required_value("SUPERGRAPH"),
                "metricsEnabled": False,
                "unrecognizedVariables": self.unrecognized_variables(),
            },
            "job": {
                "collectNodeMetrics": True,
                "podAnnotations": self.json_object("POD_ANNOTATIONS"),
                "storage": self.storage,
            },
        }

        self.validate_and_add_max_log_lines()
        self.validate_and_add_port_and_metrics_enabled()
        self.validate_and_add_storage()

        return self.values, self.errors

    def build(self):
        """Return a BuiltSpec: the path of the rendered spec and the chart values it was rendered from.

        Raises SpecBuildError when an environment variable is invalid or helm cannot render the spec.
        """
        values, errors = self.chart_values()
        if errors:
            raise SpecBuildError(errors)

        # helm keeps a cache, config and data directory under the user's home by default, which may not be
        # writable in the Job's container. Rendering a local chart stores nothing in them, so use the work dir.
        helm_env = dict(self.env)
        helm_env["HELM_CACHE_HOME"] = os.path.join(self.work_dir, "helm", "cache")
        helm_env["HELM_CONFIG_HOME"] = os.path.join(self.work_dir, "helm", "config")
        helm_env["HELM_DATA_HOME"] = os.path.join(self.work_dir, "helm", "data")

        values_file = os.path.join(self.work_dir, "values.json")
        with open(values_file, "w") as f:
            json.dump(values, f)

        rendered = subprocess.run(
            [
                "helm", "template", "router-diagnostics", self.chart_dir,
                "--values", values_file,
                "--show-only", "templates/base-spec-configmap.yaml",
            ],
            env=helm_env,
            stdout=subprocess.PIPE,
            text=True,
        )
        if rendered.returncode != 0:
            raise SpecBuildError([self.HELM_ERROR_MESSAGE])

        # support-bundle reads the spec and the redactors from the rendered ConfigMap file.
        spec_file = os.path.join(self.work_dir, "spec.yaml")
        with open(spec_file, "w") as f:
            f.write(rendered.stdout)
        return BuiltSpec(spec_file, values)


def collect_args(values):
    """The arguments templates/job.yaml passes to collect-and-upload.sh for these chart values."""
    storage = values["job"]["storage"]
    provider = storage["provider"]

    if provider == "s3":
        s3 = storage["s3"]
        return [
            "s3",
            storage["bucket"],
            storage["prefix"],
            s3["region"],
            s3["endpoint"],
            "true" if s3["forcePathStyle"] else "false",
        ]

    if provider == "gcs":
        return ["gcs", storage["bucket"], storage["prefix"], storage["gcs"]["project"]]

    url = storage["url"]
    args = ["url", url["endpoint"], url["method"]]

    # Helm ranges over a map in key order and we do the same here.
    for name, value in sorted(url["headers"].items()):
        args += ["-H", f"{name}: {value}"]
    return args

def main(env=None, chart_dir=CHART_DIR):
    with tempfile.TemporaryDirectory() as work_dir:
        spec_builder = SpecBuilder(env, chart_dir, work_dir)

        # We ignore unrecognized variables
        unrecognized = spec_builder.unrecognized_variables()
        if unrecognized:
            version = chart_version(chart_dir)
            for name in unrecognized:
                print(f"{name} is not supported by this image (version {version}) and was ignored", file=sys.stderr)

        try:
            spec = spec_builder.build()
        except SpecBuildError as e:
            for message in e.messages:
                print(message, file=sys.stderr)
            sys.exit(1)

        # collect-and-upload.sh runs support-bundle on the file ROUTER_DIAGNOSTICS_SPEC_FILE names.
        script_env = dict(spec_builder.env)
        script_env["ROUTER_DIAGNOSTICS_SPEC_FILE"] = spec.path
        collect_and_upload_script = os.path.join(chart_dir, "files", "collect-and-upload.sh")

        result = subprocess.run(["sh", collect_and_upload_script, *collect_args(spec.values)], env=script_env, cwd=work_dir)
        if result.returncode != 0:
            sys.exit(result.returncode)

        bundles = glob.glob(os.path.join(work_dir, "support-bundle-*.tar.gz"))
        if bundles:
            print(f"render-and-collect: uploaded {os.path.basename(max(bundles, key=os.path.getmtime))}")


if __name__ == "__main__":
    main()
