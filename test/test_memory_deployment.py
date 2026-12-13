"""Deployment and workload limits of the memory control plane."""

import asyncio
import os
import threading
from pathlib import Path

import httpx
from fastapi import FastAPI
from fastapi.testclient import TestClient

from fastapi_profiler import (
    MemoryProfilerMiddleware,
    PyInstrumentProfilerMiddleware,
    TracemallocProfiler,
)

TOKEN = "dummy-token-for-memory-deployment-tests"
HEADERS = {"Authorization": f"Bearer {TOKEN}"}
DASHBOARD = "/diagnostics/memory"


def _app(tmp_path, **profiler_options):
    app = FastAPI()
    app.add_middleware(
        MemoryProfilerMiddleware,
        server_app=app,
        dashboard_token=TOKEN,
        snapshot_dir=str(tmp_path),
        memory_dashboard_path=DASHBOARD,
        **profiler_options,
    )

    @app.get("/health")
    async def health():
        return {"ok": True}

    return app


def test_proxy_root_path_keeps_dashboard_private(tmp_path):
    with TestClient(_app(tmp_path), root_path="/proxy") as client:
        dashboard = f"/proxy{DASHBOARD}"
        unauthenticated = client.get(f"{dashboard}/status")
        assert unauthenticated.status_code == 401
        assert unauthenticated.headers["cache-control"] == "no-store"
        response = client.get(f"{dashboard}/status", headers=HEADERS)
        assert response.status_code == 200
        assert response.headers["cache-control"] == "no-store"
        assert response.json()["pid"] == os.getpid()
        assert client.get("/proxy/health").json() == {"ok": True}


def test_existing_cpu_profiler_works_alongside_memory_dashboard(tmp_path):
    app = _app(tmp_path)
    app.add_middleware(
        PyInstrumentProfilerMiddleware,
        server_app=app,
        is_print_each_request=False,
    )
    with TestClient(app, headers=HEADERS) as client:
        assert client.get("/health").json() == {"ok": True}
        assert client.get(f"{DASHBOARD}/status").status_code == 200


def test_snapshot_history_is_bounded_but_files_are_kept(tmp_path):
    app = _app(tmp_path, max_retained_snapshots=2)
    with TestClient(app, headers=HEADERS) as client:
        assert client.post(f"{DASHBOARD}/tracemalloc/start", json={"frames": 1}).is_success
        captures = []
        for _ in range(3):
            response = client.post(f"{DASHBOARD}/tracemalloc/snapshot")
            assert response.is_success
            captures.append(response.json())
        listed = client.get(f"{DASHBOARD}/tracemalloc/snapshots").json()["snapshots"]
        assert [entry["snapshot_id"] for entry in listed] == [
            entry["snapshot_id"] for entry in captures[-2:]
        ]
        assert all(Path(entry["file_path"]).is_file() for entry in captures)
        comparison = client.post(f"{DASHBOARD}/tracemalloc/compare").json()
        assert (comparison["snapshot_a"], comparison["snapshot_b"]) == tuple(
            entry["snapshot_id"] for entry in captures[-2:]
        )
        assert client.post(
            f"{DASHBOARD}/tracemalloc/compare",
            json={
                "snapshot_a": captures[0]["snapshot_id"],
                "snapshot_b": captures[-1]["snapshot_id"],
            },
        ).status_code == 404


def test_slow_snapshot_does_not_block_requests_or_queue_more_captures(
    tmp_path, monkeypatch
):
    slow_started = threading.Event()
    release_slow = threading.Event()

    def slow_snapshot(self, top=None):
        slow_started.set()
        assert release_slow.wait(5), "snapshot blocked the event loop"
        return {"snapshot_id": "test"}

    monkeypatch.setattr(TracemallocProfiler, "snapshot", slow_snapshot)

    async def check():
        transport = httpx.ASGITransport(app=_app(tmp_path))
        async with httpx.AsyncClient(
            transport=transport, base_url="http://test", headers=HEADERS
        ) as client:
            snapshot = asyncio.create_task(client.post(f"{DASHBOARD}/tracemalloc/snapshot"))
            try:
                async def wait_until_started():
                    while not slow_started.is_set():
                        await asyncio.sleep(0.01)

                await asyncio.wait_for(wait_until_started(), timeout=3)
                health = await asyncio.wait_for(client.get("/health"), timeout=3)
                assert health.json() == {"ok": True}
                compare = await client.post(f"{DASHBOARD}/tracemalloc/compare")
                assert compare.status_code == 409
                assert compare.headers["cache-control"] == "no-store"
                assert not snapshot.done()
            finally:
                release_slow.set()
                await snapshot
            assert snapshot.result().json() == {"snapshot_id": "test"}

    asyncio.run(check())
