#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""geogebra-ggb-mcp —— 一个零依赖的 GeoGebra .ggb 生成 MCP 服务器（stdio）。

把 JSON 作图规格离线编译为 GeoGebra 原生 .ggb 文件，供 Claude Code / Cursor /
Codex 等支持 Model Context Protocol 的 AI 助手调用。只依赖 Python 标准库。

用法：
    geogebra-ggb-mcp                  # 以 MCP stdio 服务器模式运行
    geogebra-ggb-mcp build spec.json -o out.ggb
    geogebra-ggb-mcp validate spec.json
    geogebra-ggb-mcp inspect out.ggb
    geogebra-ggb-mcp examples [name]
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import zipfile
import xml.etree.ElementTree as ET

from . import __version__
from .ggb_build import GgbError, _Builder

SERVER_NAME = "geogebra-ggb-mcp"
PROTOCOL_VERSIONS = ("2025-06-18", "2025-03-26", "2024-11-05")
DEFAULT_PROTOCOL = PROTOCOL_VERSIONS[0]

INSTRUCTIONS = (
    "本服务器把 JSON 作图规格离线编译为 GeoGebra 原生 .ggb 文件（无需安装 GeoGebra、无需联网）。"
    "推荐流程：1) 先调用 ggb_examples 查看规格格式；2) 写 spec（steps 有序、先定义后引用；"
    "标签字母开头且唯一；函数/不等式必须写 kind；自由数值只能写数字字面量，要滑块就加 slider）；"
    "3) 调用 ggb_validate 校验；4) 调用 ggb_create 生成并把返回的绝对路径告诉用户。"
    "已有 .ggb 可用 ggb_inspect 查看内容。不支持 CAS（导数/积分/求解）、切线、3D 与修改已有文件。"
)

# 内置示例（与 fvhuu/geogebra-ggb-generator 的 assets/examples 一致）
EXAMPLES = {
    "triangle": {
        "title": "三角形与圆",
        "desc": "三角形外接圆、中点、中位线、垂直平分线、角度与面积标签",
        "spec": {
            "title": "三角形与圆",
            "view": {"window": [-4, 8, -3, 7], "grid": False, "axes": True},
            "steps": [
                {"label": "A", "value": "(0, 0)"},
                {"label": "B", "value": "(6, 0)"},
                {"label": "C", "value": "(2, 4)"},
                {"label": "tri", "cmd": "Polygon", "args": ["A", "B", "C"], "color": "#26a69a"},
                {"label": "circ", "cmd": "Circle", "args": ["A", "B", "C"], "color": "#ef6c00"},
                {"label": "m", "cmd": "Midpoint", "args": ["A", "B"], "color": "#ab47bc"},
                {"label": "med", "cmd": "Segment", "args": ["C", "m"], "color": "#ab47bc"},
                {"label": "perp", "cmd": "PerpendicularBisector", "args": ["A", "B"], "color": "#78909c"},
                {"label": "ang", "cmd": "Angle", "args": ["B", "A", "C"]},
                {"label": "area", "cmd": "Area", "args": ["tri"]},
                {"label": "t1", "cmd": "Text", "args": ["\"面积 = \" + area", "(3.4, 1.2)"]},
            ],
        },
    },
    "parabola": {
        "title": "二次函数与顶点",
        "desc": "抛物线、顶点、与 x 轴交点及文字标注",
        "spec": {
            "title": "二次函数与顶点",
            "view": {"window": [-6, 6, -6, 6], "grid": True, "axes": True},
            "steps": [
                {"label": "f", "value": "x^2 - 2x - 3", "kind": "function",
                 "color": "#1565c0", "thickness": 6},
                {"label": "V", "value": "(1, -4)", "color": "#e53935", "pointSize": 7},
                {"label": "A", "value": "(-1, 0)", "color": "#43a047"},
                {"label": "B", "value": "(3, 0)", "color": "#43a047"},
                {"label": "t1", "cmd": "Text", "args": ["\"顶点 (1, -4)\"", "(1.4, -3.6)"]},
            ],
        },
    },
    "wave": {
        "title": "滑块与正弦波",
        "desc": "两个可拖动滑块控制 y = a·sin(b·x)，带对照曲线 cos(x)",
        "spec": {
            "title": "滑块与正弦波",
            "view": {"window": [-2, 8, -3, 3], "grid": True, "axes": True},
            "steps": [
                {"label": "a", "value": "1", "slider": {"min": 0, "max": 2, "step": 0.1,
                                                       "x": 80, "y": 60, "width": 280}},
                {"label": "b", "value": "1", "slider": {"min": 0.5, "max": 3, "step": 0.1,
                                                       "x": 80, "y": 110, "width": 280}},
                {"label": "f", "value": "a * sin(b * x)", "kind": "function",
                 "color": "#1e88e5", "thickness": 6},
                {"label": "g", "value": "cos(x)", "kind": "function", "color": "#e53935"},
                {"label": "O", "value": "(0, 0)", "showLabel": False},
                {"label": "t1", "cmd": "Text", "args": ["\"f(x) = a·sin(b·x)\"", "(0.3, 2.3)"]},
            ],
        },
    },
}


