"""Unit tests for router-diagnostics-job-image/render_and_collect.py.

render_and_collect.py only runs in the Apollo Operator's Job, so the chart values it builds, and every test here,
are mode: operator. mode: job and mode: local are tested by the helm-unittest suites in router-diagnostics-chart/tests.

Run with: python3 -m unittest discover -s testing/unit
"""
import contextlib
import importlib.util
import io
import os
import shutil
import subprocess
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..", "..")
CHART = os.path.join(ROOT, "router-diagnostics-chart")

spec = importlib.util.spec_from_file_location(
    "render_and_collect", os.path.join(ROOT, "router-diagnostics-job-image", "render_and_collect.py")
)
render_and_collect = importlib.util.module_from_spec(spec)
spec.loader.exec_module(render_and_collect)

PREFIX = "ROUTER_DIAGNOSTICS_"


def build_values(variables):
    """(chart values, errors) from SpecBuilder.chart_values for these environment variables."""
    return render_and_collect.SpecBuilder(variables, "/chart", "/work").chart_values()


def operator_env(**variables):
    """A valid url-provider environment, with variables (names without the prefix) layered on top.

    A variable set to None is removed.
    """
    base = {
        "NAMESPACE": "router",
        "SUPERGRAPH": "my-supergraph",
        "STORAGE_PROVIDER": "url",
        "STORAGE_URL_ENDPOINT": "https://upload.example.com/bundle",
    }
    base.update(variables)
    return {PREFIX + k: v for k, v in base.items() if v is not None}


class BuildValuesTest(unittest.TestCase):
    def errors(self, **variables):
        return build_values(operator_env(**variables))[1]

    def test_valid_url_environment_has_no_errors(self):
        values, errors = build_values(operator_env())
        self.assertEqual(errors, [])
        self.assertEqual(values["mode"], "operator")
        self.assertEqual(values["namespace"], "router")
        self.assertEqual(values["operator"]["supergraph"], "my-supergraph")
        self.assertTrue(values["job"]["collectNodeMetrics"])
        self.assertEqual(values["job"]["storage"]["url"]["method"], "PUT")

    def test_metrics_port_enables_metrics(self):
        values, errors = build_values(operator_env(METRICS_PORT="9091"))
        self.assertEqual(errors, [])
        self.assertTrue(values["operator"]["metricsEnabled"])

    def test_no_metrics_port_disables_metrics(self):
        values, errors = build_values(operator_env())
        self.assertEqual(errors, [])
        self.assertFalse(values["operator"]["metricsEnabled"])

    def test_s3_settings(self):
        values, errors = build_values(
            operator_env(
                STORAGE_PROVIDER="s3",
                STORAGE_URL_ENDPOINT=None,
                STORAGE_BUCKET="bk",
                STORAGE_PREFIX="p/",
                STORAGE_S3_REGION="us-east-1",
                STORAGE_S3_ENDPOINT="http://minio:9000",
                STORAGE_S3_FORCE_PATH_STYLE="true",
            )
        )
        self.assertEqual(errors, [])
        storage = values["job"]["storage"]
        self.assertEqual((storage["bucket"], storage["prefix"]), ("bk", "p/"))
        self.assertEqual(
            storage["s3"],
            {"region": "us-east-1", "endpoint": "http://minio:9000", "forcePathStyle": True},
        )

    def test_each_bad_input_names_its_variable(self):
        cases = {
            "NAMESPACE": {"NAMESPACE": None},
            "SUPERGRAPH": {"SUPERGRAPH": None},
            "STORAGE_PROVIDER": {"STORAGE_PROVIDER": None},
            "STORAGE_URL_ENDPOINT": {"STORAGE_URL_ENDPOINT": None},
            "METRICS_PORT": {"METRICS_PORT": "0"},
            "LOGS_MAX_LINES": {"LOGS_MAX_LINES": "0"},
            "STORAGE_URL_METHOD": {"STORAGE_URL_METHOD": "GET"},
            "STORAGE_URL_HEADERS": {"STORAGE_URL_HEADERS": "[]"},
            "POD_ANNOTATIONS": {"POD_ANNOTATIONS": "not json"},
        }
        for name, variables in cases.items():
            with self.subTest(name):
                errors = self.errors(**variables)
                self.assertEqual(len(errors), 1, errors)
                self.assertTrue(errors[0].startswith(PREFIX + name + ": "), errors)

    def test_unknown_provider(self):
        self.assertEqual(
            self.errors(STORAGE_PROVIDER="ftp"),
            [PREFIX + "STORAGE_PROVIDER: Must be one of s3, gcs or url."],
        )

    def test_bucket_is_required_for_s3_and_gcs(self):
        for provider in ("s3", "gcs"):
            with self.subTest(provider):
                errors = self.errors(STORAGE_PROVIDER=provider, STORAGE_URL_ENDPOINT=None)
                self.assertEqual(errors, [PREFIX + "STORAGE_BUCKET: Value is required."])

    def test_every_error_is_reported_at_once(self):
        errors = self.errors(NAMESPACE=None, METRICS_PORT="0", STORAGE_URL_METHOD="GET")
        self.assertEqual(len(errors), 3)


