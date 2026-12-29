import json
import os
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from ggb_mcp import server
from ggb_mcp.server import EXAMPLES, handle_message


def call(name, arguments):
    resp = handle_message({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                           "params": {"name": name, "arguments": arguments}})
    return resp["result"]


def test_initialize_negotiates_protocol_version():
    resp = handle_message({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                           "params": {"protocolVersion": "2025-03-26", "capabilities": {},
                                      "clientInfo": {"name": "pytest", "version": "0"}}})
    result = resp["result"]
    assert result["protocolVersion"] == "2025-03-26"
    assert result["serverInfo"]["name"] == "geogebra-ggb-mcp"
    assert "tools" in result["capabilities"]
    assert result["instructions"]

    resp2 = handle_message({"jsonrpc": "2.0", "id": 2, "method": "initialize",
                            "params": {"protocolVersion": "1999-01-01"}})
    assert resp2["result"]["protocolVersion"] == server.DEFAULT_PROTOCOL


def test_tools_list_and_unknown_cases():
    resp = handle_message({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    names = [t["name"] for t in resp["result"]["tools"]]
    assert names == ["ggb_create", "ggb_validate", "ggb_inspect", "ggb_examples"]
    for tool in resp["result"]["tools"]:
        assert tool["inputSchema"]["type"] == "object"

    unknown_tool = call("no_such_tool", {})
    assert unknown_tool["isError"] is True

    unknown_method = handle_message({"jsonrpc": "2.0", "id": 9, "method": "nope"})
    assert unknown_method["error"]["code"] == -32601

    # 通知（无 id）不应产生响应
    assert handle_message({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None


@pytest.mark.parametrize("name", sorted(EXAMPLES))
def test_examples_validate_create_inspect(tmp_path, name):
    validated = call("ggb_validate", {"spec": EXAMPLES[name]["spec"]})
    assert not validated.get("isError"), validated["content"][0]["text"]
    assert "校验通过" in validated["content"][0]["text"]

    created = call("ggb_create", {"spec": EXAMPLES[name]["spec"], "output_dir": str(tmp_path)})
    text = created["content"][0]["text"]
    assert not created.get("isError"), text
    out = tmp_path / (EXAMPLES[name]["spec"]["title"] + ".ggb")
    assert out.exists() and out.read_bytes()[:2] == b"PK"
    assert "已生成 GeoGebra 文件" in text

    inspected = call("ggb_inspect", {"path": str(out)})
    itext = inspected["content"][0]["text"]
    assert not inspected.get("isError"), itext
    first_label = EXAMPLES[name]["spec"]["steps"][0]["label"]
    assert first_label in itext
    assert "对象" in itext


def test_examples_tool():
    listed = call("ggb_examples", {})
    assert "triangle" in listed["content"][0]["text"]
    one = call("ggb_examples", {"name": "parabola"})
    spec = json.loads(one["content"][0]["text"])
    assert spec["title"] == "二次函数与顶点"
    missing = call("ggb_examples", {"name": "nope"})
    assert missing["isError"] is True


def test_create_errors_are_readable(tmp_path):
    bad = {"steps": [{"label": "s1", "cmd": "Segment", "args": ["A", "B"]}]}
    res = call("ggb_create", {"spec": bad, "output_dir": str(tmp_path)})
    assert res["isError"] is True
    assert "未定义" in res["content"][0]["text"]
    assert not list(tmp_path.iterdir())

    dup = {"steps": [{"label": "A", "value": "(0, 0)"}, {"label": "A", "value": "(1, 1)"}]}
    res2 = call("ggb_validate", {"spec": dup})
    assert res2["isError"] is True
    assert "重复" in res2["content"][0]["text"]

    not_obj = call("ggb_validate", {"spec": [1, 2, 3]})
    assert not_obj["isError"] is True


def test_create_custom_output_path(tmp_path):
    spec = EXAMPLES["triangle"]["spec"]
    res = call("ggb_create", {"spec": spec, "output_path": "sub/demo", "output_dir": str(tmp_path)})
    assert not res.get("isError"), res
    out = tmp_path / "sub" / "demo.ggb"
    assert out.exists()


def test_inspect_rejects_bad_files(tmp_path):
    missing = call("ggb_inspect", {"path": str(tmp_path / "missing.ggb")})
    assert missing["isError"] is True
    fake = tmp_path / "fake.ggb"
    fake.write_text("not a zip", encoding="utf-8")
    bad = call("ggb_inspect", {"path": str(fake)})
    assert bad["isError"] is True


def _rpc(proc, payload):
    proc.stdin.write(json.dumps(payload, ensure_ascii=False) + "\n")
    proc.stdin.flush()


def test_stdio_server_end_to_end(tmp_path):
    env = dict(os.environ, PYTHONPATH=ROOT, GGB_OUTPUT_DIR=str(tmp_path))
    proc = subprocess.Popen(
        [sys.executable, "-m", "ggb_mcp"],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True, encoding="utf-8", cwd=str(tmp_path), env=env,
    )
    try:
        _rpc(proc, {"jsonrpc": "2.0", "id": 1, "method": "initialize",
                    "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                               "clientInfo": {"name": "pytest", "version": "0"}}})
        init = json.loads(proc.stdout.readline())
        assert init["id"] == 1
        assert init["result"]["serverInfo"]["version"]

        _rpc(proc, {"jsonrpc": "2.0", "method": "notifications/initialized"})
        _rpc(proc, {"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        tools = json.loads(proc.stdout.readline())
        assert len(tools["result"]["tools"]) == 4

        _rpc(proc, {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                    "params": {"name": "ggb_create", "arguments": {
                        "spec": EXAMPLES["parabola"]["spec"]}}})
        created = json.loads(proc.stdout.readline())
        text = created["result"]["content"][0]["text"]
        assert "已生成 GeoGebra 文件" in text, text
        assert (tmp_path / "二次函数与顶点.ggb").exists()

        _rpc(proc, {"jsonrpc": "2.0", "id": 4, "method": "ping"})
        assert json.loads(proc.stdout.readline())["result"] == {}
    finally:
        proc.stdin.close()
        proc.wait(timeout=10)
        err = proc.stderr.read()
        proc.stderr.close()
    assert proc.returncode == 0, err


def test_cli_build_validate_inspect(tmp_path):
    spec_path = tmp_path / "spec.json"
    spec_path.write_text(json.dumps(EXAMPLES["wave"]["spec"], ensure_ascii=False), encoding="utf-8")
    out = tmp_path / "wave.ggb"
    env = dict(os.environ, PYTHONPATH=ROOT)

    r = subprocess.run([sys.executable, "-m", "ggb_mcp", "build", str(spec_path), "-o", str(out)],
                       capture_output=True, text=True, env=env)
    assert r.returncode == 0, r.stderr
    assert out.exists()

    r2 = subprocess.run([sys.executable, "-m", "ggb_mcp", "inspect", str(out)],
                        capture_output=True, text=True, env=env)
    assert r2.returncode == 0, r2.stderr
    assert "滑块与正弦波" in r2.stdout

    r3 = subprocess.run([sys.executable, "-m", "ggb_mcp", "validate", str(spec_path)],
                        capture_output=True, text=True, env=env)
    assert r3.returncode == 0 and "校验通过" in r3.stdout