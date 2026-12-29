"""Huely - elegant light control for Home Assistant.

Rooms come from Home Assistant areas, lamps/groups from light entities
with a members attribute, individual bulbs are those members. The HA
setup defines the structure; Huely keeps no mapping of its own.
"""
import asyncio
import copy
import json
import os
from pathlib import Path
from typing import Any

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

BASE = Path(__file__).parent
HA_API = os.getenv("HA_API_URL", "http://supervisor/core/api")
TOKEN = os.getenv("SUPERVISOR_TOKEN", "")
OPTIONS_FILE = os.getenv("OPTIONS_FILE", "/data/options.json")
STATE_FILE = Path(os.getenv("STATE_FILE", "/data/huely-state.json"))
TRANSITION = 0.25

COLOR_MODES = {"hs", "rgb", "rgbw", "rgbww", "xy"}
DEFAULT_PRESETS = [
    {"id": "preset_1", "name": "Entspannen", "kelvin": 2200, "brightness_pct": 40},
    {"id": "preset_2", "name": "Normal", "kelvin": 2700, "brightness_pct": 70},
    {"id": "preset_3", "name": "Hell", "kelvin": 4000, "brightness_pct": 100},
]


def load_options() -> dict[str, Any]:
    try:
        return json.loads(Path(OPTIONS_FILE).read_text())
    except (OSError, ValueError):
        return {}


OPTS = load_options()
MOCK = bool(OPTS.get("mock_mode", os.getenv("MOCK_MODE") == "1"))

# ---------------------------------------------------------------- state
app_state: dict[str, Any] = {"presets": copy.deepcopy(DEFAULT_PRESETS), "last_room": {}}
_lock = asyncio.Lock()


def _valid_preset(p: Any, fallback: dict) -> dict:
    if not isinstance(p, dict):
        return dict(fallback)
    name = str(p.get("name") or fallback["name"]).strip()[:32] or fallback["name"]
    kelvin = p.get("kelvin", fallback["kelvin"])
    bright = p.get("brightness_pct", fallback["brightness_pct"])
    return {
        "id": fallback["id"],
        "name": name,
        "kelvin": int(min(6500, max(1500, kelvin))) if isinstance(kelvin, (int, float)) else fallback["kelvin"],
        "brightness_pct": int(min(100, max(1, bright))) if isinstance(bright, (int, float)) else fallback["brightness_pct"],
    }


def load_state() -> None:
    try:
        data = json.loads(STATE_FILE.read_text())
    except (OSError, ValueError):
        return
    presets = data.get("presets")
    if isinstance(presets, list):
        app_state["presets"] = [
            _valid_preset(presets[i] if i < len(presets) else None, DEFAULT_PRESETS[i])
            for i in range(3)
        ]
    if isinstance(data.get("last_room"), dict):
        app_state["last_room"] = data["last_room"]


def save_state() -> None:
    try:
        STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = STATE_FILE.with_suffix(STATE_FILE.suffix + ".tmp")
        tmp.write_text(json.dumps(app_state))
        tmp.replace(STATE_FILE)
    except OSError as exc:
        print(f"Huely: could not persist state: {exc}")


load_state()

# ---------------------------------------------------------------- mock
# Deterministic mock in the exact shape the HA template returns, so mock
# mode exercises the same derivation as live mode.
def _light(entity_id, name, area, state="off", brightness=None, members=None,
           modes=("color_temp",), kelvin=None, rgb=None, min_k=2000, max_k=6500):
    return {
        "entity_id": entity_id, "name": name, "area_id": area, "state": state,
        "brightness": brightness, "members": members or [],
        "supported_color_modes": list(modes), "color_temp_kelvin": kelvin,
        "rgb_color": rgb, "min_color_temp_kelvin": min_k,
        "max_color_temp_kelvin": max_k,
    }


