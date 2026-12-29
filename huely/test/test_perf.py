import asyncio
import copy
import gzip
from types import SimpleNamespace

import pytest


@pytest.mark.asyncio
async def test_singleflight_and_hash_compare(main, monkeypatch):
    calls = 0

    async def fake_fetch():
        nonlocal calls
        calls += 1
        await asyncio.sleep(0.05)
        return copy.deepcopy(main.MOCK_AREAS), copy.deepcopy(main.MOCK_LIGHTS)

    monkeypatch.setattr(main, "ha_fetch", fake_fetch)
    store = main.StateStore()
    results = await asyncio.gather(*[store.refresh(force=True) for _ in range(5)])
    assert calls == 1  # one render serves every reader
    assert all(results)
    assert store.version == 1
    assert gzip.decompress(store.body_gz) == store.body
    assert b'"leaves"' not in store.body
    assert b"_leaf_ids" not in store.body  # internal, may name hidden bulbs
    assert b"wohnzimmer_sofa_2" not in store.body  # hidden fixture
    assert b"unterschranklicht_1" not in store.body  # hidden member
    # Unchanged state: no version bump, no broadcast-worthy change.
    assert not await store.refresh(force=True)
    assert store.version == 1
    # Fresh + clean: TTL path does not fetch at all.
    calls_before = calls
    assert not await store.refresh()
    assert calls == calls_before


@pytest.mark.asyncio
async def test_dirty_during_refresh_stays_dirty(main, monkeypatch):
    store = main.StateStore()

    async def fake_fetch():
        store.mark_dirty()  # mutation lands mid-render
        return copy.deepcopy(main.MOCK_AREAS), copy.deepcopy(main.MOCK_LIGHTS)

    monkeypatch.setattr(main, "ha_fetch", fake_fetch)
    await store.refresh(force=True)
    assert store.dirty


@pytest.mark.asyncio
async def test_burst_collapses_and_max_wait_caps(main):
    calls = []

    async def fn():
        calls.append(1)

    debouncer = main.Debouncer(fn, delay=0.1, max_wait=0.25)
    for _ in range(5):
        debouncer.trigger()
        await asyncio.sleep(0.03)
    await asyncio.sleep(0.3)
    assert len(calls) == 1

    # Continuous triggers still flush by max_wait.
    start = asyncio.get_running_loop().time()
    while asyncio.get_running_loop().time() - start < 0.4:
        debouncer.trigger()
        await asyncio.sleep(0.05)
    assert len(calls) >= 2


@pytest.mark.asyncio
async def test_only_newest_queued_call_runs(main):
    executed = []
    gate = asyncio.Event()

    def make(value):
        async def fn():
            executed.append(value)
            if value == 1:
                await gate.wait()
            return value
        return fn

    coalescer = main.LatestWins()
    first = asyncio.create_task(coalescer.run("k", make(1)))
    await asyncio.sleep(0.02)
    second = asyncio.create_task(coalescer.run("k", make(2)))
    await asyncio.sleep(0.02)
    third = asyncio.create_task(coalescer.run("k", make(3)))
    await asyncio.sleep(0.02)
    gate.set()
    assert await first == 1
    assert await second is None  # superseded, never sent
    assert await third == 3
    assert executed == [1, 3]


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ({"event": {"c": {"light.kitchen": {"+": {"s": "on"}}}}}, True),
        ({"event": {"a": {"light.kitchen": {"s": "on"}}}}, True),
        ({"event": {"r": ["light.kitchen"]}}, True),
        ({"event": {"event_type": "area_registry_updated", "data": {}}}, True),
        ({"event": {"c": {"sensor.temp": {"+": {"s": "21"}}}}}, False),
        ({"type": "result", "success": True}, False),
        ({}, False),
    ],
)
def test_ws_event_relevant(main, message, expected):
    assert main.ws_event_relevant(message) is expected


@pytest.mark.parametrize("attempt", range(12))
@pytest.mark.parametrize("jitter", [0.0, 1.0])
def test_backoff_capped_with_jitter(main, attempt, jitter):
    delay = main.backoff_delay(attempt, jitter)
    assert 0 < delay <= 30.0
    if attempt == 0 and jitter == 0.0:
        assert delay <= 1.0


@pytest.mark.asyncio
async def test_slow_client_keeps_only_newest(main):
    hub = main.Hub()
    queue = asyncio.Queue(maxsize=2)
    hub.clients.add(queue)
    for i in range(5):
        hub.broadcast(f"frame-{i}".encode())
    assert queue.qsize() == 1
    assert queue.get_nowait() == b"frame-4"


@pytest.fixture
def mock_state_restored(main):
    snapshot = copy.deepcopy(main.mock_lights)
    yield
    main.mock_lights[:] = snapshot
    main.store.mark_dirty()


@pytest.mark.asyncio
@pytest.mark.usefixtures("mock_state_restored")
async def test_mock_mutation_pushes_sse_frame(main):
    queue = asyncio.Queue(maxsize=4)
    main.hub.clients.add(queue)
    try:
        await main.store.refresh(force=True)
        await main.ha_service("turn_off", {"entity_id": "light.ankleide_decke"})
        frame = await asyncio.wait_for(queue.get(), 2)
    finally:
        main.hub.clients.discard(queue)
    assert b"event: state" in frame
    assert b"Ankleide" in frame


def test_gzip_and_etag_304(main):
    main._build_static_cache()
    entry = main._static_cache["index.html"]
    assert len(entry["body_gz"]) < len(entry["body"]) + 64
    request = SimpleNamespace(headers={"accept-encoding": "gzip"})
    response = main._cached_response(
        request, entry["body"], entry["body_gz"], entry["etag"],
        "text/html", "no-cache")
    assert response.headers["content-encoding"] == "gzip"
    request = SimpleNamespace(headers={"if-none-match": f'"{entry["etag"]}"'})
    response = main._cached_response(
        request, entry["body"], entry["body_gz"], entry["etag"],
        "text/html", "no-cache")
    assert response.status_code == 304
