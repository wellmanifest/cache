#!/usr/bin/env python3
"""Dependency-free conformance checker for wellmanifest.cache/v1."""

from __future__ import annotations

import argparse
import json
import os
import re
import stat
import sys
from pathlib import Path

SCHEMA = "wellmanifest.cache/v1"
ENTRY_FIELDS = {"pattern", "kind", "disposition", "cleanup", "reason"}
TOP_FIELDS = {"schema", "project", "entries"}
KINDS = {"file", "directory", "any"}
DISPOSITIONS = {"temporary", "generated", "evidence", "durable", "protected"}
CLEANUP = {"after-success", "manual", "never"}
ALLOWED_CLEANUP = {
    "temporary": {"after-success", "manual"},
    "generated": {"after-success", "manual"},
    "evidence": {"manual", "never"},
    "durable": {"never"},
    "protected": {"never"},
}
PROTECTED_PREFIXES = (".git", ".subactor", ".worktrees")


def finding(code: str, message: str, path: str = "") -> dict:
    return {"code": code, "severity": "error", "message": message, "path": path}


def validate_document(document: object, source: str = ".cache") -> list[dict]:
    findings: list[dict] = []
    if not isinstance(document, dict):
        return [finding("CACHE-SCHEMA-001", "document must be a JSON object", source)]
    extra = sorted(set(document) - TOP_FIELDS)
    if extra:
        findings.append(finding("CACHE-SCHEMA-002", "unknown top-level fields: " + ", ".join(extra), source))
    if document.get("schema") != SCHEMA:
        findings.append(finding("CACHE-SCHEMA-003", f"schema must be {SCHEMA}", source))
    if "project" in document:
        project = document["project"]
        if not isinstance(project, str) or not re.fullmatch(r"[A-Za-z0-9_.:/-]{1,128}", project):
            findings.append(finding("CACHE-SCHEMA-004", "project must match [A-Za-z0-9_.:/-]{1,128}", source))
    entries = document.get("entries")
    if not isinstance(entries, list):
        findings.append(finding("CACHE-SCHEMA-005", "entries must be an array", source))
        return findings
    seen: set[str] = set()
    for index, entry in enumerate(entries):
        location = f"{source}:entries[{index}]"
        if not isinstance(entry, dict):
            findings.append(finding("CACHE-SCHEMA-006", "entry must be an object", location))
            continue
        missing = sorted(ENTRY_FIELDS - set(entry))
        unknown = sorted(set(entry) - ENTRY_FIELDS)
        if missing:
            findings.append(finding("CACHE-SCHEMA-007", "missing fields: " + ", ".join(missing), location))
        if unknown:
            findings.append(finding("CACHE-SCHEMA-008", "unknown fields: " + ", ".join(unknown), location))
        if missing or unknown:
            continue
        pattern, kind, disposition, cleanup, reason = (
            entry["pattern"], entry["kind"], entry["disposition"], entry["cleanup"], entry["reason"],
        )
        if not isinstance(pattern, str) or not pattern.strip() or len(pattern) > 512:
            findings.append(finding("CACHE-PATH-001", "pattern must be a non-empty bounded string", location))
        else:
            if pattern.startswith("/") or "\\" in pattern or (len(pattern) > 1 and pattern[1] == ":"):
                findings.append(finding("CACHE-PATH-002", "pattern must be relative POSIX", location))
            parts = pattern.split("/")
            if any(part in {"", ".", ".."} or "\x00" in part for part in parts):
                findings.append(finding("CACHE-PATH-003", "pattern contains a noncanonical path component", location))
            if any("**" in part and part != "**" for part in parts):
                findings.append(finding("CACHE-PATH-006", "** must be an entire component", location))
            if pattern == ".cache" or parts[0] == ".cache.json":
                findings.append(finding("CACHE-PATH-004", "pattern cannot target a reserved cache declaration location", location))
            if any(pattern == prefix or pattern.startswith(prefix + "/")
                   or pattern.split("/")[0] == prefix for prefix in PROTECTED_PREFIXES):
                findings.append(finding("CACHE-PATH-005", "pattern targets protected repository state", location))
            if pattern in seen:
                findings.append(finding("CACHE-DUPLICATE-001", "duplicate pattern", location))
            seen.add(pattern)
        if not isinstance(kind, str) or kind not in KINDS:
            findings.append(finding("CACHE-POLICY-001", "invalid kind", location))
        if not isinstance(disposition, str) or disposition not in DISPOSITIONS:
            findings.append(finding("CACHE-POLICY-002", "invalid disposition", location))
        if not isinstance(cleanup, str) or cleanup not in CLEANUP:
            findings.append(finding("CACHE-POLICY-003", "invalid cleanup policy", location))
        if (isinstance(disposition, str) and disposition in DISPOSITIONS
                and isinstance(cleanup, str) and cleanup in CLEANUP
                and cleanup not in ALLOWED_CLEANUP[disposition]):
            findings.append(finding("CACHE-POLICY-004", f"cleanup {cleanup} is not allowed for {disposition}", location))
        if (not isinstance(reason, str) or not reason.strip() or len(reason) > 240
                or "\n" in reason or "\r" in reason):
            findings.append(finding("CACHE-SCHEMA-009", "reason must be a single bounded line", location))
    return findings


