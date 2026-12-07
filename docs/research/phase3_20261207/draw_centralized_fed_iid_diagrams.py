"""Build the Centralized vs Fed IID process and data-flow diagrams.

The self-contained HTML files are the source of truth. SVG and PNG files are
portable derivatives used by Markdown, GitHub Pages, and Notion.
"""

from __future__ import annotations

import html
import re
import shutil
import subprocess
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / "docs" / "research" / "teacher_dashboard" / "figures"

BG = "#f4f6f7"
PAPER = "#ffffff"
INK = "#17252e"
MUTED = "#5d6c76"
LINE = "#d7dfe4"
BLUE = "#17607a"
BLUE_SOFT = "#eaf2f6"
GREEN = "#2f7d63"
GREEN_SOFT = "#eaf4ef"
TEAL = "#2f6f8f"
TEAL_SOFT = "#eaf2f6"
CORAL = "#b4473a"
CORAL_SOFT = "#f8e9e6"
AMBER = "#9a6b1f"
AMBER_SOFT = "#f7f1e4"
FONT = "Microsoft JhengHei, Noto Sans TC, Arial, sans-serif"
ACTIVE_SLUG = "diagram"


def esc(value: str) -> str:
    return html.escape(value, quote=True)


def text(x: float, y: float, value: str, *, size: int = 16,
         color: str = INK, weight: int = 400, anchor: str = "start",
         spacing: float | None = None, opacity: float = 1.0) -> str:
    letter = f' letter-spacing="{spacing}px"' if spacing is not None else ""
    return (f'<text x="{x}" y="{y}" text-anchor="{anchor}" '
            f'font-family="{FONT}" font-size="{size}px" font-weight="{weight}" '
            f'fill="{color}" opacity="{opacity}"{letter}>{esc(value)}</text>')


def multiline(x: float, y: float, values: list[str], *, size: int = 16,
              color: str = INK, weight: int = 400, anchor: str = "middle",
              gap: int = 23) -> str:
    spans = "".join(
        f'<tspan x="{x}" dy="{0 if i == 0 else gap}">{esc(line)}</tspan>'
        for i, line in enumerate(values)
    )
    return (f'<text x="{x}" y="{y}" text-anchor="{anchor}" '
            f'font-family="{FONT}" font-size="{size}px" font-weight="{weight}" '
            f'fill="{color}">{spans}</text>')


def elbow(points: list[tuple[float, float]], *, color: str = MUTED,
          width: int = 2, marker: str = "arrow-muted") -> str:
    """Draw rounded orthogonal connector segments with an arrowhead."""
    if len(points) < 2:
        raise ValueError("An arrow needs at least two points")
    d = f"M {points[0][0]} {points[0][1]}"
    radius = 8
    for i in range(1, len(points) - 1):
        prev_x, prev_y = points[i - 1]
        x, y = points[i]
        next_x, next_y = points[i + 1]
        incoming = (1 if x > prev_x else -1) if prev_y == y else 0
        incoming_y = (1 if y > prev_y else -1) if prev_x == x else 0
        outgoing = (1 if next_x > x else -1) if next_y == y else 0
        outgoing_y = (1 if next_y > y else -1) if next_x == x else 0
        before = (x - incoming * radius, y - incoming_y * radius)
        after = (x + outgoing * radius, y + outgoing_y * radius)
        d += f" L {before[0]} {before[1]} Q {x} {y} {after[0]} {after[1]}"
    d += f" L {points[-1][0]} {points[-1][1]}"
    return (f'<path d="{d}" fill="none" stroke="{color}" stroke-width="{width}" '
            f'stroke-linecap="round" stroke-linejoin="round" marker-end="url(#{ACTIVE_SLUG}-{marker})"/>')


