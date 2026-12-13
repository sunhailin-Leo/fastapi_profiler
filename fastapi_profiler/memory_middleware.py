"""ASGI middleware exposing memory profiling control endpoints.

This middleware is intentionally separate from
:class:`fastapi_profiler.profiler.PyInstrumentProfilerMiddleware`:

- CPU/wall-time profiling is per-request, sampling-based.
- Memory profiling is process-global and operator-driven (start/stop/dump
  via HTTP).

Pass-through behaviour
----------------------
The middleware does **not** profile or record per-request data.  Its only
runtime jobs are to mount the optional authenticated dashboard and to
finalise active profiling sessions at ASGI shutdown. Requests to the host
application are forwarded unchanged.

Usage
-----
.. code-block:: python

    import os

    from fastapi import FastAPI
    from fastapi_profiler import MemoryProfilerMiddleware

    app = FastAPI()
    app.add_middleware(
        MemoryProfilerMiddleware,
        server_app=app,
        dashboard_token=os.environ["FASTAPI_PROFILER_TOKEN"],
        snapshot_dir="./mem-snapshots",
        autostart_tracemalloc=False,
    )

    # Then drive it via HTTP:
    #   curl -H "Authorization: Bearer $FASTAPI_PROFILER_TOKEN" -X POST
    #       http://localhost:8080/__memory_profiler__/tracemalloc/start
"""

from __future__ import annotations

import logging
import re
from secrets import compare_digest
from typing import Awaitable, Callable

from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from fastapi_profiler.memory.memray_profiler import MemrayProfiler
from fastapi_profiler.memory.tracemalloc_profiler import TracemallocProfiler
from fastapi_profiler.memory_dashboard import create_memory_router

_LOGGER = logging.getLogger(__name__)
_TOKEN_PATTERN = re.compile(r"[A-Za-z0-9._~+/-]{32,}=*")


class _AuthorizedDashboard:
    """Protect the whole dashboard, including status and capture metadata."""

    def __init__(self, app: ASGIApp, token: str) -> None:
        self._app = app
        self._token = token.encode("ascii")

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "websocket":
            await send({"type": "websocket.close", "code": 1008})
            return
        scheme, _, credentials = Headers(scope=scope).get(
            "Authorization", ""
        ).partition(" ")
        if scheme.lower() != "bearer" or not compare_digest(
            credentials.encode("latin-1"), self._token
        ):
            response = JSONResponse(
                {"error": "Bearer authentication required"},
                status_code=401,
                headers={"WWW-Authenticate": "Bearer", "Cache-Control": "no-store"},
            )
            await response(scope, receive, send)
            return

        async def send_no_store(message: Message) -> None:
            if message["type"] == "http.response.start":
                MutableHeaders(scope=message)["Cache-Control"] = "no-store"
            await send(message)

        await self._app(scope, receive, send_no_store)


