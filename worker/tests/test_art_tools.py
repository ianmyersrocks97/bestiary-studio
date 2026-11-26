"""Asset tool requests preserve reviewed caller registration and restart behavior."""
import json
import threading
import sys
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from types import SimpleNamespace
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from art_runtime import create_art_runtime
from server import make_handler
from test_art_runtime import temp_dirs, mock_packages, imported_catalog


@pytest.fixture
def tool_http(imported_catalog):
    engine = SimpleNamespace(art_runtime=imported_catalog, expire_pending=lambda: None)
    token = "tool-tests-local-authentication"
    server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(engine, token, "127.0.0.1"))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    def request(path, body=None, authorized=True):
        headers = {"Content-Type": "application/json"}
        if authorized:
            headers["Authorization"] = "Bearer " + token
        req = urllib.request.Request(f"http://127.0.0.1:{server.server_port}{path}",
            data=json.dumps(body).encode() if body is not None else None, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=5) as response:
                return response.status, json.loads(response.read())
        except urllib.error.HTTPError as error:
            return error.code, json.loads(error.read())
    yield request
    server.shutdown()
    server.server_close()
    thread.join(2)


def test_segment_derive_rig_restart_over_actual_http(tool_http, imported_catalog, temp_dirs):
    source = imported_catalog.catalog()["assets"][0]
    status, regions = tool_http("/v1/art/segment", {"asset_id": source["asset_id"], "grid": {"columns": 1, "rows": 1}})
    assert status == 200 and regions["candidates"]
    # Full-cell normalized crop must feed the same derivative API without conversion.
    crop = regions["candidates"][0]["crop"]
    assert all(0 <= value <= 1 for value in crop)
    status, body = tool_http("/v1/art/derive", {"asset_id": source["asset_id"], "crop": crop,
        "mask": {"mode": "edge_connected", "color": [255, 255, 255], "tolerance": 0}, "kind": "character"})
    assert status == 200
    status, caller = tool_http("/v1/art/add-caller", {"derivative_id": body["derivative_id"], "reviewed": True})
    assert status == 200
    status, sprite = tool_http("/v1/art/derive", {"asset_id": source["asset_id"], "crop": crop,
        "mask": {"mode": "edge_connected", "color": [255, 255, 255], "tolerance": 0}, "kind": "item"})
    assert status == 200
    status, rig = tool_http("/v1/art/rig", {"derivative_id": body["derivative_id"], "mouth": [.3, .3, .3, .2],
        "reviewed": True, "mouth_frames": [{"artifact_id": sprite["derivative_id"], "threshold": .12}]})
    assert status == 200 and rig["mouth_frames"][0]["sha256"] == sprite["sha256"]
    runtime = imported_catalog.runtime_dto()
    assert runtime["characters"][0]["rig"] == rig
    engine_root, data_dir, _ = temp_dirs
    reopened = create_art_runtime(engine_root, data_dir)
    assert reopened.runtime_dto()["characters"] == runtime["characters"]
    assert runtime["characters"][0]["character_id"] == caller["character_id"]


def test_tools_require_auth_and_reject_invalid_options(tool_http, imported_catalog):
    source = imported_catalog.catalog()["assets"][0]
    assert tool_http("/v1/art/segment", {"asset_id": source["asset_id"]}, authorized=False)[0] == 401
    assert tool_http("/v1/art/segment", {"asset_id": source["asset_id"], "unexpected": True})[0] == 400
    assert tool_http("/v1/art/rig", {"derivative_id": "missing", "mouth": None, "reviewed": True})[0] in {400, 404}


def test_bad_rig_does_not_hide_prepared_art(imported_catalog):
    root = imported_catalog._get_asset_root()
    (root / "rigs").mkdir()
    (root / "rigs" / "manifest.json").write_text("{broken", encoding="utf-8")
    catalog = imported_catalog.catalog()
    assert catalog["assets"] and not catalog["rigs"] and "Facial rig unavailable" in catalog["rig_error"]
    assert "Facial rig unavailable" in imported_catalog.runtime_dto()["issues"][0]
