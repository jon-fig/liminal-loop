# Liminal Loop · Registry Annex

Jay, Mark, and Stan wake up in an empty records office. A letter, a carbon copy, and a shift notice offer different accounts of the same procedure. As Overseer, you can follow all three employees or inspect what any one of them has actually learned.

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

Headless mode completes the specified number of **individual decisions** and prints Overseer JSON with the decision count, cycle, final positions, recent floor events, and conversation. The core and its tests can also run directly from source with the standard library.

```sh
PYTHONPATH=src python -m liminal_loop.main --headless 100
PYTHONPATH=src python -m unittest discover -s tests -v
```

## Try a shift

The viewer opens paused with Jay selected. Press **V** to see her sight radius, then **N** to run her first decision. Press **N** again for Mark's decision. Open the **Perception** tab to compare what each can see. To try an inspection yourself, walk beside the paper on the northwest desk and press **E**. Switch to Mark's **Knowledge** tab to compare his documents with Jay's.

At the far end of the corridor, stand one tile south of a locked door. **U** releases the locks. The overlay still stops at the closed door. **F** opens that door and reveals the passage. **R** restores the office, and the **Memory** tab shows what the selected employee retained.

| Input | Operation |
| --- | --- |
| 1–3 / Tab | Select Jay, Mark, or Stan / cycle agents |
| Click a name or map marker | Select that agent |
| I / Inspector button | Collapse or reopen the inspector |
| Click a tab / [ or ] | Select an inspector tab / cycle tabs |
| Wheel over the inspector / PgUp, PgDn | Scroll the current tab |
| Space | Run or pause the simulation clock |
| N | Pause and finish one decision, including an in-flight move |
| W A S D / right-click a map tile | Walk one tile / request a destination for the selected agent |
| Q / E / F | Cycle nearby fixtures / inspect / interact |
| V / F3 | Toggle selected agent's visibility / collision outlines |
| Arrow keys / wheel over map or +, − / Home | Pan / zoom / fit the floor plan |
| U / R | Release both locks / reset the office |
| H / Esc | Show controls / quit |

The inspector uses up to 40% of the window. **Identity**, **Perception**, **Knowledge**, **Memory**, and **Activity** follow the selection. **Perception** includes the structured observation sent to the controller. **Activity** shows its controller, execution state, destination, last request, and last completed result. **Office** contains the Overseer's conversation transcript with actual listeners, the door states, the documents on the floor, and the floor log. Selecting agents, drawing the overlay, and scrolling the inspector are read-only operations.

## Simulation architecture

| Component | Responsibility |
| --- | --- |
| `world/map_loader.py` and `world/grid.py` | Load Tiled geometry and metadata, compute four-way shortest paths, and trace symmetric grid sightlines with corner occlusion |
| `simulation/engine.py` | Own positions, collision, door and puzzle state, validate and execute actions, deliver events, and reset cycles |
| `simulation/perception.py` | Project geometry and fixtures into one agent's structured observation and determine who can hear a speaker |
| `simulation/memory.py` | Keep each agent's facts, navigation knowledge, and dated memories behind a replaceable storage interface |
| `simulation/controller.py` | Define the identity, decision input, and action interfaces and implement the deterministic policy |
| `simulation/scheduler.py` | Run one controller at a time and advance its action on a fixed simulation clock |
| `rendering/viewer.py` and `rendering/inspector.py` | Draw the cached floor and live markers, handle Overseer controls, and display private or office-wide records |

### Identity and the controller boundary

Each key in `config/agents.json` identifies a spawn. An identity contains a name, gender, personality summary, tendencies, strengths, weaknesses, and an adaptability statement. These structured fields can supply a future controller's system prompt. Marker colors belong to the renderer.

The deterministic policy looks for unread documents, investigates visible objects, reports a discovery when someone is nearby, and explores. Preferred travel distance and company help choose between comparable destinations. Jay starts out inclined to keep her distance. Recent exchanges with a familiar voice can soften that preference. Mark's preference for company and Stan's preference for longer moves leave each agent in charge of its own requests.

