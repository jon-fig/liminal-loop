"""Reproducible character sprite processing pipeline for Horizontal Loop.

Extracts approved character poses from local source sheets in ``agents/sprites/``,
normalizes them to 64x64 RGBA PNGs with consistent per-character scale and foot
baseline, and writes a frame manifest to ``src/liminal_loop/assets/sprites/``.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Dict, List, Tuple

from PIL import Image, ImageDraw

CHARACTERS = ("overseer", "jay", "mark", "stan")
FRAME_NAMES = ("idle_0", "idle_1", "walk_0", "walk_1", "walk_2", "walk_3", "jump", "fall", "land")
CANVAS_SIZE = 64
ANCHOR_X = 32
FOOT_BASELINE_Y = 60
TARGET_IDLE_HEIGHT = 52
ALPHA_THRESHOLD = 16


def _clean_alpha(img: Image.Image, threshold: int = ALPHA_THRESHOLD) -> Image.Image:
    rgba = img.convert("RGBA")
    r, g, b, a = rgba.split()
    a = a.point(lambda v: v if v > threshold else 0)
    return Image.merge("RGBA", (r, g, b, a))


def _normalize_frame(cell: Image.Image, scale: float) -> Image.Image:
    cleaned = _clean_alpha(cell)
    bbox = cleaned.getbbox()
    canvas = Image.new("RGBA", (CANVAS_SIZE, CANVAS_SIZE), (0, 0, 0, 0))
    if bbox is None:
        return canvas
    cropped = cleaned.crop(bbox)
    new_w = max(1, int(round(cropped.width * scale)))
    new_h = max(1, int(round(cropped.height * scale)))
    resized = cropped.resize((new_w, new_h), Image.Resampling.NEAREST)
    paste_x = ANCHOR_X - (new_w // 2)
    paste_y = FOOT_BASELINE_Y - new_h
    canvas.paste(resized, (paste_x, paste_y), resized)
    return canvas


def process_all(
    source_dir: Path = Path("agents/sprites"),
    output_dir: Path = Path("src/liminal_loop/assets/sprites"),
    inspection_dir: Path = Path("agents/inspection"),
) -> Dict[str, object]:
    idle_sheet = Image.open(source_dir / "characters_idle.webp").convert("RGBA")
    idle_cell_w = idle_sheet.width // len(CHARACTERS)
    idle_cell_h = idle_sheet.height

    sheet_files = {
        "overseer": source_dir / "overseer.webp",
        "jay": source_dir / "jay.png",
        "mark": source_dir / "mark.webp",
        "stan": source_dir / "stan.webp",
    }

    output_dir.mkdir(parents=True, exist_ok=True)
    inspection_dir.mkdir(parents=True, exist_ok=True)

    manifest: Dict[str, object] = {
        "frame_size": [CANVAS_SIZE, CANVAS_SIZE],
        "anchor": [ANCHOR_X, FOOT_BASELINE_Y],
        "frame_order": list(FRAME_NAMES),
        "characters": {},
    }

    contact = Image.new("RGBA", (CANVAS_SIZE * len(FRAME_NAMES), CANVAS_SIZE * len(CHARACTERS)), (24, 28, 34, 255))
    idle_comp = Image.new("RGBA", (CANVAS_SIZE * len(CHARACTERS), CANVAS_SIZE), (24, 28, 34, 255))

    for char_idx, char_id in enumerate(CHARACTERS):
        idle_cell = idle_sheet.crop((char_idx * idle_cell_w, 0, (char_idx + 1) * idle_cell_w, idle_cell_h))
        idle_clean = _clean_alpha(idle_cell)
        idle_bbox = idle_clean.getbbox()
        idle_h = (idle_bbox[3] - idle_bbox[1]) if idle_bbox else idle_cell_h

        sheet = Image.open(sheet_files[char_id]).convert("RGBA")
        cell_w = sheet.width // 4
        cell_h = sheet.height // 2

        # One canonical neutral standing pose from the individual sheet defines
        # the uniform scale for that sheet.  Every action frame (walk/jump/fall/
        # land) uses this same scale, so intentional pose changes are preserved
        # without independently stretching each frame.
        canonical = _clean_alpha(sheet.crop((0, 0, cell_w, cell_h)))
        canonical_bbox = canonical.getbbox()
        canonical_h = (canonical_bbox[3] - canonical_bbox[1]) if canonical_bbox else cell_h
        sheet_scale = TARGET_IDLE_HEIGHT / max(1, canonical_h)

        # The idle sheet is a different-resolution render of the same approved
        # artwork.  Compensate for its source cell size so the idle pose uses
        # exactly the same effective scale as the individual-sheet frames.
        idle_scale = sheet_scale * (cell_h / max(1, idle_cell_h))

        # Both idle frames use the single approved idle pose from the original
        # idle sheet.  The previous sheet-based idle_1 had visibly different
        # proportions (and an arms-raised pose), causing Mark and the Overseer
        # to oscillate in size while idling.  A static approved idle pose is
        # preferred over that oscillation.
        raw_frames: Dict[str, Image.Image] = {
            "idle_0": idle_cell,
            "idle_1": idle_cell,
            "walk_0": sheet.crop((0 * cell_w, 0, 1 * cell_w, cell_h)),
            "walk_1": sheet.crop((1 * cell_w, 0, 2 * cell_w, cell_h)),
            "walk_2": sheet.crop((2 * cell_w, 0, 3 * cell_w, cell_h)),
            "walk_3": sheet.crop((3 * cell_w, 0, 4 * cell_w, cell_h)),
            "jump": sheet.crop((1 * cell_w, cell_h, 2 * cell_w, 2 * cell_h)),
            "fall": sheet.crop((2 * cell_w, cell_h, 3 * cell_w, 2 * cell_h)),
            "land": sheet.crop((3 * cell_w, cell_h, 4 * cell_w, 2 * cell_h)),
        }

        char_out = output_dir / char_id
        char_out.mkdir(parents=True, exist_ok=True)
        frame_paths: Dict[str, str] = {}
        walk_frames: List[Image.Image] = []

        for f_idx, fname in enumerate(FRAME_NAMES):
            f_scale = idle_scale if fname.startswith("idle_") else sheet_scale
            norm = _normalize_frame(raw_frames[fname], f_scale)
            out_path = char_out / f"{fname}.png"
            norm.save(out_path, format="PNG", optimize=True)
            frame_paths[fname] = f"{char_id}/{fname}.png"
            contact.paste(norm, (f_idx * CANVAS_SIZE, char_idx * CANVAS_SIZE), norm)
            if fname == "idle_0":
                idle_comp.paste(norm, (char_idx * CANVAS_SIZE, 0), norm)
            if fname.startswith("walk_"):
                walk_frames.append(norm)

        if walk_frames:
            walk_frames[0].save(
                inspection_dir / f"{char_id}_walk.gif",
                save_all=True,
                append_images=walk_frames[1:],
                duration=140,
                loop=0,
                disposal=2,
            )

        manifest["characters"][char_id] = {
            "frames": frame_paths,
            "idle_scale": round(idle_scale, 6),
            "sheet_scale": round(sheet_scale, 6),
        }

    contact.save(inspection_dir / "contact_sheet.png", format="PNG")
    idle_comp.save(inspection_dir / "idle_comparison.png", format="PNG")
    (output_dir / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description="Process Horizontal Loop character sprites")
    parser.add_argument("--source", type=Path, default=Path("agents/sprites"))
    parser.add_argument("--output", type=Path, default=Path("src/liminal_loop/assets/sprites"))
    parser.add_argument("--inspection", type=Path, default=Path("agents/inspection"))
    args = parser.parse_args()
    manifest = process_all(args.source, args.output, args.inspection)
    print(f"Processed {len(manifest['characters'])} characters ({len(FRAME_NAMES)} frames each).")


if __name__ == "__main__":
    main()
