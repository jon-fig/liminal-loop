# The Crossing

The Crossing is a side-view platforming scenario for Liminal Loop. It is independent from Registry Annex.

## Running

```sh
liminal-loop --scenario crossing
liminal-loop --scenario crossing --headless 100
```

## Architecture

- `src/liminal_loop/crossing/`: scenario package.
- `constants.py`: centralized, documented physics constants (60 ticks/sec), action limits, presentation delay, memory limits.
- `level.py`: data-driven level definitions (`First Steps`).
- `physics.py`: deterministic platform physics (no external engine).
- `engine.py`: scenario state, agent bodies, exit/OOB tracking, attempt lifecycle, shared resets.
- `actions.py`: structured actions, validation, execution.
- `observation.py`: compact structured observations.
- `controller.py`: controller interface and deterministic offline controller.
- `scheduler.py`: round-robin decision scheduler.
- `memory.py`: bounded persistent agent memory and failure records.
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

Compact serializable dict with agent identity, position, velocity, grounded state, level id, body dimensions, movement/jump limits, terrain/platform/exit geometry, other agents, and last outcome. Round 3 adds attempt number, attempt decision count, previous failure count, and bounded memory structures (recent personal actions, significant movements, shared reset summaries).

## Attempt lifecycle (Round 3)

Session-level state persists across automatic attempt resets; attempt-level state resets.

Tracked fields include: current level id, attempt number (starts at 1), total session decisions, decisions this attempt, total session physics ticks, ticks this attempt, attempt status, failed attempt count, completed attempt count.

Lifecycle events: starting a new session, starting a new attempt, failing an attempt, completing a level, manually restarting the session/attempt.

## Automatic shared resets

When any participating agent falls out of bounds, the entire team restarts the level. All agents return to spawn positions; positions, velocities, grounded/collision state, exit arrival, active actions, attempt-specific scheduler/controller state reset. Session stats and persistent memory survive.

A short configurable presentation delay (`RESET_PRESENTATION_DELAY`, default 1.0s) applies in graphical mode only; headless execution does not wait. Duplicate resets from the same failure are prevented; the scheduler will not request decisions while a reset is pending; round-robin restarts from Jay. Resets do not unexpectedly resume a manually paused simulation.

## Failure records

A compact serializable `FailureRecord` captures attempt number, level id, failed agent, decision number, requested action, starting position, last grounded position, final position, requested/actual displacement, terrain geometry, failure reason (factual out-of-bounds), other agents' progress, agents that reached the exit, ticks. Captured before physical reset.

## Persistent agent memory

Bounded session-persistent memory per agent survives automatic resets (in-process only; no disk persistence). Each agent stores recent personal action outcomes, significant movement records, and shared reset summaries. Private memories remain isolated; all agents receive a compact shared reset summary. The failing agent retains additional details about its unsuccessful action.

Memory limits (defaults):
- 6 recent personal action outcomes.
- 4 significant movement records.
- 3 shared reset summaries.
- 10 detailed attempt records (developer history).

## Manual reset controls

- `R`: restart current attempt (retain memory and session stats).
- `Shift+R`: start a new session (clear memory, history, stats).
- Existing controls preserved otherwise.

## Scheduler

Deterministic round-robin order: Jay, Mark, Stan. Skips exited agents. Stops on completion, OOB failure, pause, or decision limit. Single-step and pause/resume supported. Headless execution bounded by total decision limit and max attempts.

## Developer controls

- `1`/`2`/`3` or `Tab`: select agent.
- Left/Right or `A`/`D`: move selected (manual mode).
- `Up`/`W` or `Space`: jump (manual).
- `M`: toggle manual/autonomous mode.
- `Space`: pause/resume autonomous.
- `N`: single autonomous decision.
- `R`: restart current attempt.
- `Shift+R`: new session.
- `I`: toggle diagnostics panel.
- `Esc`: quit.

HUD shows attempt, failed attempts, total/attempt decisions and ticks, memory counts, last reset reason, and reset notification. Headless JSON includes completion status, attempts, failed attempts, total decisions, total ticks, most recent failure, termination reason.

## Headless

```sh
liminal-loop --scenario crossing --headless 100
```

Runs autonomous decisions and prints JSON status.

## Known limitations (Round 3)