# --------------------------------------------------------------------------
# 工具实现
# --------------------------------------------------------------------------

def _text_result(text, is_error=False):
    res = {"content": [{"type": "text", "text": text}]}
    if is_error:
        res["isError"] = True
    return res


def _compile(spec):
    """编译规格，返回 (ggb 字节, 对象摘要列表)；失败抛 GgbError。"""
    if not isinstance(spec, dict):
        raise GgbError("规格必须是一个 JSON 对象，形如 {\"steps\": [...]}")
    builder = _Builder(spec)
    for i, step in enumerate(builder.steps):
        builder.add_step(i, step)
    return builder.build_bytes(), builder.summary


def _format_objects(summary):
    lines = []
    for label, typ, detail in summary:
        detail = (detail or "").strip()
        lines.append("- %-10s [%s] %s" % (label, typ, detail))
    return "\n".join(lines)


def _safe_filename(title):
    name = re.sub(r"[\\/:*?\"<>|\r\n\t]+", "_", str(title or "")).strip(" ._")
    name = name[:60].strip()
    return name or "figure"


def _resolve_output(output_path, output_dir, title=None):
    base = output_dir or os.environ.get("GGB_OUTPUT_DIR") or os.getcwd()
    base = os.path.abspath(os.path.expanduser(str(base)))
    if output_path:
        name = os.path.expanduser(str(output_path))
        path = name if os.path.isabs(name) else os.path.join(base, name)
    else:
        path = os.path.join(base, _safe_filename(title) + ".ggb")
    if not path.lower().endswith(".ggb"):
        path += ".ggb"
    return os.path.abspath(path)


def tool_ggb_create(arguments):
    spec = arguments.get("spec")
    if not isinstance(spec, dict):
        return _text_result("参数错误：spec 必须是 JSON 对象（含 steps 数组）。可先调用 ggb_examples 查看示例。", True)
    out = _resolve_output(arguments.get("output_path"), arguments.get("output_dir"), spec.get("title"))
    try:
        data, summary = _compile(spec)
    except GgbError as e:
        return _text_result("生成失败：%s\n请修正 spec 后重试（可先调用 ggb_validate 校验）。" % e, True)
    try:
        parent = os.path.dirname(out)
        if parent:
            os.makedirs(parent, exist_ok=True)
        with open(out, "wb") as f:
            f.write(data)
    except OSError as e:
        return _text_result("写入文件失败：%s（%s）" % (out, e), True)
    lines = [
        "已生成 GeoGebra 文件：%s" % out,
        "大小：%d 字节，对象数：%d" % (len(data), len(summary)),
        "对象清单：",
        _format_objects(summary),
    ]
    return _text_result("\n".join(lines))


def tool_ggb_validate(arguments):
    spec = arguments.get("spec")
    if not isinstance(spec, dict):
        return _text_result("参数错误：spec 必须是 JSON 对象（含 steps 数组）。", True)
    try:
        data, summary = _compile(spec)
    except GgbError as e:
        return _text_result("校验未通过：%s" % e, True)
    lines = [
        "校验通过：%d 个对象，生成的 .ggb 约 %d 字节。" % (len(summary), len(data)),
        "对象清单：",
        _format_objects(summary),
    ]
    return _text_result("\n".join(lines))


def _natural_key(key):
    m = re.search(r"\d+", key or "")
    return (int(m.group()) if m else 0, key or "")


