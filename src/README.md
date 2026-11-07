# src/

The generator (`lingen`, Python 3.11+, standard library only): it turns an LDF and a TOML configuration into the configuration code of a core.

    PYTHONPATH=src python3 -m lingen --ldf bus.ldf --config gen.toml --out build/lin/

Usage, configuration keys, generated files and every error: [`docs/GENERATOR.md`](../docs/GENERATOR.md).

| Module | Role |
|---|---|
| `lexer.py`, `ldf.py` | tokenizer and recursive-descent parser of the LDF subset; `UnsupportedError` for everything outside the profile |
| `config.py` | the TOML configuration (`spec/config.md`) |
| `model.py` | semantic model, validators, global layout (frame handles, buffer and flag offsets, schedule handles) |
| `emit_core.py` | `lin_cfg.h` / `lin_cfg.c` for `upstream/mcux-lin_stack` |
| `emit_lite.py` | `lite_cfg.h` / `lite_cfg.c` for `lite/` (`core.kind = "lite"`) |
| `emit_names.py` | `lin_app_names.h` (names from `spec/interface-names.md`) |
| `emit_json.py` | `frames.json` (ID, PID, length, positions) |
| `cwriter.py` | deterministic C text helpers (banner, literals) |
| `diag.py` | `GenError` (`file:line: message`) and `UnsupportedError`, the errors every input problem is reported with |
| `generate.py`, `__main__.py` | orchestration and command line |
