# Architecture notes

## Authoritative simulation boundary

`Engine` owns all world facts: map geometry, agent and Overseer positions, fixture reservations, doors, puzzle state, perception, memory updates, and activity events. Controllers receive detached `DecisionContext` snapshots. The provider schema remains exactly three verbs: `move`, `investigate`, and `speak`. Movement targets are named rooms or people; `move` with `away` is the deterministic yield request. Navigation, collision checks, inspection approaches, and bounded replanning remain engine operations.

The player-controlled Overseer is a separate actor, not a participant or controller. WASD moves the Overseer one tile through normal floor and occupancy rules. Shift+WASD nudges the selected employee one tile, and right-clicking open floor or a fixture routes that employee through the authoritative office plan; those manual routes are an Overseer testing override and never feed the employee's controller. Speech uses the ordinary hearing radius and line of sight and is recorded in the conversation and activity history. Overseer movement and speech do not pause the scheduler or spend an agent decision; manual employee commands pause it like other direct agent actions. Space remains the explicit pause/resume control. The inspector remains an administrative view and does not update agent memory.

## Agent information and memory

`perception.observe` retains exact coordinates and traversability for pathfinding, collision, rendering, and diagnostics. `AgentMemory` keeps visited and observed tile sets internally to support exploration. `messages_for` projects the decision context to named rooms, discovered fixture IDs and state, nearby people and activities, clues, relevant events, recent outcomes, and conversation. It drops raw tile arrays, tile counters, navigation traces, and coordinates before provider serialization. The Perception and Knowledge tabs use readable semantic summaries; detailed tile counts and recent routes are available in Activity's developer navigation section.

An employee learns a correct terminal slot only when its own observation includes the visible terminal progress, when it personally submits the result, or when a teammate tells them. An Overseer placement is not delivered as a private fact. Observable terminal changes produce local events, and an agent that later sees the board learns its then-visible correct slots. `AgentMemory` survives a cycle reset according to the existing memory store policy; recent events, current puzzle state, and routes do not.

## Checkpoint format and boundary

`Engine.save_snapshot` emits a versioned JSON object containing the current authoritative state, retained agent memories, experiment history, and scheduler index/pacing. Data is encoded with explicit type tags for sets, tuples, deques, and known dataclasses so it is inspectable and does not execute code on load. Credentials, providers, controllers, and HTTP request/task objects are excluded.

`Engine.load_snapshot` parses and validates the version, roster, positions, door and puzzle state, memories, and scheduler values before mutating the engine. Saves require no active movement or pending provider task. A load attempted with a pending request cancels it and refuses the restore until the scheduler has polled cancellation. This prevents a stale completion from crossing the restore boundary. The viewer's F5/F9 controls use `snapshots/dev-checkpoint.json`; tests use temporary files and local controllers only.

The intended checkpoint loop for puzzle iteration is: use the Overseer terminal to enter thirteen correct letters, save with F5, try the final decision or letter, and reload with F9 to return to the same nearly complete board without replaying the scenario.