def _attr_list(node):
    if node is None:
        return []
    return [v for _, v in sorted(node.attrib.items(), key=lambda kv: _natural_key(kv[0]))]


def tool_ggb_inspect(arguments):
    raw = arguments.get("path")
    if not isinstance(raw, str) or not raw.strip():
        return _text_result("参数错误：需要 .ggb 文件的本地路径 path。", True)
    path = os.path.abspath(os.path.expanduser(raw.strip()))
    if not os.path.exists(path):
        return _text_result("文件不存在：%s" % path, True)
    try:
        with zipfile.ZipFile(path) as zf:
            if "geogebra.xml" not in zf.namelist():
                return _text_result("不是有效的 .ggb 文件：压缩包内缺少 geogebra.xml。", True)
            xml = zf.read("geogebra.xml")
        size = os.path.getsize(path)
        root = ET.fromstring(xml)
    except (zipfile.BadZipFile, ET.ParseError, OSError) as e:
        return _text_result("无法读取 .ggb：%s" % e, True)

    cons = root.find("construction")
    if cons is None:
        return _text_result("geogebra.xml 中缺少 construction 节点。", True)

    types = {}
    elem_order = []
    for el in cons.findall("element"):
        label = el.get("label")
        if label is not None:
            types[label] = el.get("type") or "unknown"
            elem_order.append(label)

    defs = {}
    order = []
    for ex in cons.findall("expression"):
        label = ex.get("label")
        if label is None:
            continue
        order.append(label)
        defs.setdefault(label, ex.get("exp") or "")

    commands = []
    for cmd in cons.findall("command"):
        name = cmd.get("name") or "?"
        args = _attr_list(cmd.find("input"))
        outs = _attr_list(cmd.find("output"))
        expr = "%s(%s)" % (name, ", ".join(args))
        commands.append("- %s → %s" % (expr, ", ".join(outs)))
        for o in outs:
            defs.setdefault(o, expr)

    all_labels = order + [lab for lab in elem_order if lab not in order]
    lines = [
        "文件：%s（%d 字节）" % (path, size),
        "标题：%s｜作者：%s｜子应用：%s" % (
            cons.get("title") or "（无）", cons.get("author") or "（无）",
            root.get("subApp") or root.get("app") or "（未知）"),
        "对象 %d 个：" % len(all_labels),
    ]
    for lab in all_labels:
        d = defs.get(lab, "")
        lines.append("- %-10s [%s] %s" % (lab, types.get(lab, "?"), d))
    if commands:
        lines.append("命令 %d 条：" % len(commands))
        lines.extend(commands)
    return _text_result("\n".join(lines))


def tool_ggb_examples(arguments):
    name = arguments.get("name")
    if name:
        key = str(name).strip()
        if key not in EXAMPLES:
            return _text_result("没有名为 %r 的示例。可选：%s" % (key, ", ".join(EXAMPLES)), True)
        ex = EXAMPLES[key]
        return _text_result(json.dumps(ex["spec"], ensure_ascii=False, indent=2))
    lines = ["内置示例（用 ggb_examples 传入 name 获取完整 spec，或把 spec 直接传给 ggb_create）："]
    for key, ex in EXAMPLES.items():
        lines.append("- %s：%s｜%s" % (key, ex["spec"].get("title", ""), ex["desc"]))
    return _text_result("\n".join(lines))


# --------------------------------------------------------------------------
# MCP 工具定义
# --------------------------------------------------------------------------

_SPEC_PROP = {
    "type": "object",
    "description": "JSON 作图规格：{title?, author?, subApp?, view?, decimals?, angleUnit?, steps:[...]}",
    "properties": {
        "title": {"type": "string"},
        "author": {"type": "string"},
        "subApp": {"type": "string", "enum": ["graphing", "geometry"]},
        "view": {"type": "object"},
        "decimals": {"type": "number"},
        "angleUnit": {"type": "string", "enum": ["degree", "radian"]},
        "steps": {
            "type": "array",
            "description": "有序步骤：自由值 {label,value,kind?,slider?,color?...} 或命令 {label,cmd,args}",
            "items": {"type": "object"},
        },
    },
    "required": ["steps"],
}

