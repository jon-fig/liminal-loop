"""Read the finite, unflipped, single-atlas orthogonal Tiled format used here."""
import json
from dataclasses import dataclass
from pathlib import Path

Point = tuple[int, int]

@dataclass(frozen=True)
class Fixture:
    id: str
    kind: str
    pos: Point
    door: str | None = None

@dataclass
class OfficeMap:
    width: int
    height: int
    size: int
    layers: dict[str, list[int]]
    fixtures: dict[str, Fixture]
    atlas: Path
    columns: int
    graphics: dict[str, int]
    rooms: dict[Point, str]
    sight_blockers: set[int]

    def tile(self, layer: str, pos: Point) -> int:
        x, y = pos
        if 0 <= x < self.width and 0 <= y < self.height:
            return self.layers[layer][y*self.width+x]
        return 0

    def floor(self, pos):
        return bool(self.tile("Floors", pos) and not self.tile("Collision", pos)
                    and not self.tile("Walls", pos))

    def opaque(self, pos):
        return (not self.tile("Floors", pos) or bool(self.tile("Walls", pos))
                or self.tile("Furniture", pos) in self.sight_blockers
                or self.tile("Collision", pos) in self.sight_blockers)

def _read_rooms(objects, size, width, height):
    rooms = {}
    for obj in objects:
        name = obj["name"]
        geometry = [obj[k] for k in ("x", "y", "width", "height")]
        if (not name or obj.get("rotation", 0) or any(v % size for v in geometry)
                or any(k in obj for k in ("polygon", "ellipse", "gid", "polyline"))):
            raise ValueError(f"Expected a grid-aligned room rectangle for {name!r}")
        x, y, w, h = (int(v // size) for v in geometry)
        if min(x, y) < 0 or min(w, h) < 1 or x+w > width or y+h > height:
            raise ValueError(f"Invalid room bounds for {name!r}")
        for j in range(y, y+h):
            for i in range(x, x+w):
                if rooms.setdefault((i, j), name) != name:
                    raise ValueError("Different room regions overlap")
    return rooms

def load_map(path: Path) -> OfficeMap:
    data = json.loads(path.read_text())
    w, h, size = data["width"], data["height"], data["tilewidth"]
    if (data["orientation"] != "orthogonal" or data["infinite"] or
        size != data["tileheight"] or min(w,h,size) <= 0):
        raise ValueError("Expected a finite orthogonal map with square tiles")
    ref, = data["tilesets"]
    ts_path = path.parent / ref["source"]
    ts = json.loads(ts_path.read_text())
    first = ref["firstgid"]
    if first != 1 or (ts["tilewidth"], ts["tileheight"]) != (size,size):
        raise ValueError("Unsupported atlas dimensions or firstgid")
    layers = {}
    fixtures = {}
    rooms = {}
    for layer in data["layers"]:
        if any(layer.get(k, 0) for k in ("x","y","offsetx","offsety")):
            raise ValueError("Layer offsets are unsupported")
        if layer["type"] == "tilelayer":
            cells = layer["data"]
            if (layer["width"],layer["height"]) != (w,h) or len(cells) != w*h or any(
                type(g) is not int or not 0 <= g <= ts["tilecount"] for g in cells
            ):
                raise ValueError(f"Invalid tile data in {layer['name']}")
            layers[layer["name"]] = cells
        elif layer["name"] == "Rooms":
            rooms = _read_rooms(layer["objects"], size, w, h)
        elif layer["name"] == "Objects":
            for obj in layer["objects"]:
                x, y = obj["x"], obj["y"] - (size if "gid" in obj else 0)
                key, kind = obj["name"], obj.get("class") or obj["type"]
                if (not key or key in fixtures or kind not in {"spawn","door","document","passage","painting","terminal","exit"}
                    or x % size or y % size or not (0 <= x < w*size and 0 <= y < h*size)):
                    raise ValueError(f"Invalid object {key!r}")
                door = next((p["value"] for p in obj.get("properties", []) if p["name"] == "door"), None)
                fixtures[key] = Fixture(key, kind, (int(x//size), int(y//size)), door)
    if not {"Floors","Walls","Furniture","Collision"} <= layers.keys():
        raise ValueError("Missing required tile layer")
    atlas = ts_path.parent / ts["image"]
    if not atlas.is_file():
        raise ValueError(f"Missing atlas image {atlas}")
    graphics = {}
    sight_blockers = set()
    for tile in ts.get("tiles", []):
        name = tile.get("class") or tile.get("type")
        if name:
            graphics[name] = first + tile["id"]
        if any(p["name"] == "blocks_sight" and p["value"] is True
               for p in tile.get("properties", [])):
            sight_blockers.add(first + tile["id"])
    if not {"door_locked", "door_closed", "door_open"} <= graphics.keys():
        raise ValueError("Tileset is missing a door state graphic")
    board = OfficeMap(w, h, size, layers, fixtures, atlas, ts["columns"], graphics,
                      rooms, sight_blockers)
    starts = [f.pos for f in fixtures.values() if f.kind in {"door","spawn","exit"}]
    if len(set(starts)) != len(starts) or not all(map(board.floor,starts)):
        raise ValueError("Doorways, exits and spawns require distinct walkable tiles")
    for f in fixtures.values():
        if f.kind == "exit":
            door = fixtures.get(f.door)
            if (door is None or door.kind != "door"
                    or sum(abs(a-b) for a, b in zip(f.pos, door.pos)) != 1):
                raise ValueError(f"Exit {f.id} needs an adjacent door")
    return board
