# geogebra-ggb-mcp

[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![Python](https://img.shields.io/badge/Python-3.9%2B-blue.svg)](https://www.python.org/)

> 本项目位于 [geogebra-ggb-generator](https://github.com/fvhuu/geogebra-ggb-generator) 仓库的 `mcp/` 目录，与同仓库的 AI Skill 版共用一套 JSON 规格。

**一个零依赖的 GeoGebra `.ggb` 生成 MCP 服务器**：让 Claude Code、Codex、Cursor 等 AI 助手通过 [Model Context Protocol](https://modelcontextprotocol.io) 直接把"一句话数学作图需求"变成可双击打开的 GeoGebra 原生 `.ggb` 文件。

- 纯 Python 标准库，**不依赖 GeoGebra、不联网、不装任何第三方包**
- 把 JSON 作图规格编译成 GeoGebra 5.0+ 原生 `geogebra.xml` 并打包为 `.ggb`
- 覆盖点、线段、直线、圆、圆锥曲线、角、变换、函数、不等式、滑块、参数曲线、序列、文本等 30+ 命令
- 中文报错（指出第几步、哪个标签、什么原因），AI 可以自己改好再重试
- 既可以当 MCP 服务器，也可以当命令行工具或 Python 库使用

## 安装

需要 Python 3.9+。

```bash
# 方式一：直接从 GitHub 安装
pip install "git+https://github.com/fvhuu/geogebra-ggb-generator#subdirectory=mcp"

# 方式二：不安装，用 uvx 直接运行
uvx --from "git+https://github.com/fvhuu/geogebra-ggb-generator#subdirectory=mcp" geogebra-ggb-mcp

# 方式三：克隆后开发模式安装
git clone https://github.com/fvhuu/geogebra-ggb-generator
cd geogebra-ggb-generator/mcp
pip install -e .
```

## 接入 AI 助手

**Claude Code**

```bash
claude mcp add geogebra -- geogebra-ggb-mcp
# 或：claude mcp add geogebra -- uvx --from "git+https://github.com/fvhuu/geogebra-ggb-generator#subdirectory=mcp" geogebra-ggb-mcp
```

**Claude Desktop / Cursor 等（`mcpServers` 配置）**

```json
{
  "mcpServers": {
    "geogebra": {
      "command": "geogebra-ggb-mcp",
      "env": { "GGB_OUTPUT_DIR": "/Users/you/Desktop/ggb" }
    }
  }
}
```

**Codex（`~/.codex/config.toml`）**

```toml
[mcp_servers.geogebra]
command = "geogebra-ggb-mcp"
```

环境变量 `GGB_OUTPUT_DIR` 可选，用来指定默认输出目录（默认是当前工作目录）；调用工具时也可以用 `output_dir` / `output_path` 参数覆盖。

## 提供的工具

| 工具 | 作用 |
|---|---|
| `ggb_create` | 编译 JSON 规格并写出 `.ggb` 文件，返回保存路径、字节数和对象清单 |
| `ggb_validate` | 只校验规格不写文件（检查标签重复/未定义、命令是否支持、值类型） |
| `ggb_inspect` | 只读解析已有 `.ggb`，列出标题、对象标签/类型/定义和命令 |
| `ggb_examples` | 查看内置示例规格：`triangle`（三角形与圆）、`parabola`（二次函数）、`wave`（滑块正弦波） |

## 使用示例

对 AI 说："帮我做一个 y = x² − 2x − 3 的图像，标出顶点和与 x 轴的交点，生成 .ggb 文件。"

AI 会写出这样的规格：

```json
{
  "title": "二次函数与顶点",
  "view": { "window": [-6, 6, -6, 6], "grid": true, "axes": true },
  "steps": [
    { "label": "f", "value": "x^2 - 2x - 3", "kind": "function", "color": "#1565c0", "thickness": 6 },
    { "label": "V", "value": "(1, -4)", "color": "#e53935", "pointSize": 7 },
    { "label": "A", "value": "(-1, 0)", "color": "#43a047" },
    { "label": "B", "value": "(3, 0)", "color": "#43a047" },
    { "label": "t1", "cmd": "Text", "args": ["\"顶点 (1, -4)\"", "(1.4, -3.6)"] }
  ]
}
```

调用 `ggb_create` 后得到 `二次函数与顶点.ggb`，可在 GeoGebra 桌面版、网页版、计算器套件或 [GeoGebraSuite-Android](https://github.com/fvhuu/GeoGebraSuite-Android) 离线版中打开。

## JSON 规格速查

顶层字段：`title`、`author`、`subApp`（`graphing` / `geometry`）、`view`（`width` / `height` / `axes` / `grid` / `window: [xmin, xmax, ymin, ymax]`）、`decimals`、`angleUnit`（`degree` / `radian`）、`steps`（**必需**）。

`steps` 按顺序定义、**先定义后引用**，每个步骤是以下两种之一：

```json
{"label": "A", "value": "(1, 2)", "color": "#e53935", "pointSize": 7}
{"label": "f", "value": "a * sin(b * x)", "kind": "function", "thickness": 6}
{"label": "a", "value": "1", "slider": {"min": 0, "max": 2, "step": 0.1}}
{"label": "tri", "cmd": "Polygon", "args": ["A", "B", "C"], "color": "#26a69a"}
```

- `kind` 省略时自动判断：`"(x, y)"` → 点，纯数字 → 数值，`true/false` → 布尔，`{...}` → 列表；**函数和不等式必须显式写 `kind`**（`function` / `inequality`）。
- 自由 `numeric` 只能是数字字面量；要滑块就加 `slider`。表达式请写成函数，或用 `Distance` / `Area` 等命令得到数值。
- 标签必须字母开头，只能含字母/数字/下划线，区分大小写，不可重复。`Polygon` 自动生成边 `label_e1..en`；两参数 `Intersect` 生成 `label_1` / `label_2`（推荐三参数 `Intersect(a, b, 1)` 取单个交点）。
- 样式：`color`（`"#rrggbb"` 或 `[r,g,b]`）、`showLabel`、`show`、`thickness`、`pointSize`。

**支持的命令**

`Segment` `Line` `Ray` `Vector` `Polygon` `PolyLine` `Circle` `Ellipse` `Hyperbola` `Parabola` `CircularArc` `CircularSector` `Angle` `AngleBisector` `PerpendicularBisector` `PerpendicularLine` `Midpoint` `Point` `UnitVector` `PerpendicularVector` `Intersect` `Distance` `Area` `Perimeter` `Length` `Slope` `Translate` `Rotate` `Reflect` `Dilate` `Text` `Sequence` `Curve`

**不支持**：CAS（`Derivative` / `Integral` / `Solve`）、`Root` / `Extremum` / `Tangent`、3D、统计命令、对线段/多边形/圆的变换、修改已有 `.ggb`（查看已有文件请用 `ggb_inspect`）。

完整字段、每个命令的参数和报错对照见 [geogebra-ggb-generator 的规格文档](https://github.com/fvhuu/geogebra-ggb-generator/blob/main/references/spec.md)（本服务器与其使用同一套规格）。

## 命令行用法

```bash
geogebra-ggb-mcp                      # MCP stdio 服务器（默认）
geogebra-ggb-mcp build spec.json -o out.ggb
geogebra-ggb-mcp validate spec.json
geogebra-ggb-mcp inspect out.ggb
geogebra-ggb-mcp examples [triangle|parabola|wave]
geogebra-ggb-mcp --version
```

当作库使用：

```python
from ggb_mcp.server import tool_ggb_create

result = tool_ggb_create({"spec": {"steps": [{"label": "A", "value": "(0, 0)"}]},
                          "output_dir": "/tmp"})
print(result["content"][0]["text"])
```

## 开发与测试

```bash
pip install -e . pytest
pytest -q        # 11 项测试：规格校验、文件生成、inspect、stdio 端到端、CLI
```

```
mcp/
├── ggb_mcp/
│   ├── ggb_build.py      # 规格 → geogebra.xml → .ggb 编译器（纯标准库）
│   └── server.py         # MCP 服务器、工具实现、CLI
└── tests/test_server.py  # 单元测试 + stdio 端到端测试
```

## 相关项目

- [geogebra-ggb-generator](https://github.com/fvhuu/geogebra-ggb-generator) 根目录 —— 同款生成器的 AI Skill 版（适合不能接 MCP、只能执行代码的 Agent）
- [GeoGebraSuite-Android](https://github.com/fvhuu/GeoGebraSuite-Android) —— GeoGebra 计算器套件 6.0 的 Android 离线移植版

## License

[MIT](LICENSE)