def straight(start: tuple[float, float], end: tuple[float, float], *,
             color: str = MUTED, width: int = 2, marker: str = "arrow-muted") -> str:
    return (f'<path d="M {start[0]} {start[1]} L {end[0]} {end[1]}" fill="none" '
            f'stroke="{color}" stroke-width="{width}" stroke-linecap="round" '
            f'marker-end="url(#{ACTIVE_SLUG}-{marker})"/>')


def round_node(x: int, y: int, w: int, h: int, *, fill: str = PAPER,
               stroke: str = LINE, radius: int = 12, width: int = 2) -> str:
    return (f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{radius}" '
            f'fill="{fill}" stroke="{stroke}" stroke-width="{width}"/>')


def data_node(x: int, y: int, w: int, h: int, *, fill: str = PAPER,
              stroke: str = BLUE, width: int = 2) -> str:
    inset = 16
    pts = f"{x + inset},{y} {x + w},{y} {x + w - inset},{y + h} {x},{y + h}"
    return f'<polygon points="{pts}" fill="{fill}" stroke="{stroke}" stroke-width="{width}" stroke-linejoin="round"/>'


def ellipse_node(x: int, y: int, w: int, h: int, *, fill: str = PAPER,
                stroke: str = BLUE, width: int = 2) -> str:
    return (f'<ellipse cx="{x + w / 2}" cy="{y + h / 2}" rx="{w / 2}" ry="{h / 2}" '
            f'fill="{fill}" stroke="{stroke}" stroke-width="{width}"/>')


def start_svg(slug: str, width: int, height: int, title_value: str,
              description: str) -> str:
    global ACTIVE_SLUG
    ACTIVE_SLUG = slug
    return f'''<svg xmlns="http://www.w3.org/2000/svg" id="{slug}-root" viewBox="0 0 {width} {height}" role="img" aria-labelledby="{slug}-title {slug}-desc">
<title id="{slug}-title">{esc(title_value)}</title>
<desc id="{slug}-desc">{esc(description)}</desc>
<defs>
  <marker id="{slug}-arrow-muted" markerWidth="10" markerHeight="10" refX="8" refY="5" orient="auto" markerUnits="strokeWidth"><path d="M0,0 L10,5 L0,10 z" fill="{MUTED}"/></marker>
  <marker id="{slug}-arrow-blue" markerWidth="10" markerHeight="10" refX="8" refY="5" orient="auto" markerUnits="strokeWidth"><path d="M0,0 L10,5 L0,10 z" fill="{BLUE}"/></marker>
  <marker id="{slug}-arrow-green" markerWidth="10" markerHeight="10" refX="8" refY="5" orient="auto" markerUnits="strokeWidth"><path d="M0,0 L10,5 L0,10 z" fill="{GREEN}"/></marker>
  <marker id="{slug}-arrow-coral" markerWidth="10" markerHeight="10" refX="8" refY="5" orient="auto" markerUnits="strokeWidth"><path d="M0,0 L10,5 L0,10 z" fill="{CORAL}"/></marker>
</defs>
<rect x="0" y="0" width="{width}" height="{height}" fill="{BG}"/>
'''


def header(kicker: str, title_value: str, subtitle: str) -> str:
    return (text(48, 36, kicker.upper(), size=11, color=TEAL, weight=700, spacing=1.3)
            + text(48, 73, title_value, size=28, color=INK, weight=700)
            + text(48, 101, subtitle, size=14, color=MUTED))


def tagged_card(x: int, y: int, w: int, h: int, *, tag: str,
                lines: list[str], stroke: str, fill: str = PAPER,
                shape: str = "process", title_size: int = 17,
                detail_size: int = 14, focal: bool = False) -> str:
    if shape == "data":
        shape_markup = data_node(x, y, w, h, fill=fill, stroke=stroke, width=2)
    else:
        shape_markup = round_node(x, y, w, h, fill=fill, stroke=stroke, width=2)
    tag_y = y + 22
    body_y = y + 49 if len(lines) <= 2 else y + 43
    result = [shape_markup]
    result.append(text(x + 18, tag_y, tag.upper(), size=10, color=stroke,
                       weight=700, spacing=1.0))
    size = title_size if len(lines) <= 2 else detail_size
    gap = 22 if size >= 16 else 20
    result.append(multiline(x + w / 2, body_y, lines, size=size,
                            color=INK, weight=600, gap=gap))
    if focal:
        result.append(f'<circle cx="{x + w - 18}" cy="{y + 18}" r="5" fill="{CORAL}"/>')
    return "\n".join(result)


