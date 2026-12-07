# Phase 3 週報證據索引（2026-12-07）

本表只列本週週報使用的來源；`A` 是可在本機或 GitHub 直接讀取的 primary artifact，`C` 是轉述／快照，不能替代 raw evidence。

| Ref | 等級 | 來源 | 用途／限制 |
|---|---|---|---|
| E01 | B | [PROFESSOR_QA_TABLE.md](https://github.com/Jimmy0307/LEM2/blob/research/phase3-feature-iid-20261203/docs/research/phase3_20261203/PROFESSOR_QA_TABLE.md) @ `6ff5cfa0` | 教授 Q1–Q5、Q1–Q13、證據等級與 A4 逐列 transition 限制 |
| E02 | B | [REMOTE_HANDOFF.md](https://github.com/Jimmy0307/LEM2/blob/research/phase3-feature-iid-20261203/docs/research/phase3_20261203/REMOTE_HANDOFF.md) @ `6ff5cfa0` | V2 contract、1,500 tasks、pilot/full 分離、不得推 main、結果回傳規則 |
| E03 | A | [V3 acceptance report](https://github.com/Jimmy0307/LEM2/blob/research/phase3-v3-optimized-20261207/docs/research/phase3_v3/ACCEPTANCE_REPORT.md) @ `d3d772db` | 14 gates、container acceptance、V2/V3 parity、OOM drill、遠端待辦 |
| E04 | A | [LOCAL_ACCEPTANCE_RECORD.json](https://github.com/Jimmy0307/LEM2/blob/research/phase3-v3-optimized-20261207/docs/research/phase3_v3/evidence/LOCAL_ACCEPTANCE_RECORD.json) | 本機 acceptance steps、hash、execution version；commit/image 空白是本機 record 的已知欄位 |
| E05 | A | [CONTAINER_ACCEPTANCE_RECORD.json](https://github.com/Jimmy0307/LEM2/blob/research/phase3-v3-optimized-20261207/docs/research/phase3_v3/evidence/CONTAINER_ACCEPTANCE_RECORD.json) | container `ACCEPTANCE_PASS`、commit `4c76de3c`、image、step counts；x86_64 scope |
| E06 | A | [V2/V3 summaries](https://github.com/Jimmy0307/LEM2/tree/research/phase3-v3-optimized-20261207/docs/research/phase3_v3/evidence) | 504/1,716/54,388、40994、evidence=none 的欄位比對與 success-set 狀態 |
| E07 | B | [V3 final implementation summary](https://github.com/Jimmy0307/LEM2/blob/research/phase3-v3-optimized-20261207/docs/research/phase3_v3/FINAL_IMPLEMENTATION_SUMMARY.md) | V3 code scope、微型 benchmark、剩餘風險；其中「未 push」文字需由本週 GitHub state audit 校正 |
| E08 | B | [V3 development log](https://github.com/Jimmy0307/LEM2/blob/research/phase3-v3-optimized-20261207/docs/research/phase3_v3/DEVELOPMENT_LOG.md) | V2→V3 時序、問題修正、未完成的 `dc2a706`／遠端／ARM64 |
| E09 | C | 本機 `D:\Desk\LEM2_expanded_resume\phase3_review_20261207\00_ARCHIVE\REMOTE_REPORTS.md` | 12/05 remote report、12/07 DGX Spark 轉述；raw cgroup/checkpoint/task log 未回收 |
| E10 | C | 對話內 2026-12-07 11:46 SSH snapshot | 只作時間點 provenance；本機工作區沒有 snapshot 原檔，因此不填未可核對的模型級數字 |
| E11 | A | [.github/workflows/teacher-dashboard-pages.yml](https://github.com/Jimmy0307/LEM2/blob/research/report-ready-dashboard-20261109/.github/workflows/teacher-dashboard-pages.yml) | Pages 手動觸發、baseline／19-column／results release gates、`docs/` artifact path |
| E12 | A/B | [Pages workflow history](https://github.com/Jimmy0307/LEM2/actions/workflows/teacher-dashboard-pages.yml) | `47766568630`（weekly branch）被 environment protection 拒絕；既有 dashboard branch 的 `47766711438`、`47794227768`、`47797066413` 均成功。依據圖 commit `b1a0c6c8` 由 run [`47808933281`](https://github.com/Jimmy0307/LEM2/actions/runs/47808933281) 通過所有 release gates 與 deploy；公開 root、dashboard、依據圖 SVG/HTML 均 HTTP 200，頁面內容標記核對通過。這不代表 V3 remote pilot、ARM64 或 research release 已完成。 |
| E13 | Literature | [Bao et al. 2004 — An Efficient Method for Computing All Reducts](https://doi.org/10.1527/tjsai.19.166) | Rough-set reduct generation has combinatorial NP-hard aspects; supports the complexity rationale, not a runtime estimate for our data or V3 implementation |
| E14 | Literature | [Qian et al. 2010 — Positive approximation](https://doi.org/10.1016/j.artint.2010.04.018) | Positive-approximation accelerator for heuristic attribute-reduction algorithms; the article does not validate our exact minimum-cardinality implementation |
| E15 | Literature | [Chen et al. 2019 — Pufferfish](https://doi.org/10.1145/3357223.3362730) | Container memory elasticity and scheduler-aware allocation as a systems design principle; its cluster outcomes are not LEM2 V3 benchmark evidence |
| E16 | Literature | [Kavitha & Anita 2020 — Task failure resilience for MapReduce](https://doi.org/10.4218/etrij.2018-0265) | Resume from interruption point in a MapReduce system; supports checkpoint/recovery rationale, not V3 ArmStore correctness |
| E17 | Platform documentation | [Linux cgroup v2 memory interface](https://docs.kernel.org/admin-guide/cgroup-v2.html#memory-interface-files) | Defines `memory.events`, `oom`, and `oom_kill` event counters; platform documentation, not an academic study |
| E18 | A / local code review | [V3 acceptance report and weekly V2 review](https://github.com/Jimmy0307/LEM2/blob/research/diagram-redesign-20261207/docs/research/phase3_20261207/WEEKLY_RESEARCH_REPORT.md) | Greedy recursion observation, cache/dense intermediate review, local exact-oracle/parity/recovery evidence and scope limits; no external literature is claimed to directly prove those implementation-specific findings |

## 未取得的關鍵證據

- 遠端 `dc2a706` branch／patch、acceptance record、cgroup OOM event timeline、task logs、134 budget checkpoints、per-arm RSS。
- 12/07 11:46 SSH snapshot 的原始檔／receipt；本週不以對話摘要取代檔案證據。
- ARM64 container acceptance 與大型 benchmark 的 execution receipt。
- weekly research branch 不能直接部署 Pages；已驗證內容由允許的既有 dashboard branch 成功發布，workflow 仍是 manual dispatch。
