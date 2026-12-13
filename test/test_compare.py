import json
import time

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pyinstrument import Profiler
from pyinstrument.renderers import JSONRenderer

from fastapi_profiler import PyInstrumentProfilerMiddleware
from fastapi_profiler.compare import main


def _save(tmp_path, name, data):
    path = tmp_path / (name + ".json")
    path.write_text(json.dumps(data), encoding="utf-8")
    return str(path)


def _route(path, p95, count=50, errors=0):
    return {
        "method": "GET",
        "path": path,
        "count": count,
        "error_count": errors,
        "avg_duration_ms": p95 / 2,
        "p95_duration_ms": p95,
        "p99_duration_ms": p95,
    }


def _profile(root, hotspot_time):
    def frame(name, duration, children):
        return {
            "function": name,
            "file_path": root + "/predict.py",
            "time": duration,
            "children": children,
        }

    return {
        "sample_count": 100,
        "duration": 1.0,
        "root_frame": frame(
            "run",
            1.0,
            [
                frame("work", hotspot_time, []),
                {
                    "function": "[self]",
                    "file_path": "",
                    "time": 1 - hotspot_time,
                    "children": [],
                },
            ],
        ),
    }


def test_compare_all_exports(tmp_path, capsys):
    base = _save(
        tmp_path,
        "base",
        {
            "routes": [
                _route("/old", 1),
                _route("/predict", 20),
                _route("/empty", 0, 0),
            ],
            "sample_rate": 0.5,
        },
    )
    cand = _save(
        tmp_path,
        "candidate",
        {
            "routes": [
                _route("/predict", 26, 50, 1),
                _route("/new|<x>", 1),
                _route("/empty", 0),
            ],
            "sample_rate": 1,
        },
    )
    p1 = _save(tmp_path, "base-profile", _profile("/old/src", 0.2))
    p2 = _save(tmp_path, "new-profile", _profile("/new/src", 0.35))
    left = _save(
        tmp_path,
        "mem1",
        {
            "traced_memory_current_bytes": 1024,
            "traced_memory_peak_bytes": 4096,
        },
    )
    right = _save(
        tmp_path,
        "mem2",
        {
            "traced_memory_current_bytes": 1536,
            "traced_memory_peak_bytes": 8192,
        },
    )
    assert (
        main(
            [
                "compare",
                base,
                cand,
                "--base-profile",
                p1,
                "--candidate-profile",
                p2,
                "--base-source-root",
                "/old/src",
                "--candidate-source-root",
                "/new/src",
                "--base-memory",
                left,
                "--candidate-memory",
                right,
            ]
        )
        == 0
    )
    report = capsys.readouterr().out
    assert "20.00 → 26.00 (+6.00; +30.0%)" in report
    assert "0.0% → 2.0%" in report
    assert "Baseline only:** GET /old" in report
    assert "Candidate only:** GET /new&#124;&lt;x&gt;" in report
    assert "Insufficient samples:** GET /empty" in report
    assert "settings differ" in report
    assert "predict.py:work | 200.0 / 20.00% | 350.0 / 35.00% | +15.00" in report
    assert "predict.py:run | 800.0 / 80.00% | 650.0 / 65.00% | -15.00" in report
    assert "[self]" not in report
    assert "| Current | 1,024 | 1,536 | +512 |" in report


def test_low_sample_warning_uses_either_count(tmp_path, capsys):
    left = _save(tmp_path, "left", {"routes": [
        _route("/a", 10, 100), _route("/b", 10, 101), _route("/c", 10, 101),
    ]})
    right = _save(tmp_path, "right", {"routes": [
        _route("/a", 10, 101), _route("/b", 10, 99), _route("/c", 10, 101),
    ]})
    assert main(["compare", left, right]) == 0
    report = capsys.readouterr().out
    assert "1,000 observations per route in each worker" in report
    assert "since startup or reset" in report
    table, warning = report.split("**Low sample count:**")
    assert "| GET /c |" in table
    assert "- GET /a: 100 → 101" in warning
    assert "- GET /b: 101 → 99" in warning
    assert "GET /c" not in warning