MOCK_AREAS = [
    {"id": "wohnzimmer", "name": "Wohnzimmer"},
    {"id": "kuche", "name": "Küche"},
    {"id": "ankleide", "name": "Ankleide"},
    {"id": "buro", "name": "Büro"},
    {"id": "gast", "name": "Gast"},
    {"id": "eingang_flur", "name": "Eingang/Flur"},
    {"id": "schlafzimmer", "name": "Schlafzimmer"},
]
MOCK_LIGHTS = [
    _light("light.ambience", "Ambience", "wohnzimmer", "on", 102,
           ["light.hue_play_1", "light.hue_play_2"], ("color_temp", "hs"), None, [255, 128, 0]),
    _light("light.hue_play_1", "Hue Play 1", "wohnzimmer", "on", 102, [], ("color_temp", "hs"), None, [255, 128, 0]),
    _light("light.hue_play_2", "Hue Play 2", "wohnzimmer", "on", 102, [], ("color_temp", "hs"), None, [255, 128, 0]),
    _light("light.esstisch", "Esstisch", "wohnzimmer", "unavailable", None,
           ["light.esstisch_1", "light.esstisch_2", "light.esstisch_3"]),
    _light("light.esstisch_1", "Esstisch 1", "wohnzimmer", "unavailable"),
    _light("light.esstisch_2", "Esstisch 2", "wohnzimmer", "unavailable"),
    _light("light.esstisch_3", "Esstisch 3", "wohnzimmer", "unavailable"),
    _light("light.tv", "TV", "wohnzimmer", "off", None,
           ["light.tv_1", "light.tv_2", "light.tv_3", "light.tv_4"]),
    _light("light.tv_1", "TV 1", "wohnzimmer"),
    _light("light.tv_2", "TV 2", "wohnzimmer"),
    _light("light.tv_3", "TV 3", "wohnzimmer"),
    _light("light.tv_4", "TV 4", "wohnzimmer"),
    _light("light.sofa", "Sofa", "wohnzimmer", "off", None,
           ["light.sofa_stehlampe", "light.sofa_deckenlampe"]),
    _light("light.sofa_stehlampe", "Sofa Stehlampe", "wohnzimmer"),
    _light("light.sofa_deckenlampe", "Sofa Deckenlampe", "wohnzimmer"),
    _light("light.unterschranklicht", "Unterschranklicht", "kuche", "on", 102, [], ("color_temp",), 2700),
    _light("light.ankleide_decke", "Deckenlampe", "ankleide", "on", 255, [], ("color_temp",), 3000),
    _light("light.buro_decke", "Deckenlicht", "buro"),
    _light("light.gast_decke", "Deckenlampe", "gast"),
    _light("light.flur_leuchte", "Vorderseite Leuchte", "eingang_flur"),
]
mock_lights = copy.deepcopy(MOCK_LIGHTS)

# ---------------------------------------------------------------- HA access
# One template render returns areas + every light with area, members and
# colour capabilities. That is the clean REST route: no websocket
# registry dance, and the payload shape is trivially fixture-testable.
TEMPLATE = """
{% set ns = namespace(areas=[], lights=[]) %}
{% for a in areas() %}
  {% set ns.areas = ns.areas + [{'id': a, 'name': area_name(a)}] %}
{% endfor %}
{% for s in states.light %}
  {% set ns.lights = ns.lights + [{
    'entity_id': s.entity_id,
    'name': s.name,
    'area_id': area_id(s.entity_id),
    'state': s.state,
    'brightness': state_attr(s.entity_id, 'brightness'),
    'members': (state_attr(s.entity_id, 'entity_id') or []) | list,
    'supported_color_modes': state_attr(s.entity_id, 'supported_color_modes') or [],
    'color_temp_kelvin': state_attr(s.entity_id, 'color_temp_kelvin'),
    'rgb_color': state_attr(s.entity_id, 'rgb_color'),
    'min_color_temp_kelvin': state_attr(s.entity_id, 'min_color_temp_kelvin'),
    'max_color_temp_kelvin': state_attr(s.entity_id, 'max_color_temp_kelvin'),
  }] %}
{% endfor %}
{{ {'areas': ns.areas, 'lights': ns.lights} | tojson }}
""".strip()