- No live LLM integration or inter-agent communication.
- No disk-persistent memory or save/load.
- No additional levels, moving platforms, or hazards.
- Placeholder rectangles only.
## Round 4: LLM integration and inter-agent communication

### LLM controller

- `crossing/llm_controller.py` provides `CrossingLLMController`, reusing `Settings`, `GroqProvider`, `RequestGate`, and `Diagnostics` from `llm/`.
- Decisions are async and pass through the existing validator/executor/physics pipeline.
- Optional `speech` supported in walk, jump, and idle actions.
- Platform-specific system prompt includes identity/personality, coordinate system, objective, actions, limits, jump physics, pit consequences, resets, memory, communication, and JSON response format.

### Communication

- Bounded shared conversation channel on `Engine.conversation` (default 8 messages).
- Speech becomes visible when the action is accepted.
- Overseer messages via `Engine.send_overseer_message` (keyboard `T` in viewer).
- Reset system events recorded; full session restart clears history.

### Scheduling

- Crossing scheduler supports non-blocking async LLM requests, stale cancellation, and pending-request polling in both headless and graphical modes.

### Headless LLM

```sh
CONTROLLER_MODE=llm liminal-loop --scenario crossing --headless 100
```

Offline default remains:

```sh
liminal-loop --scenario crossing --headless 100
```

## Round 5: Level progression and developer diagnostics

### Level registry

Levels are data-driven entries in `crossing/level.py`:

- `first_steps`
- `the_ascent`
- `the_detour`

Each level defines world dimensions, terrain, platforms, spawns, exit region, fall boundary, and progression order. Validate with `validate_level()`.

### Level selection

```sh
liminal-loop --scenario crossing --level first_steps
liminal-loop --scenario crossing --level the_ascent
liminal-loop --scenario crossing --level the_detour
```

First Steps is the default. In the viewer, `[` and `]` cycle levels; `P` advances progression when enabled.

### Progression

```sh
liminal-loop --scenario crossing --progression --headless 1000
liminal-loop --scenario crossing --campaign --headless 1000
```

Headless progression auto-advances after completion; graphical progression waits for `P`.

### Memory policy

Attempt resets preserve session memory. Level changes archive geometry-specific movement memories under `memory_archive` and clear current personal action/movement/reset memories. Campaign statistics and inference usage remain cumulative.

### Developer inspector and geometry debug

- `I`: toggle diagnostics/inspector panel.
- `G`: toggle geometry debug overlays (collision boxes, platforms, exit, fall boundary).

Inspector exposes agent state, controller mode, request/token diagnostics, and memory counts.

### Prompt diagnostics

`Engine.prompt_size_report()` reports system, observation, memory, communication, total characters, and estimated tokens.

### Completion summaries

On completion, `level_completion_summary` contains attempts, failures, decisions, ticks, simulated time, participant status, provider requests/tokens/latency, and controller mode.

### Headless examples

```sh
liminal-loop --scenario crossing --level the_ascent --controller offline --headless 200
liminal-loop --scenario crossing --level the_detour --offline --headless 200
```

LLM mode requires explicit configuration or `--controller llm`.

## Round 6: Playable Overseer and human-agent cooperation

### Participation modes
- `spectator` (default): Jay, Mark and Stan participate physically; Overseer observes/communicates.
- `solo`: Overseer is the only physical participant; conventional keyboard platforming; no LLM requests.
- `cooperative`: Overseer plus Jay, Mark and Stan; turn-based intentional movement; shared reset on any fall.

### Launch commands
```sh
liminal-loop --scenario crossing --participation spectator --offline
liminal-loop --scenario crossing --participation solo --level first_steps
liminal-loop --scenario crossing --participation cooperative --level common_ground --offline
liminal-loop --scenario crossing --participation cooperative --level common_ground --controller llm
```

### Solo controls
- Left/Right or A/D: movement.
- Space/Up/W: jump.
- R: restart attempt; Shift+R: new session.
- Pause/resume and single-step remain available.

### Cooperative controls
- Overseer waits for input during their turn.
- Movement vocabulary: walk, jump, idle.
- Action selection HUD and distance adjustment before submission.
- Pass turn with idle.

### Common Ground
- Fourth level with pressure plate, door and release mechanism.
- Pressure plate opens door while occupied; release latches door open.
- All four participants must reach the exit.

### Shared resets
- Overseer included in shared resets and failure attribution.
- Mechanism state resets between attempts.
