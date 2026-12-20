import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "standard"))
import cache_check  # noqa: E402


def valid():
    return {
        "schema": "wellmanifest.cache/v1",
        "project": "example/project",
        "entries": [
            {
                "pattern": "work/mini-pc-lab-*",
                "kind": "directory",
                "disposition": "temporary",
                "cleanup": "after-success",
                "reason": "Temporary build workspace",
            }
        ],
    }


class CacheStandardTests(unittest.TestCase):
    def test_valid_example_passes(self):
        self.assertEqual(cache_check.validate_document(valid()), [])
        path = ROOT / "examples" / "artifacts.cache"
        result = cache_check.validate_file(path)
        self.assertTrue(result["passed"], result)

    def test_rejects_unsafe_or_inconsistent_entries(self):
        cases = [
            ("absolute", lambda d: d["entries"][0].update(pattern="/tmp/work")),
            ("parent", lambda d: d["entries"][0].update(pattern="../work")),
            ("protected", lambda d: d["entries"][0].update(pattern=".git/objects")),
            ("alternate-declaration", lambda d: d["entries"][0].update(pattern=".cache.json")),
            ("alternate-declaration-child", lambda d: d["entries"][0].update(pattern=".cache.json/item")),
            ("duplicate", lambda d: d["entries"].append(dict(d["entries"][0]))),
            ("policy", lambda d: d["entries"][0].update(disposition="protected", cleanup="after-success")),
            ("schema", lambda d: d.update(schema="wrong")),
            ("missing", lambda d: d["entries"][0].pop("reason")),
            ("extra", lambda d: d.update(extra=True)),
            ("kind-array", lambda d: d["entries"][0].update(kind=[])),
            ("disposition-object", lambda d: d["entries"][0].update(disposition={})),
            ("cleanup-array", lambda d: d["entries"][0].update(cleanup=[])),
            ("drive-prefix", lambda d: d["entries"][0].update(pattern="C:/work")),
            ("dot-component", lambda d: d["entries"][0].update(pattern="work/./item")),
            ("nul-component", lambda d: d["entries"][0].update(pattern="work/\x00item")),
            ("partial-recursive-glob", lambda d: d["entries"][0].update(pattern="work/cache**")),
            ("project-at", lambda d: d.update(project="user@host")),
            ("project-pipe", lambda d: d.update(project="project|owner")),
            ("project-non-ascii", lambda d: d.update(project="non-ascii-ą")),
            ("reason-carriage-return", lambda d: d["entries"][0].update(reason="first\rsecond")),
            ("reason-newline", lambda d: d["entries"][0].update(reason="first\nsecond")),
        ]
        for name, mutate in cases:
            with self.subTest(name=name):
                document = json.loads(json.dumps(valid()))
                mutate(document)
                self.assertTrue(cache_check.validate_document(document))

    def test_alternate_declaration_preserves_real_cache_directory(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            primary = root / ".cache"
            primary.mkdir()
            payload = primary / "existing-data"
            payload.write_bytes(b"preserve me")
            conflict = cache_check.validate_project(root)
            self.assertEqual(conflict["findings"][0]["code"], "CACHE-DIRECTORY-CONFLICT")
            alternate = root / ".cache.json"
            alternate.write_text(json.dumps(valid()) + "\n", encoding="utf-8")
            result = cache_check.validate_project(root)
            self.assertTrue(result["passed"], result)
            self.assertEqual(result["file"], str(alternate))
            self.assertEqual(payload.read_bytes(), b"preserve me")
            alternate.write_bytes(b"not json")
            self.assertFalse(cache_check.validate_project(root)["passed"])
            self.assertEqual(payload.read_bytes(), b"preserve me")

    def test_alternate_location_conflicts_fail_closed(self):
        for primary_kind, alternate_kind in (("file", "file"), ("file", "directory"),
                                              ("missing", "file"), ("directory", "directory")):
            with self.subTest(primary=primary_kind, alternate=alternate_kind), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                for name, kind in ((".cache", primary_kind), (".cache.json", alternate_kind)):
                    path = root / name
                    if kind == "file":
                        path.write_text(json.dumps(valid()) + "\n", encoding="utf-8")
                    elif kind == "directory":
                        path.mkdir()
                result = cache_check.validate_project(root)
                self.assertFalse(result["passed"], result)
                self.assertEqual(result["findings"][0]["code"], "CACHE-LOCATION-002")

    def test_alternate_symlink_is_never_selected(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / ".cache").mkdir()
            original = root / "original.json"
            original.write_text(json.dumps(valid()) + "\n", encoding="utf-8")
            try:
                (root / ".cache.json").symlink_to(original)
            except OSError:
                # Platforms denying symlink creation still exercise the same rejection path.
                from unittest.mock import patch
                with patch.object(cache_check, "_location_kind", side_effect=["directory", "unsafe"]):
                    result = cache_check.validate_project(root)
            else:
                result = cache_check.validate_project(root)
            self.assertFalse(result["passed"], result)
            self.assertEqual(result["findings"][0]["code"], "CACHE-LOCATION-002")
            self.assertTrue(original.is_file())

    def test_cli_reports_missing_root_file(self):
        with tempfile.TemporaryDirectory() as temporary:
            result = subprocess.run(
                [sys.executable, str(ROOT / "standard/cache_check.py"), "--root", temporary, "--json"],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(result.returncode, 1)
            payload = json.loads(result.stdout)
            self.assertEqual(payload["findings"][0]["code"], "CACHE-001")

    @unittest.skipUnless(hasattr(os, "mkfifo"), "requires FIFO support")
    def test_cli_rejects_fifo_without_blocking(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / ".cache"
            os.mkfifo(path)
            for flag, target in (("--file", path), ("--root", path.parent)):
                with self.subTest(flag=flag):
                    result = subprocess.run(
                        [sys.executable, str(ROOT / "standard/cache_check.py"), flag, str(target), "--json"],
                        capture_output=True, text=True, timeout=5,
                    )
                    self.assertEqual(result.returncode, 1)
                    self.assertFalse(json.loads(result.stdout)["passed"])

    def test_direct_file_rejects_symbolic_link(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            target = directory / "original.cache"
            target.write_text(json.dumps(valid()) + "\n", encoding="utf-8")
            link = directory / ".cache"
            try:
                link.symlink_to(target)
            except OSError as error:
                self.skipTest(f"symlinks unavailable: {error}")
            self.assertFalse(cache_check.validate_file(link)["passed"])
            self.assertTrue(cache_check.validate_file(target)["passed"])

    def test_cli_reports_malformed_bytes(self):
        raw = (json.dumps(valid(), indent=2) + "\n").encode("utf-8")
        cases = {
            "invalid-utf8": b'{"schema":"\xff"}\n',
            "crlf": raw.replace(b"\n", b"\r\n"),
            "duplicate-field": b'{"schema":"wrong","schema":"wellmanifest.cache/v1","entries":[]}\n',
            "bom": b"\xef\xbb\xbf" + raw,
        }
        with tempfile.TemporaryDirectory() as temporary:
            for name, body in cases.items():
                with self.subTest(case=name):
                    (Path(temporary) / ".cache").write_bytes(body)
                    result = subprocess.run(
                        [sys.executable, str(ROOT / "standard/cache_check.py"), "--root", temporary, "--json"],
                        capture_output=True, text=True, check=False,
                    )
                    self.assertEqual(result.returncode, 1, result.stdout)
                    report = json.loads(result.stdout)
                    self.assertFalse(report["passed"])
                    self.assertTrue(report["findings"])
                    self.assertNotIn("Traceback", result.stderr)

    def test_cli_accepts_valid_root_file(self):
        with tempfile.TemporaryDirectory() as temporary:
            (Path(temporary) / ".cache").write_bytes((json.dumps(valid()) + "\n").encode("utf-8"))
            result = subprocess.run(
                [sys.executable, str(ROOT / "standard/cache_check.py"), "--root", temporary, "--json"],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(result.returncode, 0, result.stdout)
            self.assertTrue(json.loads(result.stdout)["passed"])


if __name__ == "__main__":
    unittest.main()