def legend(y: int, items: list[tuple[str, str]]) -> str:
    total_width = 470
    x = 48
    result = [f'<line x1="48" y1="{y - 18}" x2="1232" y2="{y - 18}" stroke="{LINE}" stroke-width="1"/>']
    positions = [x + 30, x + 195, x + 355]
    for (label, kind), cx in zip(items, positions):
        if kind in {"data", "result"}:
            result.append(data_node(cx - 14, y - 10, 28, 18, fill=PAPER, stroke=BLUE, width=1.5))
        elif kind == "action":
            result.append(round_node(cx - 14, y - 10, 28, 18, fill=PAPER, stroke=MUTED, radius=4, width=1.5))
        else:
            result.append(ellipse_node(cx - 14, y - 10, 28, 18, fill=PAPER, stroke=TEAL, width=1.5))
        result.append(text(cx + 24, y + 4, label, size=11, color=MUTED, weight=500))
    return "\n".join(result)


def process_flowchart() -> str:
    slug = "centralized-fed-iid-flowchart"
    svg = [start_svg(
        slug, 1280, 1008,
        "Centralized 與 Fed IID 程式流程",
        "共同資料切分與 training-only discretization 後，Centralized 在 pooled table 誘導一次；Fed IID 依類別 round-robin 分 client，local induction 後 UNION。兩者用相同 held-out rows 評估，並比較 NoRule、single-decision、conflict 與 accuracy。",
    )]
    svg.append(header(
        "Phase 3 · code path review",
        "Centralized 與 Fed IID：程式流程",
        "共用同一份 split 與 held-out rows；差別在規則如何形成、合併，再進入相同評估。",
    ))

    # Shared preparation and comparison paths.
    svg.append(round_node(32, 116, 1216, 135, fill="#f8fafb", stroke=LINE, radius=16, width=1.5))
    svg.append(text(52, 141, "共同資料準備", size=11, color=MUTED, weight=700, spacing=1.0))
    svg.append(round_node(40, 310, 580, 185, fill=BLUE_SOFT, stroke="#c5d8e1", radius=16, width=1.5))
    svg.append(round_node(660, 310, 580, 185, fill=GREEN_SOFT, stroke="#c5dfd2", radius=16, width=1.5))

    # Connectors are deliberately drawn before nodes.
    svg.extend([
        straight((240, 189), (286, 189)),
        straight((596, 189), (680, 189)),
        elbow([(798, 223), (798, 270), (310, 270), (310, 326)], color=BLUE, marker="arrow-blue"),
        elbow([(1115, 223), (1115, 290), (970, 290), (970, 326)], color=GREEN, marker="arrow-green"),
        elbow([(1200, 189), (1232, 189), (1232, 593), (925, 593)], color=TEAL, marker="arrow-muted"),
        elbow([(310, 480), (310, 522), (505, 522), (505, 548)], color=BLUE, marker="arrow-blue"),
        elbow([(970, 480), (970, 522), (775, 522), (775, 548)], color=GREEN, marker="arrow-green"),
        straight((640, 638), (640, 671), color=MUTED),
        straight((640, 749), (640, 775), color=MUTED),
        straight((640, 847), (640, 865), color=MUTED),
    ])

    svg.append(ellipse_node(64, 157, 176, 64, fill=PAPER, stroke=BLUE))
    svg.append(multiline(152, 183, ["START", "dataset × seed"], size=15, color=INK, weight=600, gap=20))
    svg.append(tagged_card(286, 151, 310, 76, tag="Shared split",
                           lines=["固定 split + row IDs", "cuts 只用 Train 擬合"],
                           stroke=MUTED, fill=PAPER, shape="process", title_size=16))
    svg.append(tagged_card(680, 151, 520, 76, tag="Shared transformed data",
                           lines=["Freeze cuts → transformed Train + held-out Test", "兩條路徑使用相同 row IDs"],
                           stroke=TEAL, fill=TEAL_SOFT, shape="data", title_size=16))

    # Two parallel model paths.
    svg.append(tagged_card(80, 326, 500, 154, tag="Centralized · pooled training",
                           lines=["Pool all Train rows → global reduct + LEM2", "One induced rule set + default class", "No client-rule UNION stage"],
                           stroke=BLUE, fill=PAPER, title_size=18, detail_size=14))
    svg.append(tagged_card(700, 326, 500, 154, tag="Fed IID · client-local induction",
                           lines=["Class-wise round-robin → client rows", "Local reduct + LEM2 → exact-key UNION", "Coverage may rise; different decisions can conflict"],
                           stroke=GREEN, fill=PAPER, title_size=18, detail_size=14))

    svg.append(tagged_card(355, 548, 570, 90, tag="Same evaluation",
                           lines=["Same held-out Test IDs matched to both rule sets", "Collect candidate decisions for each Test row"],
                           stroke=TEAL, fill=TEAL_SOFT, shape="process", title_size=17))
    svg.append(tagged_card(355, 671, 570, 78, tag="Per-row candidate state",
                           lines=["NoRule  ·  one decision  ·  conflict (≥2 distinct decisions)"],
                           stroke=CORAL, fill=CORAL_SOFT, shape="data", title_size=16, focal=True))
    svg.append(tagged_card(355, 775, 570, 72, tag="Prediction",
                           lines=["Standard Voting + default class → one prediction per row"],
                           stroke=TEAL, fill=TEAL_SOFT, shape="process", title_size=15))

    # Descriptive readout, not a causal attribution.
    svg.append(round_node(48, 865, 1184, 78, fill=PAPER, stroke=LINE, radius=12, width=1.5))
    svg.append(text(68, 888, "83 DATASETS × 3 SEEDS · ARCHIVED REPLAY · DESCRIPTIVE ONLY", size=10,
                    color=MUTED, weight=700, spacing=0.7))
    facts = [
        (92, "Fed IID mean Accuracy", "+2.25 pp", BLUE),
        (390, "Coverage", "+24.85 pp", GREEN),
        (665, "NoRule", "−24.85 pp", TEAL),
        (900, "Overall conflict", "+19.06 pp", CORAL),
    ]
    for x, label, value, tint in facts:
        svg.append(text(x, 915, label, size=12, color=MUTED, weight=500))
        svg.append(text(x, 936, value, size=17, color=tint, weight=700))
    svg.append(legend(967, [("資料", "data"), ("處理步驟", "action"), ("開始", "start")]))
    svg.append(text(48, 997,
                    "Coverage 增加與 conflict 增加同時發生；舊 replay 缺逐列 paired predictions，不能把 +2.25 pp 拆成因果貢獻。",
                    size=11, color=MUTED))
    svg.append("</svg>")
    return "\n".join(svg)


