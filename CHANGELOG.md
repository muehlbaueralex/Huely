# Changelog

## 0.2.6

- Fix "Auf Weiß stellen" looking broken and colour not surviving
  off/on. The colour screen kept its colour/Kelvin in local state
  only, so after switching to white it still showed the old colour
  (handle, label, swatch) even though the lamp had switched; white
  is now a mode on the screen ("Weiß" label, handle centred in the
  Kelvin colour) and the screen syncs with external changes.
- Light actions (toggle, brightness, colour, white) now act on a
  fixture's leaf bulbs instead of the group entity: Hue
  grouped_light entities do not reliably apply colour temperature
  or restore colour after off/on, the bulbs do. Toggling off
  snapshots brightness plus colour/Kelvin per leaf (persisted in
  the app state); toggling back on restores that snapshot
  explicitly instead of a bare turn_on, so a chosen colour
  survives off/on for groups and single bulbs alike.
- Fix slider taps landing on wrong values: WKWebView animates a
  track tap stepwise through intermediate values, and each
  intermediate room-brightness target scaled proportionally from
  the still-transitioning brightness, compounding away from the
  tapped value (label, thumb and lamp all disagreed). Sliders now
  compute the pointer value themselves -- tap sets the exact value
  in one commit, drag uses pointer capture -- and room scaling
  uses a baseline snapshot from the start of the gesture, so
  revised targets are idempotent. Applies to room, lamp, colour
  brightness and Kelvin sliders alike.

## 0.2.5

- CI fix, no UI or behaviour change: snapshot pushes cannot delete
  files, so superseded hashed bundles had accumulated unreferenced
  in the remote `huely/app/static` (8 files, ~2 MB) and the
  perf check counted them against the 100 kB gzip bundle budget,
  failing CI on bytes no browser loads. The shipped-static check
  in `scripts/perf_check.py` now counts the initial load only --
  `index.html` plus referenced assets and chunks named inside
  referenced JS -- and reports unreferenced stale files as a WARN
  (count and size) instead of failing; the fresh `frontend/dist`
  build is still counted in full. The Dockerfile prunes
  unreferenced files under `app/static/assets` after `COPY app`,
  so the shipped image is clean despite the repo bloat.
  Measured: referenced bundle unchanged at 77,889 B gzip
  (JS 74,406 B, CSS 2,745 B, index 738 B); a simulated 600,000 B
  stale bundle now passes with a WARN instead of failing.

## 0.2.4

- Performance learnings codified, no UI or behaviour change: new
  root `AGENTS.md` binds every agent to the process and performance
  rules (DESIGN.md first, mock screenshot before push, optimistic
  UI, batching, pooled HTTP client, SSE push with polling fallback
  only, < 100 kB gzip bundle budget, privacy and push limits).
  New `scripts/perf_check.py` enforces the budgets deterministically
  in ~1 s (bundle gzip, mock-state payload/latency, batching and
  static invariants, non-zero exit on breach); it runs before
  every UI/API push and as a CI step.
  Measured at codification: bundle 77,889 B gzip, mock state
  5,531 B raw / 736 B gzip, state render median 0.21 ms,
  8 identical lamps batched into 1 service call.

## 0.2.3

- Hidden entities stay hidden: a light hidden in Home Assistant
  (`hidden_by` user or integration, read via the template's
  `is_hidden_entity`) no longer shows in Huely -- a hidden fixture
  disappears entirely (not counted, not switched by room actions,
  an area with only hidden lights gets no room card). A hidden
  member of a visible group is removed from the bulb list only:
  the fixture still shows even when the hidden bulb is its only
  member (Küche shape, no more "1 Birnen"), and room toggle,
  brightness, presets and "Alles aus" still reach that bulb, so
  they never leave it behind. Visible members of a hidden group
  become fixtures themselves. No frontend change; the mock data
  now carries both hidden shapes.

## 0.2.2

- Toolchain alignment only, no UI or behaviour change: pytest now
  runs with `--strict-config --strict-markers`, the version check
  also covers `huely/frontend/package.json`, and the ruff dev
  dependency floor is raised to `>=0.17.8`.

## 0.2.1

- Test infrastructure only, no UI or behaviour change: backend tests
  migrated from unittest to pytest (fixtures, parametrize,
  pytest-asyncio for the async tests; ruff now also checks the PT
  pytest rules). pytest is a dev dependency only -- the runtime image
  still installs with `uv sync --no-dev`, so nothing extra ships.

## 0.2.0

- Live instead of polling: one backend websocket to Home Assistant
  acts as change trigger (light entities + registry updates), the
  derived state is pushed to the browser over Server-Sent Events.
  External changes -- wall switch, Hue app, HA UI -- now appear in
  about a debounce (~0.2-1 s) instead of up to 5 s later. If the
  websocket or the event stream is unhealthy, the app falls back to
  5 s polling automatically; when healthy it only revalidates every
  60 s and on visibility/focus.
- Much smaller first load: the Astryx component library is dropped
  (it contributed one card; measured -383 kB CSS, -126 kB JS,
  visually identical), and all assets plus the state payload are
  served gzip-compressed from an in-memory cache with ETag/304.
  First load drops from ~759 kB to ~80 kB on the wire.
- Repeat opens paint instantly: last known rooms hydrate from
  session storage (age-capped, revalidated immediately) and an
  inline skeleton shell covers the very first paint.
- Backend: singleflight state renders (one template render serves
  every reader), derived+serialized state cached with hash compare
  so unchanged state is never re-pushed, slider bursts coalesce
  latest-wins instead of queueing stale values, plans are computed
  inside the action lock, Kelvin capability cache, split HTTP
  timeouts with keep-alive, honest 502/503 when HA is unreachable,
  no docs/openapi endpoints, unknown /api paths answer JSON 404.
- Small touches: tiny haptic tick on toggles/presets where the
  device supports it, colour-wheel handle moves via transform.

## 0.1.2

- Snappy: taps and sliders now paint instantly (optimistic UI)
  instead of waiting for Home Assistant plus a full state reload.
  Sliders and the colour wheel send live while dragging, throttled,
  with the final value always delivered.
- Room actions batch lamps with identical settings into a single
  Home Assistant service call and dispatch the rest concurrently
  instead of sequentially per bulb; shared HTTP connection, short
  state cache, immutable asset caching, 5 s polling.

## 0.1.1

- Tighter corner radius: cards and buttons now use 16 px instead
  of Climara's 24 px, which looked too large on Huely's wide room
  cards. Pills stay fully round, icon buttons stay circles.

## 0.1.0

- First release. Rooms come from Home Assistant areas, lamps/groups
  from light entities with members, individual bulbs expand inline --
  the Home Assistant setup defines the structure, no mapping config.
- Overview with every room at a glance: toggle and brightness slider
  directly on the card, "Alles aus" for the whole home.
- Room toggle switches everything off or restores the last state;
  room brightness scales all on-lamps proportionally.
- Three editable scene presets (name, colour temperature,
  brightness) in the settings; applying one pulls colour lamps to
  white at the preset Kelvin value.
- Reusable colour screen per group or single bulb: colour wheel,
  swatches, brightness, colour temperature, back to white.
- Unavailable lamps are dimmed and honest: controls disabled, room
  actions skip them and say so, no invented state.
- Resilient polling like Climara: silent retries, last data stays,
  error banner only after repeated failures.