_client: httpx.AsyncClient | None = None
_cache: dict[str, Any] = {"at": 0.0, "areas": None, "lights": None}
CACHE_TTL = 0.75  # coalesce poll + action bursts into one template render


def _http() -> httpx.AsyncClient:
    global _client
    if _client is None or _client.is_closed:
        _client = httpx.AsyncClient(
            timeout=10, headers={"Authorization": f"Bearer {TOKEN}"},
            limits=httpx.Limits(max_connections=20, max_keepalive_connections=10),
        )
    return _client


def _invalidate() -> None:
    _cache["at"] = 0.0


async def ha_fetch() -> tuple[list[dict], list[dict]]:
    if MOCK:
        return copy.deepcopy(MOCK_AREAS), copy.deepcopy(mock_lights)
    if not TOKEN:
        raise HTTPException(503, "SUPERVISOR_TOKEN missing")
    import time
    now = time.monotonic()
    if _cache["lights"] is not None and now - _cache["at"] < CACHE_TTL:
        return copy.deepcopy(_cache["areas"]), copy.deepcopy(_cache["lights"])
    response = await _http().post(f"{HA_API}/template", json={"template": TEMPLATE})
    response.raise_for_status()
    data = json.loads(response.text)
    _cache.update(at=now, areas=data.get("areas", []), lights=data.get("lights", []))
    return copy.deepcopy(_cache["areas"]), copy.deepcopy(_cache["lights"])


async def ha_service(service: str, data: dict) -> None:
    """One light service call. In mock mode it mutates the mock lights
    (groups fan out to their members, like HA)."""
    if MOCK:
        _mock_service(service, data)
        return
    if not TOKEN:
        raise HTTPException(503, "SUPERVISOR_TOKEN missing")
    response = await _http().post(f"{HA_API}/services/light/{service}", json=data)
    response.raise_for_status()
    _invalidate()


def _mock_service(service: str, data: dict) -> None:
    by_id = {light["entity_id"]: light for light in mock_lights}

    def apply(light: dict) -> None:
        if light["state"] in ("unavailable", "unknown"):
            return
        if service == "turn_off":
            light["state"] = "off"
            light["brightness"] = None
            return
        light["state"] = "on"
        if "brightness_pct" in data:
            light["brightness"] = round(data["brightness_pct"] * 255 / 100)
        if "color_temp_kelvin" in data:
            light["color_temp_kelvin"] = data["color_temp_kelvin"]
            light["rgb_color"] = None
        if "rgb_color" in data:
            light["rgb_color"] = list(data["rgb_color"])
            light["color_temp_kelvin"] = None

    for entity_id in _as_list(data.get("entity_id")):
        light = by_id.get(entity_id)
        if not light:
            continue
        apply(light)
        for member_id in light.get("members") or []:
            if member_id in by_id:
                apply(by_id[member_id])

    _mock_refresh_groups()


def _as_list(value: Any) -> list:
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


# ---------------------------------------------------------------- derivation
def _pct(light: dict) -> int | None:
    brightness = light.get("brightness")
    if light.get("state") != "on" or not isinstance(brightness, (int, float)):
        return None
    return max(1, round(brightness * 100 / 255))


def _bulb(light: dict) -> dict:
    modes = set(light.get("supported_color_modes") or [])
    return {
        "entity_id": light["entity_id"],
        "name": light.get("name") or light["entity_id"],
        "state": light.get("state", "unknown"),
        "brightness_pct": _pct(light),
        "rgb": light.get("rgb_color"),
        "kelvin": light.get("color_temp_kelvin"),
        "color_supported": bool(modes & COLOR_MODES),
        "temp_supported": "color_temp" in modes,
        "min_kelvin": light.get("min_color_temp_kelvin") or 2000,
        "max_kelvin": light.get("max_color_temp_kelvin") or 6500,
    }


