#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""GeoGebra .ggb 文件生成器（纯 Python 标准库，零依赖）。

把一份 JSON 作图规格编译为 GeoGebra 原生 geogebra.xml，再打包为 .ggb（zip）。

用法：
    python3 ggb_build.py spec.json -o out.ggb
    python3 ggb_build.py spec.json            # 默认输出到 <title 或 spec>.ggb

也可作为库使用：
    from ggb_build import build_ggb, load_spec
    result = build_ggb(spec_dict, "out.ggb")

规格格式与支持的命令详见 references/spec.md。
"""
import argparse
import io
import json
import math
import os
import re
import sys
import zipfile

__all__ = ["GgbError", "build_ggb", "build_bytes", "load_spec"]


class GgbError(ValueError):
    """规格不合法 / 命令无法生成时抛出。"""


# --------------------------------------------------------------------------
# 基础工具
# --------------------------------------------------------------------------

def _xa(value):
    """XML 属性转义（双引号包裹的属性值内容）。"""
    return (str(value).replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;"))


def _num(x):
    """数字格式化：去掉多余的 0，不用科学计数法。"""
    if isinstance(x, str):
        x = float(x)
    if math.isnan(x) or math.isinf(x):
        raise GgbError("数值非法: %r" % (x,))
    s = ("%.10f" % x).rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def _parse_color(color):
    """颜色支持 '#rrggbb' / '#rgb' / [r, g, b]。返回 (r, g, b)。"""
    if isinstance(color, (list, tuple)) and len(color) == 3:
        rgb = tuple(int(v) for v in color)
        if all(0 <= v <= 255 for v in rgb):
            return rgb
        raise GgbError("颜色分量必须在 0~255 之间: %r" % (color,))
    s = str(color).strip()
    if s.startswith("#"):
        h = s[1:]
        if len(h) == 3:
            h = "".join(ch * 2 for ch in h)
        if len(h) == 6:
            try:
                return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))
            except ValueError:
                pass
    raise GgbError("无法解析颜色 %r（请用 '#1f77b4' 或 [31, 119, 180]）" % (color,))


# --------------------------------------------------------------------------
# 类名映射：用户书写的 GeoGebra 命令名 -> XML 内部 command 名称 / 输出类型
# --------------------------------------------------------------------------

# 单输出命令: "用户命令名": (XML command 名, 输出 element 类型)
SINGLE_OUTPUT = {
    # 几何
    "Segment": ("Segment", "segment"),
    "Line": ("Line", "line"),                       # Line(A,B) 直线; Line(P, g) 平行线
    "Ray": ("Ray", "ray"),
    "Vector": ("Vector", "vector"),
    "Circle": ("Circle", "conic"),
    "Ellipse": ("Ellipse", "conic"),
    "Hyperbola": ("Hyperbola", "conic"),
    "Parabola": ("Parabola", "conic"),
    "CircularArc": ("CircleArc", "conicpart"),
    "CircleArc": ("CircleArc", "conicpart"),
    "CircularSector": ("CircleSector", "conicpart"),
    "CircleSector": ("CircleSector", "conicpart"),
    "Angle": ("Angle", "angle"),
    "AngleBisector": ("AngularBisector", "line"),
    "LineBisector": ("LineBisector", "line"),
    "PerpendicularBisector": ("LineBisector", "line"),
    "PerpendicularLine": ("OrthogonalLine", "line"),
    "OrthogonalLine": ("OrthogonalLine", "line"),
    "Midpoint": ("Midpoint", "point"),
    "Point": ("Point", "point"),                    # 路径上的点 Point(s1) / Point(c1)
    "UnitVector": ("UnitVector", "vector"),
    "PerpendicularVector": ("OrthogonalVector", "vector"),
    "OrthogonalVector": ("OrthogonalVector", "vector"),
    "PolyLine": ("PolyLine", "polyline"),
    # 数值量
    "Distance": ("Distance", "numeric"),
    "Area": ("Area", "numeric"),
    "Perimeter": ("Perimeter", "numeric"),
    "Length": ("Length", "numeric"),
    "Slope": ("Slope", "numeric"),
    # 点的变换（输入点为单输出；直线/多边形等变换请改用几何命令）
    "Translate": ("Translate", "point"),
    "Rotate": ("Rotate", "point"),
    "Reflect": ("Mirror", "point"),
    "Mirror": ("Mirror", "point"),
    "Dilate": ("Dilate", "point"),
    # 文本 / 列表 / 曲线
    "Text": ("Text", "text"),
    "Sequence": ("Sequence", "list"),
    "Curve": ("CurveCartesian", "curvecartesian"),
    "CurveCartesian": ("CurveCartesian", "curvecartesian"),
}

LINE_LIKE = {"line", "segment", "ray", "vector", "polyline"}


# --------------------------------------------------------------------------
# 表达式/值解析
# --------------------------------------------------------------------------

_POINT_RE = re.compile(
    r"^\s*\(\s*([-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)\s*,\s*"
    r"([-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)\s*\)\s*$")
_NUM_RE = re.compile(r"^\s*[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?\s*$")
_LABEL_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]*$")
_IDENT_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")

# 表达式中允许出现的内置函数 / 常量 / 变量
_BUILTINS = {
    "pi", "e", "x", "y", "z", "t", "k", "n", "i",
    "sin", "cos", "tan", "asin", "acos", "atan", "atan2",
    "sinh", "cosh", "tanh", "exp", "log", "ln", "lg", "sqrt", "cbrt",
    "abs", "sgn", "floor", "ceil", "round", "min", "max", "mod",
    "random", "deg", "rad", "true", "false", "and", "or", "not", "if",
}


def _strip_quoted(s):
    """去掉表达式中的字符串字面量（"..."），避免把文字当成标识符校验。"""
    out = []
    i = 0
    in_str = False
    while i < len(s):
        ch = s[i]
        if ch == '"':
            in_str = not in_str
            i += 1
            continue
        if not in_str:
            out.append(ch)
        i += 1
    return "".join(out)


def _check_refs(expr, defined, where):
    """校验表达式引用的标签都已定义（未定义则报错，避免生成打不开的文件）。"""
    cleaned = _strip_quoted(str(expr))
    for tok in _IDENT_RE.findall(cleaned):
        if tok in defined or tok in _BUILTINS:
            continue
        # 纯数字后缀等不可能是标签的跳过
        raise GgbError(
            "%s: 输入 %r 中的 %r 未定义。请先定义该对象，或检查拼写（大小写敏感）。"
            % (where, expr, tok))
    return cleaned


# --------------------------------------------------------------------------
# 生成器
# --------------------------------------------------------------------------

class _Builder(object):
    def __init__(self, spec):
        if not isinstance(spec, dict):
            raise GgbError("规格必须是 JSON 对象")
        self.spec = spec
        self.title = str(spec.get("title", ""))
        self.author = str(spec.get("author", ""))
        self.sub_app = str(spec.get("subApp", "graphing"))
        self.view = spec.get("view") or {}
        self.width = int(self.view.get("width", 1280))
        self.height = int(self.view.get("height", 800))
        self.axes = bool(self.view.get("axes", True))
        self.grid = bool(self.view.get("grid", False))
        self.window = self.view.get("window")  # [xmin, xmax, ymin, ymax]
        self.decimals = int(spec.get("decimals", 2))
        self.angle_unit = str(spec.get("angleUnit", "degree"))
        self.steps = spec.get("steps")
        if not isinstance(self.steps, list) or not self.steps:
            raise GgbError("规格缺少非空的 steps 数组")
        self.lines = []          # construction 内部行
        self.types = {}          # label -> element type（含自动生成的辅助标签）
        self.user_labels = set() # 用户显式给出的 label（用于校验重复）
        self.summary = []        # [(label, kind/type, detail)]

    # ---- 标签管理 ----
    def _claim_label(self, label, where, auto=False):
        if not isinstance(label, str) or not label:
            raise GgbError("%s: label 必须是非空字符串" % where)
        if not _LABEL_RE.match(label):
            raise GgbError("%s: label %r 非法（需以字母开头，仅含字母/数字/下划线）"
                           % (where, label))
        if label in self.types:
            raise GgbError("%s: 标签 %r 重复定义" % (where, label))
        self.types[label] = None  # 占位
        if not auto:
            self.user_labels.add(label)
        return label

    def _auto_label(self, base, suffix):
        cand = "%s_%s" % (base, suffix)
        i = 1
        while cand in self.types:
            i += 1
            cand = "%s_%s%d" % (base, suffix, i)
        return cand

    # ---- 样式 ----
    def _style_lines(self, label, step, elem_type, default_show_label=True):
        show_obj = "true" if step.get("show", True) else "false"
        show_lbl = "true" if step.get("showLabel", default_show_label) else "false"
        out = ['<show object="%s" label="%s"/>' % (show_obj, show_lbl)]
        if "color" in step and step["color"] is not None:
            try:
                r, g, b = _parse_color(step["color"])
            except GgbError as e:
                raise GgbError("对象 %s: %s" % (label, e))
            alpha = "0"
            if elem_type == "polygon":
                alpha = "0.15000000596046448"
            out.append('<objColor r="%d" g="%d" b="%d" alpha="%s"/>' % (r, g, b, alpha))
        elif elem_type == "polygon":
            # 默认蓝色填充
            out.append('<objColor r="21" g="101" b="192" alpha="0.10000000149011612"/>')
        out.append('<layer val="0"/>')
        out.append('<labelMode val="0"/>')
        return out

    def _line_style(self, step, elem_type, opacity="178"):
        thickness = int(step.get("thickness", 5))
        out = ['<lineStyle thickness="%d" type="0" typeHidden="%s" opacity="%s"/>'
               % (thickness, "2" if elem_type == "angle" else "1", opacity)]
        return out

    # ---- 元素片段 ----
    def _element_xml(self, label, elem_type, step, extra_lines=()):
        """生成 <element ...>...</element>。extra_lines 为类型专属内容（如 coords）。"""
        default_label_visible = elem_type not in ("polygon",)
        if elem_type == "polygon":
            default_label_visible = False
        parts = ['<element type="%s" label="%s">' % (elem_type, label)]
        parts += ["\t" + l for l in self._style_lines(label, step, elem_type, default_label_visible)]
        if elem_type in ("segment", "line", "ray", "vector", "conic", "conicpart",
                         "polyline", "curvecartesian", "function"):
            op = "204" if elem_type in ("function", "curvecartesian", "polygon", "polyline") else "178"
            parts += ["\t" + l for l in self._line_style(step, elem_type, op)]
        if elem_type in ("segment", "line", "ray"):
            parts.append('\t<eqnStyle style="implicit"/>')
        if elem_type in ("conic", "conicpart"):
            parts.append('\t<eqnStyle style="specific"/>')
        if elem_type == "point":
            ps = int(step.get("pointSize", 5))
            parts.append('\t<pointSize val="%d"/>' % ps)
            parts.append('\t<pointStyle val="0"/>')
        if elem_type == "function":
            parts.append('\t<fixed val="true"/>')
            parts.append('\t<simplifyCoefficients val="true"/>')
        if elem_type == "vector":
            parts.append('\t<coordStyle style="cartesian"/>')
        if elem_type == "angle":
            parts.append('\t<angleStyle val="0"/>')
            parts.append('\t<arcSize val="30"/>')
        parts += ["\t" + l for l in extra_lines]
        parts.append("</element>")
        return parts

    # ---- 步骤处理 ----
    def add_step(self, idx, step):
        where = "steps[%d]" % idx
        if not isinstance(step, dict):
            raise GgbError("%s: 必须是对象，如 {\"label\":\"A\",\"value\":\"(1,2)\"}" % where)
        label = step.get("label")
        if not label:
            raise GgbError("%s: 缺少 label" % where)
        where = "steps[%d](%s)" % (idx, label)
        if "cmd" in step:
            self._add_command(where, step)
        elif "value" in step:
            self._add_value(where, step)
        else:
            raise GgbError("%s: 需要 value（自由值）或 cmd+args（命令）" % where)

    # -- 自由值 --
    def _add_value(self, where, step):
        label = step["label"]
        value = step["value"]
        if isinstance(value, (int, float)):
            value = str(value)
        if not isinstance(value, str) or not value.strip():
            raise GgbError("%s: value 必须是非空字符串或数字" % where)
        kind = step.get("kind")
        v = value.strip()

        if kind is None:
            if _POINT_RE.match(v):
                kind = "point"
            elif v in ("true", "false"):
                kind = "boolean"
            elif v.startswith("{") and v.endswith("}"):
                kind = "list"
            elif _NUM_RE.match(v):
                kind = "numeric"
            else:
                raise GgbError(
                    "%s: 无法判断 value=%r 的类型，请指定 kind（point/numeric/function/"
                    "boolean/list/inequality）" % (where, value))

        self._claim_label(label, where)

        if kind == "point":
            m = _POINT_RE.match(v)
            if not m:
                raise GgbError("%s: point 的 value 需为数值坐标形式，如 \"(1, 2)\"（当前 %r）。"
                               "由点构造出的点请用 Midpoint/Intersect/Point 等命令。"
                               % (where, value))
            x, y = float(m.group(1)), float(m.group(2))
            self.lines.append('<expression label="%s" exp="(%s, %s)" type="point"/>'
                              % (label, _num(x), _num(y)))
            self.lines += self._element_xml(label, "point", step, [
                '<coords x="%s" y="%s" z="1"/>' % (_num(x), _num(y))])
            self.types[label] = "point"
            self.summary.append((label, "point", "(%s, %s)" % (_num(x), _num(y))))

        elif kind == "function":
            if "=" in v and re.match(r"^[A-Za-z][A-Za-z0-9_]*\s*\(", v):
                exp = v
            else:
                exp = "%s(x) = %s" % (label, v)
            _check_refs(exp, set(self.types), where)
            self.lines.append('<expression label="%s" exp="%s" type="function"/>'
                              % (label, _xa(exp)))
            self.lines += self._element_xml(label, "function", step)
            self.types[label] = "function"
            self.summary.append((label, "function", exp))

        elif kind == "numeric":
            if not _NUM_RE.match(v):
                raise GgbError(
                    "%s: 自由数值需为数字字面量（如 3、-1.5），当前 %r。"
                    "带变量的表达式请用命令（如 Distance）或作为函数。"
                    % (where, value))
            self.lines.append('<expression label="%s" exp="%s"/>' % (label, _xa(v)))
            extra = ['<value val="%s"/>' % _num(v)]
            slider = step.get("slider")
            if slider is not None:
                if slider is True:
                    slider = {}
                if not isinstance(slider, dict):
                    raise GgbError("%s: slider 需为对象，如 {\"min\":0,\"max\":10}" % where)
                lo = _num(slider.get("min", 0))
                hi = _num(slider.get("max", 10))
                sx = _num(slider.get("x", 100))
                sy = _num(slider.get("y", 100))
                sw = int(slider.get("width", 300))
                extra.append(
                    '<slider min="%s" max="%s" absoluteScreenLocation="true" width="%d" '
                    'x="%s" y="%s" fixed="true" horizontal="true" showAlgebra="true"/>'
                    % (lo, hi, sw, sx, sy))
                if "step" in slider:
                    extra.append('<animation step="%s" type="0" playing="false"/>'
                                 % _num(slider["step"]))
            self.lines += self._element_xml(label, "numeric", step, extra)
            self.types[label] = "numeric"
            self.summary.append((label, "numeric", v + (" (slider)" if slider else "")))

        elif kind == "boolean":
            if v not in ("true", "false"):
                raise GgbError("%s: boolean 的 value 需为 true/false" % where)
            self.lines.append('<expression label="%s" exp="%s"/>' % (label, v))
            self.lines += self._element_xml(label, "boolean", step, [
                '<value val="%s"/>' % v])
            self.types[label] = "boolean"
            self.summary.append((label, "boolean", v))

        elif kind == "list":
            if not (v.startswith("{") and v.endswith("}")):
                raise GgbError("%s: list 的 value 需形如 \"{1, 2, 3}\"" % where)
            _check_refs(v, set(self.types) - {label}, where)
            self.lines.append('<expression label="%s" exp="%s"/>' % (label, _xa(v)))
            self.lines += self._element_xml(label, "list", step)
            self.types[label] = "list"
            self.summary.append((label, "list", v))

        elif kind == "inequality":
            exp = "%s(x, y) = %s" % (label, v)
            _check_refs(v, set(self.types) - {label}, where)
            self.lines.append('<expression label="%s" exp="%s" type="inequality"/>'
                              % (label, _xa(exp)))
            self.lines += self._element_xml(label, "functionnvar", step)
            self.types[label] = "functionnvar"
            self.summary.append((label, "inequality", exp))

        else:
            raise GgbError("%s: 不支持的 kind=%r（可选 point/numeric/function/boolean/list/inequality）"
                           % (where, kind))

    # -- 命令 --
    def _pure_label(self, arg):
        """如果参数是一个已定义标签，返回其名称；否则返回 None。"""
        s = str(arg).strip()
        return s if s in self.types else None

    def _add_command(self, where, step):
        label = step["label"]
        cmd = step["cmd"]
        args = step.get("args", [])
        if not isinstance(cmd, str) or not isinstance(args, list) or not args:
            raise GgbError("%s: cmd 需为字符串且 args 为非空数组，如 {\"label\":\"s1\", "
                           "\"cmd\":\"Segment\", \"args\":[\"A\",\"B\"]}" % where)
        cmd = cmd.strip()
        # 容错：允许 cmd 写成 "Segment(A, B)" 的完整调用形式
        m = re.match(r"^([A-Za-z][A-Za-z0-9_]*)\s*\((.*)\)\s*$", cmd, re.S)
        if m and not args:
            raise GgbError("%s: 请把参数拆到 args 数组（例如 cmd=\"Segment\", args=[\"A\",\"B\"]）"
                           % where)

        if cmd not in SINGLE_OUTPUT and cmd not in ("Polygon", "Intersect"):
            raise GgbError(
                "%s: 不支持的命令 %r。可用命令见 references/spec.md；"
                "若为特殊命令，可先用自由对象或组合受支持的命令实现。" % (where, cmd))

        # 标签预占位（Intersect 双输出需要重新分配）
        self._claim_label(label, where)
        defined = set(self.types) - {label}

        # 校验输入引用
        for i, a in enumerate(args):
            if not isinstance(a, (str, int, float)):
                raise GgbError("%s: args[%d] 必须是字符串" % (where, i))
            if isinstance(a, (int, float)):
                args[i] = _num(a)
            _check_refs(args[i], defined, where)

        inputs = " ".join('a%d="%s"' % (i, _xa(a)) for i, a in enumerate(args))

        # ---- 特殊命令 ----
        if cmd == "Polygon":
            n = len(args)
            if n < 3:
                raise GgbError("%s: Polygon 至少需要 3 个顶点" % where)
            edge_labels = []
            for i in range(n):
                el = self._auto_label(label, "e%d" % (i + 1))
                self.types[el] = "segment"
                edge_labels.append(el)
            outs = ["a0=\"%s\"" % label] + ['a%d="%s"' % (i + 1, l)
                                            for i, l in enumerate(edge_labels)]
            self.lines.append('<command name="Polygon">')
            self.lines.append('\t<input %s/>' % inputs)
            self.lines.append('\t<output %s/>' % " ".join(outs))
            self.lines.append('</command>')
            self.types[label] = "polygon"
            self.lines += self._element_xml(label, "polygon", step)
            edge_step = {"showLabel": False, "color": step.get("color", "#1565c0")}
            for el in edge_labels:
                self.lines += self._element_xml(el, "segment", edge_step)
            self.summary.append((label, "polygon", "%d 边形，边 %s" % (n, ", ".join(edge_labels))))
            return

        if cmd == "Intersect":
            if len(args) >= 3:
                out_types = ["point"]
                out_labels = [label]
            else:
                t0 = self.types.get(self._pure_label(args[0]) or "")
                t1 = self.types.get(self._pure_label(args[1]) or "")
                if t0 in LINE_LIKE and t1 in LINE_LIKE:
                    out_types = ["point"]
                    out_labels = [label]
                elif "conic" in (t0, t1) or t0 is None or t1 is None:
                    # 两输出：label_1 / label_2
                    self.types.pop(label, None)
                    out_labels = [self._auto_label(label, "1"), self._auto_label(label, "2")]
                    for l in out_labels:
                        self.types[l] = "point"
                    out_types = ["point", "point"]
                    label = None  # 已用自动名
                else:
                    out_types = ["point"]
                    out_labels = [label]
            if label is not None:
                self.types[label] = "point"
            self.lines.append('<command name="Intersect">')
            self.lines.append('\t<input %s/>' % inputs)
            self.lines.append('\t<output %s/>' % " ".join(
                'a%d="%s"' % (i, l) for i, l in enumerate(out_labels)))
            self.lines.append('</command>')
            for l in out_labels:
                self.lines += self._element_xml(l, "point", step)
            self.summary.append((label or out_labels[0], "intersect", ", ".join(out_labels)))
            return

        # ---- 普通单输出命令 ----
        xml_name, elem_type = SINGLE_OUTPUT[cmd]
        self.types[label] = elem_type
        self.lines.append('<command name="%s">' % xml_name)
        self.lines.append('\t<input %s/>' % inputs)
        self.lines.append('\t<output a0="%s"/>' % label)
        self.lines.append('</command>')
        self.lines += self._element_xml(label, elem_type, step)
        self.summary.append((label, elem_type, "%s(%s)" % (cmd, ", ".join(args))))

    # ---- 输出 ----
    def _coord_system(self):
        """返回 (xZero, yZero, scale, ew, eh)。坐标系以原点在窗口要求区域居中并完整包含 view.window。"""
        w, h = self.width, self.height
        ew, eh = max(w - 72, 100), max(h - 64, 100)  # 去掉套件顶栏/侧栏后的画布尺寸
        if self.window and len(self.window) == 4:
            xmin, xmax, ymin, ymax = [float(v) for v in self.window]
            if xmax <= xmin or ymax <= ymin:
                raise GgbError("view.window 需为 [xmin, xmax, ymin, ymax] 且 max > min")
            scale = min(ew / (xmax - xmin), eh / (ymax - ymin))
            cx = (xmin + xmax) / 2.0
            cy = (ymin + ymax) / 2.0
            x_zero = ew / 2.0 - cx * scale
            y_zero = eh / 2.0 + cy * scale
        else:
            scale = 50.0
            x_zero = ew / 2.0
            y_zero = eh / 2.0
        return x_zero, y_zero, scale, ew, eh

    def build_xml(self):
        x_zero, y_zero, scale, ew, eh = self._coord_system()
        out = []
        out.append('<?xml version="1.0" encoding="utf-8"?>')
        out.append('<geogebra format="5.0" version="5.0.0.0" app="suite" subApp="%s" '
                   'platform="offline">' % _xa(self.sub_app))
        out.append('<gui><window width="%d" height="%d"/><labelingStyle val="1"/>'
                   '<font size="16"/></gui>' % (self.width, self.height))
        out.append('<euclidianView>')
        out.append('<viewNumber viewNo="1"/>')
        out.append('<size width="%d" height="%d"/>' % (ew, eh))
        out.append('<coordSystem xZero="%s" yZero="%s" scale="%s" yscale="%s"/>'
                   % (_num(x_zero), _num(y_zero), _num(scale), _num(scale)))
        out.append('<evSettings axes="%s" grid="%s" gridIsBold="false" pointCapturing="3" '
                   'rightAngleStyle="1" checkboxSize="26" gridType="3"/>'
                   % ("true" if self.axes else "false", "true" if self.grid else "false"))
        out.append('<axis id="0" show="%s" label="" unitLabel="" tickStyle="1" showNumbers="true"/>'
                   % ("true" if self.axes else "false"))
        out.append('<axis id="1" show="%s" label="" unitLabel="" tickStyle="1" showNumbers="true"/>'
                   % ("true" if self.axes else "false"))
        out.append('</euclidianView>')
        out.append('<kernel><continuous val="false"/><usePathAndRegionParameters val="true"/>'
                   '<decimals val="%d"/><angleUnit val="%s"/><algebraStyle val="3" spreadsheet="0"/>'
                   '<coordStyle val="0"/></kernel>'
                   % (self.decimals, _xa(self.angle_unit)))
        out.append('<construction title="%s" author="%s" date="">'
                   % (_xa(self.title), _xa(self.author)))
        out += self.lines
        out.append('</construction>')
        out.append('</geogebra>')
        return "\n".join(out) + "\n"

    def build_bytes(self):
        xml = self.build_xml()
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("geogebra.xml", xml.encode("utf-8"))
        return buf.getvalue()


# --------------------------------------------------------------------------
# 对外入口
# --------------------------------------------------------------------------

def load_spec(path):
    """读取 JSON 规格文件（UTF-8，容忍 BOM）。"""
    with open(path, "r", encoding="utf-8-sig") as f:
        try:
            return json.load(f)
        except json.JSONDecodeError as e:
            raise GgbError("JSON 解析失败: %s" % e)


def build_bytes(spec):
    """根据规格 dict 返回 .ggb 的字节内容；失败抛 GgbError。"""
    b = _Builder(spec)
    for i, step in enumerate(b.steps):
        b.add_step(i, step)
    return b.build_bytes()


def build_ggb(spec, out_path):
    """生成 .ggb 并写入 out_path。返回结果摘要 dict。"""
    b = _Builder(spec)
    for i, step in enumerate(b.steps):
        b.add_step(i, step)
    data = b.build_bytes()
    with open(out_path, "wb") as f:
        f.write(data)
    return {
        "output": os.path.abspath(out_path),
        "bytes": len(data),
        "objects": [{"label": s[0], "type": s[1], "detail": s[2]} for s in b.summary],
    }


def _main(argv=None):
    ap = argparse.ArgumentParser(description="Generate GeoGebra .ggb file from JSON spec")
    ap.add_argument("spec", help="JSON 规格文件路径")
    ap.add_argument("-o", "--output", help="输出 .ggb 路径（默认: 规格 title 或输入文件名 + .ggb）")
    ap.add_argument("--quiet", action="store_true", help="只输出文件路径")
    args = ap.parse_args(argv)
    try:
        spec = load_spec(args.spec)
    except (OSError, GgbError) as e:
        print("错误: %s" % e, file=sys.stderr)
        return 2
    out = args.output
    if not out:
        base = spec.get("title") if isinstance(spec, dict) else None
        if not base or not str(base).strip():
            base = os.path.splitext(os.path.basename(args.spec))[0]
        out = "%s.ggb" % str(base).strip()
    try:
        result = build_ggb(spec, out)
    except GgbError as e:
        print("生成失败: %s" % e, file=sys.stderr)
        return 1
    if args.quiet:
        print(result["output"])
    else:
        print("已生成: %s (%d 字节，%d 个对象)" % (result["output"], result["bytes"],
                                                len(result["objects"])))
        for o in result["objects"]:
            print("  - %-10s %-14s %s" % (o["label"], o["type"], o["detail"]))
    return 0


if __name__ == "__main__":
    sys.exit(_main())
