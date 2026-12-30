"""Deterministic performance budget check (see AGENTS.md / DESIGN.md).

Run before every push that touches UI or API:
    python3 scripts/perf_check.py

Stdlib only in this process. The mock-state check re-invokes this
file with the project venv python (huely/.venv, created by uv sync)
because importing the app needs its dependencies; without a venv
that one check is skipped, everything else still runs.

Generous thresholds on purpose: this catches regressions of kind
(bundle doubling, payload bloat, lost batching), not noise.
Exit code is non-zero when any check fails.

Shipped-static bundle budget counts the initial load only:
index.html plus the assets it references (and chunk filenames
referenced inside those referenced JS files). Snapshot pushes
cannot delete files, so superseded hashed bundles accumulate
unreferenced in the remote huely/app/static; counting them would
fail CI on bytes no browser ever loads. Unreferenced stale files
are reported as a WARN (count and size) instead of failing, and
the Dockerfile prunes them from the shipped image. The fresh
frontend/dist build is clean by construction, so it is still
counted in full.
"""
import gzip
import json
import os
import pathlib
import re
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
BUNDLE_BUDGET = 100_000  # bytes, gzip, index + JS + CSS
STATE_BODY_BUDGET = 16_000  # bytes, mock state JSON
STATE_GZ_BUDGET = 4_000  # bytes, mock state gzip
STATE_RENDER_BUDGET_MS = 50.0  # median mock refresh, generous

results = []
warnings = []


def check(name, ok, detail):
    results.append((name, ok, detail))


def gzip_size(path):
    return len(gzip.compress(path.read_bytes(), 9))


def bundle_gzip(directory, files=None):
    if files is None:
        files = [p for p in sorted(directory.rglob("*")) if p.is_file()]
    total = sum(gzip_size(p) for p in files)
    parts = ", ".join(f"{p.name} {gzip_size(p)} B" for p in files)
    return total, parts


def referenced_files(directory):
    """Initial load: index.html + assets it references, transitively.

    Assets named inside a referenced JS file (lazy chunks) count
    too. Returns (referenced, stale, missing) path lists.
    """
    index = directory / "index.html"
    all_files = [p for p in sorted(directory.rglob("*")) if p.is_file()]
    if not index.is_file():
        return [], all_files, [index]
    referenced = [index.resolve()]
    missing = []
    html = index.read_text(errors="ignore")
    for ref in re.findall(r"""(?:src|href)\s*=\s*["']([^"']+)["']""", html):
        ref = ref.split("?", 1)[0].split("#", 1)[0]
        if not ref or "://" in ref or ref.startswith(("data:", "//")):
            continue
        path = (directory / ref.lstrip("./").lstrip("/")).resolve()
        if path.is_file():
            if path not in referenced:
                referenced.append(path)
        elif path not in missing:
            missing.append(path)
    # Chunk filenames referenced inside referenced JS, to a fixpoint.
    changed = True
    while changed:
        changed = False
        texts = [
            p.read_text(errors="ignore")
            for p in referenced
            if p.suffix == ".js"
        ]
        for path in all_files:
            if path not in referenced and any(
                path.name in text for text in texts
            ):
                referenced.append(path)
                changed = True
    referenced = sorted(referenced)
    stale = [p for p in all_files if p.resolve() not in referenced]
    return referenced, stale, missing


def check_bundles():
    static = ROOT / "huely/app/static"
    referenced, stale, missing = referenced_files(static)
    total, parts = bundle_gzip(static, referenced)
    if missing:
        names = ", ".join(p.name for p in missing)
        check(
            "bundle gzip (shipped static)",
            False,
            f"index.html references missing file(s): {names}",
        )
    else:
        check(
            "bundle gzip (shipped static, referenced only)",
            total <= BUNDLE_BUDGET,
            f"{total} B <= {BUNDLE_BUDGET} B ({parts})",
        )
    if stale:
        raw = sum(p.stat().st_size for p in stale)
        gz = sum(gzip_size(p) for p in stale)
        names = ", ".join(p.name for p in stale)
        warnings.append(
            f"stale unreferenced static file(s): {len(stale)} file(s), "
            f"{raw} B raw / {gz} B gzip ({names}) -- not counted "
            f"against the bundle budget (snapshot pushes cannot "
            f"delete; the Dockerfile prunes them from the image)"
        )
    dist = ROOT / "huely/frontend/dist"
    if dist.is_dir():
        total, parts = bundle_gzip(dist)
        check(
            "bundle gzip (fresh frontend build)",
            total <= BUNDLE_BUDGET,
            f"{total} B <= {BUNDLE_BUDGET} B ({parts})",
        )
    else:
        check("bundle gzip (fresh frontend build)", None, "no dist/, skipped")


def read(path):
    return (ROOT / path).read_text()


