# Huely — Agent Rules

Binding for every agent (and human) working in this repository.
Huely is the sister app of Climara: a Home Assistant app (add-on)
with a React frontend and FastAPI backend, served through HA
Ingress. Target quality: iOS App Store level. UX first — core
functions easily reachable, good looks never hinder use. German UI,
no emojis in the UI.

## Read first

- **Read [DESIGN.md](DESIGN.md) before any change.** It is the
  binding UI/UX contract (structure, components, radius, navigation,
  semantics, live push, performance). When a new decision is made,
  record it in DESIGN.md in the same change.
- Also know [STACK.md](STACK.md) and [CONTRIBUTING.md](CONTRIBUTING.md).

## Process

- **Mock screenshot before push:** every visual change is verified
  in mock mode first (layout, alignment, no scrolling, states) and
  screenshot(s) are shown and approved before pushing. The user
  never QAs layout glitches.
- **Groom UX fixes individually** before implementing them — one
  decision at a time, no feature sprawl, no bundled redesigns.
- **Conventional Commits directly on `main`** (`feat:`, `fix:`,
  `perf:`, `docs:`, `chore:` …). No branches/PRs unless asked.
- **Version + changelog sync on every release:** bump the version in
  all of `huely/config.yaml`, `huely/pyproject.toml`,
  `huely/Dockerfile` (`io.hass.version`),
  `huely/frontend/package.json` (and the lockfiles), and add the
  same entry to both `CHANGELOG.md` and `huely/CHANGELOG.md` —
  the two changelogs must stay byte-identical.
  `python3 scripts/check_version.py` guards all of this; run it
  before every push.
- **Tests before every push:** backend `pytest` (`huely/test`),
  `ruff check huely/app huely/test scripts`, and the frontend tests
  (`npm test` in `huely/frontend`). All green, no exceptions.
- **Performance check before every push that touches UI or API:**
  run `python3 scripts/perf_check.py`, and record the before/after
  numbers (bundle gzip, state payload, latency) in the commit
  message or changelog entry. A regression needs a justification,
  not a shrug. See "Performance" below.
- The frontend is prebuilt into `huely/app/static` and committed on
  purpose (the image build needs no Node). After any frontend
  change: `npm run build` and copy `dist/` into `huely/app/static`.

## Push mechanics and hard limits

- **No shebang lines in scripts.** Snapshot pushes do not preserve
  the executable bit, so a shebang script arrives non-executable
  and ruff fails it with EXE001. Scripts are always invoked as
  `python3 scripts/<name>.py`.
- **`.github/workflows/` cannot be pushed by the Muse GitHub App.**
  Alexander creates/edits workflow files himself. When a workflow
  change is needed, prepare the exact diff locally, hand it over
  verbatim, and say plainly that it is not pushed yet — never claim
  CI runs something that only exists in the local copy.
- **Icon/logo are binary** (`huely/icon.png`, `huely/logo.png`):
  snapshot pushes carry UTF-8 text only, so binaries are uploaded
  manually by Alexander. Prepare the files locally and say so.
- **Stale bundles accumulate remotely.** Snapshot pushes cannot
  delete files, so superseded hashed bundles stay unreferenced in
  the remote `huely/app/static/assets` even though the local copy
  is clean (this failed CI in 0.2.4: 8 files / ~2 MB counted
  against the bundle budget). Therefore the bundle budget in
  `scripts/perf_check.py` counts the initial load only —
  `index.html` plus referenced assets (and chunks named inside
  referenced JS); unreferenced stale files print a WARN with
  count/size and never fail the check. The `huely/Dockerfile`
  prunes unreferenced files under `app/static/assets` after
  `COPY app`, so the shipped image is clean despite repo bloat.
  Do not "fix" a stale-file WARN by weakening the referenced-only
  budget, and do not count stale bytes as a perf regression.
- **Public repository — privacy is a hard rule.** No secrets, no
  tokens, no personal data, no real entity IDs, area names or
  household details in code, mock data, tests, docs or screenshots.
  Mock/test data uses generic names only. If it would identify the
  household, it does not get committed.

## Product rules (summary — DESIGN.md wins)

- **The HA setup defines the structure.** Rooms are HA areas with
  lights, lamps are light entities/groups, bulbs are group members.
  Huely keeps **no mapping configuration**; a wrong-looking
  structure is fixed in Home Assistant, never worked around in the
  app. Room actions still act on each leaf entity only once.
