import os
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("STATE_FILE", str(Path(tempfile.mkdtemp()) / "state.json"))
os.environ.setdefault("MOCK_MODE", "1")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import main


def light(entity_id, name, area, state="off", brightness=None, members=None,
          modes=("color_temp",), kelvin=None, rgb=None, min_k=2000, max_k=6500):
    return main._light(entity_id, name, area, state, brightness, members,
                       modes, kelvin, rgb, min_k, max_k)


AREAS = [{"id": "living", "name": "Living"}, {"id": "empty", "name": "Empty"}]


class DerivationTest(unittest.TestCase):
    def test_group_standalone_and_empty_area(self):
        lights = [
            light("light.ambience", "Ambience", "living", "on", 102,
                  ["light.play_1", "light.play_2"], ("color_temp", "hs"), None, [255, 128, 0]),
            light("light.play_1", "Play 1", "living", "on", 102, [], ("color_temp", "hs")),
            light("light.play_2", "Play 2", "living", "on", 102, [], ("color_temp", "hs")),
            light("light.desk", "Desk", "living"),
        ]
        rooms = main.derive_rooms(AREAS, lights)
        self.assertEqual([r["name"] for r in rooms], ["Living"])  # empty area hidden
        fixtures = {f["name"]: f for f in rooms[0]["fixtures"]}
        self.assertEqual(sorted(fixtures), ["Ambience", "Desk"])  # bulbs not fixtures
        self.assertEqual(len(fixtures["Ambience"]["members"]), 2)
        self.assertTrue(fixtures["Ambience"]["color_supported"])
        self.assertEqual(rooms[0]["on_count"], 1)
        self.assertEqual(rooms[0]["total"], 2)
        self.assertEqual(rooms[0]["brightness_pct"], 40)

    def test_overlapping_groups_dedupe_leaves(self):
        lights = [
            light("light.ambience", "Ambience", "living", "on", 102,
                  ["light.play_1", "light.play_2"]),
            light("light.sofa", "Sofa", "living", "on", 102,
                  ["light.play_1", "light.play_2", "light.floor"]),
            light("light.play_1", "Play 1", "living", "on", 102),
            light("light.play_2", "Play 2", "living", "on", 102),
            light("light.floor", "Floor", "living", "on", 102),
        ]
        room = main.derive_rooms(AREAS, lights)[0]
        self.assertEqual(sorted(room["leaves"]),
                         ["light.floor", "light.play_1", "light.play_2"])

    def test_unavailable_fixture_and_partial_group(self):
        lights = [
            light("light.table", "Table", "living", "unavailable", None,
                  ["light.table_1", "light.table_2"]),
            light("light.table_1", "Table 1", "living", "unavailable"),
            light("light.table_2", "Table 2", "living", "unavailable"),
            light("light.mixed", "Mixed", "living", "on", 128,
                  ["light.mixed_1", "light.mixed_2"]),
            light("light.mixed_1", "Mixed 1", "living", "on", 128),
            light("light.mixed_2", "Mixed 2", "living", "unavailable"),
        ]
        room = main.derive_rooms(AREAS, lights)[0]
        self.assertEqual(room["unavailable"], ["Table"])
        self.assertEqual(room["total"], 1)  # only reachable fixtures count
        mixed = next(f for f in room["fixtures"] if f["name"] == "Mixed")
        self.assertEqual(mixed["unavailable_members"], 1)

    def test_group_with_missing_members_is_own_leaf(self):
        lights = [light("light.kitchen", "Under Cabinet", "living", "on", 102,
                        ["light.kitchen_hidden"])]
        room = main.derive_rooms(AREAS, lights)[0]
        self.assertEqual(room["leaves"], ["light.kitchen"])
        self.assertEqual(room["fixtures"][0]["members"], [])