def derive_rooms(areas: list[dict], lights: list[dict]) -> list[dict]:
    """Areas -> rooms, group/standalone lights -> fixtures, members -> bulbs.

    A fixture is a light with members, or a standalone light that is not
    a member of any group in the same area. Overlapping groups (a bulb
    in two groups) are shown as HA defines them, but room actions use
    each leaf entity only once.
    """
    by_id = {light["entity_id"]: light for light in lights}
    area_names = {area["id"]: area["name"] for area in areas}
    member_of: dict[str, set[str]] = {}
    for light in lights:
        for member_id in light.get("members") or []:
            member_of.setdefault(member_id, set()).add(light["entity_id"])

    rooms: list[dict] = []
    for area in areas:
        area_id = area["id"]
        in_area = [light for light in lights if light.get("area_id") == area_id]
        if not in_area:
            continue
        fixtures = []
        for light in in_area:
            members = [m for m in (light.get("members") or []) if m in by_id]
            is_group = bool(light.get("members"))
            parents_here = [
                p for p in member_of.get(light["entity_id"], set())
                if by_id.get(p, {}).get("area_id") == area_id
            ]
            if not is_group and parents_here:
                continue  # bulb of a group in this room, shown inside it
            bulbs = [_bulb(by_id[m]) for m in members]
            fixture = _bulb(light)
            fixture["members"] = bulbs
            fixture["is_group"] = is_group
            fixture["unavailable_members"] = sum(
                1 for b in bulbs if b["state"] in ("unavailable", "unknown")
            )
            fixtures.append(fixture)
        fixtures.sort(key=lambda f: f["name"].lower())

        leaves = room_leaves(fixtures)
        reachable = [f for f in fixtures if f["state"] not in ("unavailable", "unknown")]
        on_fixtures = [f for f in reachable if f["state"] == "on"]
        leaf_pcts = [
            _pct(by_id[leaf]) for leaf in leaves
            if leaf in by_id and by_id[leaf].get("state") == "on"
        ]
        leaf_pcts = [p for p in leaf_pcts if p is not None]
        room = {
            "id": area_id,
            "name": area_names.get(area_id, area_id),
            "fixtures": fixtures,
            "on_count": len(on_fixtures),
            "total": len(reachable),
            "brightness_pct": round(sum(leaf_pcts) / len(leaf_pcts)) if leaf_pcts else None,
            "any_on": bool(on_fixtures),
            "unavailable": [f["name"] for f in fixtures if f["state"] in ("unavailable", "unknown")],
            "leaves": leaves,
        }
        room["active_preset"] = active_preset(room, by_id, app_state["presets"])
        rooms.append(room)
    return rooms


def room_leaves(fixtures: list[dict]) -> list[str]:
    """Unique leaf entities a room action acts on: group members when
    present, otherwise the fixture itself. Deduplicated, so overlapping
    groups never double-switch a bulb."""
    leaves: list[str] = []
    for fixture in fixtures:
        targets = [b["entity_id"] for b in fixture["members"]] or [fixture["entity_id"]]
        for target in targets:
            if target not in leaves:
                leaves.append(target)
    return leaves


def active_preset(room: dict, by_id: dict, presets: list[dict]) -> str | None:
    leaves = [by_id[leaf] for leaf in room["leaves"] if leaf in by_id]
    reachable = [l for l in leaves if l.get("state") not in ("unavailable", "unknown")]
    if not reachable or any(l.get("state") != "on" for l in reachable):
        return None
    for preset in presets:
        if all(
            _pct(l) is not None
            and abs(_pct(l) - preset["brightness_pct"]) <= 2
            and (
                "color_temp" not in (l.get("supported_color_modes") or [])
                or (
                    l.get("color_temp_kelvin") is not None
                    and abs(l["color_temp_kelvin"] - preset["kelvin"]) <= 100
                )
            )
            for l in reachable
        ):
            return preset["id"]
    return None