TOOLS = [
    {
        "name": "ggb_create",
        "description": (
            "把 JSON 规格离线编译为 GeoGebra .ggb 文件并保存到磁盘。spec 的 steps 有序、先定义后引用；"
            "自由值 {label,value}（kind 可省略：'(x,y)'→点、纯数字→数值、true/false、{...} 列表；"
            "函数写 kind='function'，如 value='a*sin(b*x)'；二元不等式写 kind='inequality'；"
            "数值加 slider={min,max,step?,x?,y?,width?} 变成可拖动滑块），"
            "命令 {label,cmd,args} 如 {label:'m',cmd:'Midpoint',args:['A','B']}。"
            "支持命令：Segment, Line, Ray, Vector, Polygon, PolyLine, Circle, Ellipse, Hyperbola, "
            "Parabola, CircularArc, CircularSector, Angle, AngleBisector, PerpendicularBisector, "
            "PerpendicularLine, Midpoint, Point, UnitVector, PerpendicularVector, Intersect, "
            "Distance, Area, Perimeter, Length, Slope, Translate, Rotate, Reflect, Dilate, Text, "
            "Sequence, Curve。样式：color('#rrggbb'), showLabel, show, thickness, pointSize。"
            "不支持 CAS/导数/积分/切线/3D/修改已有文件。返回保存路径、字节数与对象清单。"
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "spec": _SPEC_PROP,
                "output_path": {
                    "type": "string",
                    "description": "输出 .ggb 路径（相对路径基于 output_dir）；省略时用 title 命名",
                },
                "output_dir": {
                    "type": "string",
                    "description": "输出目录，默认环境变量 GGB_OUTPUT_DIR 或当前工作目录",
                },
            },
            "required": ["spec"],
        },
    },
    {
        "name": "ggb_validate",
        "description": "只校验 JSON 规格、不写文件：检查标签重复/未定义、命令是否支持、值类型是否合法，返回对象清单或中文报错。",
        "inputSchema": {
            "type": "object",
            "properties": {"spec": _SPEC_PROP},
            "required": ["spec"],
        },
    },
    {
        "name": "ggb_inspect",
        "description": "读取并解析已有 .ggb 文件，列出标题、全部对象的标签/类型/定义与命令（只读，用于检查或参考结构）。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": ".ggb 文件路径（绝对路径或相对当前目录）"},
            },
            "required": ["path"],
        },
    },
    {
        "name": "ggb_examples",
        "description": "查看内置示例规格（triangle 三角形与圆 / parabola 二次函数 / wave 滑块正弦波）。不带 name 返回目录，带 name 返回完整 JSON 规格。",
        "inputSchema": {
            "type": "object",
            "properties": {"name": {"type": "string", "description": "示例名，省略时列出全部示例"}},
        },
    },
]

_HANDLERS = {
    "ggb_create": tool_ggb_create,
    "ggb_validate": tool_ggb_validate,
    "ggb_inspect": tool_ggb_inspect,
    "ggb_examples": tool_ggb_examples,
}

# --------------------------------------------------------------------------
# JSON-RPC / MCP 协议处理
# --------------------------------------------------------------------------

def _result(msg_id, result):
    return {"jsonrpc": "2.0", "id": msg_id, "result": result}


def _error(msg_id, code, message):
    return {"jsonrpc": "2.0", "id": msg_id, "error": {"code": code, "message": message}}


def _negotiate_version(requested):
    if isinstance(requested, str) and requested in PROTOCOL_VERSIONS:
        return requested
    return DEFAULT_PROTOCOL