def dataflow_diagram() -> str:
    slug = "centralized-fed-iid-dataflow"
    svg = [start_svg(
        slug, 1280, 1064,
        "Centralized 與 Fed IID 資料流與指標分母",
        "從原始標記資料到共同 split、training-only cuts、transformed train/test rows；train rows 分別進入 centralized pooled induction 與 Fed IID client-local induction/UNION。兩份規則與同一 held-out test rows 配對，逐列得到 NoRule、single-decision 或 conflict，最後聚合為 dataset×seed 指標。",
    )]
    svg.append(header(
        "Phase 3 · data lineage and metric denominators",
        "Centralized 與 Fed IID：資料流與指標分母",
        "先追資料列與規則表，再看 Test rows 如何變成 coverage、NoRule、conflict 與 Accuracy。",
    ))

    # Light lane panels sit behind their arrows and process cards.
    svg.append(round_node(48, 320, 544, 146, fill=BLUE_SOFT, stroke="#c5d8e1", radius=16, width=1.5))
    svg.append(round_node(688, 320, 544, 146, fill=GREEN_SOFT, stroke="#c5dfd2", radius=16, width=1.5))

    # Main data preparation line.
    svg.extend([
        straight((384, 169), (480, 169)),
        straight((800, 169), (896, 169)),
        elbow([(982, 210), (982, 278), (320, 278), (320, 337)], color=BLUE, marker="arrow-blue"),
        elbow([(1120, 210), (1120, 302), (960, 302), (960, 337)], color=GREEN, marker="arrow-green"),
        elbow([(320, 458), (320, 496), (486, 496), (486, 536)], color=BLUE, marker="arrow-blue"),
        elbow([(960, 458), (960, 496), (794, 496), (794, 536)], color=GREEN, marker="arrow-green"),
        elbow([(1216, 168), (1250, 168), (1250, 584), (970, 584)], color=TEAL, marker="arrow-muted"),
        straight((640, 632), (640, 667)),
        straight((640, 742), (640, 774)),
        straight((640, 846), (640, 874)),
    ])

    # Typed payloads and transformations.
    svg.append(tagged_card(64, 128, 320, 82, tag="Input · labeled rows",
                           lines=["Raw X, y + row IDs", "seed · target · feature schema"],
                           stroke=BLUE, fill=PAPER, shape="data", title_size=15))
    svg.append(tagged_card(480, 128, 320, 82, tag="Split + transform",
                           lines=["Fixed split; fit cuts on Train", "freeze cuts, apply to every split"],
                           stroke=MUTED, fill=PAPER, shape="process", title_size=15))
    svg.append(tagged_card(896, 128, 320, 82, tag="Shared output data",
                           lines=["Transformed Train X,y", "held-out Test X,y · same row IDs"],
                           stroke=TEAL, fill=TEAL_SOFT, shape="data", title_size=15))

    # Two model data paths; each box summarizes the artifact transformation.
    svg.append(tagged_card(64, 337, 512, 112, tag="Centralized · pooled table → rules",
                           lines=["All transformed Train rows are pooled", "Global reduct + one LEM2 induction", "Output: central rule table + default"],
                           stroke=BLUE, fill=PAPER, title_size=16, detail_size=14))
    svg.append(tagged_card(704, 337, 512, 112, tag="Fed IID · client rows → UNION rules",
                           lines=["Class-wise shuffle + round-robin allocation", "Local reduct / LEM2 → exact-key UNION", "Output: Fed rule table + pooled support/default"],
                           stroke=GREEN, fill=PAPER, title_size=16, detail_size=14))

    svg.append(tagged_card(320, 536, 640, 96, tag="Shared held-out rows",
                           lines=["Same Test X matched against each rule table", "Collect candidate decisions for each Test row"],
                           stroke=TEAL, fill=TEAL_SOFT, shape="process", title_size=16))
    svg.append(tagged_card(320, 667, 640, 75, tag="Per-row result",
                           lines=["NoRule  ·  one distinct decision  ·  conflict (≥2 decisions)"],
                           stroke=CORAL, fill=CORAL_SOFT, shape="data", title_size=16, focal=True))
    svg.append(tagged_card(320, 774, 640, 72, tag="Prediction resolver",
                           lines=["Standard Voting + default class → one prediction per row"],
                           stroke=TEAL, fill=TEAL_SOFT, shape="process", title_size=15))

    svg.append(round_node(180, 874, 920, 120, fill=PAPER, stroke=LINE, radius=12, width=1.5))
    svg.append(text(204, 898, "METRICS · DENOMINATORS", size=10, color=MUTED, weight=700, spacing=0.8))
    svg.append(multiline(640, 925, [
        "Accuracy · Coverage · NoRule · Overall conflict  ÷  all Test rows",
        "Conditional conflict  ÷  covered Test rows",
        "CSV: dataset × seed aggregates; no row-level paired predictions",
    ], size=13, color=INK, weight=600, gap=22))
    svg.append(legend(1016, [("資料表／規則表", "data"), ("轉換／評估", "action"), ("逐列結果", "result")]))
    svg.append(text(48, 1053,
                    "範圍：11/30 Centralized/Fed IID code review；這是既有 replay 的資料路徑，不是 V3 遠端執行追蹤。",
                    size=10, color=MUTED))
    svg.append("</svg>")
    return "\n".join(svg)