# Every variable the Operator may pass (except STORAGE_PROVIDER).
# Each variable has a corresponding valid value.
OPERATOR_VARS = {
    "NAMESPACE": "router",
    "SELECTOR": "app=router",
    "SUPERGRAPH": "my-supergraph",
    "METRICS_PORT": "9091",
    "LOGS_MAX_AGE": "2h",
    "LOGS_MAX_LINES": "100",
    "POD_ANNOTATIONS": '{"a": "b"}',
    "STORAGE_BUCKET": "bk",
    "STORAGE_PREFIX": "p/",
    "STORAGE_S3_REGION": "us-east-1",
    "STORAGE_S3_ENDPOINT": "http://minio:9000",
    "STORAGE_S3_FORCE_PATH_STYLE": "true",
    "STORAGE_GCS_PROJECT": "proj",
    "STORAGE_URL_ENDPOINT": "https://upload.example.com/bundle",
    "STORAGE_URL_METHOD": "POST",
    "STORAGE_URL_HEADERS": '{"X": "y"}',
}

UNRECOGNIZED_VALUE = "some-value-that-should-never-get-printed"


class SupportedVariablesTest(unittest.TestCase):
    """The ROUTER_DIAGNOSTICS_* names are a contract with the Apollo Operator (specs/deployment/operator.md ->
    Environment variables). Renaming or removing one fails a test here."""

    def test_selector_logs_max_age_and_gcs_project_reach_their_chart_values(self):
        values, errors = build_values(
            operator_env(
                SELECTOR="app=router",
                LOGS_MAX_AGE="2h",
                STORAGE_PROVIDER="gcs",
                STORAGE_URL_ENDPOINT=None,
                STORAGE_BUCKET="bk",
                STORAGE_GCS_PROJECT="proj",
            )
        )
        self.assertEqual(errors, [])
        self.assertEqual(values["selector"], "app=router")
        self.assertEqual(values["logs"]["maxAge"], "2h")
        self.assertEqual(values["job"]["storage"]["gcs"]["project"], "proj")

    def test_script_errors_when_reading_an_unsupported_var(self):
        builder = render_and_collect.SpecBuilder(operator_env(), "/chart", "/work")
        with self.assertRaises(KeyError):
            builder.var("UNKNOWN_VAR")

    def test_every_supported_variable_is_recognized_for_each_provider(self):
        for provider in render_and_collect.SpecBuilder.PROVIDERS:
            with self.subTest(provider):
                variables = {PREFIX + k: v for k, v in OPERATOR_VARS.items()}
                variables[PREFIX + "STORAGE_PROVIDER"] = provider
                values, errors = build_values(variables)
                self.assertEqual(errors, [])
                self.assertEqual(values["operator"]["unrecognizedVariables"], [])


