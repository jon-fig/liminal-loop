# Map authoring

Open `src/liminal_loop/assets/maps/office.tmj` directly in Tiled. Its external tileset references the original 32 × 32 PNG atlas. Save edits and restart the simulation.

- Paint walkable ground on **Floors**, opaque partitions on **Walls**, and props on **Furniture**. Blank ground lies outside the office.
- Use the hidden **Collision** layer for solid footprints. A tileset tile can also carry the Boolean property `blocks_sight`. The supplied tall files and bookshelves use it.
- Use grid-aligned rectangles on **Objects** for `spawn`, `document`, `painting`, `terminal`, `passage` and `exit` markers. Use a single-tile object for each `door`. Tiled anchors tile objects at the bottom left and rectangles at the top left. Spawns, doors and exit thresholds need distinct walkable cells.
- Match spawn names to `config/agents.json` and interactive fixture names to `config/objects.json`. A passage marker gives an opening a discoverable ID. Each exit marker carries a string property named `door` identifying the adjacent doorway the agent must cross. The terminal ID and controlled doors are in `config/simulation.json`.
- Edit the hidden **Rooms** object layer to name regions. Use grid-aligned rectangles and repeat a name to cover a bending corridor. Distinct room names must occupy separate tiles. Unlabelled floor displays as “Unassigned.”
- The loader supports finite orthogonal maps with square tiles, one external unspaced atlas, unflipped tiles, zero layer offsets, and JSON tile arrays.

The map, metadata, and atlas ship in the package. `tools/build_office.py` regenerates the starter assets with Pillow 10.1+ and overwrites those three files. Ordinary Tiled edits need only a save.

The tests run headlessly, including SDL dummy-display checks for the inspector and overlay. If the Tiled CLI is on PATH, an additional test opens and exports the office offscreen and verifies its layers, fixtures, and room regions.
