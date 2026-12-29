import asyncio
import copy
import gzip
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("STATE_FILE", str(Path(tempfile.mkdtemp()) / "state.json"))
os.environ.setdefault("MOCK_MODE", "1")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import main


class StoreTest(unittest.IsolatedAsyncioTestCase):
    async def test_singleflight_and_hash_compare(self):
        calls = 0
        original = main.ha_fetch

        async def fake_fetch():
            nonlocal calls
            calls += 1
            await asyncio.sleep(0.05)
            return copy.deepcopy(main.MOCK_AREAS), copy.deepcopy(main.MOCK_LIGHTS)

        main.ha_fetch = fake_fetch
        try:
            store = main.StateStore()
            results = await asyncio.gather(
                *[store.refresh(force=True) for _ in range(5)])
            self.assertEqual(calls, 1)  # one render serves every reader
            self.assertTrue(all(results))
            self.assertEqual(store.version, 1)
            self.assertEqual(gzip.decompress(store.body_gz), store.body)
            self.assertNotIn(b'"leaves"', store.body)
            # Unchanged state: no version bump, no broadcast-worthy change.
            self.assertFalse(await store.refresh(force=True))
            self.assertEqual(store.version, 1)
            # Fresh + clean: TTL path does not fetch at all.
            calls_before = calls
            self.assertFalse(await store.refresh())
            self.assertEqual(calls, calls_before)
        finally:
            main.ha_fetch = original

    async def test_dirty_during_refresh_stays_dirty(self):
        store = main.StateStore()
        original = main.ha_fetch

        async def fake_fetch():
            store.mark_dirty()  # mutation lands mid-render
            return copy.deepcopy(main.MOCK_AREAS), copy.deepcopy(main.MOCK_LIGHTS)

        main.ha_fetch = fake_fetch
        try:
            await store.refresh(force=True)
            self.assertTrue(store.dirty)
        finally:
            main.ha_fetch = original


class DebouncerTest(unittest.IsolatedAsyncioTestCase):
    async def test_burst_collapses_and_max_wait_caps(self):
        calls = []

        async def fn():
            calls.append(1)

        debouncer = main.Debouncer(fn, delay=0.1, max_wait=0.25)
        for _ in range(5):
            debouncer.trigger()
            await asyncio.sleep(0.03)
        await asyncio.sleep(0.3)
        self.assertEqual(len(calls), 1)

        # Continuous triggers still flush by max_wait.
        start = asyncio.get_running_loop().time()
        while asyncio.get_running_loop().time() - start < 0.4:
            debouncer.trigger()
            await asyncio.sleep(0.05)
        self.assertGreaterEqual(len(calls), 2)


class LatestWinsTest(unittest.IsolatedAsyncioTestCase):
    async def test_only_newest_queued_call_runs(self):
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
        self.assertEqual(await first, 1)
        self.assertIsNone(await second)  # superseded, never sent
        self.assertEqual(await third, 3)
        self.assertEqual(executed, [1, 3])


class WsTriggerTest(unittest.TestCase):
    def test_relevant_events(self):
        self.assertTrue(main.ws_event_relevant(
            {"event": {"c": {"light.kitchen": {"+": {"s": "on"}}}}}))
        self.assertTrue(main.ws_event_relevant(
            {"event": {"a": {"light.kitchen": {"s": "on"}}}}))
        self.assertTrue(main.ws_event_relevant({"event": {"r": ["light.kitchen"]}}))
        self.assertTrue(main.ws_event_relevant(
            {"event": {"event_type": "area_registry_updated", "data": {}}}))
        self.assertFalse(main.ws_event_relevant(
            {"event": {"c": {"sensor.temp": {"+": {"s": "21"}}}}}))
        self.assertFalse(main.ws_event_relevant({"type": "result", "success": True}))
        self.assertFalse(main.ws_event_relevant({}))

    def test_backoff_capped_with_jitter(self):
        self.assertLessEqual(main.backoff_delay(0, 0.0), 1.0)
        for attempt in range(12):
            self.assertLessEqual(main.backoff_delay(attempt, 1.0), 30.0)
            self.assertGreater(main.backoff_delay(attempt, 0.0), 0)


class HubTest(unittest.IsolatedAsyncioTestCase):
    async def test_slow_client_keeps_only_newest(self):
        hub = main.Hub()
        queue = asyncio.Queue(maxsize=2)
        hub.clients.add(queue)
        for i in range(5):
            hub.broadcast(f"frame-{i}".encode())
        self.assertEqual(queue.qsize(), 1)
        self.assertEqual(queue.get_nowait(), b"frame-4")

    async def test_mock_mutation_pushes_sse_frame(self):
        queue = asyncio.Queue(maxsize=4)
        main.hub.clients.add(queue)
        snapshot = copy.deepcopy(main.mock_lights)
        try:
            await main.store.refresh(force=True)
            await main.ha_service("turn_off", {"entity_id": "light.ankleide_decke"})
            frame = await asyncio.wait_for(queue.get(), 2)
            self.assertIn(b"event: state", frame)
            self.assertIn(b"Ankleide", frame)
        finally:
            main.hub.clients.discard(queue)
            main.mock_lights[:] = snapshot
            main.store.mark_dirty()


class StaticCacheTest(unittest.TestCase):
    def test_gzip_and_etag_304(self):
        main._build_static_cache()
        entry = main._static_cache["index.html"]
        self.assertLess(len(entry["body_gz"]), len(entry["body"]) + 64)
        request = SimpleNamespace(headers={"accept-encoding": "gzip"})
        response = main._cached_response(
            request, entry["body"], entry["body_gz"], entry["etag"],
            "text/html", "no-cache")
        self.assertEqual(response.headers["content-encoding"], "gzip")
        request = SimpleNamespace(headers={"if-none-match": f'"{entry["etag"]}"'})
        response = main._cached_response(
            request, entry["body"], entry["body_gz"], entry["etag"],
            "text/html", "no-cache")
        self.assertEqual(response.status_code, 304)


if __name__ == "__main__":
    unittest.main()
