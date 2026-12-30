# Huely Design Conventions

Binding UI/UX rules for Huely, sister app of Climara. Every change
must follow these conventions; when a new decision is made, add it
here in the same change. UX comes first: core functions must be
easily reachable and simple to control, good looks are the cherry on
top and must never hinder use. Target quality: iOS App Store level.
No emojis anywhere in the UI — they look unprofessional; use icons.
German UI for now.

## Structure: Home Assistant defines it

- Rooms are HA areas that contain lights; areas without lights are
  hidden and appear automatically once a lamp is assigned.
- Lamps/groups are light entities with members (Hue rooms/zones,
  light groups) or standalone lights. A physical fixture is one
  lamp; its bulbs are the group members, expanded inline on demand
  (level 3), never a separate screen.
- Huely keeps no mapping configuration. If the structure looks
  wrong, the HA setup is wrong (overlapping groups, unnamed bulbs)
  and gets cleaned there, not worked around in the app. Room actions
  still act on each leaf entity only once, so overlapping groups
  never double-switch a bulb.
- Hidden entities stay hidden (0.2.3): `hidden_by` user/integration
  in HA (template `is_hidden_entity`) means Huely does not show the
  entity. A hidden fixture disappears entirely -- not counted, not
  switched by room actions; an area with only hidden lights gets no
  room card. A hidden member of a visible group is a level-3 rule
  only: it leaves the bulb list, but the fixture still shows (even
  with that single hidden member, Küche shape -- no "1 Birnen", no
  expand chevron) and room toggle/brightness/presets/"Alles aus"
  still reach the hidden bulb as a leaf, because the visible
  fixture represents it and they must never leave it behind. A
  skipped hidden bulb is reported under its fixture's name. Visible
  members of a hidden group become fixtures themselves. Hiding or
  unhiding in HA applies live (registry update re-renders state).

## Components: plain elements, no component library (since 0.2.0)

- Astryx was dropped for Huely in 0.2.0 on measured evidence
  (2026-12-29): it contributed exactly one Card, but cost 383 kB CSS
  and 126 kB JS; dropping it was visually identical except the reset
  line-height (1.43, now set on body). Climara keeps Astryx -- this
  decision is Huely-only and does not align the two apps.
- Build UI from plain elements + `styles.css`. A new dependency must
  justify its wire size against the performance budget below.

## Corner radius: one radius everywhere

- **All cards and buttons use the same corner radius: 16 px.**
  Deliberately tighter than Climara's 24 px: on Huely's wide room
  cards 24 px looked too large (decided 2026-12-29 from 12/16/18/24
  comparison screenshots). Do not "align" it back to Climara.
- Exceptions are only fully round elements: pills, chips, badges,
  toggles, sliders and the toast are fully round (999 px), circular
  icon buttons and colour dots are circles (50 %).

## Navigation: back arrow vs. close X

- Room detail and colour screen are one level below the overview:
  **back arrow at the top left** (36 × 36 px glass circle), no X.
  The colour screen is reusable — the entity (group or single bulb)
  is passed in, the screen is identical either way.
- Settings is an extra screen: **close X at the top right**, same
  glass circle, outermost element.
- The overview is the root screen: greeting, settings gear top
  right, neither back arrow nor X.
- Header is identical everywhere: 12 px top spacing, 36 px row,
  title 20 px / weight 650 / line-height 1.1, single line ellipsis.
  No screen gets its own title size or extra safe-area padding.
- Keep speaking aria-labels even when only an icon is visible.

## Overview

- Every room as a full-width row card: icon, name, status
  ("1 von 4 Lampen an · 40 %"), toggle and brightness slider
  directly on the card. Tapping the card opens the room.
- On-rooms carry a gradient in the dominant light colour; off-rooms
  are dimmed dark grey. Cards share the viewport height; if more
  rooms exist than fit, only the room list scrolls.
- One global action: "Alles aus" for the whole home, dimmed when
  nothing is on. No night mode — the presets cover it.
- Section headings are sentence case, never all caps.

## Room control semantics

- Room toggle: anything on → everything off (snapshot saved);
  everything off → restore the last state per lamp.
- Room brightness scales the on-lamps **proportionally**, preserving
  differences; off lamps stay off. From all-off the slider turns
  every reachable lamp on at that value. Scaling uses a baseline
  snapshot from the start of the gesture (0.2.6), so revised
  intermediate targets never compound against the still
  transitioning brightness.
- Sliders compute the pointer value themselves (0.2.6): a tap sets
  the exact tapped value in one commit, drag uses pointer capture.
  The native range tap animation in WKWebView (stepwise intermediate
  values) must never feed targets -- label, thumb and lamp converge.
- Three scene presets per room, one tap: Entspannen / Normal / Hell
  by default. Applying a preset is absolute (brightness for all,
  Kelvin clamped per lamp) and **pulls colour lamps to white**.
  The active preset is marked until the room is changed manually.
