# wellmanifest/cache

Normative Wellmanifest standard for a repository-local `.cache` declaration.
It records which paths are temporary, generated, evidence, durable or protected
so memory/storage tools such as `semcod/fixmem` can plan safe cleanup without
guessing from names or dates.

## Boundary

This repository owns:

- the `.cache` document contract (`schema/project-cache.schema.json`);
- deterministic validation (`standard/cache_check.py`);
- positive and negative examples;
- retention and cleanup disposition rules.

It does not delete files, run cleanup, or grant authority. The runtime owner of
memory/storage inspection and cleanup is `semcod/fixmem`; `wellmanifest/wellman`
validates the declaration when the standard is required or either declaration location exists.

## Contract

The default declaration is a regular root `.cache` JSON document. When the
project already uses a real `.cache` directory, the alternate declaration is a
regular root `.cache.json` file. The directory is preserved, and ambiguous or
unsafe location combinations fail validation. Both locations use this payload:

```json
{
  "schema": "wellmanifest.cache/v1",
  "entries": [
    {
      "pattern": "work/tmp-*",
      "kind": "directory",
      "disposition": "temporary",
      "cleanup": "after-success",
      "reason": "Build workspace removed after a successful delivery"
    }
  ]
}
```

See [spec/CACHE.md](spec/CACHE.md) and
[schema/project-cache.schema.json](schema/project-cache.schema.json).

## Validation

```sh
python3 standard/cache_check.py --root .
python3 standard/cache_check.py --file path/to/.cache --json
python3 tests/test_cache_check.py
```

Release version: see [VERSION](VERSION).
