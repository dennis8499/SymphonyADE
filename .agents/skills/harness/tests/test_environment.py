"""Preflight diagnostics are advisory, scoped and never execute a plan's command."""
from argparse import Namespace
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SKILL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL / "scripts"))

import preflight
import handoff
from reconcile import read_json
from report import encode, write
from workflow import workflow


class Preflight(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="Harness preflight ")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve() / "project"
        self.root.mkdir()
        cache = patch("bootstrap.user_cache_root", return_value=Path(tmp.name).resolve()/"cache"/"environments")
        cache.start()
        self.addCleanup(cache.stop)
        self.work = self.root/".harness/specs/demo"
        workflow(self.root, Namespace(command="example", work="demo", kind="feature", title="測試"))
        self.plan = read_json(self.work/"plan.json")
        self.check = self.plan["checks"][0]

    def inspect(self, **kwargs):
        write(self.work/"plan.json",encode(self.plan))
        return workflow(self.root, Namespace(command="preflight", work="demo", **kwargs))

    def test_environment_cache_venv_and_dry_command(self):
        self.check["argv"] = ["{python}","-c","open('touched','w').close()"]
        bad_cache = self.root/"cache"
        write(bad_cache,b"a file")
        with patch.dict(os.environ, UV_CACHE_DIR=str(bad_cache)), patch("subprocess.run",side_effect=AssertionError):
            info = self.inspect()
            self.assertEqual(info["state"],"READY")
            self.assertEqual({p["tool"] for p in info["probes"] if p["level"]=="WARNING"},{"venv","uv-cache"})
            self.assertFalse((self.root/"touched").exists())
            self.assertFalse((self.root/".verify-requirements").exists())
            (self.root/".verify-requirements/.venv").mkdir(parents=True)
            self.assertEqual(self.inspect()["blocked"]["planning"],[])
            import bootstrap
            bootstrap.environment_directory(self.root).mkdir(parents=True)
            self.assertEqual(self.inspect()["blocked"]["planning"],["venv"])

    def test_feature_validation_uses_user_environment(self):
        import bootstrap
        directory = bootstrap.environment_directory(self.root)
        binary = directory / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        binary.parent.mkdir(parents=True)
        binary.touch()
        (directory / bootstrap.OWNER).touch()
        legacy = self.root / ".verify-requirements/.venv"
        legacy.mkdir(parents=True)
        (legacy / ".verify-requirements-v1").touch()
        with patch("handoff.subprocess.run", return_value=subprocess.CompletedProcess([], 0, b"", b"")) as run:
            handoff.check_feature(self.work, b"Feature: sample", {})
        self.assertEqual(run.call_args.args[0][0], binary)

    def test_environment_absent_docker_only_blocks_declared_integration(self):
        sql = dict(self.check,id="TEST-SQL",requires=["testcontainers","sqlserver"])
        self.plan["checks"].append(sql)
        with patch("preflight._docker",return_value=("BLOCKED","no pipe")) as docker:
            info = self.inspect()
            docker.assert_called_once()
            self.assertEqual(info["state"],"READY")
            self.assertEqual(info["blocked"],dict(planning=[],implementation=[],acceptance=["TEST-SQL"]))
            self.assertIn(("sqlserver","UNKNOWN"),[(p["tool"],p["level"]) for p in info["probes"]])
            self.plan["tasks"][0]["requires"] = ["docker"]
            self.assertEqual(self.inspect()["blocked"]["implementation"],["TASK-1"])
            self.plan["repos"][0]["baseline"] = dict(sql,kind="local")
            self.assertEqual(self.inspect()["state"],"BLOCKED")
        with patch.dict(os.environ, DOCKER_HOST="tcp://example.invalid"), patch("subprocess.run",side_effect=AssertionError):
            self.assertEqual(preflight._docker()[0],"UNKNOWN")

    def test_environment_dotnet_unit_and_container_project(self):
        write(self.root/"Suite.csproj",b'<Project><PackageReference Include="Testcontainers.MsSql" /></Project>')
        self.check["argv"] = ["dotnet","test","Suite.csproj","--filter","Category=Unit"]
        self.check.pop("report")
        self.check.pop("case_tests")
        with patch("preflight._dotnet",return_value=None),patch("preflight._docker",return_value=("BLOCKED","no pipe")):
            info = self.inspect()
            self.assertEqual(info["blocked"]["planning"],["TEST-1"])
            self.assertIn(("locale","WARNING"),[(p["tool"],p["level"]) for p in info["probes"]])
            self.assertIn(("docker","WARNING"),[(p["tool"],p["level"]) for p in info["probes"]])
            self.check.update(report="trx",case_tests={case:[case] for case in self.check["cases"]})
            self.check["argv"] += ["--logger","trx","--results-directory","{results}"]
            info = self.inspect()
            self.assertEqual(info["state"],"READY")
            self.assertEqual(info["blocked"]["acceptance"],[])
            self.assertNotIn("locale",[p["tool"] for p in info["probes"]])
        with patch("preflight._dotnet",return_value="no SDK"):
            self.assertEqual(self.inspect()["blocked"]["acceptance"],["TEST-1"])

    def test_environment_sdk_probe_is_fixed_and_never_uses_local_binary(self):
        fake = self.root/"dotnet.exe"
        write(fake,b"fixture")
        with patch("preflight.shutil.which",return_value=str(fake)),patch("subprocess.run",side_effect=AssertionError):
            self.assertIn("工作區",preflight._dotnet(self.root))
        system = str(self.root.parent/"SDK/dotnet.exe")
        with patch("preflight.shutil.which",return_value=system),patch("subprocess.run") as run:
            run.return_value = subprocess.CompletedProcess([],0,b"9.0.203 [SDK]")
            self.assertIsNone(preflight._dotnet(self.root))
            self.assertEqual(run.call_args.args[0],[system,"--list-sdks"])
            self.assertLessEqual(run.call_args.kwargs["timeout"],5)
            run.side_effect = subprocess.TimeoutExpired("dotnet",5)
            self.assertIn("無法",preflight._dotnet(self.root))

    def test_environment_task_check_rejects_unknown_and_outside_paths(self):
        with self.assertRaisesRegex(ValueError,"--task"):
            self.inspect(path=["stock.py"])
        for path in ("../stock.py", "C:/stock.py", ".git/config"):
            with self.assertRaises(ValueError):
                self.inspect(task="TASK-1",path=[path])
        self.assertEqual(self.inspect(task="TASK-1",path=["stock.py","temp.py"])["outside"],["temp.py"])
        self.check["requires"] = ["arbitrary-command"]
        with self.assertRaisesRegex(ValueError,"環境相依"):
            self.inspect()

    def test_environment_cli_read_only_views(self):
        def invoke(*args):
            return subprocess.run([sys.executable, "-I", "-B", str(SKILL/"scripts/workflow.py"),*args],
                                  cwd=self.root,capture_output=True,check=True).stdout.decode("utf-8")
        self.assertIn("probes",invoke("preflight","demo","--environment"))
        self.assertIn("decision_count",invoke("status","demo","--brief"))
        self.assertIn("UNVERIFIED",invoke("summary","demo"))
        self.assertFalse((self.work/"progress.jsonl").exists())
