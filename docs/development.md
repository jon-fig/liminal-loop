# Development and verification

## Tests

Run `python -m pytest -q` for the full suite. The focused command below exercises terminal validation, reset and memory isolation, both exits, the fade and restart, mocked Groq transport, retries, cancellation, prompt isolation, redaction and reported usage:

```sh
python -m pytest -q tests/test_terminal.py tests/test_llm.py tests/test_viewer.py
```

Tests use an in-memory HTTP transport and need no credentials. Tests run headlessly, including SDL dummy-display checks for the inspector and overlay. If the Tiled CLI is on PATH, an additional test opens and exports the office offscreen and verifies its layers, fixtures, and room regions. See [Map authoring](map-authoring.md) for editing and asset generation.

After installing dependencies, the app and tests can also run directly from a checkout:

```sh
PYTHONPATH=src python -m liminal_loop.main --headless 100
PYTHONPATH=src python -m unittest discover -s tests -v
```

## Headless runs

Headless mode runs up to the specified number of **individual decisions**, stopping early on completion or a controller error. Its Overseer JSON includes positions, cycle, decisions, placement totals, escapes, conversation and per-agent request statistics. A provider failure exits with status 1.

## Limitations

The deterministic policy is an exploration baseline. The remote keyboard and scripted tests provide repeatable solutions. Live agents choose their own actions and may fail to escape. Provider access, quotas and reported usage depend on the account. A cancelled request may already have reached the provider. Memories, diagnostics and the completion summary live in process for the duration of the experiment.

## Activity and prompt diagnostics

The **Activity** tab lists five recent world results, including movement endpoints and discoveries, and identifies which decision ticks were included in the latest model attempt. Employees retain their last four outgoing statements alongside the eight messages they personally heard. For provider request metrics, tracing, prompt inspection, and experiments, see [LLM providers and experiments](llm-providers.md).
