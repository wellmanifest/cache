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
