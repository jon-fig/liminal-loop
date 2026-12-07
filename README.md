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
| `LLM_PROVIDER` | `groq` | Select `groq`, `nvidia` or `gemini` |
| `GROQ_API_KEY` | empty | Required when `LLM_PROVIDER=groq` |
| `NVIDIA_API_KEY` | empty | Required when `LLM_PROVIDER=nvidia` |
| `GEMINI_API_KEY` | empty | Required when `LLM_PROVIDER=gemini` |
| `LLM_MODEL` | provider default | Exact model ID: `openai/gpt-oss-120b` on Groq, `meta/llama-3.3-70b-instruct` on NVIDIA NIM, `gemini-3.8-flash` on Gemini |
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

### Gemini

Set `LLM_PROVIDER=gemini` and fill `GEMINI_API_KEY` from [Google AI Studio](https://aistudio.google.com/apikey). The default model is `gemini-3.8-flash`; `LLM_MODEL` can select another Gemini API model that supports `generateContent`. In `.env`, set `LLM_MODEL=gemini-3.8-flash`, `LLM_BASE_URL=https://generativelanguage.googleapis.com/v1beta`, `LLM_RESPONSE_FORMAT=json_object` and `LLM_REASONING_EFFORT=default` because the checked-in example supplies Groq-specific values. The client sends the system rules as `systemInstruction`, conversation entries as Gemini `contents`, and authenticates with `x-goog-api-key`. It requests JSON MIME output and still validates each action locally. Groq-only schema and reasoning settings are not sent. Gemini usage metadata is mapped into the same input/output/total token counters used by the inspector.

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

Press **W/A/S/D** to walk the distinct Overseer marker around the office while the simulation continues. Hold **Shift** with **W/A/S/D** to nudge the selected employee one tile, or right-click any open floor tile or fixture to route that employee there. Manual routes use the office's authoritative floor plan so the Overseer can stage a test before an employee has explored that area; controller decisions still use only each employee's personal map. Right-clicking a door walks the selected employee to it and inspects its state; press **F** to open it once released. Press **C** and type to speak to agents within hearing range; the message uses the ordinary hearing, conversation, and activity systems. Press **Space** only when you want to pause or resume. Press **T** anywhere to open the remote Overseer keyboard. Select a numbered slot with the arrows or a click, then type or click a letter to submit it. The keyboard advances after a correct placement. For a reset test, submit **V** once to each of slots **0–5**. The new cycle starts immediately. Remote attempts are credited to the Overseer and spend zero agent decisions. Use the **Puzzle** tab to review attempts across the reset. **F5** saves and **F9** restores `snapshots/dev-checkpoint.json`; these actions require a decision boundary with no movement or pending provider request.

<details>
<summary>Overseer solution and ending walkthrough</summary>

From a blank display at slot 0, type **INAGADDADAVIDA**. Close the keyboard with **T**. Select Jay with **1**, right-click her destination at (30, 4), press **F** to open the left door, then right-click (30, 2). Select Mark with **2** and repeat at (35, 4) for the right door. Select Stan with **3** and right-click either open doorway. After the fade, **I** reviews the office, **Enter** starts a fresh experiment and **Esc** quits.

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
| W A S D / right-click a map tile | Move the Overseer / route the selected agent to open floor or a fixture |
| Shift + W A S D | Nudge the selected agent one tile |
| C | Type a message to agents in hearing range; Enter sends, Esc cancels |
| F5 / F9 | Save / load the development checkpoint at `snapshots/dev-checkpoint.json` |
| Q / E / F | Cycle nearby fixtures / inspect / interact. F at the terminal opens the Overseer keyboard. |
| T | Open or close the remote terminal. Left/right or click selects a slot. A, D, G, I, N, V or a letter button submits. Esc also closes it. |
| V / F3 | Toggle selected agent's visibility / collision outlines |
| Arrow keys / wheel over map or +, − / Home | Pan / zoom / fit the floor plan |
| U / R | Overseer lock-release shortcut for door testing / reset the current office cycle with memories retained |
| I / Enter or R / Esc on completion | Inspect the frozen office / restart from cycle 1 with fresh memories and counters / quit |
| H / Esc | Show controls / cancel speech entry or quit |

The inspector uses up to 40% of the window. **Identity**, **Perception**, **Knowledge**, **Memory**, and **Activity** follow the selection. **Perception** summarizes the room, visible people and fixtures. **Knowledge** shows discoveries and retained evidence. Tile counts and route outcomes remain in developer navigation diagnostics under **Activity**; they are not sent in provider prompts. **Office** contains the conversation transcript with actual listeners, doors, documents and floor log. **Puzzle** shows the shared display, faults, placement authors, attempts, cycle records and escapes. **LLM** shows the selected agent's controller, provider, model, request state, last model action, recent errors and usage. The panel scrolls at 640 × 480. Opening an inspector tab never teaches an agent its contents.

## Simulation architecture

Detailed implementation notes, information boundaries, and snapshot behavior are documented in [docs/architecture.md](docs/architecture.md).

| Component | Responsibility |
| --- | --- |
| `world/map_loader.py` and `world/grid.py` | Load Tiled geometry and metadata, compute four-way shortest paths, and trace symmetric grid sightlines with corner occlusion |
| `simulation/engine.py` | Own agent and Overseer positions, collision, doors and puzzle state; validate actions, deliver events, checkpoint state, and reset cycles |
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

The deterministic offline policy investigates known unread fixtures, then visits unvisited named regions. Once those choices are exhausted it stays in its current region. It does not contain the puzzle solution. Character identities and personalities remain available to LLM controllers.

A controller implements `decide(context)` and returns an action or an awaitable action. The engine accepts controllers by agent ID. Each call receives a detached snapshot of that agent's identity, current observation, knowledge, persistent memories and recent results. The following controller waits when its turn comes.

```python
from liminal_loop.simulation.controller import Action, DecisionContext
from liminal_loop.simulation.engine import Engine

class QuietController:
    def decide(self, context: DecisionContext) -> Action:
        return {"action": "move", "target": context.observation["room"]}

world = Engine(controllers={"jay": QuietController()})
agent, result = world.scheduler.step_decision()
```

### Sight, hearing, and memory

Sight covers a circle around each employee. Walls, voids, tiles marked `blocks_sight`, and closed or locked doors stop rays. The near face of an obstruction is visible. Low desks block walking and allow sight over them. The **V** overlay highlights exactly the coordinates in the observation's `tiles` field. The renderer and engine retain navigational coordinates; LLM prompts contain named regions, visible peers, compact fixture state and relevant activity. Tile maps, visit counters and route traces stay out of provider prompts. A document's text and clue become available on a successful adjacent inspection or interaction. A bounded world activity feed stores structured IDs, ticks, types, actors, targets, visibility and readable summaries. The Activity inspector shows recent events; agents receive only events involving them or witnessed in their surroundings. The player-controlled Overseer is visible, collides normally, and speaks only through the hearing system.

Room names come from the agent's own position. Sighted thresholds and doors stay in `known_exits` with their coordinates. Canonical room names are available as movement targets from the start; visited status is learned on entry. Speech reaches listeners inside their circular hearing range along an unobstructed line. Sound can cross rooms through an open doorway or passage. The default radii are seven tiles for sight and five for hearing. Edit `vision_radius` or `hearing_radius` in `config/simulation.json` or override either value in an agent profile.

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
| `{"action":"move","target":"corridor"}` | Travel to a canonical named region using engine-owned navigation |
| `{"action":"move","target":"jay"}` | Approach an active agent within hearing distance using engine-owned navigation and bounded target tracking |
| `{"action":"investigate","target":"eden_painting"}` | Approach a personally discovered fixture and inspect it |
| `{"action":"investigate","target":"hangman_terminal","input":{"slot":2,"letter":"G"}}` | Approach the known terminal and submit an existing puzzle input |
| `{"action":"speak","target":"mark","text":"Have you found anything?"}` | Address an active nearby character through the existing audible dialogue system |

These are the only provider action verbs. Strict Groq responses wrap the action in `proposal`; investigation uses a required nullable `input` on that wire format. Local validation rejects coordinates, extra arguments, unsupported actions, empty speech and messages over 400 characters. Engine validation checks personal discovery, current accessibility and listener eligibility. Legacy coordinate and interaction commands remain for Overseer controls and internal regression tests, outside the provider schema. An occupied Hangman approach reports `target_busy` with the occupant's ID. Its temporary reservation is released on completion, interruption, or reset; merely standing near a fixture does not reserve it.

Regions come directly from the Tiled Rooms layer: `starting_office`, `corridor`, `west_passage`, `east_passage`, and `exit_lobby`. The engine selects the reachable floor tile closest to the region's geometric center, breaking ties deterministically. Occupied or disconnected candidates are excluded. Already being in the requested region completes without movement. Routes use authoritative geometry and collision checks, with at most two obstacle replans per action. `move` with target `away` deterministically moves an employee out of its active fixture's approach area and releases its reservation when a safe route exists.

Perception updates on every step, including region entry. Visible people and fixtures are learned without reading clue contents. New discoveries and speech do not interrupt travel. The next controller decision receives visited and currently reachable regions, known fixtures, inspections, retained readings, recent events, failed outcomes and the last result; no frontier lists, walkable cells, route traces or coordinates are sent.

Investigation checks personal discovery before routing to an interaction position, then rechecks sight and range at arrival. Static readings already in memory complete without redundant travel. Terminal input keeps the original placement, fault, reset and unlock rules. Investigating a released exit door opens it and walks through its associated exit; locked doors only report their state. No clue is investigated automatically on region entry.

Speech rejects self-targeting, inactive recipients and recipients outside hearing range or line of sight with distinct failure reasons. Nearby bystanders can hear it under the existing rules. The Overseer can address nearby employees through the same hearing pipeline; speech grants no administrative knowledge. Outgoing and heard messages retain their bounded memory windows, and successful exchanges enter each participant's conversation memory. Agent instructions encourage coordination after clues, progress or repeated failures without quotas. Terminal perception includes its public pattern and remaining mistakes plus only that agent's rejected guesses; after repeated misses it suggests reviewing clues or consulting a teammate. Correct terminal letters are retained only after an employee can observe them. The hidden solution and another agent's private discoveries are not included.

### Development snapshots

F5 and F9 use a version 1 JSON snapshot at `snapshots/dev-checkpoint.json`. Snapshots preserve world/puzzle state, actor positions, agent memories and recent conversations, activity and cycle records, plus scheduler order and elapsed pacing. Save and load require no route and no provider request in flight. Loading validates the whole file before replacing state. A pending provider task is cancelled and loading is refused until the scheduler polls the cancellation; its old response is never dispatched. Provider credentials and live request objects are not serialized. To prepare a near-complete Hangman checkpoint quickly, enter the first thirteen known letters with the Overseer keyboard, press F5, then use F9 to restore before trying the final slot.

`Result` retains `ok`, `message`, and `observation`. High-level outcomes include `action`, named `target`, `status`, and compact arrival observations; failures include a reason. Movement reports `running` until `completed`, `failed`, or `cancelled`. The scheduler requests one decision per action and advances travel locally. Manual takeover and resets can cancel work. Memory persists through the existing in-process `MemoryStore`; active routes do not survive resets.

Future scenarios register room names through the map's Rooms layer and fixtures through Objects plus `config/objects.json`. Fixture inspection and scenario side effects remain engine-owned. Add scenario-specific input validation there rather than exposing navigation cells or creating a second controller interface.

### Requests, errors and usage

The scheduler pumps one async request between Pygame frames. Accepted multi-tile routes use one decision. Pausing, resetting, taking manual control or quitting cancels pending work and discards stale proposals. Temporary API failures, timeouts and malformed proposals have bounded retries with backoff. Groq's Retry-After deadline applies across all participants. A recognized structured-output failure (`json_validate_failed`, `output_parse_failed`) earns one corrective retry even when the retry budget is spent, and its original category stays in history. An exhausted daily quota is not retried: the entry names the window, limit and usage read from the error body, and the experiment pauses on the same employee with state intact. Minute and request windows keep their normal retry. Exhausting retries leaves the same employee next in line. Inspect **LLM**, then press **N** to retry once through the scheduler or **Space** to resume.

Requests include named regions and discovered fixture identifiers, the employee's readings and placement discoveries, up to eight heard messages, ten recent autobiographical entries, six environmental events and five action results. Only the engine can apply a proposal. Investigation automatically approaches a known fixture; an inaccessible target produces a failed in-world action.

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

Movement already advances locally while a route is in flight. Earlier versions also stopped on repeat room crossings. A familiar boundary allows travel to continue; discoveries do not interrupt it. Personal inspection records retain the last inspected door or terminal state for comparison. Recent outcomes identify attempted fixtures and destinations. The prompt keeps the existing eight-message heard-speech window while Office retains the transcript.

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

On the official Groq endpoint the app enables strict schemas and low effort by default for GPT-OSS 120B and 20B. For other model IDs or base URLs it defaults to JSON object mode and omits effort. Explicit incompatible selections fail during configuration. Strict mode uses a required proposal object containing one of three action verbs. Investigation requires a nullable input field on the strict wire format. Local validation enforces named targets, text limits and slot bounds, and the engine checks reachability and world state. The mode stays fixed through retries. [Groq structured outputs](https://console.groq.com/docs/structured-outputs) · [Groq reasoning controls](https://console.groq.com/docs/reasoning)

With the environment activated, run these commands separately when ready to spend tokens. Each starts fresh with the same Jay-only opening decision context. Keep model, temperature, interval, budget and retry count identical.

```bash
LLM_REASONING_EFFORT=default LLM_RESPONSE_FORMAT=json_object python tools/compare_decisions.py --live --decisions 1
LLM_REASONING_EFFORT=low LLM_RESPONSE_FORMAT=json_object python tools/compare_decisions.py --live --decisions 1
LLM_REASONING_EFFORT=low LLM_RESPONSE_FORMAT=json_schema python tools/compare_decisions.py --live --decisions 1
```

Repeat each arm to sample variation. Increase the same decision limit for each arm to compare first clue, first terminal attempt, current pattern, resets and escape. Later contexts diverge as agents make different decisions. The denominator counts engine results with ok=true. Wall latency includes pacing and retries. Local invalid responses include incomplete and malformed completions. Compare usage report coverage with attempted requests and reconcile missing error usage against a Groq export. Reported totals can undercount cost. Low effort may change puzzle progress and total experiment cost.

The LLM inspector shows the shared wait deadline, finish status and recent provider failures with safe identifiers and retry disposition. A validation error may include a bounded observation derived from the failed generation. Raw failed text stays private. In the earlier export 14 of 15 JSON errors reached 1,024 output tokens. The export cannot establish why each generation failed. Pacing addresses the separate 429 responses.

Navigation is deterministic and stays outside the model context. Prompts distinguish visited regions and inspected fixtures from available new choices; recent results report failed or redundant actions. Region movement does not expose hidden clue contents or hardcode a solution.
