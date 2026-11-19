import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from liminal_loop.simulation.engine import ROOT
from liminal_loop.world.map_loader import load_map


@unittest.skipUnless(shutil.which("tiled"), "Tiled CLI is required for the editor round trip")
class TiledTest(unittest.TestCase):
    def test_editor_round_trip(self):
        with tempfile.TemporaryDirectory() as directory:
            assets = Path(directory) / "assets"
            shutil.copytree(ROOT / "assets", assets)
            source = assets / "maps/office.tmj"
            saved = source.with_name("export.tmj")
            subprocess.run(
                ["tiled", "--export-map", "json", str(source), str(saved)],
                env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
                check=True,
                timeout=30,
            )
            original, exported = load_map(source), load_map(saved)
            self.assertEqual(original.layers, exported.layers)
            self.assertEqual(original.fixtures, exported.fixtures)
            self.assertEqual(original.rooms, exported.rooms)
            self.assertEqual(original.sight_blockers, exported.sight_blockers)