def html_document(svg: str, title_value: str, description: str,
                  width: int, height: int) -> str:
    return f'''<!doctype html>
<html lang="zh-Hant">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="description" content="{esc(description)}">
<title>{esc(title_value)}</title>
<style>
html,body{{margin:0;min-height:100%;background:{BG};color:{INK};font-family:{FONT};}}
.diagram-container{{width:100%;max-width:100%;overflow-x:auto;}}
svg{{display:block;width:100%;min-width:{width}px;height:auto;}}
@media print{{.diagram-container{{overflow:visible}}svg{{min-width:0}}}}
</style>
</head>
<body>
<main class="diagram-container">
{svg}
</main>
</body>
</html>
'''


def edge_binary() -> str:
    candidates = [
        shutil.which("msedge"),
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    ]
    for item in candidates:
        if item and Path(item).exists():
            return str(item)
    raise FileNotFoundError("Microsoft Edge is required to export diagram PNG files")


def export_png(html_path: Path, png_path: Path, width: int, height: int) -> None:
    edge = edge_binary()
    with tempfile.TemporaryDirectory(prefix="lem2-diagram-edge-") as profile:
        command = [
            edge, "--headless=new", "--disable-gpu", "--hide-scrollbars",
            "--no-first-run", f"--user-data-dir={profile}",
            f"--window-size={width},{height}", "--force-device-scale-factor=2",
            f"--screenshot={png_path}", html_path.resolve().as_uri(),
        ]
        result = subprocess.run(command, capture_output=True, text=True, timeout=45)
        if result.returncode != 0 or not png_path.exists():
            raise RuntimeError(
                "Edge PNG export failed: " + (result.stderr[-1000:] or result.stdout[-1000:])
            )


