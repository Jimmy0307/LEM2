# PRISM 精簡展示版

在 VS Code 選用 `project/.venv/bin/python`，開啟專案根目錄的
`open_popup_simple.py`，按 **Run Python File**。原完整網格的
`audit/pima_binning_full_grid_20261112_125102_600555/open_popup.py` 保持原功能。

展示版直接讀取該批次 `views/train_50`、`train_60`、`train_70`、`train_80`
的已保存基準資料，八個 datasets 都可查看。不讀取等頻或差值結果，
不複製整批結果，不訓練、重切資料或重新估計 bins。

Dataset、訓練比例、Client 數、bins 與指標均可切換。完全離散資料顯示
bins=N/A，Client 數與訓練比例仍可選。主圖每格一行數值；有效 seeds
與逐 seed 值在左側明細。點格子可同步選設定，下方兩圖固定其中一軸。
灰格代表未提供或不適用；分母為0不當作0%。

可查看衝突組數、共用 IF、共用 IF 衝突比例、Overall／Target Coverage、
保存的 Global Accuracy 與平均 Local Accuracy。比例以%顯示，沒有
有效資料時為N/A。Coverage只計規則命中，不含default備援。

**Attribute 分箱明細**保留原V3的子視窗，可選 seed、全部 clients 或單一
Client，查看訓練筆數、固定global bins內的筆數、測試正確筆數與Local Accuracy。
這些Local評估使用保存的共同測試集；切換主畫面設定後明細會更新。
沒有保存證據的資料顯示N/A，不借用global模型補本地正確率。

「匯出目前圖表」可存PNG或SVG。迴歸入口、兩分箱方法的Client比較入口、
方法切換、配對表與差值說明均不在展示版中。

展示設定集中在根入口的檔案開頭。畫面與回呼已在無桌面測試環境驗證；
原生Tk視窗仍需要可用桌面／WSLg。原完整版與展示版是兩個獨立入口。
