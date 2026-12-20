# CACHE Standard 1

`.cache` is the repository-local declaration of paths whose lifecycle is known
to the project. It reduces accidental deletion and accidental retention of
build directories, replicas, QA disks and nested artifact stores.

## File

- Location: repository root `.cache`.
- Encoding: UTF-8 JSON object, LF terminated. BOM, CRLF and duplicate JSON fields are forbidden.
- Schema identifier: `wellmanifest.cache/v1`.
- Required members: `schema`, `entries`.
- Optional member: `project` (logical owner, e.g. `paxlet-com/artifacts`). Use 1–128 characters from `[A-Za-z0-9_.:/-]`.

## Entry fields

| Field | Required | Meaning |
| --- | --- | --- |
| `pattern` | yes | Relative POSIX path or glob. No leading `/`, drive prefix, empty or dot components, NUL or backslash. `**` must be a complete component. |
| `kind` | yes | `file`, `directory` or `any`. |
| `disposition` | yes | `temporary`, `generated`, `evidence`, `durable` or `protected`. |
| `cleanup` | yes | `after-success`, `manual` or `never`. |
| `reason` | yes | Short single-line explanation of why the location has this lifecycle, without CR or LF. |

## Disposition and cleanup matrix

| Disposition | Allowed cleanup |
| --- | --- |
| `temporary` | `after-success`, `manual` |
| `generated` | `after-success`, `manual` |
| `evidence` | `manual`, `never` |
| `durable` | `never` |
| `protected` | `never` |

Positive protection wins over cleanup. A pattern may never target `.git`,
`.subactor`, `.worktrees`, `.cache` itself, absolute paths or a parent
traversal. Duplicate patterns are rejected.

## Required project semantics

- `temporary` marks disposable build workspaces, QA disks and mirrored
  artifact roots. Examples from `paxlet-com/artifacts`:
  `work/mini-pc-lab-*`, `work/pc-remote-access-*`,
  `runs/mini-pc-079-*/build-store`, `runs/heyasa-merge-test-*/slm-store`,
  `runs/**/qa-flat.raw`.
- `evidence` marks reports, manifests, logs and receipts that must survive a
  normal cleanup and need explicit manual retention.
- `generated` marks renewable caches and build outputs: Python bytecode,
  `.pytest_cache`, `.ruff_cache`, `.mypy_cache`, `.code2llm_cache`, `build`,
  `dist`, `*.egg-info` and project-specific tool caches such as libguestfs.
- `durable` and `protected` mark inputs, qualified images, source worktrees,
  keys, databases and recovery state that tools must never delete.
- Tools must treat `.cache` as a declaration, not an authorization. Deletion
  still requires an explicit operator-authorized apply operation and receipt.

## Validation

`standard/cache_check.py` returns exit code `0` for valid documents and `1`
with deterministic `CACHE-*` findings for invalid documents. The checker accepts only regular declaration files and does not read symbolic
links or special files. It has no network or runtime dependency. `wellman check` runs an equivalent check when
`wellmanifest/cache` is required or `.cache` exists.
