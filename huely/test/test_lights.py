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


def test_hidden_fixture_disappears_and_hidden_only_area_has_no_room(main, areas, light):
    lights = [
        light("light.desk", "Desk", "living", "on", 102),
        # hidden_by user, on and bright: must not show, count or be a leaf
        light("light.wohnzimmer_sofa_2", "Wohnzimmer Sofa 2", "living",
              "on", 200, hidden=True),
        light("light.secret", "Secret", "empty", "on", 255, hidden=True),
    ]
    rooms = main.derive_rooms(areas, lights)
    assert [r["name"] for r in rooms] == ["Living"]  # hidden-only area: no card
    room = rooms[0]
    assert [f["name"] for f in room["fixtures"]] == ["Desk"]
    assert room["leaves"] == ["light.desk"]
    assert room["on_count"] == 1
    assert room["total"] == 1
    assert room["brightness_pct"] == 40  # hidden lamp does not skew the average
    assert "is_hidden_entity" in main.TEMPLATE  # hidden flag comes from HA


def test_hidden_bulb_in_group_not_shown_but_still_room_leaf(main, areas, light):
    lights = [
        light("light.ambience", "Ambience", "living", "on", 102,
              ["light.play_1", "light.play_2", "light.play_3"]),
        light("light.play_1", "Play 1", "living", "on", 102),
        light("light.play_2", "Play 2", "living", "on", 102, hidden=True),
        light("light.play_3", "Play 3", "living", "unavailable"),
    ]
    room = main.derive_rooms(areas, lights)[0]
    fixture = room["fixtures"][0]
    assert [b["name"] for b in fixture["members"]] == ["Play 1", "Play 3"]
    assert fixture["unavailable_members"] == 1  # of the 2 shown bulbs
    # Level 3 only: room actions/presets/all-off still reach Play 2,
    # otherwise they would leave the hidden bulb behind.
    assert room["leaves"] == ["light.play_1", "light.play_2", "light.play_3"]


def test_visible_group_with_single_hidden_member_stays_fixture(main, areas, light):
    # Küche shape: visible Hue group, its only member hidden.
    lights = [
        light("light.kuche", "Küche", "living", "on", 102,
              ["light.kuche_1"]),
        light("light.kuche_1", "Küche 1", "living", "on", 102, hidden=True),
    ]
    room = main.derive_rooms(areas, lights)[0]
    assert [f["name"] for f in room["fixtures"]] == ["Küche"]
    fixture = room["fixtures"][0]
    assert fixture["members"] == []  # nothing to expand, no "1 Birnen"
    assert fixture["is_group"]
    assert room["leaves"] == ["light.kuche_1"]  # room control reaches the bulb
    assert room["on_count"] == 1
    assert room["total"] == 1
    assert room["brightness_pct"] == 40
    # A skipped hidden bulb is reported under the fixture's name only.
    lights[1]["state"] = "unavailable"
    room = main.derive_rooms(areas, lights)[0]
    _, skipped = main.preset_plan(lights[1:], main.DEFAULT_PRESETS[0])
    assert skipped == ["light.kuche_1"]
    assert main.fixture_name_by_leaf(room)["light.kuche_1"] == "Küche"


def test_hidden_group_visible_members_become_fixtures(main, areas, light):
    lights = [
        light("light.zone", "Zone", "living", "on", 102,
              ["light.a", "light.b"], hidden=True),
        light("light.a", "A", "living", "on", 102),
        light("light.b", "B", "living", "off"),
    ]
    room = main.derive_rooms(areas, lights)[0]
    assert [f["name"] for f in room["fixtures"]] == ["A", "B"]
    assert sorted(room["leaves"]) == ["light.a", "light.b"]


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
    assert skipped == ["light.gone"]  # entity_ids; caller maps to fixture names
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
    # Mock carries both hidden shapes: a hidden standalone fixture
    # (gone entirely) and Küche's visible group with one hidden member.
    assert "Wohnzimmer Sofa 2" not in [f["name"] for f in living["fixtures"]]
    assert "light.wohnzimmer_sofa_2" not in living["leaves"]
    kitchen = rooms[1]["fixtures"][0]
    assert kitchen["name"] == "Unterschranklicht"
    assert kitchen["members"] == []
    assert rooms[1]["leaves"] == ["light.unterschranklicht_1"]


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


