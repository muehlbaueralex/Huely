FROM ghcr.io/home-assistant/base-python:3.14-alpine3.24

# Frontend is prebuilt and committed under app/static (index.html +
# assets), so the image build needs no Node stage on the device.
# Rebuild with: cd frontend && npm ci && npm run build, then copy
# dist/index.html and dist/assets into app/static.

# uv (pinned) for fast, reproducible installs from uv.lock.
COPY --from=ghcr.io/astral-sh/uv:0.14.0 /uv /uvx /bin/

# Isolated venv: Alpine system Python is externally managed (PEP 668).
# uv sync --frozen installs exactly the locked deps into /opt/venv.
ENV VIRTUAL_ENV=/opt/venv \
    PATH="/opt/venv/bin:$PATH" \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_NO_CACHE=1
WORKDIR /app
COPY pyproject.toml uv.lock /app/
RUN uv sync --frozen --no-dev --no-install-project
COPY app /app/app
# Snapshot pushes cannot delete files, so superseded hashed bundles
# accumulate unreferenced under app/static/assets in the repo.
# Prune everything index.html (and JS chunks it references) does
# not name, so the shipped image stays clean despite repo bloat.
RUN python3 -c 'exec(chr(10).join([ \
"import os, pathlib", \
"root = pathlib.Path(os.environ.get(\"HUELY_STATIC_DIR\", \"/app/app/static\"))", \
"assets = root / \"assets\"", \
"files = [p for p in sorted(assets.rglob(\"*\")) if p.is_file()] if assets.is_dir() else []", \
"texts = [(root / \"index.html\").read_text(errors=\"ignore\")]", \
"kept = set()", \
"changed = True", \
"while changed:", \
"    changed = False", \
"    for p in files:", \
"        if p not in kept and any(p.name in t for t in texts):", \
"            kept.add(p)", \
"            changed = True", \
"            if p.suffix == \".js\":", \
"                texts.append(p.read_text(errors=\"ignore\"))", \
"for p in files:", \
"    if p not in kept:", \
"        print(\"pruning stale static asset:\", p.name)", \
"        p.unlink()", \
]))'
COPY rootfs /
RUN chmod a+x /etc/s6-overlay/s6-rc.d/huely/run
LABEL \
  io.hass.name="Huely" \
  io.hass.description="Elegant light control for Home Assistant" \
  io.hass.type="app" \
  io.hass.version="0.2.5" \
  io.hass.arch="aarch64|amd64"
EXPOSE 8099
