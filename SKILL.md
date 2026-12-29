---
name: geogebra-ggb-generator
display_name: "GGB 文件生成"
description: 用纯 Python 代码生成 GeoGebra `.ggb` 文件（无需安装 GeoGebra、无需联网、零第三方依赖）。把 JSON 规格里的点、线段、直线、圆、多边形、角、函数、不等式、文本、滑块、曲线、序列等编译为 GeoGebra 原生 geogebra.xml 并打包成 .ggb。适用于：用户要求用代码/脚本生成 GeoGebra 文件或课件、把数学作图或函数图像导出为 .ggb、批量生成 .ggb、几何题配图，或在没有 GeoGebra 的环境里造 .ggb 文件。不适用于：在在线 GeoGebra 里操作、编辑已有 .ggb、3D 作图、CAS 微积分。
---

# GGB 文件生成

把数学作图需求写成一 JSON 规格，用 `scripts/ggb_build.py` 编译成可直接用 GeoGebra 打开的原生 `.ggb` 文件。脚本纯标准库、离线、秒级生成，失败会指出 `steps[序号](标签)` 和原因。

## 工作流

1. **写规格**：按作图顺序列出对象（先定义后引用）。两类步骤：
   - 自由值：`{"label": "A", "value": "(1, 2)"}`；函数 `{"label": "f", "value": "x^2 - 2x - 3", "kind": "function"}`；滑块 `{"label": "a", "value": "1", "slider": {"min": 0, "max": 2}}`；不等式 `{"label": "ineq", "value": "x + y < 3", "kind": "inequality"}`。
   - 命令：`{"label": "s1", "cmd": "Segment", "args": ["A", "B"]}`（`args` 是 GeoGebra 表达式字符串）。
   - 可选样式：`color`（`"#e53935"`）、`showLabel`、`show`、`thickness`、`pointSize`。
2. **生成**：
   ```bash
   python3 <skill_dir>/scripts/ggb_build.py spec.json -o out.ggb
   ```
   成功会列出每个对象（标签/类型/参数）并写出 `out.ggb`；失败退出码非 0，错误信息形如 `steps[3](s1): 输入 'B' 中的 'B' 未定义…`，改规格后重跑即可。
3. **交付** `out.ggb`（如需可一并给出 spec.json）。需要用 GeoGebra（桌面版 / 网页版 / 计算器套件）打开验证时说明即可，文件本身已做结构校验。

也可以当库用：

```python
import sys; sys.path.insert(0, "<skill_dir>/scripts")
from ggb_build import build_ggb, build_bytes, GgbError
result = build_ggb(spec_dict, "out.ggb")   # -> {"output", "bytes", "objects": [...]}
```

## 最小示例

```json
{
  "title": "抛物线",
  "view": {"window": [-6, 6, -6, 6], "grid": true, "axes": true},
  "steps": [
    {"label": "f", "value": "x^2 - 2x - 3", "kind": "function", "color": "#1565c0"},
    {"label": "V", "value": "(1, -4)", "color": "#e53935", "pointSize": 7},
    {"label": "t1", "cmd": "Text", "args": ["\"顶点\"", "(1.4, -3.6)"]}
  ]
}
```

```json
{
  "title": "三角形",
  "steps": [
    {"label": "A", "value": "(0, 0)"}, {"label": "B", "value": "(6, 0)"}, {"label": "C", "value": "(2, 4)"},
    {"label": "tri", "cmd": "Polygon", "args": ["A", "B", "C"], "color": "#26a69a"},
    {"label": "circ", "cmd": "Circle", "args": ["A", "B", "C"]},
    {"label": "ang", "cmd": "Angle", "args": ["B", "A", "C"]},
    {"label": "area", "cmd": "Area", "args": ["tri"]},
    {"label": "t1", "cmd": "Text", "args": ["\"面积 = \" + area", "(3.4, 1.2)"]}
  ]
}
```

现成可运行的例子在 `assets/examples/`：`parabola.json`、`triangle.json`、`wave.json`（滑块 + 正弦函数）。直接 `python3 scripts/ggb_build.py assets/examples/wave.json -o wave.ggb` 即可。

## 关键规则速记

- 标签字母开头、仅字母/数字/下划线、大小写敏感、不可重复；自动生成的辅助标签：`Polygon` → `label_e1..en`（边），两参数 `Intersect` → `label_1` / `label_2`（推荐用三参数 `Intersect(a, b, 1)` 取单点）。
- 函数/不等式必须写 `"kind"`；自由 `numeric` 只能是数字字面量（表达式请写成函数或改用 `Distance`/`Area` 等命令）。
- 完整字段、**全部支持的命令与参数**、限制与报错对照：读 `references/spec.md`。
- 不支持：`Root`/`Extremum`/`Roots`/`Tangent`（输出数随结果变化）、CAS（`Derivative`/`Integral`/`Solve`）、3D、统计/概率、对线段或多边形的变换、读取/修改已有 `.ggb`。
- 自由 `numeric` 在 GeoGebra 里默认显示为滑块；`slider` 字段可指定 `min/max/x/y/width/step`（像素坐标）。
- `view.window = [xmin, xmax, ymin, ymax]` 会把该范围等比框入视野；默认 `view.width/height = 1280/800`。

## 资源

- `scripts/ggb_build.py` — 生成器（CLI + 库）。
- `references/spec.md` — 规格字段、支持命令表、样式、限制与常见错误。
- `assets/examples/*.json` — 三个可运行的示例规格。