def test_light_action_targets_leaves_not_group_entity(main, areas, light):
    # Küche shape: visible group, only member hidden. Colour/white/
    # toggle must reach the bulb, not the Hue grouped_light entity,
    # which does not reliably apply Kelvin or restore colour.
    lights = [
        light("light.kuche", "Küche", "living", "on", 59,
              ["light.kuche_1"], ("color_temp", "hs"), None, [255, 128, 0]),
        light("light.kuche_1", "Küche 1", "living", "on", 59, [],
              ("color_temp", "hs"), None, [255, 128, 0], hidden=True),
        light("light.desk", "Desk", "living", "on", 102),
    ]
    rooms = main.derive_rooms(areas, lights)
    assert main.resolve_targets("light.kuche", rooms) == ["light.kuche_1"]
    assert main.resolve_targets("light.kuche_1", rooms) == ["light.kuche_1"]
    assert main.resolve_targets("light.desk", rooms) == ["light.desk"]


def test_restore_data_carries_colour_or_kelvin(main, light):
    orange = light("light.a", "A", "living", "on", 59, [],
                   ("color_temp", "hs"), None, [255, 128, 0])
    assert main.restore_data(main.snapshot_light(orange)) == {
        "brightness_pct": 23, "rgb_color": [255, 128, 0]}
    white = light("light.b", "B", "living", "on", 128, [],
                  ("color_temp", "hs"), 4950, None)
    assert main.restore_data(main.snapshot_light(white)) == {
        "brightness_pct": 50, "color_temp_kelvin": 4950}
    assert main.restore_data({}) == {}


def test_white_then_toggle_cycle_restores_white(main):
    # End to end in mock mode: orange -> white -> off -> on stays
    # white at the same brightness, on the leaf bulb.
    import asyncio
    import copy

    main.mock_lights = copy.deepcopy(main.MOCK_LIGHTS)
    main.app_state["last_light"] = {}
    asyncio.run(main.store.refresh(force=True))
    asyncio.run(main.light_white("light.unterschranklicht",
                                 main.KelvinIn(kelvin=4950)))
    bulb = next(l for l in main.mock_lights
                if l["entity_id"] == "light.unterschranklicht_1")
    assert bulb["color_temp_kelvin"] == 4950
    assert bulb["rgb_color"] is None
    asyncio.run(main.light_toggle("light.unterschranklicht",
                                  main.ToggleIn(on=False)))
    assert bulb["state"] == "off"
    asyncio.run(main.light_toggle("light.unterschranklicht",
                                  main.ToggleIn(on=True)))
    assert bulb["state"] == "on"
    assert bulb["color_temp_kelvin"] == 4950
    assert bulb["rgb_color"] is None
    assert bulb["brightness"] == 59  # 23 % restored, not a default


def test_colour_survives_toggle_cycle(main):
    import asyncio
    import copy

    main.mock_lights = copy.deepcopy(main.MOCK_LIGHTS)
    main.app_state["last_light"] = {}
    asyncio.run(main.store.refresh(force=True))
    asyncio.run(main.light_toggle("light.unterschranklicht",
                                  main.ToggleIn(on=False)))
    asyncio.run(main.light_toggle("light.unterschranklicht",
                                  main.ToggleIn(on=True)))
    bulb = next(l for l in main.mock_lights
                if l["entity_id"] == "light.unterschranklicht_1")
    assert bulb["state"] == "on"
    assert bulb["rgb_color"] == [255, 128, 0]  # orange restored
    assert bulb["brightness"] == 59


def test_room_brightness_baseline_is_idempotent(main, light):
    # Tap/drag sends intermediate targets; each must scale from the
    # gesture baseline, not from the still-transitioning brightness,
    # or the final value compounds away from the tapped value.
    leaves = [light("light.a", "A", "living", "on", 59)]  # 23 %
    baseline = {"light.a": 23}
    for target in (30, 45, 60, 76):
        plan = main.room_brightness_plan(leaves, target, baseline)
        assert plan[0]["data"]["brightness_pct"] == target
    # Proportional differences preserved from baseline.
    leaves = [light("light.a", "A", "living", "on", 51),
              light("light.b", "B", "living", "on", 153)]
    plan = main.room_brightness_plan(leaves, 80, {"light.a": 20, "light.b": 60})
    by_id = {s["entity_id"]: s["data"]["brightness_pct"] for s in plan}
    assert by_id == {"light.a": 40, "light.b": 100}
    # No baseline (all off): absolute target; zero turns off.
    off = [light("light.a", "A", "living")]
    assert main.room_brightness_plan(off, 50, {})[0]["data"] == {"brightness_pct": 50}
    on = [light("light.a", "A", "living", "on", 128)]
    assert main.room_brightness_plan(on, 0, {"light.a": 50})[0]["service"] == "turn_off"
