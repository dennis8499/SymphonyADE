"""Exercise setup in disposable projects. Network-dependent installers are simulated."""
from __future__ import annotations

import contextlib
import io
import os
from pathlib import Path
import sys
import tempfile
import tomllib
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import bootstrap as boot


class Setup(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix=".setup-", dir=ROOT)
        self.addCleanup(temp.cleanup)
        self.project = Path(temp.name).resolve() / "project"
        self.project.mkdir()
        self.cache = Path(temp.name).resolve() / "cache" / "environments"
        cache = patch.object(boot, "user_cache_root", return_value=self.cache)
        cache.start()
        self.addCleanup(cache.stop)
        self.env = boot.environment_directory(self.project)
        self.bin = self.env / ("Scripts" if os.name == "nt" else "bin")
        self.python = self.bin / ("python.exe" if os.name == "nt" else "python")
        self.uv = self.bin / ("uv.exe" if os.name == "nt" else "uv")
        packages = tomllib.loads(boot.LOCK.read_text("utf-8"))["package"]
        self.locked = {pkg["name"]: pkg["version"] for pkg in packages}

    def test_empty_project_creates_real_isolated_python_without_system_packages(self):
        foreign = self.project / ".venv"
        foreign.mkdir()
        marker = foreign / "untouched"
        marker.write_bytes(b"original")
        python, packages = boot.ensure_venv(self.project)
        self.assertEqual(python, self.python)
        self.assertIn("pip", packages)
        self.assertNotIn("crosshair-tool", packages)
        self.assertEqual(marker.read_bytes(), b"original")
        self.assertFalse(self.env.is_relative_to(self.project))
        self.assertTrue((self.env / boot.OWNER).is_file())
        with patch.object(boot, "run", wraps=boot.run) as calls:
            self.assertEqual(boot.ensure_venv(self.project)[0], self.python)
            self.assertEqual(calls.call_count, 1)
            self.assertNotIn("venv", calls.call_args.args)

    def test_unowned_directory_is_untouched(self):
        self.env.mkdir(parents=True)
        sentinel = self.env / "previous"
        sentinel.write_bytes(b"prior")
        with self.assertRaises(boot.SetupError):
            boot.ensure_venv(self.project)
        self.assertEqual(sentinel.read_bytes(), b"prior")
        self.assertEqual(list(self.env.parent.glob(self.env.name + ".broken-*")), [])

    def test_bad_interpreter_preserves_owned_environment(self):
        self.env.mkdir(parents=True)
        (self.env / boot.OWNER).touch()
        (self.env / "previous").write_bytes(b"prior")
        with patch.object(boot, "inspect_env", side_effect=[boot.SetupError("bad"), {}]), \
                patch.object(boot, "run") as create, contextlib.redirect_stderr(io.StringIO()):
            boot.ensure_venv(self.project)
        backup, = self.env.parent.glob(self.env.name + ".broken-*")
        self.assertEqual((backup / "previous").read_bytes(), b"prior")
        self.assertTrue((self.env / boot.OWNER).is_file())
        self.assertEqual(create.call_args.args[-2:], ("venv", self.env))

    def test_workspace_environment_is_never_used_or_modified(self):
        legacy = self.project / ".verify-requirements" / ".venv"
        legacy.mkdir(parents=True)
        (legacy / ".verify-requirements-v1").touch()
        with patch.object(boot, "run", side_effect=AssertionError("unexpected execution")):
            self.assertIsNone(boot.existing_python(self.project))
        self.assertTrue((legacy / ".verify-requirements-v1").exists())

    def test_cache_in_workspace_is_rejected(self):
        with patch.object(boot, "user_cache_root", return_value=self.project / "cache"):
            with self.assertRaises(boot.SetupError):
                boot.ensure_venv(self.project)

    def test_cache_identity_separates_projects(self):
        other = self.project.parent / "other"
        self.assertNotEqual(boot.environment_directory(other), self.env)
        self.assertEqual(boot.environment_directory(self.project), self.env)
        lock = self.project.parent / "different.lock"
        lock.write_bytes(boot.LOCK.read_bytes() + b"\n")
        with patch.object(boot, "LOCK", lock):
            self.assertNotEqual(boot.environment_directory(self.project), self.env)

    def test_workspace_interpreter_is_rejected_before_execution(self):
        with patch.object(sys, "executable", str(self.project / "python.exe")), \
                patch.object(boot, "run", side_effect=AssertionError("unexpected execution")):
            with self.assertRaises(boot.SetupError):
                boot.ensure_venv(self.project)

    @unittest.skipIf(os.name == "nt", "POSIX permissions")
    def test_shared_cache_directory_is_rejected(self):
        self.cache.mkdir(parents=True)
        self.cache.chmod(0o777)
        with self.assertRaises(boot.SetupError):
            boot.ensure_venv(self.project)

    def test_uv_installs_with_local_pip_even_if_global_uv_exists(self):
        self.bin.mkdir(parents=True)
        self.uv.touch()
        with patch.object(boot, "run", return_value=f"uv {boot.UV_VERSION} build".encode()) as run:
            self.assertEqual(boot.ensure_uv(self.python, {"pip": "25"}), self.uv)
        installer, version = run.call_args_list
        self.assertEqual(installer.args[1], self.python)
        self.assertIn("pip", installer.args)
        self.assertIn(f"uv=={boot.UV_VERSION}", installer.args)
        self.assertEqual(version.args[1:], (self.uv, "--version"))

    def test_uv_pip_config_is_disabled_only_for_install(self):
        self.bin.mkdir(parents=True)
        self.uv.touch()
        config = self.project / "pip.ini"
        outside = self.project / "outside"
        settings = {"PIP_CONFIG_FILE": str(config), "PIP_INDEX_URL": "https://packages.invalid/simple",
                    "HTTPS_PROXY": "http://proxy.invalid", "UV_OFFLINE": "1"}
        destinations = ("PIP_TARGET", "PIP_PREFIX", "PIP_ROOT", "PIP_USER")
        settings.update(dict.fromkeys(destinations, "redirect"))
        for option in ("target", "prefix", "root", "user"):
            value = "true" if option == "user" else str(outside)
            config.write_text(f"[install]\n{option} = {value}\n", encoding="utf8")
            with self.subTest(option=option), patch.dict(os.environ, settings), \
                    patch.object(boot.subprocess, "run") as run:
                run.return_value.returncode = 0
                run.return_value.stdout = f"uv {boot.UV_VERSION}".encode()
                boot.ensure_uv(self.python, {"pip": "25"})
                install, check = run.call_args_list
                env = install.kwargs["env"]
                self.assertEqual(env["PIP_CONFIG_FILE"], os.devnull)
                self.assertTrue(all(key not in env for key in destinations))
                self.assertEqual(env["PIP_NO_INDEX"], "1")
                for name in ("PIP_INDEX_URL", "HTTPS_PROXY"):
                    self.assertEqual(env[name], settings[name])
                self.assertEqual(check.kwargs["env"]["PIP_CONFIG_FILE"], str(config))
                self.assertEqual(os.environ["PIP_CONFIG_FILE"], str(config))
                self.assertFalse(outside.exists())

    def test_uv_requires_local_executable_and_locked_version(self):
        with patch.object(boot, "run", return_value=f"uv {boot.UV_VERSION}".encode()), \
                self.assertRaises(boot.SetupError):
            boot.ensure_uv(self.python, {"pip": "25"})
        self.bin.mkdir(parents=True)
        self.uv.touch()
        with patch.object(boot, "run", return_value=b"uv 0.0.1"), self.assertRaises(boot.SetupError):
            boot.ensure_uv(self.python, {"pip": "25"})

    def test_existing_env_does_not_require_installer_or_network(self):
        with patch.object(boot, "ensure_venv", return_value=(self.python, self.locked)), \
                patch.object(boot, "ensure_uv", return_value=self.uv), \
                patch.object(boot, "run", return_value=b"") as run:
            self.assertEqual(boot.prepare(self.project), self.python)
        for call in run.call_args_list:
            self.assertNotIn("install", call.args)
            if call.args[1] == self.uv:
                self.assertIn("--offline", call.args)

    def test_missing_or_wrong_version_uses_exported_hashes_and_target_python(self):
        for version in (None, "0.0"):
            with self.subTest(version=version):
                installed = dict(self.locked)
                if version:
                    installed["z3-solver"] = version
                else:
                    del installed["z3-solver"]
                with patch.object(boot, "ensure_venv", return_value=(self.python, installed)), \
                        patch.object(boot, "ensure_uv", return_value=self.uv), \
                        patch.object(boot, "inspect_env", return_value=self.locked), \
                        patch.object(boot, "run", return_value=b"from-lock") as run:
                    boot.prepare(self.project)
                export, install, check, imports = run.call_args_list
                self.assertIn("--locked", export.args)
                self.assertIn(boot.VERIFY, export.args)
                self.assertIn("--require-hashes", install.args)
                self.assertEqual(install.args[install.args.index("--python") + 1], self.python)
                self.assertEqual(install.kwargs["data"], b"from-lock")
                self.assertIn("check", check.args)
                self.assertEqual(imports.args[1], self.python)

    def test_import_failure_only_retries_once(self):
        def fail_imports(stage, *cmd, **kwargs):
            if "-c" in cmd:
                raise boot.SetupError("import failed")
            return b"requirements"

        with patch.object(boot, "ensure_venv", return_value=(self.python, self.locked)), \
                patch.object(boot, "ensure_uv", return_value=self.uv), \
                patch.object(boot, "inspect_env", return_value=self.locked), \
                patch.object(boot, "run", side_effect=fail_imports) as calls:
            with self.assertRaisesRegex(boot.SetupError, "import failed"):
                boot.prepare(self.project)
        self.assertEqual(sum("--reinstall" in c.args for c in calls.call_args_list), 1)

    def test_setup_failure_cannot_execute_model_or_claim_success(self):
        with patch.object(boot, "prepare", side_effect=boot.SetupError("offline")), \
                patch.object(boot.subprocess, "call") as call, \
                contextlib.redirect_stderr(io.StringIO()) as output:
            self.assertEqual(boot.main([".harness/specs/example"]), 2)
        call.assert_not_called()
        self.assertIn("UNVERIFIED", output.getvalue())
        self.assertIn("offline", output.getvalue())

    def test_timeout_and_exit_status_propagate_to_verifier_in_target_project(self):
        work = self.project / ".harness" / "specs" / "含 空格"
        with patch.object(boot, "prepare", return_value=self.python) as prepare, \
                patch.object(boot.subprocess, "call", return_value=3) as run:
            self.assertEqual(boot.main(["--timeout", "42", str(work)]), 3)
        prepare.assert_called_once_with(self.project)
        cmd, = run.call_args.args
        self.assertEqual(cmd[0], self.python)
        self.assertEqual(cmd[-4:], [boot.VERIFY, "--timeout", "42", work])

    def test_status_bypasses_install_and_setup_only_skips_verifier(self):
        with patch.object(boot, "prepare", return_value=self.python) as prepare, \
                patch.object(boot.subprocess, "call", return_value=2) as call:
            self.assertEqual(boot.main(["--status", ".harness/specs/one"]), 2)
            prepare.assert_not_called()
            self.assertIn("--status", call.call_args.args[0])
            call.reset_mock()
            with contextlib.redirect_stdout(io.StringIO()) as output:
                self.assertEqual(boot.main(["--setup-only"]), 0)
            self.assertIn("READY", output.getvalue())
            call.assert_not_called()
            prepare.assert_called_once_with(Path.cwd())


if __name__ == "__main__":
    unittest.main()
