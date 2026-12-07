# Architecture notes

## Components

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

## Authoritative simulation boundary

`Engine` owns all world facts: map geometry, agent and Overseer positions, fixture reservations, doors, puzzle state, perception, memory updates, and activity events. Controllers receive detached `DecisionContext` snapshots. The provider schema remains exactly three verbs: `move`, `investigate`, and `speak`. Movement targets are named rooms or people; `move` with `away` is the deterministic yield request. Navigation, collision checks, inspection approaches, and bounded replanning remain engine operations.

The player-controlled Overseer is visible to agents but remains a separate actor, not a participant or controller. WASD moves the Overseer one tile through normal floor and occupancy rules. Shift+WASD nudges the selected employee one tile, and right-clicking open floor or a fixture routes that employee through the authoritative office plan; those manual routes are an Overseer testing override and never feed the employee's controller. Speech uses the ordinary hearing radius and line of sight and is recorded in the conversation and activity history. Overseer movement and speech do not pause the scheduler or spend an agent decision; manual employee commands pause it like other direct agent actions. Space remains the explicit pause/resume control. The inspector remains an administrative view and does not update agent memory.

## Identity and the controller boundary

Each key in `config/agents.json` identifies a spawn. An identity contains a name, gender, personality summary, tendencies, strengths, weaknesses and an adaptability statement. The LLM controller supplies that employee's identity with the common interaction rules. Marker colors belong to the renderer.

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

## Sight, hearing, and memory

Sight covers a circle around each employee. Walls, voids, tiles marked `blocks_sight`, and closed or locked doors stop rays. The near face of an obstruction is visible. Low desks block walking and allow sight over them. The **V** overlay highlights exactly the coordinates in the observation's `tiles` field. The renderer and engine retain navigational coordinates; LLM prompts contain named regions, visible peers, compact fixture state and relevant activity. Tile maps, visit counters and route traces stay out of provider prompts. A document's text and clue become available on a successful adjacent inspection or interaction. A bounded world activity feed stores structured IDs, ticks, types, actors, targets, visibility and readable summaries. The Activity inspector shows recent events; agents receive only events involving them or witnessed in their surroundings.

Room names come from the agent's own position. Sighted thresholds and doors stay in `known_exits` with their coordinates. Canonical room names are available as movement targets from the start; visited status is learned on entry. Speech reaches listeners inside their circular hearing range along an unobstructed line. Sound can cross rooms through an open doorway or passage. The default radii are seven tiles for sight and five for hearing. Edit `vision_radius` or `hearing_radius` in `config/simulation.json` or override either value in an agent profile.

| Record | Contents | Lifetime |
| --- | --- | --- |
| Current observation | Position, room, visible peers and objects, visible and traversable tiles, available adjacent steps, known exits, recent private events | Fresh at decision time and after movement |
| Recent private events | Own actions, discoveries, witnessed door changes, and speech within earshot | Most recent 24 entries in this cycle |
| Discovered knowledge | Documents read, clues extracted, rooms visited, object and exit locations, and last observed walkability | Across resets, per agent |
| Persistent memories | First room visits, readings, own correct and failed slot-letter discoveries, correct slots explicitly inspected, latest eight heard messages with speaker and time | Across resets, per agent |
| Overseer records | Floor events, placement attempts and totals, completed or failed terminal cycles, conversation with listeners | Last 512 floor events, latest 128 attempts, cycle summaries and full transcript within this experiment |

`perception.observe` retains exact coordinates and traversability for pathfinding, collision, rendering, and diagnostics. `AgentMemory` keeps visited and observed tile sets internally to support exploration. `messages_for` projects the decision context to named rooms, discovered fixture IDs and state, nearby people and activities, clues, relevant events, recent outcomes, and conversation. It drops raw tile arrays, tile counters, navigation traces, and coordinates before provider serialization. The Perception and Knowledge tabs use readable semantic summaries; detailed tile counts and recent routes are available in Activity's developer navigation section.

An employee learns a correct terminal slot only when its own observation includes the visible terminal progress, when it personally submits the result, or when a teammate tells them. An Overseer placement is not delivered as a private fact. Observable terminal changes produce local events, and an agent that later sees the board learns its then-visible correct slots. A listener receives the speaker and message. Reading the underlying document is a separate action.

Reset restores spawns, doors, and puzzle progress, clears active routes and recent events, and starts the decision order with the first participant. `AgentMemory` survives a cycle reset according to the existing memory store policy; recent events, current puzzle state, and routes do not. The in-process `MemoryStore` interface has `load(agent_id)` and `save(agent_id, memory)` methods. A caller can share an `InMemoryStore` between engine instances.

## Actions and scheduling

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

`Result` retains `ok`, `message`, and `observation`. High-level outcomes include `action`, named `target`, `status`, and compact arrival observations; failures include a reason. Movement reports `running` until `completed`, `failed`, or `cancelled`. The scheduler requests one decision per action and advances travel locally. Manual takeover and resets can cancel work. A familiar room boundary does not stop a route, and discoveries do not interrupt travel. Recent outcomes identify attempted fixtures and destinations. Personal inspection records retain the last inspected door or terminal state for comparison. Navigation is deterministic and stays outside the model context. Prompts distinguish visited regions and inspected fixtures from available new choices; recent results report failed or redundant actions. Region movement does not expose hidden clue contents or hardcode a solution.

## Checkpoint format and boundary

`Engine.save_snapshot` emits a version 1 JSON object containing the current authoritative state, actor positions, retained agent memories and recent conversations, activity and cycle records, and scheduler order/index and elapsed pacing. Data is encoded with explicit type tags for sets, tuples, deques, and known dataclasses so it is inspectable and does not execute code on load. Credentials, providers, controllers, and HTTP request/task objects are excluded.

`Engine.load_snapshot` parses and validates the whole file, including the version, roster, positions, door and puzzle state, memories, and scheduler values, before mutating the engine. Saves require no active route or pending provider task. A load attempted with a pending request cancels it and refuses the restore until the scheduler has polled cancellation. This prevents a stale completion from crossing the restore boundary. The viewer's F5/F9 controls use `snapshots/dev-checkpoint.json`; tests use temporary files and local controllers only.

The intended checkpoint loop for puzzle iteration is: use the Overseer terminal to enter thirteen correct letters, save with F5, try the final decision or letter, and reload with F9 to return to the same nearly complete board without replaying the scenario.

Future scenarios register room names through the map's Rooms layer and fixtures through Objects plus `config/objects.json`. Fixture inspection and scenario side effects remain engine-owned. Add scenario-specific input validation there rather than exposing navigation cells or creating a second controller interface.

## Request lifecycle

Pausing, resetting, taking manual control or quitting cancels pending work and discards stale proposals. Temporary API failures, timeouts and malformed proposals have bounded retries with backoff. See [LLM providers and experiments](llm-providers.md) for provider-specific retry, quota, and usage behavior.