def write_diagram(stem: str, svg: str, title_value: str,
                  description: str, width: int, height: int) -> None:
    html_path = OUT / f"{stem}.html"
    svg_path = OUT / f"{stem}.svg"
    png_path = OUT / f"{stem}.png"
    html_path.write_text(html_document(svg, title_value, description, width, height), encoding="utf-8")
    # SVG is extracted from the canonical self-contained HTML, not authored as a
    # separate source. There is one top-level SVG and no nested SVG elements.
    match = re.search(r"<svg\b.*?</svg>", html_path.read_text(encoding="utf-8"), flags=re.DOTALL)
    if not match:
        raise RuntimeError(f"No inline SVG found in {html_path}")
    svg_path.write_text(match.group(0), encoding="utf-8")
    export_png(html_path, png_path, width, height)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    write_diagram(
        "centralized_fed_iid_flowchart",
        process_flowchart(),
        "Centralized 與 Fed IID：程式流程",
        "比較 Centralized 與 Fed IID 規則形成流程，並說明舊 replay 的描述性差異。",
        1280, 1008,
    )
    write_diagram(
        "centralized_fed_iid_dataflow",
        dataflow_diagram(),
        "Centralized 與 Fed IID：資料流與指標分母",
        "展示共同 split、training-only discretization、Centralized/Fed IID 規則資料流、held-out test 評估和指標分母。",
        1280, 1064,
    )
    print(f"Generated self-contained HTML, SVG, and PNG diagrams in {OUT}")


if __name__ == "__main__":
    main()
