# Huely

Elegant, UX-first light control for Home Assistant -- the sister app of
[Climara](https://github.com/muehlbaueralex/Climara). Huely is a Home
Assistant app (add-on) with a React frontend and FastAPI backend,
served through Home Assistant Ingress and connected through the
Supervisor proxy. No long-lived token and no open port are required.

## How it works

Your Home Assistant setup defines the structure, Huely keeps no
mapping of its own:

- **Rooms** are Home Assistant areas that contain lights.
- **Lamps/groups** are light entities with members (Hue rooms/zones,
  light groups) or standalone lights -- a physical fixture is one lamp.
- **Individual bulbs** are the members of a group, shown on demand.

Keep the HA setup clean (one group per fixture, bulbs named) and the
app follows automatically.

## Features

- Every room at a glance, toggle and brightness directly on the card
- Room toggle all-off / restore last state, room brightness scales
  all on-lamps proportionally
- Three editable scene presets (name, colour temperature,
  brightness); applying one pulls colour lamps to white
- Colour screen per group or single bulb
- Honest unavailable handling, resilient polling, no scrolling on
  phones for typical setups

## Install (English)

1. In Home Assistant go to **Settings -> Apps -> Install app -> ... -> Repositories**.
2. Add this repository URL.
3. Install **Huely**, start it, and open it from the sidebar.

## Installation (Deutsch)

1. In Home Assistant **Einstellungen -> Apps -> App installieren -> ... -> Repositories** öffnen.
2. URL dieses Repositorys hinzufügen.
3. **Huely** installieren, starten und über die Seitenleiste öffnen.

## Configuration

Only `mock_mode: true` for demo data without Home Assistant control.
Presets and last room states persist in `/data/huely-state.json`.

## Updates / Aktualisierung

Huely is published as a prebuilt multi-arch image
(`ghcr.io/muehlbaueralex/huely:<version>`). Home Assistant Supervisor
compares the `version` in `huely/config.yaml` with the installed
version and offers an update when a newer version is in the
repository. No re-adding the repository and no on-device build are
needed; the image tag must match the config version, which the
GitHub Actions workflow guarantees.

Huely wird als vorgefertigtes Multi-Arch-Image veröffentlicht. Der
Supervisor vergleicht die `version` in `huely/config.yaml` mit der
installierten Version und bietet ein Update an, wenn eine neuere
Version im Repository liegt.

## Development

Frontend: React 19 + Vite + Astryx. Backend: Python FastAPI, uv.
See [STACK.md](STACK.md), [DESIGN.md](DESIGN.md) and
[CONTRIBUTING.md](CONTRIBUTING.md).

## License

MIT (c) Alexander Mühlbauer. See [LICENSE](LICENSE).