- **`hidden_by` is respected:** an entity hidden in HA
  (`is_hidden_entity`) does not show in Huely. A hidden fixture
  disappears entirely; a hidden member of a visible group leaves
  the bulb list only, while room actions still reach it as a leaf.
  Visible members of a hidden group become fixtures themselves.
- **Corner radius 16 px** for all cards and buttons — deliberately
  tighter than Climara's 24 px, decided from comparison
  screenshots. Do not "align" it back. Only pills/chips/toggles/
  sliders/toast are fully round, icon buttons and colour dots are
  circles.
- Plain elements + `styles.css`, **no component library**. Astryx
  was removed in 0.2.0 (see below); Climara keeping it does not
  align the two apps.

## Performance: snappy or it is broken

Measured targets: **tap feedback < 100 ms** (same frame),
**external change visible < 1 s**, **idle = 0 requests** (except
the 60 s safety revalidation). If a change cannot meet these, it
is not done.

### Interaction

- **Optimistic UI, same frame.** A tap paints immediately; network
  and the confirming state fetch happen behind it (~0.9 s reconcile).
  **Never await a POST plus reload before showing feedback.**
- **Optimistic guard:** a pushed/fetched state within 600 ms of a
  local action is deferred, never painted over the tap.
- **Sliders and the colour wheel commit live while dragging,**
  throttled to ~5 sends/second (200 ms), and the **trailing value
  is always sent**. The backend coalesces bursts **latest-wins**
  per control, so a stale value never queues behind a slow HA call.

### Backend calls

- **Batch service calls:** identical lamp settings go out as one HA
  service call with an `entity_id` list (`batch_plan`), never one
  call per bulb.
- **Parallel, not sequential:** distinct calls are dispatched
  concurrently (`asyncio.gather` in `run_plan`).
- **One pooled HTTP client** with keep-alive for all HA traffic.
  Never create a new client per call.
- **Singleflight** state renders: one render serves every reader;
  derived + serialised state is cached, hash-compared, and
  unchanged state is never re-pushed. Small payloads — internal
  fields (leaf IDs, hidden bulbs) never reach the wire.

### Live updates

- **Websocket trigger + SSE push is the path:** one backend
  websocket to HA is only a change trigger (debounced), state is
  re-rendered from the one template and pushed over SSE. Never
  build a second state model from websocket diffs.
- **Polling is fallback only:** 5 s while SSE/websocket is
  unhealthy, 60 s safety revalidation when healthy, immediate
  reload on visibility/focus/online, paused while hidden. Healthy
  push means zero idle polls.
- Slow SSE clients keep only the newest frame; reconnect backoff
  is capped with jitter.

### Wire and rendering budget

- **Initial bundle < 100 kB gzip total** (index + referenced
  JS/CSS only; stale unreferenced bundles warn, see push limits).
  `scripts/perf_check.py` enforces it. Every new dependency must
  justify its wire size against this budget before it lands.
  Lesson (2026-12-29): Astryx contributed one Card but cost
  509 kB of the 758 kB bundle (383 kB CSS + 126 kB JS); removing
  it was visually identical and brought first load to ~78 kB gzip.
  Measure, then decide — never adopt on faith.
- Assets are gzip-compressed once in memory and served
  **immutable** with far-future caching; index/state are no-cache
  with **ETag/304**.
- **Instant start:** repeat opens hydrate from `sessionStorage`
  (10 min age cap, immediate revalidation) behind an inline
  skeleton shell — no blank screen, no spinner-first paint.
- **No expensive paint:** no full-screen or large-area blur
  (`backdrop-filter` only on the small glass circles), no heavy
  shadows/animations on big surfaces. Memoise derived data and
  keep re-renders scoped; a state push must not repaint the world.

### Enforcement

`python3 scripts/perf_check.py` is deterministic and CI-fast
(< 60 s): bundle gzip budget, mock-state payload/latency, batching
and the static invariants above. Generous thresholds, PASS/FAIL
per check, non-zero exit on breach. Run it before every UI/API
push and record before/after. The behavioural side is covered by
`huely/test/test_perf.py` (singleflight, latest-wins, debounce,
backoff, gzip/ETag) — extend those tests when adding a perf
mechanism, and extend `perf_check.py` when adding a budget.
