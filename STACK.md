# Stack

Same proven base as Climara:

- **App**: Docker-based Home Assistant app (add-on), Supervisor
  managed, UI through Ingress sidebar panel behind HA login, no
  open port, HA access through the Supervisor proxy with the
  automatically injected `SUPERVISOR_TOKEN`.
- **Backend**: Python FastAPI, dependencies via uv (`pyproject.toml`
  + `uv.lock`, `uv sync --frozen --no-dev` into `/opt/venv` in the
  image, so dev tools never ship). Tests are pytest (+ pytest-asyncio)
  under `huely/test/`, run with
  `uv run --project huely pytest huely/test`.
  One HA template render returns areas + lights with members and
  colour capabilities; service calls go to `light.turn_on/off`.
- **Frontend**: React 19 + Vite + Astryx, prebuilt and committed
  under `huely/app/static/` so the device never builds Node.
- **Publishing**: GitHub Actions builds a multi-arch image on push
  to `main` under `huely/**`, tagged with the version from
  `huely/config.yaml` plus `latest`, pushed to GHCR. Supervisor
  pulls the tag matching `version`, so bumping the version offers
  the update. Note: HA can offer a version before the image build
  finishes; wait a minute and retry.
- **CI**: frontend tests + build, backend pytest tests, ruff, version
  consistency (`scripts/check_version.py`). The workflows folder
  needs the GitHub `workflows` permission to push.
- **State**: presets and last room states in
  `/data/huely-state.json`.
