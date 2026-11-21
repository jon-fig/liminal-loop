# Liminal Loop · Registry Annex

Jay, Mark, and Stan wake up in the Registry Annex. Three clues in the office point to a title. A letter terminal controls the locks on the two exit doors. As Overseer, you can watch the experiment, inspect each employee's evidence, or operate the terminal yourself.

## Run

Use Python 3.11 or newer. Run these commands from the checkout on Linux or macOS.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev]'
liminal-loop
```

On Windows, create the environment with `py -m venv .venv` and activate it in PowerShell with `.\.venv\Scripts\Activate.ps1`. The Python package is `liminal_loop`.

```sh
liminal-loop --headless 100
python -m pytest -q
```

The default deterministic mode works offline. Headless mode runs up to the specified number of **individual decisions**, stopping early on completion or a controller error. Its Overseer JSON includes positions, cycle, decisions, placement totals, escapes, conversation and per-agent request statistics. A provider failure exits with status 1. After installing dependencies, you can also run from source.

```sh
PYTHONPATH=src python -m liminal_loop.main --headless 100
PYTHONPATH=src python -m unittest discover -s tests -v
```

## First live Groq experiment

From the checkout, copy the example and open the new local file in your editor.

```sh
cp .env.example .env
```

Set `CONTROLLER_MODE=llm` and enter your Groq API key as `GROQ_API_KEY`. Run `liminal-loop` from that directory. The viewer starts paused. Press **N** for one request from Jay. Select **LLM** to see its result, then press **Space** to let the experiment run. Use `CONTROLLER_MODE=deterministic liminal-loop --headless 100` for an offline run even when your file selects Groq.

The CLI reads `.env` in its working directory with python-dotenv. Exported environment variables take precedence. The tracked `.env.example` has an empty key. Local credential files are ignored by Git.

| Variable | Default | Purpose |
| --- | --- | --- |
| `CONTROLLER_MODE` | `deterministic` | Select `llm` for the participants |
| `LLM_PROVIDER` | `groq` | Select `groq` or `nvidia` |
| `GROQ_API_KEY` | empty | Required when `LLM_PROVIDER=groq` |
| `NVIDIA_API_KEY` | empty | Required when `LLM_PROVIDER=nvidia` |
| `LLM_MODEL` | provider default | Exact model ID: `openai/gpt-oss-120b` on Groq, `meta/llama-3.3-70b-instruct` on NVIDIA NIM |
| `LLM_BASE_URL` | `https://api.groq.com/openai/v1` | HTTPS API base |
| `LLM_REASONING_EFFORT` | `low` on Groq GPT-OSS | low, medium, high, or default to omit the parameter |
| `LLM_RESPONSE_FORMAT` | `json_schema` on Groq GPT-OSS | Strict action envelope or explicit json_object mode |
| `LLM_TEMPERATURE` | `0.7` | Sampling temperature from 0 to 2 |
| `LLM_MAX_OUTPUT_TOKENS` | `1024` | Completion budget per request |
| `LLM_REQUEST_TIMEOUT` | `60` | Deadline in seconds for each network attempt |
| `LLM_MIN_REQUEST_INTERVAL` | `2` | Minimum seconds between request starts, shared by all agents |
| `LLM_MAX_RETRIES` | `2` | Additional attempts per decision, configurable from 0 to 10 |
| `LLM_TRACE_PATH` | empty | Optional JSONL file for one credential-free trace line per decision |