class UnrecognizedVariablesTest(unittest.TestCase):
    def unrecognized(self, variables):
        values, errors = build_values(variables)
        self.assertEqual(errors, [])
        return values["operator"]["unrecognizedVariables"]

    def test_none_by_default(self):
        self.assertEqual(self.unrecognized(operator_env()), [])

    def test_an_unrecognized_variable_is_reported_by_name_only(self):
        self.assertEqual(self.unrecognized(operator_env(NEW_SETTING=UNRECOGNIZED_VALUE)), [PREFIX + "NEW_SETTING"])

    def test_several_unknown_vars_are_all_reported(self):
        unrecognized = self.unrecognized(operator_env(ZED="1", ALPHA="1", MIDDLE="1"))
        self.assertIn(PREFIX + "ALPHA", unrecognized)
        self.assertIn(PREFIX + "MIDDLE", unrecognized)
        self.assertIn(PREFIX + "ZED", unrecognized)

    def test_an_empty_var_is_not_reported(self):
        self.assertEqual(self.unrecognized(operator_env(EMPTY="", SET="1")), [PREFIX + "SET"])

    def test_spec_file_is_not_reported(self):
        # main() sets ROUTER_DIAGNOSTICS_SPEC_FILE for collect-and-upload.sh itself.
        self.assertEqual(self.unrecognized(operator_env(SPEC_FILE="/work/spec.yaml")), [])

    def test_other_prefixes_are_not_reported(self):
        variables = operator_env()
        variables["PATH"] = "/usr/bin"
        variables["ROUTER_DIAGNOSTICSX"] = "1"
        self.assertEqual(self.unrecognized(variables), [])


class CollectArgsTest(unittest.TestCase):
    def args(self, **variables):
        values, errors = build_values(operator_env(**variables))
        self.assertEqual(errors, [])
        return render_and_collect.collect_args(values)

    def test_url_headers_are_dash_h_pairs_in_key_order(self):
        args = self.args(STORAGE_URL_METHOD="POST", STORAGE_URL_HEADERS='{"B": "2", "A": "1"}')
        self.assertEqual(
            args, ["url", "https://upload.example.com/bundle", "POST", "-H", "A: 1", "-H", "B: 2"]
        )

    def test_header_values_are_not_altered(self):
        value = 'a$HOME "q" `echo hi`; $(id)\n'
        args = self.args(STORAGE_URL_HEADERS='{"X-Test": %s}' % render_and_collect.json.dumps(value))
        self.assertEqual(args[-2:], ["-H", "X-Test: " + value])


