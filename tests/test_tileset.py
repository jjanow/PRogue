from pathlib import Path
import unittest
from unittest.mock import mock_open, patch

from classes.tileset import TileImage, load_tileset


class TilesetTests(unittest.TestCase):
    def test_load_standalone_and_atlas_tiles(self) -> None:
        manifest = Path("mod") / "tileset.json"
        data = '{"version": 1, "sizes": {"40": {"player": "hero.png", "item": {"image": "items.png", "cell": [2, 1]}}}}'
        with patch("pathlib.Path.open", mock_open(read_data=data)):
            self.assertEqual(load_tileset(manifest), {40: {
                "player": TileImage(manifest.parent / "hero.png"),
                "item": TileImage(manifest.parent / "items.png", (2, 1)),
            }})

    def test_invalid_manifests_explain_the_error(self) -> None:
        cases = (
            ('{"version": true, "sizes": {}}', "version 1"),
            ('{"version": 1, "sizes": {"0": {}}}', "invalid tile size"),
            ('{"version": 1, "sizes": {"40": {"player": " "}}}', "relative image path"),
            ('{"version": 1, "sizes": {"40": {"player": {"image": "tiles.png", "cell": [-1, 0]}}}}', "atlas cell"),
        )
        for data, error in cases:
            with self.subTest(data=data), patch("pathlib.Path.open", mock_open(read_data=data)):
                with self.assertRaisesRegex(ValueError, error):
                    load_tileset(Path("mod.json"))
