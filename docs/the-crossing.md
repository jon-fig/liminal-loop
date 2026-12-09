# The Crossing

The Crossing is a side-view platforming scenario for Liminal Loop. It is independent from Registry Annex.

## Running

```sh
liminal-loop --scenario crossing
liminal-loop --scenario crossing --headless 100
```

## Architecture

- `src/liminal_loop/crossing/`: scenario package.
- `constants.py`: centralized, documented physics constants (60 ticks/sec) and action limits.
- `level.py`: data-driven level definitions (`First Steps`).
- `physics.py`: deterministic platform physics (no external engine).
- `engine.py`: scenario state, agent bodies, exit/OOB tracking, reset.
- `actions.py`: structured actions, validation, execution.
- `observation.py`: compact structured observations.
- `controller.py`: controller interface and deterministic offline controller.
- `scheduler.py`: round-robin decision scheduler.
- `viewer.py`: Pygame side-view renderer and developer controls.

## First Steps

Safe start on the left, a pit with two floating platforms, safe destination on the right, and an exit region. The pit is not crossable in a single normal jump.

## Action schema

### Walk

```json
{"action": "walk", "direction": "left|right", "distance": 80}
```

Distance is positive horizontal displacement in pixels (1..300).

### Jump

```json
{"action": "jump", "direction": "left|right|none", "distance": 180}
```

Distance 0..300. `none` requires distance 0 (vertical jump). Jump requires grounded state.

### Idle

```json
{"action": "idle"}
```

## Action outcome

Structured result includes agent, action, valid, status, start/end positions, requested/actual displacement, ticks, grounded, collision, exited, out_of_bounds, reason.

## Observation

Compact serializable dict with agent identity, position, velocity, grounded state, level id, body dimensions, movement/jump limits, terrain/platform/exit geometry, other agents, and last outcome.

## Scheduler

Deterministic round-robin order: Jay, Mark, Stan. Skips exited agents. Stops on completion, OOB failure, pause, or decision limit. Single-step and pause/resume supported.

## Developer controls

- `1`/`2`/`3` or `Tab`: select agent.
- Left/Right or `A`/`D`: move selected (manual mode).
- `Up`/`W` or `Space`: jump (manual).
- `M`: toggle manual/autonomous mode.
- `Space`: pause/resume autonomous.
- `N`: single autonomous decision.
- `R`: reset level.
- `Esc`: quit.

Unselected agents stay horizontally stationary but obey gravity and collisions.

## Headless

```sh
liminal-loop --scenario crossing --headless 100
```

Runs autonomous decisions and prints JSON status.

## Known limitations (Round 2)

- No live LLM integration or inter-agent communication.
- No persistent memory or automatic shared resets.
- Placeholder rectangles only.