Groq supports strict structured outputs on its GPT-OSS models. The client calls the OpenAI-compatible `/chat/completions` endpoint with tool use disabled and validates the returned JSON locally. Account access and rate limits vary. Authentication and unavailable-model errors pause the experiment on the same agent. [Groq model card](https://console.groq.com/docs/model/openai/gpt-oss-120b) · [API reference](https://console.groq.com/docs/api-reference) · [Account rate limits](https://console.groq.com/docs/rate-limits)

### NVIDIA NIM

Set `LLM_PROVIDER=nvidia` and fill `NVIDIA_API_KEY` from [build.nvidia.com](https://build.nvidia.com). `LLM_MODEL` accepts any NIM catalog id; `meta/llama-3.3-70b-instruct` is the default, and `meta/llama-3.1-8b-instruct` is a small alternative. The client posts to `https://integrate.api.nvidia.com/v1/chat/completions` with only `model`, `messages`, `temperature` and `max_tokens`, so Groq-only controls stay off. NIM therefore runs in `json_object` mode with local schema validation and the single corrective retry; choosing `LLM_RESPONSE_FORMAT=json_schema` or a reasoning effort fails at configuration rather than sending an unsupported parameter. NIM may not return rate-limit headers, so a 429 falls back to the configured backoff. Missing keys, rejected credentials and unknown models pause the experiment with NVIDIA NIM named in the message.

## Participants

Set `ACTIVE_AGENTS=stan`, `ACTIVE_AGENTS=jay,mark` or `ACTIVE_AGENTS=jay,mark,stan` in either controller mode. Any nonempty subset works. Turns follow the listed order. Only participants spawn, receive decisions and count toward escape. Keys **1/2/3** always address Jay/Mark/Stan. **Tab** cycles participants.

While paused with no movement or request pending, open **Agents**, toggle names, then click **Restart selected · clear all memories**. This starts cycle 1 in roster order with fresh memories and counters. **R** during play resets the world cycle with the same participants and their discoveries intact.

## Hangman Terminal

Coordinates are zero-based Tiled tiles. North decreases y.

| Fixture | Tile | Where to inspect |
| --- | --- | --- |
| Garden painting | (9, 8) | Stand at (9, 9) in the starting office. The frame holds a view of the Garden of Eden. |
| Metal Wings | (22, 5) | Stand at (22, 6) at the corridor bend. The posted sheet contains an unsigned clue. |
| Redacted record | (16, 10) | Approach the office printer from (15, 10) or (16, 11). Only a date is legible. |
| Hangman Terminal | (32, 3) | Stand at (32, 4) in the lobby, between the locked doors. |

The terminal starts at `__-_-_____-__-____`. Its keyboard has **A, D, G, I, N, V**. Slots **0–13** count only letters, from left to right. The five groups use slots **0–1**, **2**, **3–7**, **8–9**, and **10–13**. Hyphens stay fixed and letters can be reused.

A correct letter locks into its slot for the cycle. Each distinct incorrect slot-letter pair lights a fault lamp. An exact repeat, an invalid input or an occupied slot costs zero faults. The sixth fault records the failed cycle and restores spawns, locks, clues and a blank terminal. Routes, pending decisions and current activity clear. Each employee retains their own discoveries, readings and remembered speech.

The fourteenth correct placement releases both locks. The doors are still closed. Approach either door, interact to open it, then step through it onto its marked exit tile. The left door at **(30, 3)** leads to **(30, 2)** and the right door at **(35, 3)** leads to **(35, 2)**. Each employee leaves independently and vacates the tile. The remaining employees keep taking turns. The last participating employee’s escape starts the fade to black and opens the completion screen with totals and each employee's exit.

## Try a shift

With the default roster the viewer opens paused with Jay selected. Press **V** to see her sight radius, then **N** to run her first decision. Press **N** again for Mark's decision. Open **Perception** to compare what each can see. Walk Jay up to the garden painting and press **E**. Switch to Mark's **Knowledge** tab to compare his readings with Jay's.

Press **T** anywhere to open the remote Overseer keyboard. Select a numbered slot with the arrows or a click, then type or click a letter to submit it. The keyboard advances after a correct placement. For a reset test, submit **V** once to each of slots **0–5**. The new cycle starts immediately. Remote attempts are credited to the Overseer and spend zero agent decisions. Use the **Puzzle** tab to review attempts across the reset.

<details>
<summary>Overseer solution and ending walkthrough</summary>

From a blank display at slot 0, type **INAGADDADAVIDA**. Close the keyboard with **T**. Select Jay with **1**, walk her to (30, 4), press **F** to open the left door and walk north twice. Select Mark with **2** and repeat at (35, 4) for the right door. Select Stan with **3** and walk him through either open doorway. After the fade, **I** reviews the office, **Enter** starts a fresh experiment and **Esc** quits.

</details>

| Input | Operation |
| --- | --- |
| 1–3 / Tab | Select Jay, Mark, or Stan / cycle agents |
| Click a name or map marker | Select that agent |
| I / Inspector button | Collapse or reopen the inspector |
| Click a tab / [ or ] | Select an inspector tab / cycle tabs |
| Wheel over the inspector / PgUp, PgDn | Scroll the current tab |
| Space | Run or pause. Pausing cancels pending provider work. Resume retries the same agent. |
| N | Finish one decision, including an in-flight move or request, then pause |
| W A S D / right-click a map tile | Walk one tile / request a destination for the selected agent |
| Q / E / F | Cycle nearby fixtures / inspect / interact. F at the terminal opens the Overseer keyboard. |
| T | Open or close the remote terminal. Left/right or click selects a slot. A, D, G, I, N, V or a letter button submits. Esc also closes it. |
| V / F3 | Toggle selected agent's visibility / collision outlines |
| Arrow keys / wheel over map or +, − / Home | Pan / zoom / fit the floor plan |
| U / R | Overseer lock-release shortcut for door testing / reset the current office cycle with memories retained |
| I / Enter or R / Esc on completion | Inspect the frozen office / restart from cycle 1 with fresh memories and counters / quit |
| H / Esc | Show controls / quit |

The inspector uses up to 40% of the window. **Identity**, **Perception**, **Knowledge**, **Memory**, and **Activity** follow the selection. **Perception** includes the structured observation. **Activity** shows the controller, execution state, destination and last action result. **Office** contains the conversation transcript with actual listeners, doors, documents and floor log. **Puzzle** shows the shared display, faults, placement authors, attempts, cycle records and escapes. **LLM** shows the selected agent's controller, provider, model, request state, last model action, recent errors and usage. The panel scrolls at 640 × 480. Opening an inspector tab never teaches an agent its contents.

## Simulation architecture

| Component | Responsibility |
| --- | --- |
| `world/map_loader.py` and `world/grid.py` | Load Tiled geometry and metadata, compute four-way shortest paths, and trace symmetric grid sightlines with corner occlusion |
| `simulation/engine.py` | Own positions, collision, door and puzzle state, validate and execute actions, deliver events, and reset cycles |
| `simulation/perception.py` | Project geometry and fixtures into one agent's structured observation and determine who can hear a speaker |
| `simulation/memory.py` | Keep each agent's facts, navigation knowledge, and dated memories behind a replaceable storage interface |
| `simulation/controller.py` | Define the identity, decision input, and action interfaces and implement the deterministic policy |
| `simulation/scheduler.py` | Run one controller at a time and advance its action on a fixed simulation clock |
| `simulation/puzzle.py` | Validate slot submissions and project the public terminal display |
| `llm/settings.py`, `llm/provider.py`, `llm/actions.py`, `llm/controller.py` | Load runtime settings, call the provider, validate proposals and assemble private prompts |
| `rendering/viewer.py` and `rendering/inspector.py` | Draw the cached floor and live markers, handle Overseer controls, and display private or office-wide records |
| `rendering/terminal.py` | Display the remote keyboard and submit attributed Overseer attempts |

### Identity and the controller boundary

Each key in `config/agents.json` identifies a spawn. An identity contains a name, gender, personality summary, tendencies, strengths, weaknesses and an adaptability statement. The Groq controller supplies that employee's identity with the common interaction rules. Marker colors belong to the renderer.

The deterministic policy looks for unread documents, investigates visible objects, reports a discovery when someone is nearby, and explores. Preferred travel distance and company help choose between comparable destinations. Jay starts out inclined to keep her distance. Recent exchanges with a familiar voice can soften that preference. Mark's preference for company and Stan's preference for longer moves leave each agent in charge of its own requests.

A controller implements `decide(context)` and returns an action or an awaitable action. The engine accepts controllers by agent ID. Each call receives a detached snapshot of that agent's identity, current observation, knowledge, persistent memories and recent results. The following controller waits when its turn comes.

```python
from liminal_loop.simulation.controller import Action, DecisionContext
from liminal_loop.simulation.engine import Engine

class QuietController:
    def decide(self, context: DecisionContext) -> Action:
        return {"action": "wait"}

world = Engine(controllers={"jay": QuietController()})
agent, result = world.scheduler.step_decision()
```

### Sight, hearing, and memory

Sight covers a circle around the agent. Walls, voids, tiles marked `blocks_sight`, and closed or locked doors stop rays. The near face of an obstruction is visible. Low desks block walking and allow sight over them. The **V** overlay highlights exactly the coordinates in the observation's `tiles` field. Controllers receive navigational coordinates, visible peers, and interactive fixtures within sight. A document's text and clue become available on a successful adjacent inspection or interaction.

Room names come from the agent's own position. Sighted thresholds and doors stay in `known_exits` with their coordinates. Room names beyond those thresholds become known on entry. Speech reaches listeners inside their circular hearing range along an unobstructed line. Sound can cross rooms through an open doorway or passage. The default radii are seven tiles for sight and five for hearing. Edit `vision_radius` or `hearing_radius` in `config/simulation.json` or override either value in an agent profile.

| Record | Contents | Lifetime |
| --- | --- | --- |
| Current observation | Position, room, visible peers and objects, visible and traversable tiles, available adjacent steps, known exits, recent private events | Fresh at decision time and after movement |
| Recent private events | Own actions, discoveries, witnessed door changes, and speech within earshot | Most recent 24 entries in this cycle |
| Discovered knowledge | Documents read, clues extracted, rooms visited, object and exit locations, and last observed walkability | Across resets, per agent |
| Persistent memories | First room visits, readings, own correct and failed slot-letter discoveries, correct slots explicitly inspected, latest eight heard messages with speaker and time | Across resets, per agent |
| Overseer records | Floor events, placement attempts and totals, completed or failed terminal cycles, conversation with listeners | Last 512 floor events, latest 128 attempts, cycle summaries and full transcript within this experiment |

A listener receives the speaker and message. Reading the underlying document is a separate action. Reset restores spawns, doors, and puzzle progress, clears active routes and recent events, and starts the decision order with the first participant. The in-process `MemoryStore` interface has `load(agent_id)` and `save(agent_id, memory)` methods. A caller can share an `InMemoryStore` between engine instances.

### Actions and scheduling

| Request | Resolution |
| --- | --- |
| `{"action": "explore", "region_id": "r18-13"}` | Walk to the nearest reachable frontier of a personally known exploration region and keep moving without another decision |
| `{"action": "move_to", "target": [7, 11]}` | Plan a shortest route through remembered walkable tiles, using current sightings to update terrain and avoid visible occupants. A known fixture tile resolves to an inspection instead |
| `{"action": "inspect", "object_id": "metal_wings"}` | Walk to the nearest reachable inspection position for a visible or personally remembered fixture and inspect it in one decision |
| `{"action": "interact", "object_id": "left"}` | Operate a reachable door or read a document |
| `{"action": "interact", "object_id": "hangman_terminal", "input": {"slot": 2, "letter": "G"}}` | Submit a slot and a letter from within reach. Feedback includes the outcome and public display. |
| `{"action": "speak", "message": "I found a letter."}` | Deliver the message to eligible listeners and record it in the Overseer's transcript |
| `{"action": "wait"}` | End the decision in place |

Every request returns a `Result` with `ok`, `message`, and a structured `observation` of its outcome. A completed movement result includes its target, final position, `arrived` flag, `status` (`arrived` or `interrupted`), the exploration `goal` and an `outcome`. Unknown, occupied, or unreachable destinations can return `ok=False`. The engine checks each step against actual collisions. A field of view grows while a route is in flight: new rooms, fixtures and sightings update perception and memory, but they do not end a targeted route. Only a genuine obstruction interrupts one, and the engine first reroutes up to twice on the same decision. A route that still cannot continue ends with `route_blocked` or `route_obstructed`.

For `inspect`, the engine searches the office geometry for a reachable position on or cardinally adjacent to the fixture. It records sightings along the way and continues through discoveries. If the next step becomes blocked, the engine can replan twice during the same decision. An unreachable approach ends the inspection with `inspection_unreachable`. At arrival the agent must still see the fixture within reach to receive its inspection result.

One accepted move can span several tiles. In timed play each clock pulse advances one tile or starts a new action. The next controller runs after the current action finishes and receives a fresh observation. Set `ticks_per_second` in the simulation configuration to adjust the pulse rate. `scheduler.step_decision()` completes one decision without a display or timer. `Engine.advance()` completes a round in sequence. Manual actions can interrupt an active route and leave the next scheduled agent in order.

The `Puzzle.on_action` hook still records inspections and interactions. The terminal returns `unlock` on completion and `reset` on the sixth fault. An agent at the display can see correct slots. Explicit inspection retains those visible letters. Each submitter privately remembers their own accepted and rejected pairs. Hearing another employee's claim retains the speaker and words.

### Requests, errors and usage

The scheduler pumps one async request between Pygame frames. Accepted multi-tile routes use one decision. Pausing, resetting, taking manual control or quitting cancels pending work and discards stale proposals. Temporary API failures, timeouts and malformed proposals have bounded retries with backoff. Groq's Retry-After deadline applies across all participants. A recognized structured-output failure (`json_validate_failed`, `output_parse_failed`) earns one corrective retry even when the retry budget is spent, and its original category stays in history. An exhausted daily quota is not retried: the entry names the window, limit and usage read from the error body, and the experiment pauses on the same employee with state intact. Minute and request windows keep their normal retry. Exhausting retries leaves the same employee next in line. Inspect **LLM**, then press **N** to retry once through the scheduler or **Space** to resume.

Requests include compact runs of personally observed floor tiles, the employee's readings and placement discoveries, up to eight heard messages, ten recent autobiographical entries, six environmental events and five action results. Only the engine can apply a proposal. An `interact` request for an out-of-reach fixture produces an ordinary failed in-world action.

Usage counts each request attempt, including retries. The input, output and total token counters use the fields Groq reports, including usage received with an unusable action. A request with missing usage adds zero reported tokens. Model reasoning and raw error bodies stay outside the simulation records.

## Edit the office in Tiled

Open `src/liminal_loop/assets/maps/office.tmj` directly in Tiled. Its external tileset references the original 32 × 32 PNG atlas. Save edits and restart the simulation.

- Paint walkable ground on **Floors**, opaque partitions on **Walls**, and props on **Furniture**. Blank ground lies outside the office.
- Use the hidden **Collision** layer for solid footprints. A tileset tile can also carry the Boolean property `blocks_sight`. The supplied tall files and bookshelves use it.
- Use grid-aligned rectangles on **Objects** for `spawn`, `document`, `painting`, `terminal`, `passage` and `exit` markers. Use a single-tile object for each `door`. Tiled anchors tile objects at the bottom left and rectangles at the top left. Spawns, doors and exit thresholds need distinct walkable cells.
- Match spawn names to `config/agents.json` and interactive fixture names to `config/objects.json`. A passage marker gives an opening a discoverable ID. Each exit marker carries a string property named `door` identifying the adjacent doorway the agent must cross. The terminal ID and controlled doors are in `config/simulation.json`.
- Edit the hidden **Rooms** object layer to name regions. Use grid-aligned rectangles and repeat a name to cover a bending corridor. Distinct room names must occupy separate tiles. Unlabelled floor displays as “Unassigned.”
- The loader supports finite orthogonal maps with square tiles, one external unspaced atlas, unflipped tiles, zero layer offsets, and JSON tile arrays.

The map, metadata, and atlas ship in the package. `tools/build_office.py` regenerates the starter assets with Pillow 10.1+ and overwrites those three files. Ordinary Tiled edits need only a save.

The tests run headlessly, including SDL dummy-display checks for the inspector and overlay. If the Tiled CLI is on PATH, an additional test opens and exports the office offscreen and verifies its layers, fixtures, and room regions.

## Verification and limitations

Run `python -m pytest -q` for the full suite. `python -m pytest -q tests/test_terminal.py tests/test_llm.py tests/test_viewer.py` exercises terminal validation, reset and memory isolation, both exits, the fade and restart, mocked Groq transport, retries, cancellation, prompt isolation, redaction and reported usage. Tests use an in-memory HTTP transport and need no credentials.

The deterministic policy is an exploration baseline. The remote keyboard and scripted tests provide repeatable solutions. Live agents choose their own actions and may fail to escape. Groq access, quotas and reported usage depend on the account. A cancelled request may already have reached the provider. Memories, diagnostics and the completion summary live in process for the duration of the experiment.

Movement already advances locally while a route is in flight. Earlier versions also stopped on repeat room crossings. A familiar boundary now allows travel to continue unless fresh discoveries or obstacles interrupt it. Personal inspection records retain the last inspected door or terminal state for comparison. Recent outcomes identify attempted fixtures and destinations. The prompt keeps the existing eight-message heard-speech window while Office retains the transcript.

**LLM** shows attempted, successful, failed and cancelled requests and the latest 24 attempts per participant. Success means a schema-valid model action. Reported totals include usage on invalid proposals. The average uses successful proposals with a reported total or both input and output counts. Cached input and reasoning output are subsets when supplied. Missing counts are unknown. Attempt latency covers the provider call and validation and excludes pacing. A rate-limit entry records safe numeric limit headers, retry delay and disposition. The existing global interval and Retry-After gate apply across participants. Account quotas vary. Historical TPM divides reported tokens by experiment wall time, including pauses, ending at the final escape.

The **Activity** tab lists five recent world results, including movement endpoints and discoveries, and identifies which decision ticks were included in the latest model attempt. Employees retain their last four outgoing statements alongside the eight messages they personally heard.

Open **Prompt** for the selected participant’s latest sanitized outbound messages, including retry instructions. Scroll with the wheel or PgDn. Section sizes are serialized character counts. The inspector retains one prompt per agent up to 131,072 content characters. Larger requests show their size.

Set `LLM_TRACE_PATH` (for example `.trace/decisions.jsonl`) to append one JSON line per decision: agent, sequence, action, navigation goal, movement outcome, discoveries, prompt characters, reported tokens, latency and error category. Tracing is off by default, `.trace/` is ignored by Git, and credentials or raw provider bodies never enter the trace.

### Compare Groq decisions

For a small experiment use the following settings with your local API key.

```dotenv
CONTROLLER_MODE=llm
ACTIVE_AGENTS=jay
LLM_MODEL=openai/gpt-oss-120b
LLM_REASONING_EFFORT=low
LLM_RESPONSE_FORMAT=json_schema
LLM_MAX_OUTPUT_TOKENS=1024
LLM_MIN_REQUEST_INTERVAL=15
```

On the official Groq endpoint the app enables strict schemas and low effort by default for GPT-OSS 120B and 20B. For other model IDs or base URLs it defaults to JSON object mode and omits effort. Explicit incompatible selections fail during configuration. Strict mode uses a required proposal object containing one of five action verbs. The interact verb requires an input field containing either null for an ordinary interaction or a slot and letter for a terminal placement. Local validation enforces coordinate length, text limits and slot bounds, and the engine checks reachability and world state. The mode stays fixed through retries. [Groq structured outputs](https://console.groq.com/docs/structured-outputs) · [Groq reasoning controls](https://console.groq.com/docs/reasoning)

With the environment activated, run these commands separately when ready to spend tokens. Each starts fresh with the same Jay-only opening decision context. Keep model, temperature, interval, budget and retry count identical.

```bash
LLM_REASONING_EFFORT=default LLM_RESPONSE_FORMAT=json_object python tools/compare_decisions.py --live --decisions 1
LLM_REASONING_EFFORT=low LLM_RESPONSE_FORMAT=json_object python tools/compare_decisions.py --live --decisions 1
LLM_REASONING_EFFORT=low LLM_RESPONSE_FORMAT=json_schema python tools/compare_decisions.py --live --decisions 1
```

Repeat each arm to sample variation. Increase the same decision limit for each arm to compare first clue, first terminal attempt, current pattern, resets and escape. Later contexts diverge as agents make different decisions. The denominator counts engine results with ok=true. Wall latency includes pacing and retries. Local invalid responses include incomplete and malformed completions. Compare usage report coverage with attempted requests and reconcile missing error usage against a Groq export. Reported totals can undercount cost. Low effort may change puzzle progress and total experiment cost.

The LLM inspector shows the shared wait deadline, finish status and recent provider failures with safe identifiers and retry disposition. A validation error may include a bounded observation derived from the failed generation. Raw failed text stays private. In the earlier export 14 of 15 JSON errors reached 1,024 output tokens. The export cannot establish why each generation failed. Pacing addresses the separate 429 responses.

Navigation uses runs of personally observed tiles and the engine already plans routes. The export has no per-task reasoning breakdown that would attribute token use to decoding coordinates. Each private prompt includes up to six reachable exploration regions, each with an access frontier, compass direction, path distance, unexplored potential and previous failed attempts, plus a reachable approach for each known fixture that has one. Regions are grouped from the agent's own frontiers and never name a room it has not entered. Movement failures distinguish unobserved destinations, remembered obstructions or visible occupants, and disconnected known floor. The engine recomputes routes on each request.