def _unique_fields(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON field: {key}")
        result[key] = value
    return result


def _read_regular_file(path: Path) -> bytes:
    before = path.lstat()
    if (not stat.S_ISREG(before.st_mode)
            or getattr(before, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        raise OSError("cache declaration must be a regular file")
    flags = (os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
             | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0))
    with os.fdopen(os.open(path, flags), "rb") as stream:
        opened = os.fstat(stream.fileno())
        if (not stat.S_ISREG(opened.st_mode)
                or (opened.st_dev, opened.st_ino) != (before.st_dev, before.st_ino)):
            raise OSError("cache declaration changed before reading")
        return stream.read()


def validate_file(path: Path) -> dict:
    try:
        raw = _read_regular_file(path).decode("utf-8")
    except OSError as error:
        return {"passed": False, "file": str(path), "findings": [finding("CACHE-IO-001", str(error), str(path))]}
    except UnicodeDecodeError as error:
        return {"passed": False, "file": str(path),
                "findings": [finding("CACHE-SCHEMA-012", str(error), str(path))]}
    if raw.startswith("\ufeff"):
        return {"passed": False, "file": str(path),
                "findings": [finding("CACHE-SCHEMA-010", "UTF-8 BOM is forbidden", str(path))]}
    if "\r" in raw:
        return {"passed": False, "file": str(path),
                "findings": [finding("CACHE-SCHEMA-011", "only LF line endings are canonical", str(path))]}
    try:
        document = json.loads(raw, object_pairs_hook=_unique_fields)
    except (ValueError, RecursionError) as error:
        return {"passed": False, "file": str(path), "findings": [finding("CACHE-JSON-001", str(error), str(path))]}
    findings = validate_document(document, str(path))
    return {"passed": not findings, "file": str(path), "schema": SCHEMA, "findings": findings}


def _location_kind(path: Path) -> str:
    try:
        info = path.lstat()
    except FileNotFoundError:
        return "missing"
    if getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        return "unsafe"
    if stat.S_ISREG(info.st_mode):
        return "file"
    if stat.S_ISDIR(info.st_mode):
        return "directory"
    return "unsafe"


def _project_declaration(root: Path) -> tuple[Path, dict | None]:
    primary, alternate = root / ".cache", root / ".cache.json"
    try:
        primary_kind, alternate_kind = _location_kind(primary), _location_kind(alternate)
    except OSError as error:
        return primary, finding("CACHE-LOCATION-001", str(error), str(root))
    if primary_kind == "file" and alternate_kind == "missing":
        return primary, None
    if primary_kind == "directory" and alternate_kind == "file":
        return alternate, None
    if primary_kind == "missing" and alternate_kind == "missing":
        return primary, finding("CACHE-001", "project root .cache declaration is missing", str(primary))
    if primary_kind == "directory" and alternate_kind == "missing":
        return primary, finding("CACHE-DIRECTORY-CONFLICT", "preserve .cache directory; a regular .cache.json declaration is required", str(primary))
    return primary, finding("CACHE-LOCATION-002", "ambiguous or unsafe cache declaration locations", str(root))


def validate_project(root: Path) -> dict:
    path, issue = _project_declaration(root)
    if issue is not None:
        return {"passed": False, "file": str(path), "findings": [issue]}
    result = validate_file(path)
    current, issue = _project_declaration(root)
    if issue is not None or current != path:
        return {"passed": False, "file": str(path), "findings": [finding(
            "CACHE-LOCATION-003", "declaration locations changed during validation", str(root))]}
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path)
    parser.add_argument("--file", type=Path)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    if bool(args.root) == bool(args.file):
        parser.error("select exactly one of --root or --file")
    result = validate_project(args.root.resolve()) if args.root else validate_file(args.file)
    if args.json:
        print(json.dumps(result, indent=2, sort_keys=True))
    else:
        print(("PASS " if result["passed"] else "FAIL ") + result.get("file", ""))
        for item in result["findings"]:
            print(f"{item['code']} {item['path']}: {item['message']}")
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
