# Playing the simulation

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

The fourteenth correct placement releases both locks. The doors are still closed. Approach either door, interact to open it, then step through it onto its marked exit tile. The left door at **(30, 3)** leads to **(30, 2)** and the right door at **(35, 3)** leads to **(35, 2)**. Each employee leaves independently and vacates the tile. The remaining employees keep taking turns. The last participating employee's escape starts the fade to black and opens the completion screen with totals and each employee's exit.

## Try a shift

With the default roster the viewer opens paused with Jay selected. Press **V** to see her sight radius, then **N** to run her first decision. Press **N** again for Mark's decision. Open **Perception** to compare what each can see. Walk Jay up to the garden painting and press **E**. Switch to Mark's **Knowledge** tab to compare his readings with Jay's.

Press **W/A/S/D** to walk the distinct Overseer marker around the office while the simulation continues. Hold **Shift** with **W/A/S/D** to nudge the selected employee one tile, or right-click any open floor tile or fixture to route that employee there. Manual routes use the office's authoritative floor plan so the Overseer can stage a test before an employee has explored that area; controller decisions still use only each employee's personal map. Right-clicking a door walks the selected employee to it and inspects its state; press **F** to open it once released. Press **C** and type to speak to agents within hearing range. Press **Space** to pause or resume. Press **T** anywhere to open the remote Overseer keyboard. Select a numbered slot with the arrows or a click, then type or click a letter to submit it. The keyboard advances after a correct placement. For a reset test, submit **V** once to each of slots **0–5**. The new cycle starts immediately. Remote attempts are credited to the Overseer and spend zero agent decisions. Use the **Puzzle** tab to review attempts across the reset. **F5** saves and **F9** restores `snapshots/dev-checkpoint.json`; these actions require a decision boundary with no movement or pending provider request.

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
