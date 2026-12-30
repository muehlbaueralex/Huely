"""Huely - elegant light control for Home Assistant.

Rooms come from Home Assistant areas, lamps/groups from light entities
with a members attribute, individual bulbs are those members. The HA
setup defines the structure; Huely keeps no mapping of its own.
"""
import asyncio
import copy
import gzip
import hashlib
import json
import os
import random
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse
from pydantic import BaseModel, Field

BASE = Path(__file__).parent
HA_API = os.getenv("HA_API_URL", "http://supervisor/core/api")
HA_WS_URL = os.getenv("HA_WS_URL") or (
    HA_API.replace("http://", "ws://").replace("https://", "wss://")
    .removesuffix("/api") + "/websocket")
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
app_state: dict[str, Any] = {"presets": copy.deepcopy(DEFAULT_PRESETS), "last_room": {},
                             "last_light": {}}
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
    if isinstance(data.get("last_light"), dict):
        app_state["last_light"] = data["last_light"]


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
           modes=("color_temp",), kelvin=None, rgb=None, min_k=2000, max_k=6500,
           hidden=False):
    return {
        "entity_id": entity_id, "name": name, "area_id": area, "state": state,
        "brightness": brightness, "members": members or [],
        "supported_color_modes": list(modes), "color_temp_kelvin": kelvin,
        "rgb_color": rgb, "min_color_temp_kelvin": min_k,
        "max_color_temp_kelvin": max_k, "hidden": hidden,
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
    # Hidden in HA (hidden_by user): must never show or count in Huely.
    _light("light.wohnzimmer_sofa_2", "Wohnzimmer Sofa 2", "wohnzimmer",
           "on", 200, hidden=True),
    # Visible Hue group whose only member is hidden: the fixture shows,
    # the hidden bulb does not (level 3 only), room actions still reach it.
    _light("light.unterschranklicht", "Unterschranklicht", "kuche", "on", 59,
           ["light.unterschranklicht_1"], ("color_temp", "hs"), None, [255, 128, 0]),
    _light("light.unterschranklicht_1", "Unterschranklicht 1", "kuche",
           "on", 59, [], ("color_temp", "hs"), None, [255, 128, 0], hidden=True),
    _light("light.ankleide_decke", "Deckenlampe", "ankleide", "on", 255, [], ("color_temp",), 3000),
    _light("light.buro_decke", "Deckenlicht", "buro"),
    _light("light.gast_decke", "Deckenlampe", "gast"),
    _light("light.flur_leuchte", "Vorderseite Leuchte", "eingang_flur"),
]
mock_lights = copy.deepcopy(MOCK_LIGHTS)


