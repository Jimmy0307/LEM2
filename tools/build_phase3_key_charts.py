from pathlib import Path


OUT_DIR = Path(__file__).resolve().parents[1] / "docs" / "research" / "teacher_dashboard" / "figures"
OUT_DIR.mkdir(parents=True, exist_ok=True)

SVG = r'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 1460" role="img" aria-labelledby="phase3-charts-title phase3-charts-desc">
<title id="phase3-charts-title">LEM2 Phase 3 key data charts</title>
<desc id="phase3-charts-desc">Three data charts show the 80/20 versus 64/16/20 accuracy comparison, zero mismatch parity rails, and the current status of seven release gates.</desc>
<defs>
  <style>
    .paper{fill:#f7f7f2}.panel{fill:#ffffff;stroke:#d7dfe4;stroke-width:2}.ink{fill:#17252e}.muted{fill:#5d6c76}.rule{stroke:#d7dfe4;stroke-width:2}.blue{fill:#17607a}.green{fill:#2f7d63}.green-tint{fill:#d8ece3}.amber{fill:#a97626}.amber-tint{fill:#fbf3e3}.red{fill:#b4473a}.red-tint{fill:#f8e4e1}.soft{fill:#eef2f2}.white{fill:#ffffff}.serif{font-family:Georgia,'Noto Serif TC','Microsoft JhengHei',serif}.sans{font-family:'Noto Sans TC','Microsoft JhengHei',Arial,sans-serif}.mono{font-family:'SFMono-Regular',Consolas,monospace}.title{font-size:34px;font-weight:700}.h2{font-size:24px;font-weight:700}.h3{font-size:18px;font-weight:700}.body{font-size:16px}.small{font-size:14px}.tiny{font-size:12px}.label{font-size:13px;font-weight:700;letter-spacing:1.3px}.center{text-anchor:middle}.right{text-anchor:end}.axis{stroke:#aeb9bf;stroke-width:2}.grid{stroke:#e3e8ea;stroke-width:1}.bar-blue{fill:#17607a}.bar-green{fill:#2f7d63}.bar-gray{fill:#b6c2c7}
  </style>
</defs>
<rect class="paper" x="0" y="0" width="1200" height="1460"/>
<text x="48" y="54" class="label muted sans">LEM2 / KEY DATA CHARTS / 2026-11-30—12-07</text>
<text x="48" y="98" class="title ink serif">What the numbers actually say</text>
<text x="48" y="130" class="body muted sans">Data first: accuracy comparison, parity mismatch, and release readiness.</text>
<line x1="48" y1="154" x2="1152" y2="154" class="rule"/>

<!-- Chart 1: accuracy comparison -->
<rect x="48" y="184" width="1104" height="452" rx="8" class="panel"/>
<text x="76" y="224" class="label blue sans">01 / ACCURACY COMPARISON</text>
<text x="76" y="260" class="h2 ink serif">80/20 與 64/16/20：四個 regime 的 Test Accuracy</text>
<text x="76" y="290" class="small muted sans">A row；每個 regime 取六種固定 policy 的最高值。不是 validation selection，也不是 full-scale estimate。</text>
<line x1="118" y1="528" x2="830" y2="528" class="axis"/><line x1="118" y1="324" x2="118" y2="528" class="axis"/>
<line x1="118" y1="528" x2="830" y2="528" class="grid"/><line x1="118" y1="460" x2="830" y2="460" class="grid"/><line x1="118" y1="392" x2="830" y2="392" class="grid"/><line x1="118" y1="324" x2="830" y2="324" class="grid"/>
<text x="104" y="532" class="tiny muted sans right">50</text><text x="104" y="464" class="tiny muted sans right">55</text><text x="104" y="396" class="tiny muted sans right">60</text><text x="104" y="328" class="tiny muted sans right">65</text>
<!-- y = 528 - (value - 50) * 13.6 -->
<g class="sans">
  <rect x="180" y="383" width="42" height="145" class="bar-blue"/><rect x="228" y="382" width="42" height="146" class="bar-green"/><text x="201" y="373" class="tiny blue center">60.63</text><text x="249" y="372" class="tiny green center">60.72</text>
  <rect x="348" y="354" width="42" height="174" class="bar-blue"/><rect x="396" y="351" width="42" height="177" class="bar-green"/><text x="369" y="344" class="tiny blue center">62.83</text><text x="417" y="341" class="tiny green center">62.97</text>
  <rect x="516" y="388" width="42" height="140" class="bar-blue"/><rect x="564" y="391" width="42" height="137" class="bar-green"/><text x="537" y="378" class="tiny blue center">60.30</text><text x="585" y="381" class="tiny green center">60.24</text>
  <rect x="684" y="464" width="42" height="64" class="bar-blue"/><rect x="732" y="460" width="42" height="68" class="bar-green"/><text x="705" y="454" class="tiny blue center">54.67</text><text x="753" y="450" class="tiny green center">55.00</text>
  <text x="225" y="552" class="small ink center">Centralized</text><text x="393" y="552" class="small ink center">Fed IID</text><text x="561" y="552" class="small ink center">Fed α=.5</text><text x="729" y="552" class="small ink center">Fed α=.1</text>
  <rect x="884" y="350" width="18" height="18" class="bar-blue"/><text x="914" y="365" class="small ink">80/20</text><rect x="884" y="386" width="18" height="18" class="bar-green"/><text x="914" y="401" class="small ink">64/16/20</text>
  <text x="884" y="448" class="h3 ink">讀圖重點</text><text x="884" y="478" class="small muted">IID 差距很小：+0.14 pp</text><text x="884" y="504" class="small muted">α=.5 略低：−0.06 pp</text><text x="884" y="530" class="small muted">α=.1 略高：+0.33 pp</text>
</g>

<!-- Chart 2: parity rails -->
<rect x="48" y="666" width="1104" height="438" rx="8" class="panel"/>
<text x="76" y="706" class="label blue sans">02 / PARITY MISMATCH</text>
<text x="76" y="742" class="h2 ink serif">所有已核對欄位：mismatch = 0</text>
<text x="76" y="772" class="small muted sans">每條 rail 顯示「mismatch / compared fields」；不同列的 unit 不同，長度只表達核對規模。</text>
<line x1="330" y1="818" x2="1010" y2="818" class="axis"/>
<g class="sans">
  <text x="76" y="850" class="h3 ink">V2/V3 small all</text><rect x="330" y="834" width="594" height="24" rx="4" class="green-tint"/><rect x="330" y="834" width="594" height="24" rx="4" class="green"/><text x="944" y="852" class="small green">0 / 54,388</text>
  <text x="76" y="900" class="h3 ink">evidence = none</text><rect x="330" y="884" width="450" height="24" rx="4" class="green-tint"/><rect x="330" y="884" width="450" height="24" rx="4" class="green"/><text x="800" y="902" class="small green">0 / 25,764</text>
  <text x="76" y="950" class="h3 ink">aggregate decomposition</text><rect x="330" y="934" width="390" height="24" rx="4" class="green-tint"/><rect x="330" y="934" width="390" height="24" rx="4" class="green"/><text x="740" y="952" class="small green">0 / 14,256</text>
  <text x="76" y="1000" class="h3 ink">OpenML 40994</text><rect x="330" y="984" width="240" height="24" rx="4" class="green-tint"/><rect x="330" y="984" width="240" height="24" rx="4" class="green"/><text x="590" y="1002" class="small green">0 / 4,956</text>
  <text x="76" y="1050" class="h3 ink">historical / F3-F4</text><rect x="330" y="1034" width="160" height="24" rx="4" class="green-tint"/><rect x="330" y="1034" width="160" height="24" rx="4" class="green"/><text x="510" y="1052" class="small green">0 / 36 + 264</text>
</g>

<!-- Chart 3: release status -->
<rect x="48" y="1134" width="1104" height="278" rx="8" class="panel"/>
<text x="76" y="1174" class="label blue sans">03 / RELEASE READINESS</text>
<text x="76" y="1210" class="h2 ink serif">7 gates：本機已過，remote release 未過</text>
<text x="76" y="1240" class="small muted sans">狀態不是 completion percentage；它是下一個可核對的研究關卡。</text>
<g class="sans">
  <rect x="76" y="1270" width="136" height="54" rx="6" class="amber-tint" stroke="#a97626" stroke-width="2"/><text x="144" y="1292" class="h3 amber center">G1</text><text x="144" y="1312" class="tiny ink center">V2 freeze</text>
  <rect x="226" y="1270" width="136" height="54" rx="6" class="red-tint" stroke="#b4473a" stroke-width="2"/><text x="294" y="1292" class="h3 red center">G2</text><text x="294" y="1312" class="tiny ink center">dc2a706</text>
  <rect x="376" y="1270" width="136" height="54" rx="6" class="amber-tint" stroke="#a97626" stroke-width="2"/><text x="444" y="1292" class="h3 amber center">G3</text><text x="444" y="1312" class="tiny ink center">remote V3</text>
  <rect x="526" y="1270" width="136" height="54" rx="6" class="amber-tint" stroke="#a97626" stroke-width="2"/><text x="594" y="1292" class="h3 amber center">G4</text><text x="594" y="1312" class="tiny ink center">ARM64</text>
  <rect x="676" y="1270" width="136" height="54" rx="6" class="amber-tint" stroke="#a97626" stroke-width="2"/><text x="744" y="1292" class="h3 amber center">G5</text><text x="744" y="1312" class="tiny ink center">large cal.</text>
  <rect x="826" y="1270" width="136" height="54" rx="6" class="red-tint" stroke="#b4473a" stroke-width="2"/><text x="894" y="1292" class="h3 red center">G6</text><text x="894" y="1312" class="tiny ink center">formal pilot</text>
  <rect x="976" y="1270" width="136" height="54" rx="6" class="red-tint" stroke="#b4473a" stroke-width="2"/><text x="1044" y="1292" class="h3 red center">G7</text><text x="1044" y="1312" class="tiny ink center">release tag</text>
  <rect x="76" y="1350" width="18" height="18" class="green"/><text x="104" y="1365" class="small muted">green = passed local engineering gate</text><rect x="394" y="1350" width="18" height="18" class="amber"/><text x="422" y="1365" class="small muted">amber = verify next</text><rect x="664" y="1350" width="18" height="18" class="red"/><text x="692" y="1365" class="small muted">red = blocker</text>
</g>
<text x="76" y="1390" class="tiny muted mono">d3d772db visible ≠ remote pilot complete · dc2a706 unresolved · V2/V3 stay separate</text>
</svg>'''

HTML = f'''<!doctype html>
<html lang="zh-Hant">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>LEM2 Phase 3 key data charts</title>
<style>
:root{{color-scheme:light;--paper:#f7f7f2;--ink:#17252e;--muted:#5d6c76;--rule:#d7dfe4}}
*{{box-sizing:border-box}}body{{margin:0;background:var(--paper);color:var(--ink);font-family:"Noto Sans TC","Microsoft JhengHei",Arial,sans-serif}}
main{{max-width:1240px;margin:0 auto;padding:28px 20px 48px}}h1{{font-family:Georgia,"Noto Serif TC","Microsoft JhengHei",serif;font-size:clamp(28px,4vw,44px);line-height:1.2;margin:10px 0 6px}}p{{color:var(--muted);line-height:1.7;margin:0 0 16px}}.eyebrow{{color:var(--muted);font-size:12px;font-weight:700;letter-spacing:.12em}}.frame{{overflow-x:auto;border:1px solid var(--rule);background:#fff}}svg{{display:block;min-width:1200px;width:1200px;height:auto}}.caption{{font-size:13px;margin-top:12px}}
</style>
</head>
<body><main><div class="eyebrow">LEM2 / KEY DATA CHARTS / 2026-11-30—12-07</div><h1>What the numbers actually say</h1><p>資料圖表入口：先看 accuracy、parity mismatch 與 release readiness，再回到完整週報的文字證據。</p><div class="frame">{SVG}</div><p class="caption">Scope：V3 figures are local/x86_64 engineering acceptance; they do not represent a completed large benchmark, ARM64 run, remote pilot, or formal research release.</p></main></body></html>'''

(OUT_DIR / "phase3_key_charts.svg").write_text(SVG, encoding="utf-8")
(OUT_DIR / "phase3_key_charts.html").write_text(HTML, encoding="utf-8")
print(f"wrote {OUT_DIR / 'phase3_key_charts.svg'}")
print(f"wrote {OUT_DIR / 'phase3_key_charts.html'}")
