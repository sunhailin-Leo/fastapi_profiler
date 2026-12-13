"""Exercise profiler teardown through the actual FastAPI ASGI lifespan."""

import asyncio
import tracemalloc
from contextlib import asynccontextmanager
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from fastapi_profiler import MemoryProfilerMiddleware

DASHBOARD = "/__memory_profiler__"
TOKEN = "dummy-token-for-memory-lifespan-tests"
HEADERS = {"Authorization": f"Bearer {TOKEN}"}


def _make_app(snapshot_dir, custom_lifespan, events):
    @asynccontextmanager
    async def lifespan(_app):
        events.append("entered")
        try:
            yield
        finally:
            events.append("exited")

    app = FastAPI(lifespan=lifespan) if custom_lifespan else FastAPI()
    app.add_middleware(
        MemoryProfilerMiddleware,
        server_app=app,
        dashboard_token=TOKEN,
        snapshot_dir=str(snapshot_dir),
    )

    @app.get("/allocate")
    def allocate():
        allocation = bytearray(1024 * 32)
        return {"size": len(allocation)}

    return app


@pytest.mark.parametrize("custom_lifespan", [False, True])
def test_asgi_shutdown_stops_tracemalloc(tmp_path, custom_lifespan):
    events = []
    app = _make_app(tmp_path, custom_lifespan, events)
    try:
        with TestClient(app, headers=HEADERS) as client:
            response = client.post(f"{DASHBOARD}/tracemalloc/start", json={"frames": 1})
            assert response.status_code == 200
            assert response.json()["running"] is True
            assert tracemalloc.is_tracing()
        assert not tracemalloc.is_tracing()
        assert events == (["entered", "exited"] if custom_lifespan else [])
    finally:
        if tracemalloc.is_tracing():
            tracemalloc.stop()


@pytest.mark.parametrize("custom_lifespan", [False, True])
def test_asgi_shutdown_finalises_readable_memray_capture(tmp_path, custom_lifespan):
    memray = pytest.importorskip("memray")
    events = []
    app = _make_app(tmp_path, custom_lifespan, events)
    with TestClient(app, headers=HEADERS) as client:
        response = client.post(f"{DASHBOARD}/memray/start")
        assert response.status_code == 200, response.text
        capture = Path(response.json()["output_path"])
        assert capture.parent == tmp_path
        assert capture.suffix == ".bin"
        assert client.get("/allocate").json()["size"] == 32768
        # Deliberately leave the capture running; lifespan must close it.
    with memray.FileReader(str(capture)) as reader:
        assert reader.metadata.total_allocations > 0
        assert list(reader.get_high_watermark_allocation_records())
    assert events == (["entered", "exited"] if custom_lifespan else [])


def test_unstarted_profiler_does_not_stop_host_tracemalloc(tmp_path):
    app = _make_app(tmp_path, True, [])
    tracemalloc.start(1)
    try:
        with TestClient(app, headers=HEADERS) as client:
            assert client.get(f"{DASHBOARD}/tracemalloc/status").json()["running"]
        assert tracemalloc.is_tracing()
    finally:
        tracemalloc.stop()


def test_explicit_cleanup_is_safe_to_repeat(tmp_path):
    app = FastAPI()
    profiler = MemoryProfilerMiddleware(
        app, snapshot_dir=str(tmp_path), autostart_tracemalloc=True
    )
    try:
        assert tracemalloc.is_tracing()
        asyncio.run(profiler.aclose())
        asyncio.run(profiler.aclose())
        assert not tracemalloc.is_tracing()
    finally:
        if tracemalloc.is_tracing():
            tracemalloc.stop()