# ---------------------------------------------------------------- plans
def proportional_plan(leaves: list[dict], target_pct: int) -> list[dict]:
    """Scale the on-lamps proportionally so their average hits the
    target, preserving differences. Off lamps stay off; from all-off
    every reachable lamp turns on at the target."""
    reachable = [l for l in leaves if l.get("state") not in ("unavailable", "unknown")]
    if target_pct <= 0:
        return [{"entity_id": l["entity_id"], "service": "turn_off", "data": {}}
                for l in reachable if l.get("state") == "on"]
    on = [l for l in reachable if l.get("state") == "on" and _pct(l)]
    if not on:
        return [{"entity_id": l["entity_id"], "service": "turn_on",
                 "data": {"brightness_pct": target_pct}} for l in reachable]
    current_avg = sum(_pct(l) for l in on) / len(on)
    factor = target_pct / current_avg if current_avg else 1
    return [
        {"entity_id": l["entity_id"], "service": "turn_on",
         "data": {"brightness_pct": max(1, min(100, round(_pct(l) * factor)))}}
        for l in on
    ]


def preset_plan(leaves: list[dict], preset: dict) -> tuple[list[dict], list[str]]:
    """Absolute preset for every reachable leaf: brightness for all,
    Kelvin (clamped per lamp) for lamps that support colour
    temperature -- colour lamps are pulled to white. Unavailable
    lamps are skipped and reported by name."""
    plan, skipped = [], []
    for leaf in leaves:
        if leaf.get("state") in ("unavailable", "unknown"):
            skipped.append(leaf.get("name") or leaf["entity_id"])
            continue
        data: dict[str, Any] = {"brightness_pct": preset["brightness_pct"]}
        if "color_temp" in (leaf.get("supported_color_modes") or []):
            low = leaf.get("min_color_temp_kelvin") or 2000
            high = leaf.get("max_color_temp_kelvin") or 6500
            data["color_temp_kelvin"] = int(min(high, max(low, preset["kelvin"])))
        plan.append({"entity_id": leaf["entity_id"], "service": "turn_on", "data": data})
    return plan, skipped


def batch_plan(plan: list[dict]) -> list[dict]:
    """Group steps with identical service+data into one call with an
    entity_id list. A preset for 8 lamps becomes 1-2 HA calls instead
    of 8 sequential ones."""
    groups: dict[tuple, dict] = {}
    for step in plan:
        key = (step["service"], tuple(sorted(
            (k, tuple(v) if isinstance(v, list) else v) for k, v in step["data"].items())))
        group = groups.setdefault(key, {"service": step["service"],
                                        "data": dict(step["data"]), "entity_id": []})
        if step["entity_id"] not in group["entity_id"]:
            group["entity_id"].append(step["entity_id"])
    return list(groups.values())


async def run_plan(plan: list[dict]) -> None:
    """Dispatch batched groups concurrently: distinct brightness
    values still fan out, but never sequentially."""
    calls = [ha_service(g["service"], {
        "entity_id": g["entity_id"], "transition": TRANSITION, **g["data"],
    }) for g in batch_plan(plan)]
    if calls:
        await asyncio.gather(*calls)


# ---------------------------------------------------------------- API
app = FastAPI(title="Huely")


class ToggleIn(BaseModel):
    on: bool


class BrightnessIn(BaseModel):
    brightness_pct: int = Field(ge=0, le=100)


class PresetApplyIn(BaseModel):
    preset_id: str


class ColorIn(BaseModel):
    rgb: list[int] = Field(min_length=3, max_length=3)


class KelvinIn(BaseModel):
    kelvin: int = Field(ge=1500, le=6500)


class PresetIn(BaseModel):
    name: str = Field(min_length=1, max_length=32)
    kelvin: int = Field(ge=1500, le=6500)
    brightness_pct: int = Field(ge=1, le=100)


