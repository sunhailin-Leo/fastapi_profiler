<h1 align="center">fastapi_profiler</h1>
<p align="center">
    <em>A FastAPI Middleware of joerick/pyinstrument to check your service performance.</em>
</p>
<p align="center">
    <a href="https://codecov.io/gh/sunhailin-Leo/fastapi_profiler">
        <img src="https://codecov.io/gh/sunhailin-Leo/fastapi_profiler/branch/main/graph/badge.svg" alt="Codecov">
    </a>
    <a href="https://img.shields.io/pypi/v/fastapi_profiler">
        <img src="https://img.shields.io/pypi/v/fastapi_profiler.svg" alt="Package version">
    </a>
    <a href="https://pypi.org/project/fastapi_profiler/">
        <img src="https://img.shields.io/pypi/pyversions/fastapi_profiler.svg?colorB=brightgreen" alt="PyPI - Python Version">
    </a>
</p>

<p align="center">
    <a href="https://pypi.org/project/fastapi_profiler">
        <img src="https://img.shields.io/pypi/format/fastapi_profiler.svg" alt="PyPI - Format">
    </a>
    <a href="https://github.com/sunhailin-LEO/fastapi_profiler/pulls">
        <img src="https://img.shields.io/badge/contributions-welcome-brightgreen.svg?style=flat" alt="Contributions welcome">
    </a>
    <a href="https://opensource.org/licenses/MIT">
        <img src="https://img.shields.io/badge/License-MIT-brightgreen.svg" alt="License">
    </a>
</p>

## 📣 Info

