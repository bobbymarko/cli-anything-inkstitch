# P1-11 — Click usage errors under `--json` (AUDIT M4)

| command | before | after |
|---|---|---|
| `--json tools text-to-satin --font /nope.ttf …` | plain usage text, exit 2 | `{"error": {"type": "UsageError", "message": "Invalid value for '--font': File '/nope.ttf' does not exist.", "usage": …}}`, exit 1 |
| `--json export file --format dst` (no `--out`) | plain text, exit 2 | UsageError "Missing option '--out'.", exit 1 |
| `--json nosuchgroup` | plain text, exit 2 | UsageError "No such command 'nosuchgroup'.", exit 1 |
| same commands without `--json` | plain text, exit 2 | **unchanged** |
| `UserError` / `EngineOutputError` / … from inside commands | JSON + their exit code | unchanged |

`cli.py GroupedCLI.main`: when `--json` is among the root options, it runs
Click non-standalone and renders `click.UsageError` in the documented shape.
Other Click exceptions, Abort and Exit keep standalone behaviour. The REPL
(`standalone_mode=False`) is untouched. Tests: `tests/test_usage_errors_json.py`.