def check_static_invariants():
    main = read("huely/app/main.py")
    jsx = read("huely/frontend/src/main.jsx")
    logic = read("huely/frontend/src/logic.js")
    css = read("huely/frontend/src/styles.css")

    check(
        "one pooled HTTP client",
        main.count("httpx.AsyncClient(") == 1 and "keepalive" in main,
        f"{main.count('httpx.AsyncClient(')} AsyncClient construction(s)",
    )
    check(
        "batched entity_id list + parallel dispatch",
        "def batch_plan" in main and "asyncio.gather" in main,
        "batch_plan groups identical settings, run_plan gathers",
    )
    check(
        "singleflight + latest-wins",
        "class StateStore" in main and "class LatestWins" in main,
        "StateStore singleflights renders, LatestWins coalesces bursts",
    )
    check(
        "gzip + ETag + immutable assets",
        "gzip.compress" in main and "ETag" in main and "immutable" in main,
        "assets pre-gzipped/immutable, state ETag/304",
    )
    check(
        "SSE push, polling fallback only",
        "EventSource" in jsx and "60000" in logic and "5000" in logic,
        "SSE healthy = 60 s safety poll, unhealthy = 5 s fallback",
    )
    check(
        "instant start + optimistic guard + live throttle",
        "sessionStorage" in jsx and "<600" in jsx and "<200" in jsx,
        "sessionStorage hydrate, 600 ms guard, 200 ms (~5/s) throttle",
    )
    blurs = css.count("backdrop-filter")
    check(
        "no expensive paint",
        blurs <= 1,
        f"{blurs} backdrop-filter use(s), small glass circles only",
    )
    shebangs = [
        p.name
        for p in sorted((ROOT / "scripts").glob("*.py"))
        if p.read_text().startswith("#!")
    ]
    check(
        "no shebang scripts (EXE001)",
        not shebangs,
        f"shebang in {shebangs}" if shebangs else "scripts run via python3",
    )


def mock_state_child():
    """Runs under the venv python: measure mock state, print JSON."""
    import asyncio
    import statistics
    import time

    sys.path.insert(0, str(ROOT / "huely"))
    from app import main

    async def measure():
        times = []
        for _ in range(20):
            main.store.mark_dirty()
            start = time.perf_counter()
            await main.store.refresh(force=True)
            times.append((time.perf_counter() - start) * 1000)
        plan = [
            {"entity_id": f"light.x{i}", "service": "turn_on",
             "data": {"brightness": 128}}
            for i in range(8)
        ]
        batched = main.batch_plan(plan)
        return {
            "body": len(main.store.body),
            "body_gz": len(main.store.body_gz),
            "median_ms": round(statistics.median(times), 2),
            "batch_calls": len(batched),
            "batch_entities": len(batched[0]["entity_id"]) if batched else 0,
        }

    print(json.dumps(asyncio.run(measure())))


def check_mock_state():
    venv_python = ROOT / "huely/.venv/bin/python"
    if not venv_python.exists():
        check("mock state payload/latency", None, "no huely/.venv, skipped")
        return
    env = dict(os.environ, MOCK_MODE="1", HUELY_PERF_CHILD="1")
    with tempfile.TemporaryDirectory() as tmp:
        env["STATE_FILE"] = str(pathlib.Path(tmp) / "state.json")
        proc = subprocess.run(
            [str(venv_python), str(pathlib.Path(__file__).resolve())],
            capture_output=True, text=True, timeout=30, env=env, check=False,
        )
    if proc.returncode != 0:
        check("mock state payload/latency", False,
              f"child failed: {proc.stderr.strip()[-300:]}")
        return
    data = json.loads(proc.stdout.strip().splitlines()[-1])
    check(
        "mock state payload",
        data["body"] <= STATE_BODY_BUDGET and data["body_gz"] <= STATE_GZ_BUDGET,
        f"{data['body']} B raw / {data['body_gz']} B gzip "
        f"(budgets {STATE_BODY_BUDGET} / {STATE_GZ_BUDGET})",
    )
    check(
        "mock state render latency",
        data["median_ms"] <= STATE_RENDER_BUDGET_MS,
        f"median {data['median_ms']} ms <= {STATE_RENDER_BUDGET_MS} ms",
    )
    check(
        "batching: 8 identical lamps = 1 call",
        data["batch_calls"] == 1 and data["batch_entities"] == 8,
        f"{data['batch_calls']} call(s), {data['batch_entities']} entity_ids",
    )


def main():
    if os.environ.get("HUELY_PERF_CHILD") == "1":
        mock_state_child()
        return 0
    check_bundles()
    check_static_invariants()
    check_mock_state()
    failed = 0
    for name, ok, detail in results:
        label = "SKIP" if ok is None else "PASS" if ok else "FAIL"
        failed += ok is False
        print(f"{label}  {name}: {detail}")
    for warning in warnings:
        print(f"WARN  {warning}")
    print(f"\n{len(results) - failed}/{len(results)} checks ok"
          + (f", {failed} FAILED" if failed else ""))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
