# Huely

Elegant light control for Home Assistant. Rooms are HA areas with
lights, lamps/groups are light entities with members, individual
bulbs expand inline. No mapping configuration.

## Configuration
- `mock_mode`: run with demo data, no Home Assistant calls.

Presets (3 scenes: name, colour temperature, brightness) are edited
in the app settings and persist in /data/huely-state.json together
with the last state per room for the all-on restore.
