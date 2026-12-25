"""The project directory is portable, versionable and independent of product changes."""
from argparse import Namespace
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

import challenges
import engines
import layout
from install import MARK, install, manifest
from workflow import workflow
from workspace import reserved, snapshot


class ProjectLayout(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="Harness layout ")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.folder = self.root / ".harness"
        self.work = self.folder / "specs/demo"

    def op(self, command, name="demo"):
        return workflow(self.root, Namespace(command=command, work=name, title="會員", kind="feature"))

    def test_preview_and_status_leave_no_project_changes(self):
        self.op("preview")
        self.assertFalse(self.folder.exists())
        self.assertEqual(Path(self.op("init")["work"]), self.work)
        self.assertEqual(set(self.root.iterdir()), {self.folder})
        self.assertEqual(snapshot({"app": self.root}), {"app": {}})
        ignore = self.folder / ".gitignore"
        ignore.unlink()
        self.op("status")
        self.assertFalse(ignore.exists())
        self.assertFalse((self.folder / "ubiquitous-language.json").exists())
        self.assertTrue(reserved(".HARNESS/specs/demo/plan.json"))
        self.assertFalse(reserved(".harness-tools/plan.json"))

    @unittest.skipUnless(shutil.which("git"), "requires git")
    def test_git_tracks_work_and_terms_but_snapshot_omits_managed_files(self):
        def git(*args):
            return subprocess.check_output(["git", *args], cwd=self.root).decode().splitlines()

        git("init", "-q")
        (self.root / ".gitignore").write_bytes(b"# project\n")
        (self.root / "product.py").touch()
        self.folder.mkdir()
        ignore = self.folder / ".gitignore"
        ignore.write_bytes(b"/local/\r\n/cache/")
        before = snapshot({"app": self.root})
        self.op("example")
        rules = ignore.read_bytes()
        self.assertTrue(rules.startswith(b"/local/\r\n/cache/\n"))
        self.assertEqual(rules.count(b"/cache/"), 1)
        self.op("example", "second")
        self.assertEqual(ignore.read_bytes(), rules)
        self.assertEqual((self.root / ".gitignore").read_bytes(), b"# project\n")
        for name in ("cache/data", "backups/old", "ubiquitous-language.lock", "ubiquitous-language.json"):
            path = self.folder / name
            path.parent.mkdir(exist_ok=True)
            path.touch()
        names = git("ls-files", "--others", "--exclude-standard")
        self.assertIn(".harness/specs/demo/plan.json", names)
        self.assertIn(".harness/ubiquitous-language.json", names)
        for name in ("cache/data", "backups/old", "ubiquitous-language.lock"):
            self.assertNotIn(".harness/" + name, names)
        git("-c", "core.autocrlf=false", "add", "--", ".harness/specs/demo/plan.json")
        self.assertEqual(snapshot({"app": self.root}), before)

    def test_legacy_v6_cannot_be_opened_or_shadowed(self):
        legacy = self.root / "docs/specs/demo"
        (legacy / "verification").mkdir(parents=True)
        for name in ("plan.json", "verification/ledger.json"):
            (legacy / name).write_bytes(b'{"version":6}')
        for command in ("init", "example", "status", "plan", "trace", "glossary"):
            with self.assertRaisesRegex(ValueError, "原版續作"):
                self.op(command)
        with self.assertRaisesRegex(ValueError, "原版續作"):
            layout.checked_work(legacy)
        self.assertFalse(self.folder.exists())
        (legacy.parent / ".harness").mkdir()
        old = legacy.parent / ".harness/ubiquitous-language.json"
        old.write_bytes(b"old catalog")
        self.op("init", "new")
        self.assertEqual(old.read_bytes(), b"old catalog")
        self.assertFalse((self.root / layout.CATALOG).exists())

    def test_updates_back_up_managed_installation_only(self):
        dest = Path(install(self.root)["destination"])
        (dest / "SKILL.md").write_bytes(b"previous version")
        (dest / MARK).write_text(json.dumps(manifest(dest)), encoding="utf-8")
        self.assertEqual(install(self.root, check=True)["action"], "update")
        self.assertFalse(self.folder.exists())
        result = install(self.root)
        backup = Path(result["backup"])
        self.assertEqual(backup.parent, self.folder / "backups")
        self.assertEqual((backup / "SKILL.md").read_bytes(), b"previous version")
        self.assertIn("/backups/", (self.folder / ".gitignore").read_text("utf-8"))
        self.assertFalse((self.root / ".verify-requirements").exists())
        self.assertEqual(install(self.root)["action"], "current")

    def test_product_challenge_reads_scenarios_from_new_relative_path(self):
        self.op("example")
        (self.work / "scenarios.json").write_bytes(b"reviewed")

        def inspect(check, root, fault):
            self.assertEqual((root / ".harness/specs/demo/scenarios.json").read_bytes(), b"reviewed")
            self.assertFalse((root / "docs").exists())

        with patch.object(challenges, "run_product", side_effect=inspect) as run:
            challenges._attempt(self.work, {"repos": [{"id": "app", "path": "."}]},
                                {"app": self.root}, {"app": {}}, {"repo": "app"}, None)
            run.assert_called_once()

    def test_hypothesis_uses_a_fresh_cache_per_run(self):
        self.op("example")
        locations = []

        def simulate(args, **opts):
            storage = Path(opts["env"]["HYPOTHESIS_STORAGE_DIRECTORY"])
            self.assertEqual(storage.parent, self.folder / "cache")
            self.assertFalse(Path(opts["cwd"]).is_relative_to(self.root))
            self.assertEqual(list(storage.iterdir()), [])
            (storage / "marker").touch()
            locations.append(storage)
            return subprocess.CompletedProcess(args, 0, stdout="[]", stderr="")

        with patch.object(engines.subprocess, "run", side_effect=simulate):
            for _ in range(2):
                engines.run_engine("hypothesis", self.work/"verification", [], 30)
        self.assertEqual(len(set(locations)), 2)
        self.assertEqual(list((self.folder / "cache").iterdir()), [])
        self.assertFalse((self.root / ".hypothesis").exists())

    def test_project_link_cannot_redirect_writes(self):
        other = self.root / "outside"
        other.mkdir()
        if os.name == "nt":
            # Directory junctions exercise Windows path resolution without developer mode.
            subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
                            "New-Item -ItemType Junction -Path .harness -Target "
                            "(Resolve-Path -LiteralPath outside).Path -ErrorAction Stop | Out-Null"],
                           check=True, cwd=self.root)
            self.addCleanup(self.folder.rmdir)
        else:
            self.folder.symlink_to(other, target_is_directory=True)
        with self.assertRaises(ValueError):
            self.op("init")
        with self.assertRaises(ValueError):
            layout.checked_work(self.work)
        with self.assertRaises(ValueError):
            layout.ensure_project(self.root)
        self.assertEqual(list(other.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