A controller implements `decide(context) -> Action`. The engine accepts controllers by agent ID. Each call receives detached data containing that agent's identity, current observation, knowledge, persistent memories, and last result. The following controller waits when its turn comes.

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
| Persistent memories | Cycle- and decision-stamped first room visits and document readings | Across resets, per agent |
| Overseer records | Floor events and conversation with delivery information | Last 512 floor events and every message across cycles |

A listener receives the speaker and message. Reading the underlying document is a separate action. Reset restores spawns, doors, and puzzle progress, clears active routes and recent events, and starts the decision order with Jay. The in-process `MemoryStore` interface has `load(agent_id)` and `save(agent_id, memory)` methods. A caller can share an `InMemoryStore` between engine instances.

### Actions and scheduling

| Request | Resolution |
| --- | --- |
| `{"action": "move_to", "target": [7, 11]}` | Plan a shortest route through remembered walkable tiles, using current sightings to update terrain and avoid visible occupants |
| `{"action": "inspect", "object_id": "letter"}` | Read a visible fixture on the same tile or one cardinal step away |
| `{"action": "interact", "object_id": "left"}` | Operate a reachable door or read a document |
| `{"action": "speak", "message": "I found a letter."}` | Deliver the message to eligible listeners and record it in the Overseer's transcript |
| `{"action": "wait"}` | End the decision in place |

Every request returns a `Result` with `ok`, `message`, and a structured `observation` of its outcome. A completed movement result includes its target, final position, `arrived` flag, and `status` (`arrived` or `interrupted`). Unknown, occupied, or unreachable destinations can return `ok=False`. The engine checks each step against actual collisions. A newly discovered fixture, an agent coming into sight, a room change, or an obstruction can interrupt a route and give the agent a chance to reconsider on its next turn.

One accepted move can span several tiles. In timed play each clock pulse advances one tile or starts a new action. The next controller runs after the current action finishes and receives a fresh observation. Set `ticks_per_second` in the simulation configuration to adjust the pulse rate. `scheduler.step_decision()` completes one decision without a display or timer. `Engine.advance()` completes a round in sequence. Manual actions can interrupt an active route and leave the next scheduled agent in order.

The existing `Puzzle.on_action` hook records successful inspections and interactions and can return `unlock` or `reset`. The supplied office uses the Overseer's lock release.

## Edit the office in Tiled

Open `src/liminal_loop/assets/maps/office.tmj` directly in Tiled. Its external tileset references the original 32 × 32 PNG atlas. Save edits and restart the simulation.

- Paint walkable ground on **Floors**, opaque partitions on **Walls**, and props on **Furniture**. Blank ground lies outside the office.
- Use the hidden **Collision** layer for solid footprints. A tileset tile can also carry the Boolean property `blocks_sight`. The supplied tall files and bookshelves use it.
- Use grid-aligned rectangles on **Objects** for `spawn`, `document`, and `passage` markers. Use a single-tile object for each `door`. Tiled anchors tile objects at the bottom left and rectangles at the top left. Spawns and doors need distinct walkable cells.
- Match spawn names to `config/agents.json`. Match door and document names to `config/objects.json`. A passage marker gives an opening a discoverable ID. Use a name suitable for an agent to see.
- Edit the hidden **Rooms** object layer to name regions. Use grid-aligned rectangles and repeat a name to cover a bending corridor. Distinct room names must occupy separate tiles. Unlabelled floor displays as “Unassigned.”
- The loader supports finite orthogonal maps with square tiles, one external unspaced atlas, unflipped tiles, zero layer offsets, and JSON tile arrays.

The map, metadata, and atlas ship in the package. `tools/build_office.py` regenerates the starter assets with Pillow 10.1+ and overwrites those three files. Ordinary Tiled edits need only a save.

The tests run headlessly, including SDL dummy-display checks for the inspector and overlay. If the Tiled CLI is on PATH, an additional test opens and exports the office offscreen and verifies its layers, fixtures, and room regions.
