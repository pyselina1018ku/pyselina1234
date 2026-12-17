# 本機銷售與統計分析工作台

這個資料夾包含單一繁體中文網頁，整合銷售儀表板、標準統計檢定、生存分析與 seaborn 投稿級圖表。資料檔只在你自己的電腦上讀取；分析資料留在服務記憶體，閒置一小時後自動清除。

## 啟動方式

專案虛擬環境使用 Python 3.12。這個環境已安裝於 `.venv`。在此資料夾開啟終端機即可啟動：

```bash
.venv/bin/python app.py
```

使用瀏覽器開啟 <http://127.0.0.1:8000/>，透過頁首導覽在銷售儀表板和臨床統計分析之間切換；兩者都位於同一個頁面。舊版 `/analysis` 位址仍會導回該頁的統計分析區段。安裝完成後請保留 `.venv`。

若要在其他電腦建立環境，需先安裝 Python 3.12 與 [uv](https://docs.astral.sh/uv/)，再於專案資料夾執行：

```bash
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python -r requirements.txt
```

## 分析項目

- 描述統計：樣本數、缺失數、平均值、樣本 SD／SE、中位數、線性插值 Q1／Q3、最小值與最大值，可依類別分組。
- 母數檢定：Welch 獨立樣本 t 檢定（Satterthwaite 自由度、雙尾 p 值與平均差 95% CI）、單因子 ANOVA（F、自由度、p 值、η²）。
- 無母數檢定：Mann–Whitney U（漸近雙尾法與同值校正）、Kruskal–Wallis H（同值校正）。
- 類別變項：Pearson 卡方獨立性檢定；2 × 2 表格可選擇 Yates 連續性校正，並顯示觀察值與預期次數檢查。
- 相關分析：Pearson r（含 Fisher 95% CI）或 Spearman ρ，雙尾 p 值與檢定統計量。
- Overall survival：Kaplan–Meier 曲線、Greenwood 95% CI、中位存活時間與指定時間點存活率；Log-rank 檢定可獨立執行。
- Cox 比例風險迴歸：數值與類別共變數、係數、SE、z、p 值、HR、95% CI、概似比檢定、concordance 及 Schoenfeld 比例風險診斷。
- seaborn：盒鬚圖、散佈圖、平均值與 95% CI 長條圖；字型、字級、配色、標題、軸標籤、軸範圍與刻度均可調整，支援 600 dpi PNG 和 SVG。
- 每項生統計算均有獨立按鍵：Welch t-test、One-way ANOVA、Mann–Whitney U、Kruskal–Wallis、Pearson／Spearman 相關、Kaplan–Meier、log-rank、卡方及 Cox。
- 可按「刪除含缺失值的列」執行完整個案刪除（任一欄為缺失值便移除該列）；操作只更新本機載入中的資料集，不會改寫來源檔案，其他統計分析也會使用清理後資料。

銷售儀表板與統計分析皆支援 CSV、XLSX 及 XLS 匯入；銷售資料使用 UTF-8 或 Big5 CSV 編碼，並可從 Excel 中自動尋找第一個含有「日期、類別、金額」欄位的工作表。Excel 讀取使用 SheetJS CDN，因此匯入 Excel 時需要網路連線。圖表外觀設定可調整三張銷售圖表的字型、字級、配色、主要色彩、高度、軸標籤、刻度間距與 Y 軸範圍；統計分析的 seaborn 圖表亦可調整並匯出。生存分析必須明確選擇事件發生值；事件以外的非缺失值視為設限，分析時間沿用原資料欄位的單位。輸入 CSV 需有唯一、非空白的欄位名稱。

## 統計解讀注意事項

應依研究設計決定檢定、事件編碼、時間單位與缺失值處理。Welch t 檢定與 ANOVA 假設觀測值獨立，ANOVA 後續比較不會自動執行；Mann–Whitney U 與 Kruskal–Wallis 的 p 值使用漸近近似。Pearson 卡方在預期次數偏低時可能不適當。Cox 的 Schoenfeld 檢定需要配合圖形和領域知識判讀，不能單憑 p 值視為假設通過。這個工具不代替統計或臨床審查。

此服務預設只監聽 `127.0.0.1`，不應未經身分驗證、TLS 與適當隱私設計就公開到網際網路。Tailwind CSS 由 CDN 載入，因此網頁樣式需要網路連線；分析運算與資料檔讀取則在本機進行。

## 執行測試

安裝 requirements 後執行：

```bash
python -m unittest discover -s tests -v
```