class PresetsIn(BaseModel):
    presets: list[PresetIn] = Field(min_length=3, max_length=3)


async def current_rooms() -> tuple[list[dict], dict]:
    areas, lights = await ha_fetch()
    return derive_rooms(areas, lights), {l["entity_id"]: l for l in lights}


def find_room(rooms: list[dict], room_id: str) -> dict:
    for room in rooms:
        if room["id"] == room_id:
            return room
    raise HTTPException(404, "Raum nicht gefunden")


@app.get("/api/state")
async def get_state():
    rooms, _ = await current_rooms()
    for room in rooms:
        room.pop("leaves", None)
    return {"rooms": rooms, "presets": app_state["presets"], "mock": MOCK}


@app.post("/api/all-off")
async def all_off():
    rooms, by_id = await current_rooms()
    leaves = []
    for room in rooms:
        for leaf in room["leaves"]:
            if leaf not in leaves:
                leaves.append(leaf)
    plan = [{"entity_id": leaf, "service": "turn_off", "data": {}}
            for leaf in leaves if by_id.get(leaf, {}).get("state") == "on"]
    async with _lock:
        await run_plan(plan)
    return {"ok": True, "switched": len(plan)}


@app.post("/api/rooms/{room_id}/toggle")
async def room_toggle(room_id: str, body: ToggleIn):
    rooms, by_id = await current_rooms()
    room = find_room(rooms, room_id)
    leaves = [by_id[leaf] for leaf in room["leaves"] if leaf in by_id]
    async with _lock:
        if not body.on:
            snapshot = {
                l["entity_id"]: {
                    "brightness_pct": _pct(l),
                    "kelvin": l.get("color_temp_kelvin"),
                    "rgb": l.get("rgb_color"),
                }
                for l in leaves if l.get("state") == "on"
            }
            if snapshot:
                app_state["last_room"][room_id] = snapshot
                save_state()
            await run_plan([{"entity_id": l["entity_id"], "service": "turn_off", "data": {}}
                            for l in leaves if l.get("state") == "on"])
        else:
            snapshot = app_state["last_room"].get(room_id) or {}
            plan = []
            for leaf in leaves:
                if leaf.get("state") in ("unavailable", "unknown"):
                    continue
                saved = snapshot.get(leaf["entity_id"]) or {}
                data: dict[str, Any] = {"brightness_pct": saved.get("brightness_pct") or 70}
                if saved.get("rgb"):
                    data["rgb_color"] = saved["rgb"]
                elif saved.get("kelvin"):
                    data["color_temp_kelvin"] = saved["kelvin"]
                plan.append({"entity_id": leaf["entity_id"], "service": "turn_on", "data": data})
            await run_plan(plan)
    return {"ok": True}


@app.post("/api/rooms/{room_id}/brightness")
async def room_brightness(room_id: str, body: BrightnessIn):
    rooms, by_id = await current_rooms()
    room = find_room(rooms, room_id)
    leaves = [by_id[leaf] for leaf in room["leaves"] if leaf in by_id]
    async with _lock:
        await run_plan(proportional_plan(leaves, body.brightness_pct))
    return {"ok": True}


@app.post("/api/rooms/{room_id}/preset")
async def room_preset(room_id: str, body: PresetApplyIn):
    preset = next((p for p in app_state["presets"] if p["id"] == body.preset_id), None)
    if not preset:
        raise HTTPException(404, "Szene nicht gefunden")
    rooms, by_id = await current_rooms()
    room = find_room(rooms, room_id)
    leaves = [by_id[leaf] for leaf in room["leaves"] if leaf in by_id]
    plan, skipped = preset_plan(leaves, preset)
    fixture_of = {}
    for fixture in room["fixtures"]:
        for bulb in fixture["members"]:
            fixture_of[bulb["name"]] = fixture["name"]
    skipped = list(dict.fromkeys(fixture_of.get(name, name) for name in skipped))
    async with _lock:
        await run_plan(plan)
    return {"ok": True, "applied": len(plan), "skipped": skipped, "preset": preset["name"]}


