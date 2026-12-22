# 生統數據分析與繪圖平台

這個資料夾包含單一繁體中文生物統計網站，提供標準統計檢定、生存分析與可投稿級圖表。直接開啟 `index.html` 即可使用匯入、資料清理、分析與繪圖；不必啟動 Python 服務。

## 啟動方式

在檔案總管／Finder 雙擊 `index.html`，或將它拖入瀏覽器。資料集明細每頁顯示 10 筆，可用上一頁／下一頁瀏覽。Tailwind CSS、SheetJS、jStat 與 Plotly 程式庫均隨專案放在 `assets/vendor/`，不需連線至第三方 CDN；使用 GitHub Pages 網址時，開啟網站本身仍需網路。CSV／Excel 資料與統計計算都只在瀏覽器分頁記憶體中處理，不會傳送到伺服器。匯入的資料不會跨分頁或瀏覽器重新啟動保存，需重新選取來源檔。

## 分析項目

- 描述統計：樣本數、缺失數、平均值、樣本 SD／SE、中位數、線性插值 Q1／Q3、最小值與最大值，可依類別分組。
- 母數檢定：Welch 獨立樣本 t 檢定（Satterthwaite 自由度、雙尾 p 值與平均差 95% CI）、單因子 ANOVA（F、自由度、p 值、η²）。
- 無母數檢定：Mann–Whitney U（漸近雙尾法與同值校正）、Kruskal–Wallis H（同值校正）。
- 單一樣本與配對分析：單一樣本 t、Wilcoxon 符號等級、配對 t 與 Wilcoxon 配對檢定；t 檢定回報平均差 95% CI，Wilcoxon 使用同值校正與連續性校正的漸近雙尾 p 值。
- 分布與模型假設診斷：Jarque–Bera 常態性檢定（漸近 χ²(2)，至少 8 筆有效值）及以組內中位數為中心的 Brown–Forsythe 變異數齊一性檢定。
- 事後比較：ANOVA 後 pooled-variance pairwise t-test、Kruskal–Wallis 後 Dunn 秩次比較；兩者均回報原始 p 值及 Holm 多重比較校正 p 值。
- 類別變項：Pearson 卡方獨立性檢定（2 × 2 可選 Yates 連續性校正）、2 × 2 Fisher 精確雙尾檢定及配對類別 McNemar 檢定（含連續性校正與精確二項 p 值）。
- 相關分析：Pearson r（含 Fisher 95% CI）或 Spearman ρ，雙尾 p 值與檢定統計量。
- Overall survival：Kaplan–Meier 曲線、Greenwood 95% CI、中位存活時間與指定時間點存活率；Log-rank 檢定可獨立執行。
- 存活曲線可獨立調整標題、X/Y 軸標籤、字型、字級、配色、軸範圍與刻度，切換 95% 信賴區間及設限標記，並匯出高解析度 PNG／SVG。
- Cox 比例風險迴歸：以追蹤時間、事件欄位與事件值三步驟設定模型，並可複選數值或類別分析因素。結果優先顯示 HR、95% CI 與 p 值，並繪製含 HR = 1 參考線的森林圖。森林圖可調整標題、標籤、字型／字級、顏色、對數／線性尺度、HR 軸範圍、因素排序、點大小、參考線與網格，並下載 PNG／SVG；完整係數、SE、z、概似比檢定、concordance 及 Schoenfeld 比例風險診斷保留在展開區。
- 「投稿級繪圖」獨立頁：Plotly 盒鬚圖、散佈圖、平均值與 t 分布 95% CI 長條圖；字型、字級、配色、標題、軸標籤、軸範圍與刻度均可調整，支援高解析度 PNG 和向量 SVG。
- 交接報告：依目前資料集自動整理資料摘要、已完成的分析結果與已產生圖表；內容可在編輯器中自行修改，再匯出 PDF（使用瀏覽器列印視窗的「儲存為 PDF」）或可編輯的 Word DOCX。報告及圖表圖片均於瀏覽器本機產生。
- 每個分析頁提供各方法的獨立操作按鍵；分析涵蓋描述統計、組間比較、單一樣本／配對檢定、診斷與事後比較、類別檢定、相關、生存分析及 Cox。
- 「缺失值處理」獨立區塊可一次選擇一個含缺失值的欄位，並只刪除該欄位有缺失值的資料列；其他欄位的缺失值會保留，操作只更新瀏覽器中載入的資料集，不會改寫來源檔案，其他統計分析也會使用刪除後的資料。

資料匯入支援 UTF-8／Big5 CSV、XLSX 及 XLS。圖表使用瀏覽器端 Plotly，不再使用 seaborn；長條圖誤差線為 t 分布平均值信賴區間。匯出 PNG／SVG 使用專案內附的 Plotly。生存分析必須明確選擇事件發生值；事件以外的非缺失值視為設限，分析時間沿用原資料欄位的單位。輸入 CSV 需有唯一、非空白的欄位名稱。

Cox 模型採 Efron 同值處理。比例風險檢查是 Schoenfeld 殘差對事件時間等級的趨勢近似檢查，不等同 lifelines 的完整檢定；重要研究應使用經驗證的統計軟體複核。

## 統計解讀注意事項

應依研究設計決定檢定、事件編碼、時間單位與缺失值處理。配對檢定假設每列資料代表同一受試者的配對測量。Jarque–Bera 與 Brown–Forsythe 均採漸近分布；小樣本結果須審慎解讀。Mann–Whitney U、Kruskal–Wallis 及 Wilcoxon 的 p 值使用漸近近似。ANOVA／Dunn 事後比較使用 Holm 校正；ANOVA pairwise t-test 使用 pooled within-group variance，不等同 Tukey HSD。Pearson 卡方在預期次數偏低時可能不適當，可考慮 2 × 2 Fisher 精確檢定。Cox 的比例風險近似診斷需配合圖形和領域知識判讀，不能單憑 p 值視為假設通過。這個工具不代替統計或臨床審查。

網站執行時不會連線載入第三方程式庫；GitHub Pages 網址仍需網路連線才能取得網站檔案。選取的資料及統計運算都留在瀏覽器記憶體，不會隨分析請求傳送至外部服務。第三方程式庫及其授權條款收錄於 `assets/vendor/`。

## 選用：Python API 回歸測試

網站不需 Python。若要執行保留的 Flask API 回歸測試，需先安裝 `requirements.txt` 中的相依套件，再執行：

```bash
python -m unittest discover -s tests -v
```
