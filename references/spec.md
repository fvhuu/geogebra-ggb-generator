# `.ggb` 规格参考（`scripts/ggb_build.py` 输入）

`.ggb` 是 zip 包，内含描述作图的 `geogebra.xml`。`ggb_build.py` 把下面这份 JSON 规格编译成完整的 `geogebra.xml` 并打包为 `.ggb`（纯标准库，无第三方依赖）。

## 目录

1. [顶层字段](#1-顶层字段)
2. [steps：自由值对象](#2-steps自由值对象-value)
3. [steps：命令对象](#3-steps命令对象-cmd--args)
4. [支持的命令清单](#4-支持的命令清单)
5. [样式字段](#5-样式字段)
6. [限制与常见错误](#6-限制与常见错误)

---

## 1. 顶层字段

| 字段 | 必需 | 说明 |
|---|---|---|
| `title` | 否 | 文件标题（写入 `construction title`）；CLI 未给 `-o` 时也用它当文件名 |
| `author` | 否 | 作者 |
| `subApp` | 否 | 默认 `"graphing"`（绘图）。另一常用值 `"geometry"`（几何） |
| `view` | 否 | 视图设置对象：`width`/`height`（默认 1280/800）、`axes`（默认 true）、`grid`（默认 false）、`window: [xmin, xmax, ymin, ymax]`（把该矩形完整框入视野，等比缩放、居中；不指定则约 ±12 个单位的默认视野） |
| `decimals` | 否 | 显示小数位（默认 2） |
| `angleUnit` | 否 | `"degree"`（默认）或 `"radian"` |
| `steps` | **是** | 有序对象数组；**后面的步骤才能引用前面定义的标签** |

最小示例：

```json
{"steps": [{"label": "A", "value": "(1, 2)"}, {"label": "B", "value": "(4, 6)"},
           {"label": "s1", "cmd": "Segment", "args": ["A", "B"]}]}
```

## 2. steps：自由值对象（`value`）

`{"label": 标签, "value": 字符串, "kind": 可选类型}`，可附加 slider 与样式字段。

`kind` 不写时自动判断：`"(x, y)"` → point，纯数字 → numeric，`true/false` → boolean，`{...}` → list；其余（函数、不等式）**必须**显式写 `kind`。

| kind | value 写法 | 说明 |
|---|---|---|
| `point` | `"(1, 2)"` | 自由点，坐标为数字字面量（不能写 `(1+2, 3)`；用命令或先定义数值） |
| `numeric` | `"3"`、`"-1.5"` | 数字字面量。可加 `"slider": {"min":0,"max":10,"x":120,"y":120,"width":300,"step":0.1}` → 变成可拖动滑块（`x`/`y` 为屏幕像素，`step` 可选动画步长） |
| `function` | `"x^2 - 2x - 3"` 或 `"f(x) = x^2"` | 生成 `label(x) = 表达式`；函数可引用前面定义的数值（如滑块 `"a * sin(b * x)"`） |
| `boolean` | `"true"` / `"false"` | 复选框；后面可被引用 |
| `list` | `"{1, 2, 3}"` | 列表 |
| `inequality` | `"x + y < 3"` | 二元不等式，绘制半平面填充 |

示例：

```json
{"label": "A", "value": "(1, 2)", "color": "#e53935", "pointSize": 7}
{"label": "a", "value": "1", "slider": {"min": 0, "max": 2, "step": 0.1}}
{"label": "f", "value": "a * sin(b * x)", "kind": "function", "thickness": 6}
{"label": "ineq1", "value": "x + y < 3", "kind": "inequality"}
```

## 3. steps：命令对象（`cmd` + `args`）

`{"label": 输出标签, "cmd": 命令名, "args": ["参数1", "参数2", ...]}`

- `args` 里每一项是 **GeoGebra 表达式字符串**：可以写标签（`"A"`）、数字（`"3"`）、坐标（`"(0, 0)"`）、公式（`"x^2"`、`"2*pi"`）、带引号的文本（`"\"面积 = \" + area"`）。
- 所有引用的标签都必须在前面已定义，否则脚本报 `未定义` 错误。
- 标签独占：`label` 是主输出名；多输出命令的辅助输出自动命名（见下）。

**多输出命令的自动命名**

- `Polygon(A,B,C,...)`：输出多边形 `label`，各边自动命名 `label_e1`, `label_e2`, ...（按顶点顺序，边数 = 顶点数）。
- `Intersect(对象1, 对象2)`（两参数）：输出两个点 `label_1`, `label_2`；若两参数都是直线/线段/射线/向量则只输出一个点 `label`。
- `Intersect(对象, 对象, 序号)`（三参数）：按序号取单个交点，输出 `label`。**推荐用这种形式拿单个点。**

## 4. 支持的命令清单

| 命令 | 典型参数 | 输出 | 说明 |
|---|---|---|---|
| `Segment` | `A, B` | segment | 线段 |
| `Line` | `A, B` | line | 过两点直线 |
| `Line` | `P, g` | line | 过点 P 平行于 g 的平行线（GeoGebra 原始语法） |
| `Ray` | `A, B` | ray | 射线（起点 A） |
| `Vector` | `A, B` | vector | 向量 |
| `Circle` | `C, 3` / `A, B` / `A, B, C` | conic | 圆心+半径 / 圆心+圆上一点 / 过三点 |
| `Ellipse` | `F1, F2, P` | conic | 两焦点 + 过一点 |
| `Hyperbola` | `F1, F2, P` | conic | 两焦点 + 过一点 |
| `Parabola` | `F, g` | conic | 焦点 + 准线 |
| `CircularArc` | `A, B, C` | conicpart | 圆弧（圆心、起点、终点） |
| `CircularSector` | `A, B, C` | conicpart | 扇形 |
| `Angle` | `A, B, C` | angle | ∠ABC（顶点 B） |
| `AngleBisector` | `A, B, C` | line | 角平分线 |
| `PerpendicularBisector` | `A, B` | line | 垂直平分线（别名 `LineBisector`） |
| `PerpendicularLine` | `P, g` | line | 过 P 垂直于 g（别名 `OrthogonalLine`） |
| `Midpoint` | `A, B` / `s` | point | 中点 |
| `Point` | `s` / `c` / `g` | point | 路径（线段/圆/直线）上的动点 |
| `UnitVector` | `v` | vector | 单位向量 |
| `PerpendicularVector` | `g` | vector | 垂直向量（别名 `OrthogonalVector`） |
| `PolyLine` | `A, B, C, ...` | polyline | 折线 |
| `Intersect` | `a, b` 或 `a, b, 1` | point(×1~2) | 交点；见上节输出规则 |
| `Distance` | `A, B` | numeric | 距离（数值） |
| `Area` | `poly1` | numeric | 多边形面积 |
| `Perimeter` | `poly1` | numeric | 多边形周长 |
| `Length` | `s1` | numeric | 线段/曲线长度 |
| `Slope` | `l1` | numeric | 直线斜率 |
| `Translate` | `A, v` | point | 点按向量平移 |
| `Rotate` | `A, 90, C` | point | 点绕 C 旋转 90°（度） |
| `Reflect` | `A, s1` / `A, B` | point | 关于直线/点对称（别名 `Mirror`） |
| `Dilate` | `A, 2, C` | point | 以 C 为中心位似（缩放 2 倍） |
| `Text` | `"\"面积 = \" + area", "(3, 1)"` | text | 文本，支持字符串拼接、中文、下标 `x_1` |
| `Sequence` | `k^2, k, 1, 5` | list | 序列（列表） |
| `Curve` | `cos(t), sin(t), t, 0, 2*pi` | curvecartesian | 参数曲线（别名 `CurveCartesian`） |

> `Translate`/`Rotate`/`Reflect`/`Dilate` 仅支持**点**的变换（输出单点）。线段、多边形的变换会产生多个隐藏辅助点，未纳入支持。

## 5. 样式字段

任意 step 可附带（自由值与命令均可）：

| 字段 | 类型 | 默认 | 说明 |
|---|---|---|---|
| `color` | `"#rrggbb"` 或 `[r,g,b]` | GeoGebra 默认 | 对象颜色 |
| `showLabel` | bool | 大多 `true`；`polygon` 默认 `false` | 是否显示代数标签 |
| `show` | bool | `true` | `false` 时隐藏对象 |
| `thickness` | int | `5` | 线宽（线段/直线/圆/函数/曲线等） |
| `pointSize` | int | `5` | 点大小（point 类型） |

## 6. 限制与常见错误

**不支持的对象/命令**（脚本会报 `不支持的命令`）：

- 输出个数随结果变化的命令：`Root`、`Extremum`、`Roots`、`Tangent`（多解时输出数不定）。
- CAS 类：`Derivative`、`Integral`、`Solve`、`NSolve` 等（在纯 graphing 的套件里非核心；生成 XML 需要 CAS 输出记录）。
- 3D 命令（`Sphere`、`Cube`、`Plane` 等）、统计/概率命令、`Slider`/`ZoomIn` 等脚本命令（滑块用 `numeric` + `slider` 代替）。
- 复杂变换（对线段/多边形/圆做 `Translate`/`Rotate`/`Reflect`/`Dilate`）。

**常见错误提示与解决**

| 报错 | 原因 / 解决 |
|---|---|
| `输入 'X' 中的 'X' 未定义` | 标签拼写/大小写不符，或对象定义在当前步骤之后；先定义再引用 |
| `标签 'A' 重复定义` | 同一 label 用了两次；换名（含自动生成的 `xxx_e1`、`xxx_1` 也要避开） |
| `无法判断 value=... 的类型` | 自由值不是坐标/纯数字/bool/list，需写 `"kind": "function"` 或 `"inequality"` |
| `自由数值需为数字字面量` | 把表达式写成 numeric；改用 `Distance`、`Area` 等命令，或写成函数 |
| `point 的 value 需为数值坐标形式` | 坐标带运算；先定义数值或改用 `Midpoint`、`Intersect` 等 |

**其它说明**

- 标签必须字母开头，只能含字母/数字/下划线，区分大小写；一个步骤一个主标签。
- 自由 `numeric` 在 GeoGebra 里默认会被渲染为滑块（不想要可 `show: false`，或改用命令生成的数值）。
- 生成的文件是标准 GeoGebra 5.0+ XML（`app="suite"`），可在 GeoGebra 桌面版 / 网页版 / 计算器套件 / 离线移植版中打开；视图坐标按 `view.window` 等比框入，窗口尺寸取 `view.width/height`（默认 1280×800，已预留套件顶栏和侧栏）。
- 不支持读取或修改已有 `.ggb`；需基于已有文件改动时，先解包取其 `geogebra.xml` 参考结构，再用本生成器重建。
