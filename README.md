# GeoGebra GGB Generator（AI 技能）

用**纯 Python 代码**生成 GeoGebra `.ggb` 文件的 AI Agent 技能：把一份简单的 JSON 作图规格编译成 GeoGebra 原生 `geogebra.xml` 并打包为 `.ggb`——无需安装 GeoGebra、无需联网、零第三方依赖。

适用于任何支持代码执行 / 文件的 AI Agent（豆包、OpenAI、Claude 等）：把本仓库目录放进你的 skills 目录即可让 AI 学会用代码造 `.ggb` 文件。

## 能力

- 支持对象：点、数值/滑块、函数、不等式、列表、布尔、线段/直线/射线/向量、圆/椭圆/双曲线/抛物线/圆弧/扇形、角与角平分线、垂直平分线、垂线、中点、路径上的点、多边形（及自动边）、交点、距离/面积/周长/长度/斜率、点变换（平移/旋转/对称/位似）、折线、文本、序列、参数曲线。
- 样式：颜色、线宽、点大小、显示/隐藏、标签显隐；滑块可指定范围/步长/屏幕位置。
- 视图：窗口范围、网格/坐标轴开关、画布尺寸、小数位、角度单位。
- 报错友好：指出 `steps[序号](标签)` 与原因（未定义引用、标签重复、类型不明等）——方便 AI 自动修正规格重试。

## 快速开始

```bash
# 命令行
python3 scripts/ggb_build.py assets/examples/wave.json -o wave.ggb

# 作为库使用
python3 - <<'EOF'
import sys; sys.path.insert(0, "scripts")
from ggb_build import build_ggb
spec = {"title": "抛物线", "view": {"window": [-6, 6, -6, 6], "grid": True},
        "steps": [{"label": "f", "value": "x^2 - 2x - 3", "kind": "function", "color": "#1565c0"},
                  {"label": "V", "value": "(1, -4)", "color": "#e53935", "pointSize": 7}]}
print(build_ggb(spec, "parabola.ggb"))
EOF
```

生成的 `.ggb` 可直接用 GeoGebra 桌面版 / 网页版 / 安卓计算器套件打开。

## 作为 AI 技能安装

- `SKILL.md`：给 AI 的总指令（工作流、最小示例、规则速记）。
- `references/spec.md`：完整规格字段、全部支持命令与参数、样式、限制与报错对照。
- `scripts/ggb_build.py`：生成器（CLI + 库，纯标准库）。
- `assets/examples/*.json`：三个可直接运行的示例（二次函数与顶点、三角形与圆、滑块与正弦波）。
- `agents/doubao.yaml`、`agents/openai.yaml`：技能界面描述（display_name：GGB 文件生成）。

把整个目录放入你的 Agent 技能目录即可；AI 读 `SKILL.md` 后会按工作流写 JSON 规格 → 调 `ggb_build.py` → 交付 `.ggb`。

## 示例规格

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

## 限制

- 不支持：结果数量不定的命令（Root/Extremum/Tangent 等）、CAS（Derivative/Integral/Solve）、3D、统计/概率、对线段/多边形/圆的变换、读取或修改已有 `.ggb`。
- 实现细节与完整命令表见 [references/spec.md](references/spec.md)。

## MCP 服务器版（`mcp/` 目录）

同仓库的 `mcp/` 目录提供一个零依赖的 MCP（Model Context Protocol）服务器 `geogebra-ggb-mcp`，让 Claude Code / Codex / Cursor 等 AI 助手直接调用 `ggb_create` / `ggb_validate` / `ggb_inspect` / `ggb_examples` 四个工具生成 `.ggb`：

```bash
pip install "git+https://github.com/fvhuu/geogebra-ggb-generator#subdirectory=mcp"
geogebra-ggb-mcp        # 启动 stdio MCP 服务器，也可用 build / validate / inspect / examples 子命令
```

详见 [mcp/README.md](mcp/README.md)。

## 许可

[MIT](LICENSE)