- Presets are global (one set for all rooms), edited in settings:
  name (editable text field), colour temperature, brightness.
  Auto-save, no save button. No per-lamp Kelvin sliders in the
  room — presets keep control simple.

## Colour

- Colour dot on every colour-capable lamp/bulb opens the colour
  screen for exactly that entity. Lamps without colour support get
  no dot.
- Colour screen: wheel with handle, swatches, brightness, colour
  temperature slider and "Auf Weiß stellen" as the way back from
  colour. Subtitle says whether it applies to the group or only
  this bulb.
- White is a mode on the colour screen (0.2.6): after "Auf Weiß
  stellen" or moving the Kelvin slider the label reads "Weiß", the
  handle sits in the wheel centre in the Kelvin colour, and no
  swatch is active. The screen syncs with external changes; it
  never keeps showing a colour the lamp no longer has.
- Light actions act on the fixture's leaf bulbs, never on a Hue
  group entity (grouped_light does not reliably apply Kelvin or
  restore colour). Toggling a lamp off snapshots brightness plus
  colour/Kelvin per leaf; toggling back on restores that snapshot
  explicitly -- off/on never resets a chosen colour to white.

## Unavailable lamps (HA standard)

- `unavailable` = not reachable, `unknown` = value unknown; never
  show an invented state.
- Unavailable lamp/group: dimmed, "Nicht verfügbar" (unknown:
  "Status unbekannt"), toggle/slider/colour dot disabled, tapping
  explains honestly ("… nicht erreichbar, Wandschalter prüfen").
- A group is only unavailable when all members are; a partially
  unavailable group stays controllable with a hint
  ("1 von 2 Birnen nicht verfügbar").
- Room actions and presets skip unavailable lamps and report them
  ("Entspannen angewendet · Esstisch nicht erreichbar"). No retry
  queue; the UI updates automatically when the lamp returns.

## Error banner, live push and polling fallback

- Position: below the greeting, above the actions. Smooth red
  gradient like the room cards
  (`linear-gradient(145deg,#5c0b0b,#3d0707 60%,#2a0505)`), 16 px
  radius, retry as circular glass icon button only
  (`aria-label="Erneut versuchen"`).
- Live push first (0.2.0): one backend websocket to HA is only a
  change trigger (light entities + registry updates, debounced
  200 ms / max 1 s); state itself is always re-rendered from the
  one template and pushed over SSE (`GET /api/events`, snapshot on
  connect, 15 s heartbeat). Never build a second state model from
  websocket diffs.
- Polling is the fallback, never removed: 5 s while SSE or the HA
  websocket is unhealthy, 60 s safety revalidation when healthy,
  immediate reload on visibility/focus/online, polling pauses while
  hidden. Silent retries with backoff, last data stays on screen,
  banner only after 3 consecutive failed loads (like Climara).
- The optimistic guard stays: a pushed/fetched state within 600 ms
  of a local action is deferred, never painted over the tap.

## Process

- **Groom every UX fix individually before implementing it.**
- **Show mock screenshot(s) before every push** and wait for
  approval. Verify in mock mode first (layout, alignment, no
  scrolling, states) so the user never has to QA layout glitches.
- Conventional Commits directly on `main`; keep `CHANGELOG.md` and
  `huely/CHANGELOG.md` identical and in sync with every version
  bump; `scripts/check_version.py` guards the version everywhere.

## Performance: snappy or it is broken

- A tap paints in the same frame (optimistic UI); network and the
  confirming state fetch happen behind it, reconciled ~0.9 s later.
  Never await a service call plus reload before showing feedback.
- Sliders and the colour wheel commit live while dragging,
  throttled to about 5 sends per second, trailing value always
  sent; the backend coalesces bursts latest-wins per slider, so a
  stale value is never queued behind a slow HA call.
- Room actions batch identical lamp settings into one HA service
  call and dispatch distinct ones concurrently — never sequentially
  per bulb. One shared HTTP client (keep-alive), singleflight state
  renders, derived+serialized state cached with hash compare and
  ETag/304; unchanged state is never re-pushed.
- Wire budget: first load <= ~100 kB gzipped total (0.2.0: ~80 kB;
  0.1.2 was 759 kB uncompressed). Assets are gzip-compressed once in
  memory at startup and served immutable; index/state are no-cache
  with ETag. Repeat opens hydrate from session storage (10 min age
  cap, immediate revalidation) behind an inline skeleton shell.
- Idle cost when push is healthy: zero state polls except the 60 s
  safety revalidation; the backend renders state only when an SSE
  client listens or a reader arrives (dirty flag otherwise).
- Targets: tap feedback < 100 ms, navigation < 100 ms, slider local
  response per frame, service dispatch < 300 ms, external change
  visible < 1.5 s (debounce + one ~10 ms template render).