def handle_message(message):
    """处理一条 JSON-RPC 消息；通知返回 None。"""
    if not isinstance(message, dict):
        return _error(None, -32600, "Invalid Request")
    method = message.get("method")
    msg_id = message.get("id")
    is_notification = "id" not in message
    params = message.get("params") or {}

    if method == "initialize":
        if is_notification:
            return None
        return _result(msg_id, {
            "protocolVersion": _negotiate_version(params.get("protocolVersion")),
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {"name": SERVER_NAME, "version": __version__},
            "instructions": INSTRUCTIONS,
        })
    if method == "ping":
        return None if is_notification else _result(msg_id, {})
    if method in ("notifications/initialized", "notifications/cancelled",
                  "notifications/roots/list_changed"):
        return None
    if method == "tools/list":
        if is_notification:
            return None
        return _result(msg_id, {"tools": TOOLS})
    if method == "tools/call":
        if is_notification:
            return None
        name = params.get("name")
        arguments = params.get("arguments")
        if arguments is None:
            arguments = {}
        if not isinstance(arguments, dict):
            return _result(msg_id, _text_result("arguments 必须是对象。", True))
        handler = _HANDLERS.get(name)
        if handler is None:
            return _result(msg_id, _text_result(
                "未知工具：%r。可用工具：%s" % (name, ", ".join(_HANDLERS)), True))
        try:
            return _result(msg_id, handler(arguments))
        except Exception as e:  # 防止单次调用异常打断服务
            return _result(msg_id, _text_result("内部错误：%s: %s" % (type(e).__name__, e), True))
    if method == "resources/list":
        return None if is_notification else _result(msg_id, {"resources": []})
    if method == "prompts/list":
        return None if is_notification else _result(msg_id, {"prompts": []})
    if method == "logging/setLevel":
        return None if is_notification else _result(msg_id, {})
    if is_notification:
        return None
    return _error(msg_id, -32601, "Method not found: %s" % method)


def serve(stdin=None, stdout=None):
    """MCP stdio 主循环：逐行读取 JSON-RPC 消息并回复。"""
    stdin = stdin or sys.stdin
    stdout = stdout or sys.stdout
    for line in stdin:
        line = line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except json.JSONDecodeError as e:
            resp = _error(None, -32700, "Parse error: %s" % e)
        else:
            try:
                resp = handle_message(message)
            except Exception as e:  # 不让服务崩溃
                msg_id = message.get("id") if isinstance(message, dict) else None
                resp = _error(msg_id, -32603, "Internal error: %s: %s" % (type(e).__name__, e))
        if resp is not None:
            stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
            stdout.flush()
    return 0


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------

def _load_spec_file(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="geogebra-ggb-mcp",
        description="零依赖的 GeoGebra .ggb 生成 MCP 服务器（不传子命令时以 stdio 服务器运行）",
    )
    parser.add_argument("--version", action="version", version="%(prog)s " + __version__)
    sub = parser.add_subparsers(dest="command")

    sub.add_parser("serve", help="以 MCP stdio 服务器模式运行（默认）")

    p_build = sub.add_parser("build", help="由 JSON 规格生成 .ggb 文件")
    p_build.add_argument("spec", help="JSON 规格文件")
    p_build.add_argument("-o", "--output", help="输出 .ggb 路径")
    p_build.add_argument("--output-dir", help="输出目录")

    p_val = sub.add_parser("validate", help="只校验 JSON 规格，不写文件")
    p_val.add_argument("spec", help="JSON 规格文件")

    p_ins = sub.add_parser("inspect", help="查看已有 .ggb 的对象清单")
    p_ins.add_argument("ggb", help=".ggb 文件路径")

    p_ex = sub.add_parser("examples", help="列出/打印内置示例规格")
    p_ex.add_argument("name", nargs="?", help="示例名：triangle / parabola / wave")

    args = parser.parse_args(argv)
    cmd = args.command or "serve"

    if cmd == "serve":
        return serve()

    if cmd in ("build", "validate"):
        try:
            spec = _load_spec_file(args.spec)
        except OSError as e:
            print("无法读取规格文件：%s" % e, file=sys.stderr)
            return 2
        except json.JSONDecodeError as e:
            print("JSON 解析失败：%s" % e, file=sys.stderr)
            return 2
        if cmd == "build":
            res = tool_ggb_create({"spec": spec, "output_path": args.output,
                                   "output_dir": args.output_dir})
        else:
            res = tool_ggb_validate({"spec": spec})
        print(res["content"][0]["text"], file=sys.stderr if res.get("isError") else sys.stdout)
        return 1 if res.get("isError") else 0

    if cmd == "inspect":
        res = tool_ggb_inspect({"path": args.ggb})
        print(res["content"][0]["text"], file=sys.stderr if res.get("isError") else sys.stdout)
        return 1 if res.get("isError") else 0

    if cmd == "examples":
        res = tool_ggb_examples({"name": args.name} if args.name else {})
        print(res["content"][0]["text"], file=sys.stderr if res.get("isError") else sys.stdout)
        return 1 if res.get("isError") else 0

    return 0


if __name__ == "__main__":
    sys.exit(main())