A FastAPI Middleware of [pyinstrument](https://github.com/joerick/pyinstrument) to check your service code performance.  
Supports per-request profiling, sampling rate control, structured JSON logging, a built-in Web UI Dashboard, per-route profile history, runtime enable/disable, and request statistics aggregation (p95/p99).

## 🔰 Installation

**Use uv (recommended)**
```shell
$ uv add fastapi_profiler
```

**Use pip**
```shell
$ pip install fastapi_profiler -U
```

## 📝 Quick Start

```python
import uvicorn
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi_profiler import PyInstrumentProfilerMiddleware

app = FastAPI()
app.add_middleware(PyInstrumentProfilerMiddleware)

@app.get("/test")
async def normal_request():
    return JSONResponse({"retMsg": "Hello World!"})

if __name__ == "__main__":
    uvicorn.run(app=app, host="0.0.0.0", port=8080, workers=1)
```

## ⚙️ Configuration Reference

All parameters are passed as keyword arguments to `add_middleware()`.

### Core Parameters

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `server_app` | `FastAPI \| None` | `None` | Pass the FastAPI app instance to register a shutdown handler that writes file-based output automatically. Required for `html`, `prof`, `json`, `speedscope` output types. |
| `profiler_output_type` | `str` | `"text"` | Output format. One of `"text"`, `"html"`, `"prof"`, `"json"`, `"speedscope"`. |
| `is_print_each_request` | `bool` | `True` | Print/log the profile summary after every request. |
| `profiler_interval` | `float` | `0.0001` | pyinstrument sampling interval in seconds. |
| `async_mode` | `str` | `"enabled"` | pyinstrument async mode. |
| `html_file_name` | `str \| None` | `"./fastapi-profiler.html"` | Output file name for `html` type. |
| `prof_file_name` | `str \| None` | `"./fastapi-profiler.prof"` | Output file name for `prof`, `json`, and `speedscope` types. |
| `open_in_browser` | `bool` | `False` | Automatically open the HTML report in a browser on shutdown. |
| `filter_paths` | `list[str] \| None` | `None` | List of URL path prefixes to skip profiling entirely (e.g. `["/health", "/metrics"]`). |

### 1.5.0 New Parameters

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `slow_request_threshold_ms` | `float` | `0` | Only emit profile output when request duration exceeds this value in milliseconds. `0` means always emit. |
| `profiler_sample_rate` | `float` | `1.0` | Fraction of requests to profile (`0.0` – `1.0`). Useful for reducing overhead in production. |
| `always_profile_errors` | `bool` | `True` | Always profile 5xx responses regardless of `profiler_sample_rate` or `slow_request_threshold_ms`. |
| `log_format` | `str` | `"text"` | Log format for request lines. `"text"` emits a human-readable string; `"json"` emits a structured JSON object. |
| `max_profiles_per_route` | `int` | `10` | Maximum number of `ProfileRecord` objects to keep in memory per route (rolling window). |
| `enable_dashboard` | `bool` | `False` | Mount a built-in Web UI Dashboard with stats and runtime control APIs. |
| `dashboard_path` | `str` | `"/__profiler__"` | URL prefix for the dashboard. Only used when `enable_dashboard=True`. |
| `enabled` | `bool` | `True` | Master switch. When `False`, the middleware passes all requests through without profiling. Controllable at runtime via the `/config` API. |

### Memory Profiler Parameters (`MemoryProfilerMiddleware`)

The memory profiler is a **separate middleware** that runs alongside the CPU profiler.  It exposes an HTTP control plane to drive `tracemalloc` (always available) and `memray` (optional native allocator tracker).

Capture sessions are **per process**. The dashboard's combined `/status` returns
the worker PID. On a multi-worker server, separate HTTP calls can hit different
workers; use a single-worker diagnostic replica or a route pinned to one worker.
Tracemalloc capture and comparison run in the thread pool with at most one
operation per dashboard; overlapping requests receive `409`. A single snapshot
can still be expensive on a large heap, and the memory limit is a count, not
a byte limit.

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `server_app` | `FastAPI \| None` | `None` | The host application, required when mounting the HTTP dashboard. |
| `dashboard_token` | `str \| None` | `None` | Opt in to the HTTP dashboard with a bearer token of at least 32 characters. Without it, the routes are not mounted. |
| `memory_dashboard_path` | `str` | `"/__memory_profiler__"` | URL prefix where the memory profiler endpoints are mounted. |
| `snapshot_dir` | `str` | `"./mem-snapshots"` | Directory used for both tracemalloc `.snap` files and memray `.bin` files. Created on demand. |
| `max_retained_snapshots` | `int` | `4` | Recent tracemalloc snapshots kept in memory and available to list/compare (minimum 2). Older files stay on disk; manage their retention separately. |
| `tracemalloc_frames` | `int` | `25` | Default frame depth passed to `tracemalloc.start` when no explicit `frames` is supplied via HTTP. |
| `tracemalloc_top` | `int` | `20` | Default top-N size for `snapshot` / `compare` JSON responses. |
| `autostart_tracemalloc` | `bool` | `False` | Start `tracemalloc` during middleware construction so allocations from app startup are also captured. |

## 🚀 Usage Examples

### Basic — print profile to stdout

```python
app.add_middleware(PyInstrumentProfilerMiddleware)
```

### Output to HTML file

Each sampled request that exceeds the slow-request threshold writes (or
overwrites) the configured HTML file with the latest call-tree profile:

```python
app.add_middleware(
    PyInstrumentProfilerMiddleware,
    server_app=app,
    profiler_output_type="html",
    is_print_each_request=False,
    html_file_name="./fastapi-profiler.html",
)
```

> **Note:** The file is updated on every qualifying request; it always
> contains the **most recent** profile.  Use `profiler_output_type="text"`
> with `is_print_each_request=True` if you want a log entry per request.

### Sampling rate — profile only 10% of requests

```python
app.add_middleware(
    PyInstrumentProfilerMiddleware,
    server_app=app,
    profiler_sample_rate=0.1,   # Profile ~10% of requests
)
```

### Always profile errors — even with sampling disabled

```python
app.add_middleware(
    PyInstrumentProfilerMiddleware,
    server_app=app,
    profiler_sample_rate=0.0,   # Normally profile nothing...
    always_profile_errors=True, # ...but always profile 5xx responses
)
```

### Slow-request threshold — only profile requests slower than 200 ms

```python
app.add_middleware(
    PyInstrumentProfilerMiddleware,
    server_app=app,
    slow_request_threshold_ms=200,
)
```

### Structured JSON logging

```python
import logging
logging.basicConfig(level=logging.INFO, format="%(message)s")

app.add_middleware(
    PyInstrumentProfilerMiddleware,
    server_app=app,
    log_format="json",  # {"logger": "fastapi_profiler", "method": "GET", ...}
)
```

### Built-in Web UI Dashboard

```python
app.add_middleware(
    PyInstrumentProfilerMiddleware,
    server_app=app,
    enable_dashboard=True,
    dashboard_path="/__profiler__",
    filter_paths=["/__profiler__"],  # Exclude dashboard from stats
)
```

After starting the server, open `http://localhost:8080/__profiler__` in your browser.

#### Dashboard API endpoints

| Method | Path | Description |
|--------|------|-------------|
| `GET` | `/__profiler__/` | HTML dashboard UI |
| `GET` | `/__profiler__/stats` | JSON stats for all routes |
| `POST` | `/__profiler__/reset` | Clear all collected stats |
| `POST` | `/__profiler__/config` | Update runtime configuration |

**`/stats` response shape:**

```json
{
  "enabled": true,
  "sample_rate": 1.0,
  "slow_request_threshold_ms": 0,
  "routes": [
    {
      "path": "/test",
      "method": "GET",
      "count": 42,
      "error_count": 1,
      "avg_duration_ms": 3.14,
      "p95_duration_ms": 8.20,
      "p99_duration_ms": 12.50,
      "max_duration_ms": 15.00
    }
  ]
}
```

**`/config` request body (all fields optional):**

```json
{
  "enabled": false,
  "sample_rate": 0.5,
  "slow_request_threshold_ms": 200
}
```

### Runtime enable/disable

```python
app.add_middleware(
    PyInstrumentProfilerMiddleware,
    server_app=app,
    enabled=True,
    enable_dashboard=True,
)
```

Toggle profiling without restarting the server:

```shell
# Disable profiling
curl -X POST http://localhost:8080/__profiler__/config \
     -H "Content-Type: application/json" \
     -d '{"enabled": false}'

# Re-enable with 50% sampling
curl -X POST http://localhost:8080/__profiler__/config \
     -H "Content-Type: application/json" \
     -d '{"enabled": true, "sample_rate": 0.5}'
```

### Per-route profile history

```python
app.add_middleware(
    PyInstrumentProfilerMiddleware,
    server_app=app,
    enable_dashboard=True,
    max_profiles_per_route=20,  # Keep last 20 profiles per route
)
```

### All features combined

```python
app.add_middleware(
    PyInstrumentProfilerMiddleware,
    server_app=app,
    # Sampling & thresholds
    profiler_sample_rate=0.5,
    always_profile_errors=True,
    slow_request_threshold_ms=100,
    # Logging
    is_print_each_request=True,
    log_format="json",
    # Dashboard & stats
    enable_dashboard=True,
    dashboard_path="/__profiler__",
    max_profiles_per_route=10,
    filter_paths=["/__profiler__"],
    # Runtime toggle
    enabled=True,
)
```

### Memory profiling — tracemalloc + memray via HTTP

Set a randomly generated secret before starting your app. For local development, generate one with `python -c 'import secrets; print(secrets.token_urlsafe(32))'` and supply it as `FASTAPI_PROFILER_TOKEN` to the app and client. In deployments, inject the token through your secret manager.

The memory dashboard is disabled by default. Supply the token to enable its HTTP control plane:

```python
import os

from fastapi import FastAPI
from fastapi_profiler import MemoryProfilerMiddleware, PyInstrumentProfilerMiddleware

app = FastAPI()
# CPU profiling stays active; its dashboard is disabled in this example.
app.add_middleware(
    PyInstrumentProfilerMiddleware,
    server_app=app,
    enable_dashboard=False,
    filter_paths=["/__memory_profiler__"],
)
# Memory profiler (new, independent)
app.add_middleware(
    MemoryProfilerMiddleware,
    server_app=app,
    dashboard_token=os.environ["FASTAPI_PROFILER_TOKEN"],
    snapshot_dir="./mem-snapshots",
    autostart_tracemalloc=False,
)
```

Normal ASGI shutdown finalises an active Memray session and stops tracemalloc
started by this middleware, including when you supply a custom FastAPI
`lifespan`. If you instantiate the middleware yourself and manage teardown
explicitly, you can also `await profiler.aclose()` in your lifespan's
`finally` block. Calling it more than once is safe. Force-killing the
process is not a graceful shutdown and may leave a capture incomplete.

Drive it with `curl` on a local/private connection:

```shell
# tracemalloc — Python-level allocations, always available
curl -H "Authorization: Bearer $FASTAPI_PROFILER_TOKEN" -XPOST localhost:8080/__memory_profiler__/tracemalloc/start \
     -H "Content-Type: application/json" -d '{"frames": 25}'
curl -H "Authorization: Bearer $FASTAPI_PROFILER_TOKEN" -XPOST localhost:8080/__memory_profiler__/tracemalloc/snapshot \
     -H "Content-Type: application/json" -d '{"top": 20}'
# ...exercise traffic...
curl -H "Authorization: Bearer $FASTAPI_PROFILER_TOKEN" -XPOST localhost:8080/__memory_profiler__/tracemalloc/snapshot
curl -H "Authorization: Bearer $FASTAPI_PROFILER_TOKEN" -XPOST localhost:8080/__memory_profiler__/tracemalloc/compare \
     -H "Content-Type: application/json" -d '{"top": 20}'
curl -H "Authorization: Bearer $FASTAPI_PROFILER_TOKEN" -XPOST localhost:8080/__memory_profiler__/tracemalloc/stop

# memray — native + Python allocations, dumps a .bin file
# Install with:  pip install 'fastapi_profiler[memray]'   (Linux/macOS only)
curl -H "Authorization: Bearer $FASTAPI_PROFILER_TOKEN" -XPOST localhost:8080/__memory_profiler__/memray/start \
     -H "Content-Type: application/json" -d '{"native": true}'
# ...exercise traffic...
curl -H "Authorization: Bearer $FASTAPI_PROFILER_TOKEN" -XPOST localhost:8080/__memory_profiler__/memray/stop
# → render the resulting .bin with the memray CLI:
memray flamegraph ./mem-snapshots/memray-<id>.bin
memray tree       ./mem-snapshots/memray-<id>.bin
memray stats      ./mem-snapshots/memray-<id>.bin
```

#### Memory Profiler API endpoints

| Method | Path | Description |
|--------|------|-------------|
| `GET`  | `/__memory_profiler__/` | HTML index with usage hints |
| `GET`  | `/__memory_profiler__/status` | Combined status of both profilers |
| `GET`  | `/__memory_profiler__/tracemalloc/status` | tracemalloc state (running, frames, traced memory) |
| `POST` | `/__memory_profiler__/tracemalloc/start` | Body: `{"frames": int?}` |
| `POST` | `/__memory_profiler__/tracemalloc/stop` | Stop and clear in-memory snapshots |
| `POST` | `/__memory_profiler__/tracemalloc/snapshot` | Body: `{"top": int?}` — dumps a `.snap` file and returns top-N stats |
| `POST` | `/__memory_profiler__/tracemalloc/compare` | Body: `{"top": int?, "snapshot_a": str?, "snapshot_b": str?}` — defaults to last two snapshots |
| `GET`  | `/__memory_profiler__/tracemalloc/snapshots` | List captured snapshot ids and file paths |
| `GET`  | `/__memory_profiler__/memray/status` | memray availability + current session |
| `POST` | `/__memory_profiler__/memray/start` | Body: `{"native": bool?, "follow_fork": bool?, "trace_python_allocators": bool?}` |
| `POST` | `/__memory_profiler__/memray/stop` | Finalise the `.bin` capture file |

> **Security note:** only the memory dashboard checks `FASTAPI_PROFILER_TOKEN`. Keep it on a private network, use TLS for remote access, and restrict access to capture files. The CPU dashboard has no built-in authentication; if you enable it, bind it to localhost or put it behind an authenticated private proxy. Never expose it directly to the public internet. `filter_paths` excludes requests from CPU profiling; it is not access control. The memory dashboard generates capture filenames under `snapshot_dir`; HTTP clients cannot supply filesystem paths.

> **memray availability:** the `memray` extra is a soft dependency. When it is missing or you are on Windows, `/memray/start` returns `503` with a clear `availability` payload; `/memray/status` always works. Install with `pip install 'fastapi_profiler[memray]'`.

## 📂 Example Files

| File | Description |
|------|-------------|
| [`fastapi_example.py`](example/fastapi_example.py) | Minimal setup — print to stdout |
| [`fastapi_to_html_example.py`](example/fastapi_to_html_example.py) | Output to HTML file |
| [`fastapi_to_json_example.py`](example/fastapi_to_json_example.py) | Output to JSON file |
| [`fastapi_to_prof_example.py`](example/fastapi_to_prof_example.py) | Output to `.prof` file |
| [`fastapi_to_speedscope_example.py`](example/fastapi_to_speedscope_example.py) | Output to Speedscope JSON |
| [`fastapi_sampling_rate_example.py`](example/fastapi_sampling_rate_example.py) | Sampling rate control |
| [`fastapi_always_profile_errors_example.py`](example/fastapi_always_profile_errors_example.py) | Always profile 5xx errors |
| [`fastapi_json_logging_example.py`](example/fastapi_json_logging_example.py) | Structured JSON logging |
| [`fastapi_stats_dashboard_example.py`](example/fastapi_stats_dashboard_example.py) | Web UI Dashboard + stats API |
| [`fastapi_per_route_history_example.py`](example/fastapi_per_route_history_example.py) | Per-route profile history |
| [`fastapi_runtime_toggle_example.py`](example/fastapi_runtime_toggle_example.py) | Runtime enable/disable |
| [`fastapi_full_features_example.py`](example/fastapi_full_features_example.py) | All features combined |
| [`fastapi_memory_profiler_example.py`](example/fastapi_memory_profiler_example.py) | Memory profiler (tracemalloc + memray) via HTTP control plane |

## ⛏ Development

### Setup

This project is managed with [uv](https://github.com/astral-sh/uv). Install all dependencies (including dev tools) with:

```shell
$ uv sync --group dev
```

### Common Tasks

Use `make` (Linux/macOS) or `make.bat` (Windows) for common development tasks:

| Command | Description |
|---|---|
| `make install` | Install all dependencies |
| `make lint` | Run ruff + flake8 linters |
| `make typecheck` | Run ty type checker |
| `make test` | Run pytest with coverage |
| `make check` | Run lint + typecheck + test |
| `make build` | Build distribution packages |
| `make clean` | Remove build artifacts |

### Releasing

For a normal release, run CI on the exact commit, confirm the package version
and its changelog entry, then push the matching `vX.Y.Z` tag. The
[release workflow](.github/workflows/release.yml) builds the wheel and source
archive, publishes them to PyPI, then creates the GitHub Release.
`make build` only builds locally. Do not combine the tag workflow with
`make publish`, `make.bat publish`, or `python setup.py publish`; those
legacy commands upload to PyPI directly.

### Code Style

This project uses the following tools to ensure code quality:

- **[ruff](https://github.com/astral-sh/ruff)** — fast linter and formatter
- **[flake8](http://flake8.pycqa.org/en/latest/index.html)** — style guide enforcement
- **[ty](https://github.com/astral-sh/ty)** — fast Python type checker
- **[Codecov](https://codecov.io/)** — test coverage reporting

### CI

GitHub Actions runs the full matrix across Python **3.8 – 3.14** on Ubuntu, macOS, and Windows.

## Compare two performance runs locally

Use a local or isolated instance with **one worker**. Keep the CPU dashboard
off public interfaces. For each revision:

1. Start the app with the same interpreter and profiler settings.
2. Warm up with the same workload. Stop sending traffic and wait for all
   in-flight requests to finish, then call `POST /__profiler__/reset`.
3. Run the same request mix, input data, concurrency, and planned request
   count. When the load finishes and the worker is idle again, save the
   `GET /__profiler__/stats` response as `baseline-stats.json` or
   `candidate-stats.json`.

```bash
fastapi-profiler compare baseline-stats.json candidate-stats.json > comparison.md
fastapi-profiler compare baseline-stats.json candidate-stats.json --route 'POST /predict'
```

`--route` matches the exact exported method and path, including case. If a
route is present in only one export, the report says which; if neither export
contains it, the command exits with an input error. This filter applies to
request timing only, not to the optional profile or memory files.

Mean latency and error rate include all recorded requests since startup or
reset. p95/p99 use only the last 1,000 observations per route per worker.
For longer runs, keep the final workload phase comparable: a change in the
last 1,000 requests can move p99 without moving the overall mean. A comparison
with 100 or fewer requests on either side is flagged because p99 for that side
is just the maximum. Larger counts don't guarantee a stable percentile.

For more detail, use `profiler_output_type="json"` to collect comparable
Pyinstrument sessions. Use the same route and workload phase, and save or copy
each export before running the next workload. You can also supply the JSON
returned by the tracemalloc snapshot endpoint in versions with the memory
dashboard (not the binary snapshot file):

```bash
fastapi-profiler compare baseline-stats.json candidate-stats.json \
  --base-profile baseline-profile.json --candidate-profile candidate-profile.json \
  --base-memory baseline-memory.json --candidate-memory candidate-memory.json \
  > comparison.md
```

Use `--base-source-root` and `--candidate-source-root` if the two checkouts use
different absolute paths. The report shows the largest p95 increases first and
lists routes missing from either capture separately. The hottest frame changes
are estimates from the exported visible stack, not measured CPU consumption or
a claim about the cause of a regression. Tracemalloc measures Python allocations
rather than process RSS. Capture multiple comparable runs before drawing
conclusions. A slowdown does **not** change the exit code; invalid inputs do.
The command performs no network calls and does not read binary profile artifacts.
Review route and source path labels before sharing a report.


## 💡 Author

* [@sunhailin-Leo](https://github.com/sunhailin-Leo)

## 📃 License

MIT [©sunhailin-Leo](https://github.com/sunhailin-Leo)