class MemoryProfilerMiddleware:
    """ASGI middleware that mounts a memory profiler control router.

    Parameters
    ----------
    app:
        The ASGI application to wrap.
    server_app:
        The host Starlette/FastAPI application, required to mount the dashboard.
    dashboard_token:
        Explicitly enable the HTTP dashboard with this bearer token, which
        must contain at least 32 token characters. Use a randomly generated
        token from configuration; the default None leaves all routes unmounted.
    memory_dashboard_path:
        URL prefix where the memory profiler endpoints are mounted
        (default ``"/__memory_profiler__"``).
    snapshot_dir:
        Directory used for both tracemalloc ``.snap`` files and memray
        ``.bin`` files (default ``"./mem-snapshots"``).
    tracemalloc_frames:
        Default frame depth passed to ``tracemalloc.start`` when the
        ``/tracemalloc/start`` endpoint is called without an explicit
        ``frames`` value.
    tracemalloc_top:
        Default top-N size for ``snapshot`` / ``compare`` responses.
    max_retained_snapshots:
        Maximum in-memory tracemalloc snapshots available for comparison.
        Older snapshot files are left on disk.
    autostart_tracemalloc:
        When True, ``tracemalloc.start`` is invoked during middleware
        construction.  Useful when you want to capture allocations from
        application startup as well.  Defaults to False so the middleware
        has zero overhead until explicitly activated.
    """

    DEFAULT_PATH = "/__memory_profiler__"
    DEFAULT_SNAPSHOT_DIR = "./mem-snapshots"

    def __init__(
        self,
        app: ASGIApp,
        *,
        server_app=None,
        dashboard_token: str | None = None,
        memory_dashboard_path: str = DEFAULT_PATH,
        snapshot_dir: str = DEFAULT_SNAPSHOT_DIR,
        tracemalloc_frames: int = TracemallocProfiler.DEFAULT_FRAMES,
        tracemalloc_top: int = TracemallocProfiler.DEFAULT_TOP,
        autostart_tracemalloc: bool = False,
        max_retained_snapshots: int = TracemallocProfiler.DEFAULT_MAX_RETAINED_SNAPSHOTS,
    ) -> None:
        self.app = app
        self._dashboard_path = memory_dashboard_path.rstrip("/") or self.DEFAULT_PATH
        self._snapshot_dir = snapshot_dir

        self._tracemalloc = TracemallocProfiler(
            snapshot_dir=snapshot_dir,
            default_frames=tracemalloc_frames,
            default_top=tracemalloc_top,
            max_retained_snapshots=max_retained_snapshots,
        )
        self._memray = MemrayProfiler(output_dir=snapshot_dir)

        if dashboard_token is not None:
            if server_app is None:
                raise ValueError("server_app is required to enable the memory dashboard")
            if not _TOKEN_PATTERN.fullmatch(dashboard_token):
                raise ValueError(
                    "dashboard_token must be a bearer token of at least 32 characters"
                )
            router = create_memory_router(
                tracemalloc_profiler=self._tracemalloc,
                memray_profiler=self._memray,
            )
            server_app.mount(
                self._dashboard_path, app=_AuthorizedDashboard(router, dashboard_token)
            )

        if autostart_tracemalloc:
            self._tracemalloc.start(frames=tracemalloc_frames)

    # ------------------------------------------------------------------
    # ASGI entry point
    # ------------------------------------------------------------------

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "lifespan":
            await self.app(scope, receive, send)
            return

        finalised = False

        async def send_after_cleanup(message: Message) -> None:
            nonlocal finalised
            if message["type"] in (
                "lifespan.shutdown.complete",
                "lifespan.shutdown.failed",
                "lifespan.startup.failed",
            ):
                await self.aclose()
                finalised = True
            await send(message)

        try:
            await self.app(scope, receive, send_after_cleanup)
        finally:
            if not finalised:
                await self.aclose()

    # ------------------------------------------------------------------
    # Accessors (used by tests and advanced integrations)
    # ------------------------------------------------------------------

    @property
    def tracemalloc_profiler(self) -> TracemallocProfiler:
        return self._tracemalloc

    @property
    def memray_profiler(self) -> MemrayProfiler:
        return self._memray

    @property
    def dashboard_path(self) -> str:
        return self._dashboard_path

    # ------------------------------------------------------------------
    # Lifecycle hooks
    # ------------------------------------------------------------------

    async def aclose(self) -> None:
        """Finalise owned sessions, safe to call repeatedly.

        Called automatically by the ASGI middleware at application shutdown,
        including with a custom FastAPI lifespan. Advanced integrations can
        also await this method from their own teardown.
        """
        try:
            if self._memray.is_running():
                self._memray.stop()
        except Exception:  # noqa: BLE001 - do not block application shutdown
            _LOGGER.exception("Could not finalise memory profiler's Memray session")
        try:
            self._tracemalloc.close()
        except Exception:  # noqa: BLE001 - do not block application shutdown
            _LOGGER.exception("Could not stop memory profiler's tracemalloc session")

    # Keep the original hook name and accessor for programmatic integrations.
    _on_shutdown = aclose

    def get_shutdown_handler(self) -> Callable[[], Awaitable[None]]:
        return self.aclose