class PlanTest(unittest.TestCase):
    def test_proportional_scaling_preserves_differences(self):
        leaves = [
            light("light.a", "A", "living", "on", 51),    # 20 %
            light("light.b", "B", "living", "on", 153),   # 60 %
            light("light.c", "C", "living", "off"),
        ]
        plan = main.proportional_plan(leaves, 80)  # avg 40 -> 80, factor 2
        by_id = {step["entity_id"]: step["data"]["brightness_pct"] for step in plan}
        self.assertEqual(by_id, {"light.a": 40, "light.b": 100})  # clamped, C stays off

    def test_proportional_from_all_off_and_to_zero(self):
        leaves = [light("light.a", "A", "living"), light("light.b", "B", "living", "unavailable")]
        plan = main.proportional_plan(leaves, 50)
        self.assertEqual([s["entity_id"] for s in plan], ["light.a"])
        on = [light("light.a", "A", "living", "on", 128)]
        self.assertEqual(main.proportional_plan(on, 0)[0]["service"], "turn_off")

    def test_preset_clamps_kelvin_pulls_colour_to_white_skips_unavailable(self):
        leaves = [
            light("light.play", "Play", "living", "on", 102, [],
                  ("color_temp", "hs"), None, [255, 128, 0], 2200, 6500),
            light("light.plain", "Plain", "living", "off", None, [], ("brightness",)),
            light("light.gone", "Gone", "living", "unavailable"),
        ]
        preset = {"id": "preset_1", "name": "Entspannen", "kelvin": 2000, "brightness_pct": 40}
        plan, skipped = main.preset_plan(leaves, preset)
        self.assertEqual(skipped, ["Gone"])
        play = next(s for s in plan if s["entity_id"] == "light.play")
        self.assertEqual(play["data"]["color_temp_kelvin"], 2200)  # clamped to lamp min
        plain = next(s for s in plan if s["entity_id"] == "light.plain")
        self.assertNotIn("color_temp_kelvin", plain["data"])  # brightness only

    def test_active_preset_detection(self):
        lights = [
            light("light.a", "A", "living", "on", 102, [], ("color_temp",), 2250),
            light("light.b", "B", "living", "on", 102, [], ("color_temp",), 2200),
        ]
        room = main.derive_rooms(AREAS, lights)[0]
        self.assertEqual(room["active_preset"], "preset_1")
        lights[0]["brightness"] = 255
        room = main.derive_rooms(AREAS, lights)[0]
        self.assertIsNone(room["active_preset"])


class StateTest(unittest.TestCase):
    def test_preset_validation(self):
        preset = main._valid_preset(
            {"name": "  Abend  ", "kelvin": 99999, "brightness_pct": 0},
            main.DEFAULT_PRESETS[0])
        self.assertEqual(preset["name"], "Abend")
        self.assertEqual(preset["kelvin"], 6500)
        self.assertEqual(preset["brightness_pct"], 1)
        self.assertEqual(preset["id"], "preset_1")

    def test_mock_rooms_match_mockup(self):
        rooms = main.derive_rooms(main.MOCK_AREAS, main.MOCK_LIGHTS)
        self.assertEqual([r["name"] for r in rooms],
                         ["Wohnzimmer", "Küche", "Ankleide", "Büro", "Gast", "Eingang/Flur"])
        living = rooms[0]
        self.assertEqual(living["unavailable"], ["Esstisch"])
        self.assertEqual(living["brightness_pct"], 40)


class BatchTest(unittest.TestCase):
    def test_preset_batches_to_few_calls(self):
        leaves = [light(f"light.{i}", f"L{i}", "living", "on", 102)
                  for i in range(8)]
        plan, _ = main.preset_plan(leaves, main.DEFAULT_PRESETS[1])
        batched = main.batch_plan(plan)
        self.assertEqual(len(batched), 1)  # 8 lamps, identical data, 1 call
        self.assertEqual(len(batched[0]["entity_id"]), 8)

    def test_distinct_brightness_stays_separate(self):
        plan = [{"entity_id": "light.a", "service": "turn_on",
                 "data": {"brightness_pct": 40}},
                {"entity_id": "light.b", "service": "turn_on",
                 "data": {"brightness_pct": 80}},
                {"entity_id": "light.c", "service": "turn_off", "data": {}}]
        self.assertEqual(len(main.batch_plan(plan)), 3)


if __name__ == "__main__":
    unittest.main()