@app.post("/api/lights/{entity_id}/toggle")
async def light_toggle(entity_id: str, body: ToggleIn):
    async with _lock:
        if body.on:
            await ha_service("turn_on", {"entity_id": entity_id, "transition": TRANSITION})
        else:
            await ha_service("turn_off", {"entity_id": entity_id, "transition": TRANSITION})
    return {"ok": True}


@app.post("/api/lights/{entity_id}/brightness")
async def light_brightness(entity_id: str, body: BrightnessIn):
    async with _lock:
        if body.brightness_pct <= 0:
            await ha_service("turn_off", {"entity_id": entity_id, "transition": TRANSITION})
        else:
            await ha_service("turn_on", {
                "entity_id": entity_id, "transition": TRANSITION,
                "brightness_pct": body.brightness_pct,
            })
    return {"ok": True}


@app.post("/api/lights/{entity_id}/color")
async def light_color(entity_id: str, body: ColorIn):
    rgb = [max(0, min(255, int(v))) for v in body.rgb]
    async with _lock:
        await ha_service("turn_on", {
            "entity_id": entity_id, "transition": TRANSITION, "rgb_color": rgb,
        })
    return {"ok": True}


@app.post("/api/lights/{entity_id}/white")
async def light_white(entity_id: str, body: KelvinIn):
    _, by_id = await current_rooms()
    light = by_id.get(entity_id, {})
    low = light.get("min_color_temp_kelvin") or 2000
    high = light.get("max_color_temp_kelvin") or 6500
    kelvin = int(min(high, max(low, body.kelvin)))
    async with _lock:
        await ha_service("turn_on", {
            "entity_id": entity_id, "transition": TRANSITION,
            "color_temp_kelvin": kelvin,
        })
    return {"ok": True, "kelvin": kelvin}


@app.put("/api/presets")
async def put_presets(body: PresetsIn):
    app_state["presets"] = [
        _valid_preset(p.model_dump(), DEFAULT_PRESETS[i])
        for i, p in enumerate(body.presets)
    ]
    save_state()
    return {"ok": True, "presets": app_state["presets"]}


# ---------------------------------------------------------------- static
STATIC = BASE / "static"
class CachedStatic(StaticFiles):
    def file_response(self, *args, **kwargs):
        response = super().file_response(*args, **kwargs)
        # Vite asset filenames are content-hashed: cache forever.
        response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        return response


if (STATIC / "assets").exists():
    app.mount("/assets", CachedStatic(directory=STATIC / "assets"), name="assets")


@app.get("/{path:path}")
async def index(path: str):
    target = STATIC / path
    if path and target.is_file() and STATIC in target.resolve().parents:
        return FileResponse(target)
    return FileResponse(
        STATIC / "index.html",
        headers={"Cache-Control": "no-store"},
    )


def _mock_refresh_groups() -> None:
    """HA derives group state/brightness from members; mirror that."""
    by_id = {light["entity_id"]: light for light in mock_lights}
    for light in mock_lights:
        members = [by_id[m] for m in light.get("members") or [] if m in by_id]
        if not members:
            continue
        if all(m["state"] in ("unavailable", "unknown") for m in members):
            light["state"] = "unavailable"
            light["brightness"] = None
        elif any(m["state"] == "on" for m in members):
            light["state"] = "on"
            on = [m["brightness"] for m in members
                  if m["state"] == "on" and m["brightness"]]
            light["brightness"] = round(sum(on) / len(on)) if on else None
            colored = next((m for m in members if m["state"] == "on" and m["rgb_color"]), None)
            light["rgb_color"] = colored["rgb_color"] if colored else None
        else:
            light["state"] = "off"
            light["brightness"] = None