class MainTest(unittest.TestCase):
    """main() with helm and collect-and-upload.sh replaced, so only what it asks them to do is checked."""

    def run_main(self, variables, helm_returncode=0, script_returncode=0):
        calls = []

        def fake_run(argv, **kwargs):
            calls.append((argv, kwargs))
            if argv[0] == "helm":
                return subprocess.CompletedProcess(argv, helm_returncode, stdout="rendered spec")
            return subprocess.CompletedProcess(argv, script_returncode)

        stderr = io.StringIO()
        with mock.patch.object(render_and_collect.subprocess, "run", fake_run), contextlib.redirect_stderr(stderr):
            try:
                render_and_collect.main(env=variables, chart_dir="/chart")
                code = 0
            except SystemExit as e:
                code = e.code
        return code, calls, stderr.getvalue()

    def test_renders_with_the_job_values_then_runs_the_chart_script_on_the_spec(self):
        code, calls, _ = self.run_main(operator_env(STORAGE_URL_HEADERS='{"X": "y"}'))
        self.assertEqual(code, 0)
        helm, script = calls
        self.assertEqual(helm[0][:4], ["helm", "template", "router-diagnostics", "/chart"])
        self.assertIn("templates/base-spec-configmap.yaml", helm[0])
        self.assertEqual(script[0][:2], ["sh", "/chart/files/collect-and-upload.sh"])
        self.assertEqual(
            script[0][2:], ["url", "https://upload.example.com/bundle", "PUT", "-H", "X: y"]
        )
        spec_file = script[1]["env"][PREFIX + "SPEC_FILE"]
        self.assertTrue(spec_file.endswith("spec.yaml"))
        self.assertEqual(script[1]["env"][PREFIX + "NAMESPACE"], "router")

    def test_unrecognized_variable_warns_and_still_collects(self):
        with mock.patch.object(render_and_collect, "chart_version", return_value="9.9.9"):
            code, calls, stderr = self.run_main(operator_env(NEW_SETTING=UNRECOGNIZED_VALUE, OTHER="1"))
        self.assertEqual(code, 0)
        _, script = calls
        self.assertEqual(script[0][:2], ["sh", "/chart/files/collect-and-upload.sh"])
        self.assertEqual(
            stderr.splitlines(),
            [
                f"{PREFIX}NEW_SETTING is not supported by this image (version 9.9.9) and was ignored",
                f"{PREFIX}OTHER is not supported by this image (version 9.9.9) and was ignored",
            ],
        )
        self.assertNotIn(UNRECOGNIZED_VALUE, stderr)

    def test_no_warning_when_every_variable_is_recognized(self):
        code, _, stderr = self.run_main(operator_env())
        self.assertEqual(code, 0)
        self.assertEqual(stderr, "")

    def test_bad_input_exits_before_running_anything(self):
        code, calls, stderr = self.run_main(operator_env(NAMESPACE=None))
        self.assertEqual(code, 1)
        self.assertEqual(calls, [])
        self.assertIn(PREFIX + "NAMESPACE: Value is required.", stderr)

    def test_helm_failure_exits_1_and_skips_collection(self):
        code, calls, stderr = self.run_main(operator_env(), helm_returncode=1)
        self.assertEqual(code, 1)
        self.assertEqual(len(calls), 1)
        self.assertIn("Helm could not render", stderr)

    def test_collection_failure_exit_code_is_kept(self):
        code, _, _ = self.run_main(operator_env(), script_returncode=7)
        self.assertEqual(code, 7)


class SpecBuilderBuildTest(unittest.TestCase):
    def build(self, variables, helm_returncode=0):
        calls = []

        def fake_run(argv, **kwargs):
            calls.append((argv, kwargs))
            return subprocess.CompletedProcess(argv, helm_returncode, stdout="rendered spec")

        with tempfile.TemporaryDirectory() as work_dir:
            builder = render_and_collect.SpecBuilder(variables, "/chart", work_dir)
            with mock.patch.object(render_and_collect.subprocess, "run", fake_run):
                try:
                    built = builder.build()
                except render_and_collect.SpecBuildError as e:
                    return None, e, calls
            with open(built.path) as f:
                self.assertEqual(f.read(), "rendered spec")
            self.assertEqual(os.path.dirname(built.path), work_dir)
            return built, None, calls

    def test_returns_the_spec_path_and_the_values(self):
        built, error, calls = self.build(operator_env())
        self.assertIsNone(error)
        self.assertEqual(built.values["namespace"], "router")
        self.assertEqual(len(calls), 1)

    def test_environment_defaults_to_the_process_environment(self):
        with mock.patch.dict(os.environ, operator_env(), clear=True):
            builder = render_and_collect.SpecBuilder(None, "/chart", "/work")
        self.assertEqual(builder.chart_values()[1], [])


