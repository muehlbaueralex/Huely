# Changelog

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