# ---------------------------------------------------------------- HA access
# One template render returns areas + every light with area, members,
# colour capabilities and the entity-registry hidden flag
# (is_hidden_entity covers hidden_by user and integration alike;
# measured ~10 ms in HA for 21 lights). That stays the single source
# of truth for state; the websocket below is only a change trigger,
# never a second state model. Registry updates already trigger a
# re-render, so hiding/unhiding an entity in HA lands live.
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
    'hidden': is_hidden_entity(s.entity_id),
  }] %}
{% endfor %}
{{ {'areas': ns.areas, 'lights': ns.lights} | tojson }}
""".strip()


_client: httpx.AsyncClient | None = None
_kelvin_caps: dict[str, tuple[int, int]] = {}


def _http() -> httpx.AsyncClient:
    global _client
    if _client is None or _client.is_closed:
        _client = httpx.AsyncClient(
            timeout=httpx.Timeout(connect=3, read=8, write=5, pool=3),
            headers={"Authorization": f"Bearer {TOKEN}"},
            limits=httpx.Limits(max_connections=20, max_keepalive_connections=10,
                                keepalive_expiry=60),
        )
    return _client


async def _ha_post(path: str, payload: dict) -> httpx.Response:
    if not TOKEN:
        raise HTTPException(503, "SUPERVISOR_TOKEN missing")
    try:
        response = await _http().post(f"{HA_API}{path}", json=payload)
        response.raise_for_status()
    except httpx.HTTPError as exc:
        raise HTTPException(502, f"Home Assistant nicht erreichbar: {exc}") from exc
    return response


async def ha_fetch() -> tuple[list[dict], list[dict]]:
    """Raw areas+lights. No cache/deepcopy here: the store singleflights
    and caches the derived, serialized result."""
    if MOCK:
        return MOCK_AREAS, mock_lights
    response = await _ha_post("/template", {"template": TEMPLATE})
    try:
        data = json.loads(response.text)
    except ValueError as exc:
        raise HTTPException(502, "Ungültige Antwort von Home Assistant") from exc
    return data.get("areas", []), data.get("lights", [])


async def ha_service(service: str, data: dict) -> None:
    """One light service call. In mock mode it mutates the mock lights
    (groups fan out to their members, like HA). Every successful
    mutation marks the store dirty and, if SSE clients listen,
    schedules a debounced state push."""
    if MOCK:
        _mock_service(service, data)
    else:
        await _ha_post(f"/services/light/{service}", data)
    schedule_flush()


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


# ---------------------------------------------------------------- live push
# One backend websocket to HA is the change trigger; browsers get the
# derived state over SSE (GET /api/events). External changes (wall
# switch, Hue app, HA UI) then land in ~a debounce instead of up to a
# 5 s poll. If the websocket or SSE is unhealthy the frontend falls
# back to 5 s polling, so push is an accelerator, never a dependency.
CACHE_TTL = 0.75  # coalesce poll + action bursts into one template render
HEARTBEAT_S = 15.0
REGISTRY_EVENTS = {"entity_registry_updated", "area_registry_updated",
                   "device_registry_updated"}


def _sse_frame(event: str, data: bytes, frame_id: int | None = None) -> bytes:
    head = f"id: {frame_id}\n" if frame_id is not None else ""
    return f"{head}event: {event}\ndata: ".encode() + data + b"\n\n"


class Hub:
    """SSE subscribers. Broadcast never blocks: a slow client drops
    intermediate frames and keeps only the newest."""

    def __init__(self) -> None:
        self.clients: set[asyncio.Queue] = set()

    def broadcast(self, frame: bytes) -> None:
        for queue in list(self.clients):
            try:
                queue.put_nowait(frame)
            except asyncio.QueueFull:
                while not queue.empty():
                    queue.get_nowait()
                queue.put_nowait(frame)


hub = Hub()


class Debouncer:
    """Trailing debounce with a max wait: a burst of triggers runs fn
    once, delay after the last trigger, but never later than max_wait
    after the first."""

    def __init__(self, fn, delay: float = 0.2, max_wait: float = 1.0) -> None:
        self._fn = fn
        self._delay = delay
        self._max_wait = max_wait
        self._task: asyncio.Task | None = None
        self._first = 0.0
        self._at = 0.0

    def trigger(self) -> None:
        now = time.monotonic()
        if self._task is None or self._task.done():
            self._first = now
            self._at = now + self._delay
            self._task = asyncio.get_running_loop().create_task(self._run())
        else:
            self._at = min(now + self._delay, self._first + self._max_wait)

    async def _run(self) -> None:
        while True:
            wait = self._at - time.monotonic()
            if wait <= 0:
                break
            await asyncio.sleep(wait)
        self._task = None
        await self._fn()


class StateStore:
    """Derived + serialized state cache. One template render serves
    every reader (singleflight); the JSON body, its gzip form and its
    ETag are computed once per change, not per request."""

    def __init__(self) -> None:
        self.body = b""
        self.body_gz = b""
        self.etag = ""
        self.version = 0
        self.at = 0.0
        self.dirty = True
        self.live = MOCK  # websocket to HA connected (mock: always)
        self.rooms: list[dict] = []
        self.by_id: dict[str, dict] = {}
        self._gen = 0  # bumped on every dirty mark
        self._task: asyncio.Task | None = None

    def mark_dirty(self) -> None:
        self.dirty = True
        self._gen += 1

    def set_live(self, live: bool) -> None:
        if live == self.live:
            return
        self.live = live
        self.mark_dirty()
        hub.broadcast(_sse_frame("health", json.dumps({"live": live}).encode()))
        schedule_flush()

    async def refresh(self, force: bool = False) -> bool:
        """Refresh if dirty/stale (or forced). Concurrent callers share
        one fetch. Returns True when the serialized state changed."""
        if not force and not self.dirty and time.monotonic() - self.at < CACHE_TTL:
            return False
        if self._task is None or self._task.done():
            self._task = asyncio.get_running_loop().create_task(self._refresh_once())
        return await asyncio.shield(self._task)

    async def _refresh_once(self) -> bool:
        gen = self._gen
        areas, lights = await ha_fetch()
        for light in lights:
            _kelvin_caps[light["entity_id"]] = (
                light.get("min_color_temp_kelvin") or 2000,
                light.get("max_color_temp_kelvin") or 6500,
            )
        rooms = derive_rooms(areas, lights)
        public = _public_rooms(rooms)
        payload = {"rooms": public, "presets": app_state["presets"],
                   "mock": MOCK, "live": self.live}
        body = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode()
        etag = hashlib.sha256(body).hexdigest()[:32]
        changed = etag != self.etag
        self.rooms = rooms
        self.by_id = {light["entity_id"]: light for light in lights}
        self.at = time.monotonic()  # completion time, not start
        if self._gen == gen:
            self.dirty = False
        if changed:
            self.body = body
            self.body_gz = gzip.compress(body, 6)
            self.etag = etag
            self.version += 1
        return changed


store = StateStore()


async def _flush() -> None:
    try:
        changed = await store.refresh(force=True)
    except HTTPException:
        return  # clients keep the last state; polling fallback covers it
    if changed:
        hub.broadcast(_sse_frame("state", store.body, store.version))


_debouncer = Debouncer(_flush)


def schedule_flush() -> None:
    """Mark state dirty; render+broadcast only when someone listens.
    With no SSE clients the next reader refreshes lazily."""
    store.mark_dirty()
    if hub.clients:
        _debouncer.trigger()


def backoff_delay(attempt: int, rand: float) -> float:
    """Exponential reconnect backoff with jitter, capped at 30 s."""
    return min(30.0, (2 ** min(attempt, 5)) * (0.5 + rand))


def ws_event_relevant(message: dict) -> bool:
    """True when a HA websocket message may change light state or the
    room structure. The message is a trigger only; state itself is
    always re-rendered from the template."""
    event = message.get("event")
    if not isinstance(event, dict):
        return False
    if event.get("event_type") in REGISTRY_EVENTS:
        return True
    data = event.get("data")
    if isinstance(data, dict) and str(data.get("entity_id", "")).startswith("light."):
        return True
    # subscribe_entities diff: {"a": {eid: ...}, "c": {eid: ...}, "r": [eid]}
    for key in ("a", "c"):
        section = event.get(key)
        if isinstance(section, dict) and any(
                str(eid).startswith("light.") for eid in section):
            return True
    removed = event.get("r")
    return isinstance(removed, list) and any(
        str(eid).startswith("light.") for eid in removed)


async def _ws_once() -> None:
    import websockets

    async with websockets.connect(
            HA_WS_URL, max_size=2 ** 22, ping_interval=30, ping_timeout=10,
            close_timeout=5) as ws:
        await ws.recv()  # auth_required
        await ws.send(json.dumps({"type": "auth", "access_token": TOKEN}))
        auth = json.loads(await ws.recv())
        if auth.get("type") != "auth_ok":
            raise ConnectionError(f"HA websocket auth failed: {auth.get('type')}")
        store.set_live(True)
        schedule_flush()
        next_id = 1
        filtered_id = None

        async def send(command: dict) -> int:
            nonlocal next_id
            command_id = next_id
            next_id += 1
            await ws.send(json.dumps({"id": command_id, **command}))
            return command_id

        # Filtered subscription first; older HA rejects the include
        # filter, then fall back to unfiltered and filter locally.
        filtered_id = await send(
            {"type": "subscribe_entities", "include": {"domains": ["light"]}})
        for event_type in sorted(REGISTRY_EVENTS):
            await send({"type": "subscribe_events", "event_type": event_type})
        async for raw in ws:
            try:
                message = json.loads(raw)
            except ValueError:
                continue
            if (message.get("type") == "result" and message.get("id") == filtered_id
                    and not message.get("success")):
                filtered_id = None
                await send({"type": "subscribe_entities"})
            elif message.get("type") == "event" and ws_event_relevant(message):
                schedule_flush()


async def _ws_loop() -> None:
    attempt = 0
    while True:
        try:
            await _ws_once()
            attempt = 0
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 - reconnect is the handling
            print(f"Huely: HA websocket down ({exc}), reconnecting")
        store.set_live(False)
        await asyncio.sleep(backoff_delay(attempt, random.random()))
        attempt += 1


class LatestWins:
    """Coalesce slider bursts per key: while one call runs, only the
    newest queued call survives; superseded callers return None when
    the chain drains instead of sending a stale value to HA."""

    def __init__(self) -> None:
        self._running: set[str] = set()
        self._pending: dict[str, Any] = {}

    async def run(self, key: str, fn):
        if key in self._running:
            future = asyncio.get_running_loop().create_future()
            old = self._pending.get(key)
            if old is not None and not old[1].done():
                old[1].set_result(None)
            self._pending[key] = (fn, future)
            return await future
        self._running.add(key)
        try:
            current, future = fn, None
            own_result, own_error = None, None
            while True:
                try:
                    result, error = await current(), None
                except Exception as exc:  # noqa: BLE001 - re-raised below
                    result, error = None, exc
                if future is None:
                    own_result, own_error = result, error
                if future is not None and not future.done():
                    if error is not None:
                        future.set_exception(error)
                    else:
                        future.set_result(result)
                nxt = self._pending.pop(key, None)
                if nxt is None:
                    if own_error is not None:
                        raise own_error
                    return own_result
                current, future = nxt
        finally:
            self._running.discard(key)
            leftover = self._pending.pop(key, None)
            if leftover is not None and not leftover[1].done():
                leftover[1].set_result(None)


coalescer = LatestWins()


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


def _public_rooms(rooms: list[dict]) -> list[dict]:
    """Rooms as sent to the browser: internal keys (room leaves, each
    fixture's _leaf_ids -- which may name hidden bulbs) never leave
    the backend."""
    return [
        {**{k: v for k, v in room.items() if k != "leaves"},
         "fixtures": [{k: v for k, v in fixture.items()
                       if not k.startswith("_")}
                      for fixture in room["fixtures"]]}
        for room in rooms
    ]


def derive_rooms(areas: list[dict], lights: list[dict]) -> list[dict]:
    """Areas -> rooms, group/standalone lights -> fixtures, members -> bulbs.

    A fixture is a visible light with members, or a visible standalone
    light that is not a member of any visible group in the same area.
    Hidden entities (hidden_by user or integration) never show: a
    hidden fixture is dropped entirely, a hidden member of a visible
    group is dropped from the bulb list (level 3) only -- the fixture
    still shows, even when that hidden bulb is its only member, and
    room actions still reach the hidden bulb as a leaf, because the
    visible fixture represents it. Visible members of a hidden group
    become fixtures themselves. Overlapping groups (a bulb in two
    groups) are shown as HA defines them, but room actions use each
    leaf entity only once.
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
        fixtures = []
        for light in in_area:
            if light.get("hidden"):
                continue  # hidden fixture/bulb: never shown, never counted
            member_ids = [m for m in (light.get("members") or []) if m in by_id]
            is_group = bool(light.get("members"))
            parents_here = [
                p for p in member_of.get(light["entity_id"], set())
                if by_id.get(p, {}).get("area_id") == area_id
                and not by_id.get(p, {}).get("hidden")
            ]
            if not is_group and parents_here:
                continue  # bulb of a visible group in this room, shown inside it
            bulbs = [_bulb(by_id[m]) for m in member_ids
                     if not by_id[m].get("hidden")]
            fixture = _bulb(light)
            fixture["members"] = bulbs
            fixture["is_group"] = is_group
            # Room actions act on every real member, hidden ones
            # included; without members present the fixture is its
            # own leaf. Internal only, stripped from the payload.
            fixture["_leaf_ids"] = member_ids or [light["entity_id"]]
            fixture["unavailable_members"] = sum(
                1 for b in bulbs if b["state"] in ("unavailable", "unknown")
            )
            fixtures.append(fixture)
        if not fixtures:
            continue  # no visible lights: no room card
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
    """Unique leaf entities a room action acts on: every real group
    member (hidden members of a visible fixture included -- they are
    only hidden from the bulb list, not from room control), otherwise
    the fixture itself. Deduplicated, so overlapping groups never
    double-switch a bulb."""
    leaves: list[str] = []
    for fixture in fixtures:
        targets = (fixture.get("_leaf_ids")
                   or [b["entity_id"] for b in fixture["members"]]
                   or [fixture["entity_id"]])
        for target in targets:
            if target not in leaves:
                leaves.append(target)
    return leaves


def fixture_name_by_leaf(room: dict) -> dict[str, str]:
    """Leaf entity_id -> name of the fixture that represents it, so a
    skipped hidden bulb is reported under its fixture's name and its
    own name never reaches the UI."""
    return {leaf_id: fixture["name"]
            for fixture in room["fixtures"]
            for leaf_id in fixture.get("_leaf_ids") or [fixture["entity_id"]]}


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


# Proportional room scaling must be idempotent within one gesture:
# intermediate targets (drag, tap animation) each scaled from the
# still-transitioning HA brightness compound into a wrong final
# value. The baseline is snapshotted at the first call of a burst
# and reused until the gesture goes quiet.
_room_baseline: dict[str, tuple[float, dict[str, int]]] = {}
BASELINE_QUIET_S = 2.0


def room_brightness_plan(leaves: list[dict], target_pct: int,
                         baseline: dict[str, int]) -> list[dict]:
    """Absolute per-leaf targets from the gesture baseline: each
    on-lamp scales by target/baseline-average, however often the
    target is revised mid-gesture. Off lamps stay off; with no
    baseline (all off) every reachable lamp goes to the target."""
    reachable = [l for l in leaves
                 if l.get("state") not in ("unavailable", "unknown")]
    if target_pct <= 0:
        return [{"entity_id": l["entity_id"], "service": "turn_off", "data": {}}
                for l in reachable if l.get("state") == "on"]
    if not baseline:
        return [{"entity_id": l["entity_id"], "service": "turn_on",
                 "data": {"brightness_pct": target_pct}} for l in reachable]
    avg = sum(baseline.values()) / len(baseline)
    factor = target_pct / avg if avg else 1
    return [{"entity_id": entity_id, "service": "turn_on",
             "data": {"brightness_pct": max(1, min(100, round(pct * factor)))}}
            for entity_id, pct in baseline.items()]


def preset_plan(leaves: list[dict], preset: dict) -> tuple[list[dict], list[str]]:
    """Absolute preset for every reachable leaf: brightness for all,
    Kelvin (clamped per lamp) for lamps that support colour
    temperature -- colour lamps are pulled to white. Unavailable
    lamps are skipped and reported by entity_id (the caller maps
    them to fixture names, so hidden bulbs stay unnamed)."""
    plan, skipped = [], []
    for leaf in leaves:
        if leaf.get("state") in ("unavailable", "unknown"):
            skipped.append(leaf["entity_id"])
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



def resolve_targets(entity_id: str, rooms: list[dict]) -> list[str]:
    """Leaf entities a light action acts on. A fixture (group, incl.
    a visible group whose only member is hidden) acts on its leaves,
    never on the group entity itself: Hue grouped_light entities do
    not reliably apply colour temperature or restore colour after
    off/on, the bulbs do. A bulb/standalone light is its own target."""
    for room in rooms:
        for fixture in room["fixtures"]:
            if fixture["entity_id"] == entity_id:
                return list(fixture.get("_leaf_ids") or [entity_id])
    return [entity_id]


def snapshot_light(light: dict) -> dict:
    return {"brightness_pct": _pct(light),
            "kelvin": light.get("color_temp_kelvin"),
            "rgb": light.get("rgb_color")}


def restore_data(saved: dict) -> dict:
    """Explicit turn_on data restoring a snapshot: brightness plus
    colour or Kelvin. A bare turn_on leaves the restored colour to
    the integration/group, which resets Hue groups to white."""
    data: dict[str, Any] = {}
    if saved.get("brightness_pct"):
        data["brightness_pct"] = saved["brightness_pct"]
    if saved.get("rgb"):
        data["rgb_color"] = saved["rgb"]
    elif saved.get("kelvin"):
        data["color_temp_kelvin"] = saved["kelvin"]
    return data


# ---------------------------------------------------------------- API
@asynccontextmanager
async def lifespan(_app: FastAPI):
    _build_static_cache()
    ws_task = None
    if not MOCK and TOKEN:
        ws_task = asyncio.create_task(_ws_loop())
    yield
    if ws_task is not None:
        ws_task.cancel()
    if _client is not None and not _client.is_closed:
        await _client.aclose()


app = FastAPI(title="Huely", docs_url=None, redoc_url=None,
              openapi_url=None, lifespan=lifespan)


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
    await store.refresh()
    return store.rooms, store.by_id


def find_room(rooms: list[dict], room_id: str) -> dict:
    for room in rooms:
        if room["id"] == room_id:
            return room
    raise HTTPException(404, "Raum nicht gefunden")


def _cached_response(request: Request, body: bytes, body_gz: bytes,
                     etag: str, media_type: str, cache_control: str) -> Response:
    headers = {"ETag": f'"{etag}"', "Cache-Control": cache_control,
               "Vary": "Accept-Encoding"}
    if request.headers.get("if-none-match", "").strip('"') == etag:
        return Response(status_code=304, headers=headers)
    if "gzip" in request.headers.get("accept-encoding", ""):
        return Response(body_gz, media_type=media_type,
                        headers={**headers, "Content-Encoding": "gzip"})
    return Response(body, media_type=media_type, headers=headers)


@app.get("/api/state")
async def get_state(request: Request):
    await store.refresh()
    return _cached_response(request, store.body, store.body_gz, store.etag,
                            "application/json", "no-cache")


@app.get("/api/events")
async def get_events():
    """SSE state push: snapshot on connect, then every derived-state
    change, heartbeat comment every 15 s so proxies/webviews and the
    frontend can tell a live stream from a dead one."""
    queue: asyncio.Queue = asyncio.Queue(maxsize=4)
    hub.clients.add(queue)

    async def stream():
        try:
            try:
                await store.refresh()
            except HTTPException:
                pass  # send the last snapshot (or health) instead
            if store.body:
                yield _sse_frame("state", store.body, store.version)
            else:
                yield _sse_frame("health", json.dumps({"live": store.live}).encode())
            while True:
                try:
                    yield await asyncio.wait_for(queue.get(), HEARTBEAT_S)
                except TimeoutError:
                    yield b": heartbeat\n\n"
        finally:
            hub.clients.discard(queue)

    return StreamingResponse(stream(), media_type="text/event-stream", headers={
        "Cache-Control": "no-cache", "X-Accel-Buffering": "no",
        "Connection": "keep-alive",
    })


@app.post("/api/all-off")
async def all_off():
    async with _lock:
        rooms, by_id = await current_rooms()
        leaves = []
        for room in rooms:
            for leaf in room["leaves"]:
                if leaf not in leaves:
                    leaves.append(leaf)
        plan = [{"entity_id": leaf, "service": "turn_off", "data": {}}
                for leaf in leaves if by_id.get(leaf, {}).get("state") == "on"]
        await run_plan(plan)
    return {"ok": True, "switched": len(plan)}


@app.post("/api/rooms/{room_id}/toggle")
async def room_toggle(room_id: str, body: ToggleIn):
    async with _lock:
        rooms, by_id = await current_rooms()
        room = find_room(rooms, room_id)
        leaves = [by_id[leaf] for leaf in room["leaves"] if leaf in by_id]
        if not body.on:
            snapshot = {
                leaf["entity_id"]: {
                    "brightness_pct": _pct(leaf),
                    "kelvin": leaf.get("color_temp_kelvin"),
                    "rgb": leaf.get("rgb_color"),
                }
                for leaf in leaves if leaf.get("state") == "on"
            }
            if snapshot:
                app_state["last_room"][room_id] = snapshot
                save_state()
            await run_plan([{"entity_id": leaf["entity_id"], "service": "turn_off",
                             "data": {}}
                            for leaf in leaves if leaf.get("state") == "on"])
        else:
            snapshot = app_state["last_room"].get(room_id) or {}
            plan = []
            for leaf in leaves:
                if leaf.get("state") in ("unavailable", "unknown"):
                    continue
                saved = snapshot.get(leaf["entity_id"]) or {}
                data = {"brightness_pct": saved.get("brightness_pct") or 70,
                        **{k: v for k, v in restore_data(saved).items()
                           if k != "brightness_pct"}}
                plan.append({"entity_id": leaf["entity_id"], "service": "turn_on",
                             "data": data})
            await run_plan(plan)
    return {"ok": True}


@app.post("/api/rooms/{room_id}/brightness")
async def room_brightness(room_id: str, body: BrightnessIn):
    async def apply():
        async with _lock:
            rooms, by_id = await current_rooms()
            room = find_room(rooms, room_id)
            leaves = [by_id[leaf] for leaf in room["leaves"] if leaf in by_id]
            now = time.monotonic()
            cached = _room_baseline.get(room_id)
            if cached and now - cached[0] < BASELINE_QUIET_S:
                baseline = cached[1]
            else:
                baseline = {l["entity_id"]: _pct(l) for l in leaves
                            if l.get("state") == "on" and _pct(l)}
            _room_baseline[room_id] = (now, baseline)
            await run_plan(room_brightness_plan(leaves, body.brightness_pct,
                                                baseline))

    await coalescer.run(f"room-brightness:{room_id}", apply)
    return {"ok": True}


@app.post("/api/rooms/{room_id}/preset")
async def room_preset(room_id: str, body: PresetApplyIn):
    preset = next((p for p in app_state["presets"] if p["id"] == body.preset_id), None)
    if not preset:
        raise HTTPException(404, "Szene nicht gefunden")
    async with _lock:
        rooms, by_id = await current_rooms()
        room = find_room(rooms, room_id)
        leaves = [by_id[leaf] for leaf in room["leaves"] if leaf in by_id]
        plan, skipped_ids = preset_plan(leaves, preset)
        fixture_of = fixture_name_by_leaf(room)
        skipped = list(dict.fromkeys(
            fixture_of.get(entity_id, entity_id) for entity_id in skipped_ids))
        await run_plan(plan)
    return {"ok": True, "applied": len(plan), "skipped": skipped, "preset": preset["name"]}


@app.post("/api/lights/{entity_id}/toggle")
async def light_toggle(entity_id: str, body: ToggleIn):
    async with _lock:
        rooms, by_id = await current_rooms()
        targets = resolve_targets(entity_id, rooms)
        if not body.on:
            # Snapshot before switching off, so turning back on in
            # Huely restores exactly this colour/Kelvin/brightness
            # instead of whatever the group/integration defaults to.
            snapshot = {t: snapshot_light(by_id[t]) for t in targets
                        if by_id.get(t, {}).get("state") == "on"}
            if snapshot:
                app_state["last_light"][entity_id] = snapshot
                save_state()
            await run_plan([{"entity_id": t, "service": "turn_off", "data": {}}
                            for t in targets])
        else:
            snapshot = app_state["last_light"].get(entity_id) or {}
            plan = []
            for target in targets:
                saved = snapshot.get(target) or {}
                plan.append({"entity_id": target, "service": "turn_on",
                             "data": restore_data(saved)})
            await run_plan(plan)
    return {"ok": True}


async def _light_action(entity_id: str, data: dict) -> None:
    """One setting for a fixture/bulb, batched onto its leaves, and
    remembered as the state a later off/on cycle restores."""
    async with _lock:
        rooms, by_id = await current_rooms()
        targets = resolve_targets(entity_id, rooms)
        snapshot = app_state["last_light"].setdefault(entity_id, {})
        for target in targets:
            saved = snapshot.get(target) or (
                snapshot_light(by_id[target]) if target in by_id else {})
            if "brightness_pct" in data:
                saved["brightness_pct"] = data["brightness_pct"]
            if "rgb_color" in data:
                saved["rgb"], saved["kelvin"] = data["rgb_color"], None
            if "color_temp_kelvin" in data:
                saved["kelvin"], saved["rgb"] = data["color_temp_kelvin"], None
            snapshot[target] = saved
        save_state()
        await run_plan([{"entity_id": t, "service": "turn_on", "data": data}
                        for t in targets])


@app.post("/api/lights/{entity_id}/brightness")
async def light_brightness(entity_id: str, body: BrightnessIn):
    async def apply():
        if body.brightness_pct <= 0:
            async with _lock:
                rooms, _ = await current_rooms()
                await run_plan([{"entity_id": t, "service": "turn_off",
                                 "data": {}}
                                for t in resolve_targets(entity_id, rooms)])
        else:
            await _light_action(entity_id,
                                {"brightness_pct": body.brightness_pct})

    await coalescer.run(f"light-brightness:{entity_id}", apply)
    return {"ok": True}


@app.post("/api/lights/{entity_id}/color")
async def light_color(entity_id: str, body: ColorIn):
    rgb = [max(0, min(255, int(v))) for v in body.rgb]

    async def apply():
        await _light_action(entity_id, {"rgb_color": rgb})

    await coalescer.run(f"light-color:{entity_id}", apply)
    return {"ok": True}


@app.post("/api/lights/{entity_id}/white")
async def light_white(entity_id: str, body: KelvinIn):
    caps = _kelvin_caps.get(entity_id)
    if caps is None:  # capability cache miss: one refresh, then clamp
        await store.refresh(force=True)
        caps = _kelvin_caps.get(entity_id, (2000, 6500))
    kelvin = int(min(caps[1], max(caps[0], body.kelvin)))

    async def apply():
        await _light_action(entity_id, {"color_temp_kelvin": kelvin})

    await coalescer.run(f"light-white:{entity_id}", apply)
    return {"ok": True, "kelvin": kelvin}


@app.put("/api/presets")
async def put_presets(body: PresetsIn):
    app_state["presets"] = [
        _valid_preset(p.model_dump(), DEFAULT_PRESETS[i])
        for i, p in enumerate(body.presets)
    ]
    save_state()
    schedule_flush()
    return {"ok": True, "presets": app_state["presets"]}


# ---------------------------------------------------------------- static
# Assets are prebuilt and committed; compress them once in memory at
# startup (gzip level 6) instead of shipping .gz files, and serve the
# cached bytes with immutable caching. First load drops from ~759 kB
# to the gzipped bundle size; repeat loads are cache hits.
STATIC = BASE / "static"
_MEDIA_TYPES = {".js": "text/javascript", ".css": "text/css",
                ".html": "text/html", ".svg": "image/svg+xml",
                ".png": "image/png", ".json": "application/json"}
_static_cache: dict[str, dict] = {}


def _build_static_cache() -> None:
    _static_cache.clear()
    if not STATIC.exists():
        return
    for path in sorted(STATIC.rglob("*")):
        if not path.is_file():
            continue
        body = path.read_bytes()
        _static_cache[path.relative_to(STATIC).as_posix()] = {
            "body": body,
            "body_gz": gzip.compress(body, 6),
            "etag": hashlib.sha256(body).hexdigest()[:32],
            "media_type": _MEDIA_TYPES.get(path.suffix, "application/octet-stream"),
        }


_build_static_cache()


@app.get("/assets/{name}")
async def asset(name: str, request: Request):
    entry = _static_cache.get(f"assets/{name}")
    if entry is None:
        return JSONResponse({"detail": "Not found"}, status_code=404)
    # Vite asset filenames are content-hashed: cache forever.
    return _cached_response(request, entry["body"], entry["body_gz"], entry["etag"],
                            entry["media_type"],
                            "public, max-age=31536000, immutable")


@app.get("/{path:path}")
async def index(path: str, request: Request):
    if path == "api" or path.startswith("api/") or path in (
            "docs", "redoc", "openapi.json"):
        return JSONResponse({"detail": "Not found"}, status_code=404)
    entry = _static_cache.get(path) if path else None
    if entry is not None:
        return _cached_response(request, entry["body"], entry["body_gz"],
                                entry["etag"], entry["media_type"],
                                "public, max-age=31536000, immutable")
    entry = _static_cache.get("index.html")
    if entry is None:
        return JSONResponse({"detail": "Frontend not built"}, status_code=503)
    return _cached_response(request, entry["body"], entry["body_gz"], entry["etag"],
                            entry["media_type"], "no-cache")