@unittest.skipUnless(shutil.which("helm"), "helm is not installed")
class RenderedSpecTest(unittest.TestCase):
    """A positive control: the chart really renders from the values build_values produces."""

    def test_chart_renders_a_config_map_for_the_namespace(self):
        values, errors = build_values(operator_env(NAMESPACE="my-router-ns"))
        self.assertEqual(errors, [])
        import json
        import tempfile

        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "values.json")
            with open(path, "w") as f:
                json.dump(values, f)
            out = subprocess.run(
                ["helm", "template", "router-diagnostics", CHART, "--values", path,
                 "--show-only", "templates/base-spec-configmap.yaml"],
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, check=True,
            ).stdout
        self.assertIn("kind: ConfigMap", out)
        self.assertIn("kind: SupportBundle", out)
        self.assertIn("kind: Redactor", out)
        self.assertIn("my-router-ns", out)
        self.assertIn('"mode": "operator",', out)
        self.assertIn('"supergraph": "my-supergraph",', out)
        self.assertIn('"metrics_enabled": false,', out)
        self.assertIn('"unrecognized_variables": [],', out)

    def test_chart_version_reads_the_chart(self):
        self.assertRegex(render_and_collect.chart_version(CHART), r"^[0-9]+\.[0-9]+\.[0-9]+")

    def test_unrecognized_variables_are_in_meta_json_without_their_values(self):
        values, errors = build_values(operator_env(NEW_SETTING=UNRECOGNIZED_VALUE, OTHER=UNRECOGNIZED_VALUE))
        self.assertEqual(errors, [])
        import json
        import tempfile

        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "values.json")
            with open(path, "w") as f:
                json.dump(values, f)
            out = subprocess.run(
                ["helm", "template", "router-diagnostics", CHART, "--values", path,
                 "--show-only", "templates/base-spec-configmap.yaml"],
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, check=True,
            ).stdout
        self.assertIn(f'"unrecognized_variables": ["{PREFIX}NEW_SETTING","{PREFIX}OTHER"],', out)
        self.assertNotIn(UNRECOGNIZED_VALUE, out)


@unittest.skipUnless(shutil.which("helm") and shutil.which("yq"), "helm and yq are not installed")
class JobParityTest(unittest.TestCase):
    """render-and-collect passes collect-and-upload.sh the same arguments as mode: job's Job.

    Since both modes run the same upload script, matching arguments mean the Operator's Job uploads a
    bundle exactly the way job mode does.
    """

    def job_arguments(self, values):
        """Returns the the arguments mode: job's Job passes to collect-and-upload.sh
        for these values."""
        import json
        import tempfile

        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "values.json")
            # We swap the mode because templates/job.yaml renders nothing unless we are in job mode.
            # Everything else, including job.storage, is copied unchanged.
            with open(path, "w") as f:
                json.dump({**values, "mode": "job"}, f)
            job = subprocess.run(
                ["helm", "template", "router-diagnostics", CHART, "--values", path,
                 "--show-only", "templates/job.yaml"],
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, check=True,
            ).stdout
        command = subprocess.run(
            ["yq", "-o=json", ".spec.template.spec.containers[0].command"],
            input=job, stdout=subprocess.PIPE, text=True, check=True,
        ).stdout
        # The command is /bin/sh, -c, <script>, collect-and-upload, then the arguments.
        return json.loads(command)[4:]

    def test_each_provider(self):
        cases = {
            "s3": operator_env(
                STORAGE_PROVIDER="s3", STORAGE_URL_ENDPOINT=None, STORAGE_BUCKET="bk", STORAGE_PREFIX="p/",
                STORAGE_S3_REGION="us-east-1", STORAGE_S3_ENDPOINT="http://minio:9000",
                STORAGE_S3_FORCE_PATH_STYLE="true",
            ),
            "gcs": operator_env(
                STORAGE_PROVIDER="gcs", STORAGE_URL_ENDPOINT=None, STORAGE_BUCKET="bk", STORAGE_PREFIX="p/",
                STORAGE_GCS_PROJECT="proj",
            ),
            "url": operator_env(STORAGE_URL_METHOD="POST", STORAGE_URL_HEADERS='{"B": "2", "A": "1"}'),
            "url without headers": operator_env(),
        }
        for name, variables in cases.items():
            with self.subTest(name):
                values, errors = build_values(variables)
                self.assertEqual(errors, [])
                self.assertEqual(render_and_collect.collect_args(values), self.job_arguments(values))


if __name__ == "__main__":
    unittest.main()
