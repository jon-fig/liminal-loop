# The Crossing

The Crossing is a side-view platforming scenario for Liminal Loop. It is independent from Registry Annex.

## Running

```sh
liminal-loop --scenario crossing
liminal-loop --scenario crossing --headless 100
```

## Architecture

- `src/liminal_loop/crossing/`: scenario package.
- `constants.py`: centralized, documented physics constants (60 ticks/sec).
- `level.py`: data-driven level definitions (`First Steps`).
- `physics.py`: deterministic platform physics (no external engine).
- `engine.py`: scenario state, agent bodies, exit/OOB tracking, reset.
- `viewer.py`: Pygame side-view renderer and developer controls.

## First Steps

Safe start on the left, a pit with two floating platforms, safe destination on the right, and an exit region. The pit is not crossable in a single normal jump.

## Developer controls

- `1`/`2`/`3` or `Tab`: select agent.
- Left/Right or `A`/`D`: move selected agent.
- `Space`/`Up`/`W`: jump.
- `R`: reset level.
- `Esc`: quit.

Unselected agents stay horizontally stationary but obey gravity and collisions.

## Known limitations (Round 1)

- No LLM controllers or autonomous scheduling.
- No persistent memory or automatic shared resets.
- No agent-agent collisions.
- Placeholder rectangles instead of sprites.