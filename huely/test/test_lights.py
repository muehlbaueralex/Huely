import pytest


def test_group_standalone_and_empty_area(main, areas, light):
    lights = [
        light("light.ambience", "Ambience", "living", "on", 102,
              ["light.play_1", "light.play_2"], ("color_temp", "hs"), None, [255, 128, 0]),
        light("light.play_1", "Play 1", "living", "on", 102, [], ("color_temp", "hs")),
        light("light.play_2", "Play 2", "living", "on", 102, [], ("color_temp", "hs")),
        light("light.desk", "Desk", "living"),
    ]
    rooms = main.derive_rooms(areas, lights)
    assert [r["name"] for r in rooms] == ["Living"]  # empty area hidden
    fixtures = {f["name"]: f for f in rooms[0]["fixtures"]}
    assert sorted(fixtures) == ["Ambience", "Desk"]  # bulbs not fixtures
    assert len(fixtures["Ambience"]["members"]) == 2
    assert fixtures["Ambience"]["color_supported"]
    assert rooms[0]["on_count"] == 1
    assert rooms[0]["total"] == 2
    assert rooms[0]["brightness_pct"] == 40


def test_overlapping_groups_dedupe_leaves(main, areas, light):
    lights = [
        light("light.ambience", "Ambience", "living", "on", 102,
              ["light.play_1", "light.play_2"]),
        light("light.sofa", "Sofa", "living", "on", 102,
              ["light.play_1", "light.play_2", "light.floor"]),
        light("light.play_1", "Play 1", "living", "on", 102),
        light("light.play_2", "Play 2", "living", "on", 102),
        light("light.floor", "Floor", "living", "on", 102),
    ]
    room = main.derive_rooms(areas, lights)[0]
    assert sorted(room["leaves"]) == ["light.floor", "light.play_1", "light.play_2"]


def test_unavailable_fixture_and_partial_group(main, areas, light):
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
    room = main.derive_rooms(areas, lights)[0]
    assert room["unavailable"] == ["Table"]
    assert room["total"] == 1  # only reachable fixtures count
    mixed = next(f for f in room["fixtures"] if f["name"] == "Mixed")
    assert mixed["unavailable_members"] == 1


def test_group_with_missing_members_is_own_leaf(main, areas, light):
    lights = [light("light.kitchen", "Under Cabinet", "living", "on", 102,
                    ["light.kitchen_hidden"])]
    room = main.derive_rooms(areas, lights)[0]
    assert room["leaves"] == ["light.kitchen"]
    assert room["fixtures"][0]["members"] == []


def test_proportional_scaling_preserves_differences(main, light):
    leaves = [
        light("light.a", "A", "living", "on", 51),    # 20 %
        light("light.b", "B", "living", "on", 153),   # 60 %
        light("light.c", "C", "living", "off"),
    ]
    plan = main.proportional_plan(leaves, 80)  # avg 40 -> 80, factor 2
    by_id = {step["entity_id"]: step["data"]["brightness_pct"] for step in plan}
    assert by_id == {"light.a": 40, "light.b": 100}  # clamped, C stays off


def test_proportional_from_all_off_and_to_zero(main, light):
    leaves = [light("light.a", "A", "living"), light("light.b", "B", "living", "unavailable")]
    plan = main.proportional_plan(leaves, 50)
    assert [s["entity_id"] for s in plan] == ["light.a"]
    on = [light("light.a", "A", "living", "on", 128)]
    assert main.proportional_plan(on, 0)[0]["service"] == "turn_off"


def test_preset_clamps_kelvin_pulls_colour_to_white_skips_unavailable(main, light):
    leaves = [
        light("light.play", "Play", "living", "on", 102, [],
              ("color_temp", "hs"), None, [255, 128, 0], 2200, 6500),
        light("light.plain", "Plain", "living", "off", None, [], ("brightness",)),
        light("light.gone", "Gone", "living", "unavailable"),
    ]
    preset = {"id": "preset_1", "name": "Entspannen", "kelvin": 2000, "brightness_pct": 40}
    plan, skipped = main.preset_plan(leaves, preset)
    assert skipped == ["Gone"]
    play = next(s for s in plan if s["entity_id"] == "light.play")
    assert play["data"]["color_temp_kelvin"] == 2200  # clamped to lamp min
    plain = next(s for s in plan if s["entity_id"] == "light.plain")
    assert "color_temp_kelvin" not in plain["data"]  # brightness only


def test_active_preset_detection(main, areas, light):
    lights = [
        light("light.a", "A", "living", "on", 102, [], ("color_temp",), 2250),
        light("light.b", "B", "living", "on", 102, [], ("color_temp",), 2200),
    ]
    room = main.derive_rooms(areas, lights)[0]
    assert room["active_preset"] == "preset_1"
    lights[0]["brightness"] = 255
    room = main.derive_rooms(areas, lights)[0]
    assert room["active_preset"] is None


@pytest.mark.parametrize(
    ("raw", "field", "expected"),
    [
        ({"name": "  Abend  ", "kelvin": 3000, "brightness_pct": 50}, "name", "Abend"),
        ({"name": "Abend", "kelvin": 99999, "brightness_pct": 50}, "kelvin", 6500),
        ({"name": "Abend", "kelvin": 3000, "brightness_pct": 0}, "brightness_pct", 1),
    ],
)
def test_preset_validation(main, raw, field, expected):
    preset = main._valid_preset(raw, main.DEFAULT_PRESETS[0])
    assert preset[field] == expected
    assert preset["id"] == "preset_1"


def test_mock_rooms_match_mockup(main):
    rooms = main.derive_rooms(main.MOCK_AREAS, main.MOCK_LIGHTS)
    assert [r["name"] for r in rooms] == [
        "Wohnzimmer", "Küche", "Ankleide", "Büro", "Gast", "Eingang/Flur"]
    living = rooms[0]
    assert living["unavailable"] == ["Esstisch"]
    assert living["brightness_pct"] == 40


def test_preset_batches_to_few_calls(main, light):
    leaves = [light(f"light.{i}", f"L{i}", "living", "on", 102) for i in range(8)]
    plan, _ = main.preset_plan(leaves, main.DEFAULT_PRESETS[1])
    batched = main.batch_plan(plan)
    assert len(batched) == 1  # 8 lamps, identical data, 1 call
    assert len(batched[0]["entity_id"]) == 8


def test_distinct_brightness_stays_separate(main):
    plan = [{"entity_id": "light.a", "service": "turn_on",
             "data": {"brightness_pct": 40}},
            {"entity_id": "light.b", "service": "turn_on",
             "data": {"brightness_pct": 80}},
            {"entity_id": "light.c", "service": "turn_off", "data": {}}]
    assert len(main.batch_plan(plan)) == 3
