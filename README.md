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

## Horizontal Loop (formerly The Crossing)

Horizontal Loop is the side-view platforming scenario. Launching `liminal-loop` without `--scenario` opens the graphical scenario selection menu (Registry Annex, Horizontal Loop, Exit) and the Horizontal Loop configuration menu (Participation mode: `spectator` / `solo` / `cooperative`, Level, Progression: `single` / `campaign`, and Autonomous controller: `offline` / `llm`).

Direct CLI launch (bypasses the menu):

```sh
liminal-loop --scenario horizontal-loop
liminal-loop --scenario crossing   # compatibility alias
```

Headless execution (defaults to Registry Annex when `--scenario` is omitted):

```sh
liminal-loop --scenario horizontal-loop --headless 100 --offline
liminal-loop --headless 100
```

Controls:

- `M`: toggle manual/auto mode.
- `Space`: pause/resume (auto) or jump (manual).
- `N`: single step.
- `Arrows` / `A`/`D`: move selected participant (manual).
- `Up` / `W`: jump (manual).
- `R` / `Shift+R`: restart attempt / new session.
- `I`: toggle developer diagnostics and geometry overlays.
- `T`: enter Overseer text message.
- `Esc`: quit.

Character sprites are stored as 64×64 RGBA PNGs in `src/liminal_loop/assets/sprites/` with `manifest.json`, generated from externally generated artwork supplied by the project owner via `tools/process_sprites.py` (Pillow). Animation states (`idle`, `walk`, `jump`, `fall`, `land`) are driven by participant physics without modifying deterministic simulation behavior.
