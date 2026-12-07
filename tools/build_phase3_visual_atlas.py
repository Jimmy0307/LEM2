from pathlib import Path


OUT_DIR = Path(__file__).resolve().parents[1] / "docs" / "research" / "teacher_dashboard" / "figures"
OUT_DIR.mkdir(parents=True, exist_ok=True)

SVG = r'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 1940" role="img" aria-labelledby="phase3-atlas-title phase3-atlas-desc">
<title id="phase3-atlas-title">LEM2 Phase 3 visual atlas</title>
<desc id="phase3-atlas-desc">A visual summary of the LEM2 V2 scalability review, V3 engineering acceptance, evidence levels, and release blockers for 2026-11-30 through 2026-12-07.</desc>
<defs>
  <marker id="arrow-muted" markerWidth="10" markerHeight="10" refX="8" refY="5" orient="auto"><path d="M0 0 L10 5 L0 10 Z" fill="#7d8b93"/></marker>
  <marker id="arrow-green" markerWidth="10" markerHeight="10" refX="8" refY="5" orient="auto"><path d="M0 0 L10 5 L0 10 Z" fill="#2f7d63"/></marker>
  <style>
    .paper{fill:#f7f7f2}.panel{fill:#ffffff;stroke:#d7dfe4;stroke-width:2}.ink{fill:#17252e}.muted{fill:#5d6c76}.rule{stroke:#d7dfe4;stroke-width:2}.soft{fill:#eef2f2}.green{fill:#2f7d63}.green-tint{fill:#d8ece3}.blue{fill:#17607a}.blue-tint{fill:#e1eef2}.amber{fill:#a97626}.amber-tint{fill:#fbf3e3}.red{fill:#b4473a}.red-tint{fill:#f8e4e1}.white{fill:#ffffff}.serif{font-family:Georgia,'Noto Serif TC','Microsoft JhengHei',serif}.sans{font-family:'Noto Sans TC','Microsoft JhengHei',Arial,sans-serif}.mono{font-family:'SFMono-Regular',Consolas,monospace}.title{font-size:34px;font-weight:700}.h2{font-size:24px;font-weight:700}.h3{font-size:18px;font-weight:700}.label{font-size:14px;font-weight:700;letter-spacing:1.5px}.body{font-size:16px}.small{font-size:14px}.tiny{font-size:12px}.tag{font-size:12px;font-weight:700;letter-spacing:1px}.center{text-anchor:middle}.right{text-anchor:end}.line{fill:none;stroke:#7d8b93;stroke-width:3;stroke-linecap:round;stroke-linejoin:round;marker-end:url(#arrow-muted)}.line-green{fill:none;stroke:#2f7d63;stroke-width:3;stroke-linecap:round;stroke-linejoin:round;marker-end:url(#arrow-green)}
  </style>
</defs>
<rect class="paper" x="0" y="0" width="1200" height="1940"/>

<!-- Header -->
<text x="48" y="54" class="label muted sans">LEM2 / RESEARCH VISUAL ATLAS / 2026-11-30—12-07</text>
<text x="48" y="96" class="title ink serif">From scalability risk to release evidence</text>
<text x="48" y="128" class="body muted sans">V2 code review → V3 engineering acceptance → remote gates still required</text>
<line x1="48" y1="152" x2="1152" y2="152" class="rule"/>

<!-- 01 Research spine -->
<rect x="48" y="184" width="1104" height="286" rx="8" class="panel"/>
<text x="76" y="224" class="label blue sans">01 / RESEARCH SPINE</text>
<text x="76" y="260" class="h2 ink serif">先回答問題，再允許 release</text>
<text x="76" y="290" class="small muted sans">本週的主張是 engineering acceptance；不是 full-scale effect、remote pilot 或 formal release。</text>

<!-- arrows first -->
<path d="M200 378 H236" class="line"/><path d="M380 378 H416" class="line"/><path d="M560 378 H596" class="line-green"/><path d="M740 378 H776" class="line"/><path d="M920 378 H956" class="line"/>
<!-- nodes -->
<g class="sans">
  <rect x="76" y="326" width="124" height="104" rx="6" class="soft" stroke="#d7dfe4" stroke-width="2"/><text x="92" y="350" class="tag blue">INPUT</text><text x="92" y="378" class="h3 ink">教授 QA</text><text x="92" y="402" class="small muted">Q1–Q5 + 12/02</text>
  <rect x="256" y="326" width="124" height="104" rx="6" class="soft" stroke="#d7dfe4" stroke-width="2"/><text x="272" y="350" class="tag blue">AUDIT</text><text x="272" y="378" class="h3 ink">V2 review</text><text x="272" y="402" class="small muted">scalability risk</text>
  <rect x="436" y="326" width="124" height="104" rx="6" class="green-tint" stroke="#2f7d63" stroke-width="3"/><text x="452" y="350" class="tag green">PASS</text><text x="452" y="378" class="h3 ink">V3 gates</text><text x="452" y="402" class="small muted">local / x86_64</text>
  <rect x="616" y="326" width="124" height="104" rx="6" class="green-tint" stroke="#2f7d63" stroke-width="2"/><text x="632" y="350" class="tag green">CHECK</text><text x="632" y="378" class="h3 ink">Parity</text><text x="632" y="402" class="small muted">0 differences</text>
  <rect x="796" y="326" width="124" height="104" rx="6" class="amber-tint" stroke="#a97626" stroke-width="2"/><text x="812" y="350" class="tag amber">NEXT</text><text x="812" y="378" class="h3 ink">Remote</text><text x="812" y="402" class="small muted">freeze + ARM64</text>
  <rect x="976" y="326" width="124" height="104" rx="6" class="red-tint" stroke="#b4473a" stroke-width="2"/><text x="992" y="350" class="tag red">BLOCKED</text><text x="992" y="378" class="h3 ink">Release</text><text x="992" y="402" class="small muted">pilot / tag</text>
</g>

<!-- 02 Architecture delta -->
<rect x="48" y="506" width="1104" height="504" rx="8" class="panel"/>
<text x="76" y="546" class="label blue sans">02 / ARCHITECTURE DELTA</text>
<text x="76" y="582" class="h2 ink serif">V2 的風險，如何變成 V3 的 guardrail</text>
<text x="76" y="612" class="small muted sans">這是工程對應關係，不是把 V3 寫成新的 scientific effect。</text>
<text x="168" y="652" class="label muted sans center">V2 / FAILURE MODE</text><text x="1032" y="652" class="label green sans center">V3 / CONTROL</text>
<!-- delta arrows first -->
<path d="M500 710 H700" class="line-green"/><path d="M500 790 H700" class="line-green"/><path d="M500 870 H700" class="line-green"/><path d="M500 950 H700" class="line-green"/>
<g class="sans">
  <rect x="76" y="678" width="424" height="64" rx="6" class="soft" stroke="#d7dfe4" stroke-width="2"/><text x="96" y="704" class="h3 ink">Exact combinations + groupby</text><text x="96" y="726" class="small muted">高維成本；profile 約 97.7% 該次時間</text>
  <rect x="700" y="678" width="424" height="64" rx="6" class="green-tint" stroke="#2f7d63" stroke-width="2"/><text x="720" y="704" class="h3 ink">Compressed table + core pruning</text><text x="720" y="726" class="small muted">保留 minimum-cardinality / tie-break</text>
  <rect x="76" y="758" width="424" height="64" rx="6" class="soft" stroke="#d7dfe4" stroke-width="2"/><text x="96" y="784" class="h3 ink">Dense support / match matrices</text><text x="96" y="806" class="small muted">峰值記憶體不透明，可能放大 OOM</text>
  <rect x="700" y="758" width="424" height="64" rx="6" class="green-tint" stroke="#2f7d63" stroke-width="2"/><text x="720" y="784" class="h3 ink">Bitset-oriented bounded path</text><text x="720" y="806" class="small muted">parity gate 約束，不宣稱 full-scale speed</text>
  <rect x="76" y="838" width="424" height="64" rx="6" class="soft" stroke="#d7dfe4" stroke-width="2"/><text x="96" y="864" class="h3 ink">Recursive greedy + large cache</text><text x="96" y="886" class="small muted">約 1,000 features 後 recursion risk</text>
  <rect x="700" y="838" width="424" height="64" rx="6" class="green-tint" stroke="#2f7d63" stroke-width="2"/><text x="720" y="864" class="h3 ink">Iterative greedy + bounded cache</text><text x="720" y="886" class="small muted">900 / 1,200 / 2,000 tested cases complete</text>
  <rect x="76" y="918" width="424" height="64" rx="6" class="soft" stroke="#d7dfe4" stroke-width="2"/><text x="96" y="944" class="h3 ink">Task checkpoint + oversubscription</text><text x="96" y="966" class="small muted">16 GiB × 16 tasks / 64 GiB container risk</text>
  <rect x="700" y="918" width="424" height="64" rx="6" class="green-tint" stroke="#2f7d63" stroke-width="2"/><text x="720" y="944" class="h3 ink">Arm checkpoint + memory-aware scheduler</text><text x="720" y="966" class="small muted">admission、OOM/SIGKILL breaker、retry</text>
</g>
<text x="76" y="990" class="tiny muted sans">V2 的數學路徑沒有被這份 review 判定為已證實錯誤；問題是 scalability 與 observability。</text>

<!-- 03 Scorecard -->
<rect x="48" y="1046" width="1104" height="352" rx="8" class="panel"/>
<text x="76" y="1086" class="label blue sans">03 / ACCEPTANCE SCORECARD</text>
<text x="76" y="1122" class="h2 ink serif">可重現的本機證據，清楚標出它的邊界</text>
<text x="76" y="1152" class="small muted sans">每個數字都保留 scope：local/container、x86_64、不是大型 remote benchmark。</text>
<text x="76" y="1194" class="h3 ink sans">Container gate 14</text>
<rect x="76" y="1214" width="600" height="36" rx="4" fill="#eef2f2"/>
<rect x="76" y="1214" width="563" height="36" rx="4" class="green"/><rect x="639" y="1214" width="37" height="36" class="amber"/>
<text x="88" y="1238" class="small white sans">457 passed</text><text x="648" y="1238" class="tiny white sans">28</text>
<text x="76" y="1282" class="small muted sans">0 failed · 28 skipped · 8 CPU · 8g · network none</text>
<line x1="76" y1="1304" x2="676" y2="1304" class="rule"/>
<text x="76" y="1332" class="small muted sans">423 exact oracle tests</text><text x="676" y="1332" class="h3 green sans right">PASS</text>
<text x="76" y="1362" class="small muted sans">504 checkpoints · 54,388 fields</text><text x="676" y="1362" class="h3 green sans right">0 diff</text>
<g class="sans">
  <rect x="744" y="1190" width="176" height="92" rx="6" class="green-tint" stroke="#2f7d63" stroke-width="2"/><text x="764" y="1216" class="tag green">PARITY</text><text x="764" y="1250" class="title ink">36/36</text><text x="764" y="1270" class="tiny muted">historical exact match</text>
  <rect x="940" y="1190" width="176" height="92" rx="6" class="blue-tint" stroke="#17607a" stroke-width="2"/><text x="960" y="1216" class="tag blue">DECOMP</text><text x="960" y="1250" class="title ink">0/14,256</text><text x="960" y="1270" class="tiny muted">aggregate mismatch</text>
  <rect x="744" y="1302" width="372" height="64" rx="6" class="amber-tint" stroke="#a97626" stroke-width="2"/><text x="764" y="1328" class="tag amber">OOM DRILL</text><text x="764" y="1352" class="h3 ink">1 GB container → breaker → retry OK</text>
</g>

<!-- 04 Release gates -->
<rect x="48" y="1434" width="1104" height="456" rx="8" class="panel"/>
<text x="76" y="1474" class="label blue sans">04 / EVIDENCE → RELEASE</text>
<text x="76" y="1510" class="h2 ink serif">Evidence level 決定下一步，不由文字敘述代替</text>
<text x="76" y="1540" class="small muted sans">A/B 是可讀來源；C 仍是轉述；D 代表尚未完成或原始證據未回收。</text>
<g class="sans">
  <rect x="76" y="1564" width="238" height="42" rx="4" class="green-tint"/><text x="94" y="1590" class="h3 green">A</text><text x="124" y="1590" class="small ink">local tests / JSON / CSV</text>
  <rect x="326" y="1564" width="238" height="42" rx="4" class="blue-tint"/><text x="344" y="1590" class="h3 blue">B</text><text x="374" y="1590" class="small ink">GitHub / QA / handoff</text>
  <rect x="576" y="1564" width="238" height="42" rx="4" class="amber-tint"/><text x="594" y="1590" class="h3 amber">C</text><text x="624" y="1590" class="small ink">reported, raw receipt missing</text>
  <rect x="826" y="1564" width="290" height="42" rx="4" class="red-tint"/><text x="844" y="1590" class="h3 red">D</text><text x="874" y="1590" class="small ink">not run / evidence absent</text>
</g>
<!-- kanban cards -->
<text x="76" y="1640" class="label green sans">DONE</text><text x="436" y="1640" class="label amber sans">VERIFY NEXT</text><text x="796" y="1640" class="label red sans">BLOCKED</text>
<g class="sans">
  <rect x="76" y="1660" width="300" height="54" rx="6" class="green-tint" stroke="#2f7d63" stroke-width="2"/><text x="96" y="1693" class="h3 ink">14 local gates + parity</text>
  <rect x="76" y="1730" width="300" height="54" rx="6" class="green-tint" stroke="#2f7d63" stroke-width="2"/><text x="96" y="1763" class="h3 ink">Pages release gates + smoke check</text>
  <rect x="436" y="1660" width="300" height="54" rx="6" class="amber-tint" stroke="#a97626" stroke-width="2"/><text x="456" y="1693" class="h3 ink">V2 freeze + checkpoint audit</text>
  <rect x="436" y="1730" width="300" height="54" rx="6" class="amber-tint" stroke="#a97626" stroke-width="2"/><text x="456" y="1763" class="h3 ink">ARM64 + large calibration</text>
  <rect x="796" y="1660" width="320" height="54" rx="6" class="red-tint" stroke="#b4473a" stroke-width="2"/><text x="816" y="1693" class="h3 ink">dc2a706 raw evidence</text>
  <rect x="796" y="1730" width="320" height="54" rx="6" class="red-tint" stroke="#b4473a" stroke-width="2"/><text x="816" y="1763" class="h3 ink">formal remote pilot / release tag</text>
</g>
<text x="76" y="1832" class="small muted sans">Release rule：G1–G5、contract/hash freeze、remote evidence 與 ARM64／large calibration 全部通過後，才允許 formal pilot 或 tag。</text>
<text x="76" y="1864" class="tiny muted mono">d3d772db visible ≠ remote pilot complete · dc2a706 unresolved · V2/V3 remain separate batches</text>
</svg>'''


HTML = f'''<!doctype html>
<html lang="zh-Hant">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>LEM2 Phase 3 visual atlas</title>
<style>
:root{{color-scheme:light;--paper:#f7f7f2;--ink:#17252e;--muted:#5d6c76;--rule:#d7dfe4;--link:#17607a}}
*{{box-sizing:border-box}}
body{{margin:0;background:var(--paper);color:var(--ink);font-family:"Noto Sans TC","Microsoft JhengHei",Arial,sans-serif}}
main{{max-width:1240px;margin:0 auto;padding:28px 20px 48px}}
.eyebrow{{color:var(--muted);font-size:12px;font-weight:700;letter-spacing:.12em}}
h1{{font-family:Georgia,"Noto Serif TC","Microsoft JhengHei",serif;font-size:clamp(28px,4vw,44px);line-height:1.2;margin:10px 0 6px}}
p{{color:var(--muted);line-height:1.7;margin:0 0 16px}}
.frame{{overflow-x:auto;border:1px solid var(--rule);background:#fff;padding:0}}
svg{{display:block;min-width:1200px;width:1200px;height:auto}}
.caption{{font-size:13px;margin-top:12px}}
a{{color:var(--link)}}
@media print{{main{{max-width:none;padding:0}}.frame{{border:0}}.caption{{display:none}}}}
</style>
</head>
<body>
<main>
<div class="eyebrow">LEM2 / RESEARCH VISUAL ATLAS / 2026-11-30—12-07</div>
<h1>From scalability risk to release evidence</h1>
<p>四張圖把本週的研究主線、V2→V3 工程對應、可重現驗收與 release blocker 放在同一張可追溯畫布上。</p>
<div class="frame">{SVG}</div>
<p class="caption">資料邊界：V3 數字是本機／x86_64 container acceptance；尚不代表大型 benchmark、ARM64、remote pilot 或正式 research release。回到 <a href="../index.html#phase3-20261207">teacher dashboard Phase 3</a>。</p>
</main>
</body>
</html>'''

(OUT_DIR / "phase3_visual_atlas.svg").write_text(SVG, encoding="utf-8")
(OUT_DIR / "phase3_visual_atlas.html").write_text(HTML, encoding="utf-8")
print(f"wrote {OUT_DIR / 'phase3_visual_atlas.svg'}")
print(f"wrote {OUT_DIR / 'phase3_visual_atlas.html'}")