def test_route_filter_is_exact(tmp_path, capsys):
    get = _route("/predict", 12)
    post = dict(get, method="POST")
    nearby = dict(post, path="/predict/batch")
    left = _save(tmp_path, "left", {"routes": [
        get, post, nearby, _route("/left-only", 5),
    ]})
    right = _save(tmp_path, "right", {"routes": [get, post, nearby]})
    assert main(["compare", left, right, "--route", "POST /predict"]) == 0
    report = capsys.readouterr().out
    assert "| POST /predict |" in report
    assert "GET /predict" not in report
    assert "/predict/batch" not in report
    assert "/left-only" not in report


@pytest.mark.parametrize("side", ["Baseline", "Candidate"])
def test_route_filter_preserves_one_sided_route(tmp_path, capsys, side):
    present = _save(tmp_path, "present", {"routes": [_route("/old", 5)]})
    absent = _save(tmp_path, "absent", {"routes": [_route("/other", 5)]})
    files = [present, absent] if side == "Baseline" else [absent, present]
    assert main(["compare", *files, "--route", "GET /old"]) == 0
    report = capsys.readouterr().out
    assert f"**{side} only:** GET /old" in report
    assert "/other" not in report


@pytest.mark.parametrize("route", ["get /predict", "GET /Predict", "GET /pre"])
def test_route_filter_reports_not_found(tmp_path, capsys, route):
    path = _save(tmp_path, "stats", {"routes": [_route("/predict", 10)]})
    assert main(["compare", path, path, "--route", route]) == 2
    captured = capsys.readouterr()
    assert "not found in either export" in captured.err
    assert not captured.out


def test_route_filter_requires_method_and_path(capsys):
    with pytest.raises(SystemExit) as exc:
        main(["compare", "base.json", "cand.json", "--route", "/predict"])
    assert exc.value.code == 2
    assert 'expected a route like "POST /predict"' in capsys.readouterr().err


@pytest.mark.parametrize(
    "bad",
    [
        {"no_routes": True},
        {"routes": [42]},
        {"routes": [_route("/test", float("nan"))]},
        {"routes": [_route("/test", float("inf"))]},
        {"routes": [_route("/test", 5, count=2, errors=3)]},
        {"routes": [_route("/test", 5), _route("/test", 6)]},
    ],
)
def test_rejects_invalid_exports(tmp_path, capsys, bad):
    base = _save(tmp_path, "bad", bad)
    cand = _save(tmp_path, "good", {"routes": []})
    assert main(["compare", base, cand]) == 2
    captured = capsys.readouterr()
    assert not captured.out
    assert "bad.json" in captured.err


def test_requires_optional_inputs_in_pairs(tmp_path, capsys):
    with pytest.raises(SystemExit) as exc:
        main(["compare", "base.json", "cand.json", "--base-profile", "profile.json"])
    assert exc.value.code == 2
    assert "must be provided together" in capsys.readouterr().err


def test_uses_real_dashboard_and_pyinstrument_exports(tmp_path, capsys):
    app = FastAPI()
    app.add_middleware(
        PyInstrumentProfilerMiddleware,
        server_app=app,
        enable_dashboard=True,
        is_print_each_request=False,
    )

    @app.get("/demo")
    def demo():
        return {"ok": True}

    with TestClient(app) as client:
        assert client.get("/demo").status_code == 200
        data = client.get("/__profiler__/stats").json()
    path = _save(tmp_path, "stats", data)
    profiler = Profiler(interval=0.001)
    with profiler:
        time.sleep(0.020)
    profile = tmp_path / "profile.json"
    profile.write_text(profiler.output(renderer=JSONRenderer()), encoding="utf-8")
    assert (
        main(
            [
                "compare",
                path,
                path,
                "--base-profile",
                str(profile),
                "--candidate-profile",
                str(profile),
            ]
        )
        == 0
    )
    report = capsys.readouterr().out
    assert "GET /demo" in report
    assert "1 → 1" in report
    assert "## Pyinstrument hotspots" in report
    assert "sleep" in report
