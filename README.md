# Liminal Loop · Registry Annex

Jay, Mark, and Stan wake up in the Registry Annex. Three clues point to a title, and a letter terminal controls the locks on the exit doors. As Overseer, you can watch the experiment, inspect each employee's evidence, or operate the terminal yourself.

Liminal Loop is a small, tile-based simulation about agents exploring, sharing information, and solving a puzzle. It runs offline with a deterministic controller or with configurable LLM providers.

## Run

Use Python 3.11 or newer. From a checkout on Linux or macOS:

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev]'
liminal-loop
```

On Windows, create the environment with `py -m venv .venv` and activate it in PowerShell with `.\.venv\Scripts\Activate.ps1`. The Python package is `liminal_loop`.

The default deterministic mode works offline. Run headlessly for up to 100 individual decisions, or run the test suite:

```sh
liminal-loop --headless 100
python -m pytest -q
```

## Project guides

- [Playing the simulation](docs/playing.md): participants, puzzle rules, controls, and the inspector.
- [LLM providers and experiments](docs/llm-providers.md): credentials, provider settings, request behavior, diagnostics, and decision comparisons.
- [Architecture](docs/architecture.md): simulation ownership, agent information boundaries, actions, scheduling, and snapshots.
- [Map authoring](docs/map-authoring.md): editing the office in Tiled and rebuilding its starter assets.
- [Development and verification](docs/development.md): tests, limitations, and diagnostic behavior.

## The Crossing

The Crossing is a separate side-view platforming scenario. Run it with:

```sh
liminal-loop --scenario crossing
```

Headless (physics ticks):

```sh
liminal-loop --scenario crossing --headless 100
```

Controls (developer testing mode):

- `1`/`2`/`3` or `Tab`: select Jay/Mark/Stan.
- Left/Right arrows or `A`/`D`: move selected agent.
- `Space`, `Up`, or `W`: jump.
- `R`: reset the level.
- `Esc`: quit.

Registry Annex remains the default scenario (`liminal-loop`).
