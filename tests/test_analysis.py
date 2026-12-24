import io
import unittest
from openpyxl import Workbook

import numpy as np

import app


class AnalysisEndpointsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        rng = np.random.default_rng(42)
        rows = 72
        x = rng.normal(size=rows)
        groups = np.repeat(["A", "B"], rows // 2)
        groups_three = np.repeat(["A", "B", "C"], rows // 3)
        numeric = rng.normal(loc=np.select([groups_three == "A", groups_three == "B"], [0.0, 0.8], 1.5), scale=1.1)
        times = rng.exponential(scale=15, size=rows) + 1
        events = rng.binomial(1, 0.65, size=rows)
        cls.csv_bytes = (
            "group,group_three,numeric,category,category2,x,y,time,event,covariate\n"
            + "".join(
                f"{groups[i]},{groups_three[i]},{numeric[i]:.8f},{'yes' if i % 3 else 'no'},"
                f"{'red' if i % 4 < 2 else 'blue'},{x[i]:.8f},"
                f"{(0.45 * x[i] + rng.normal()):.8f},{times[i]:.8f},"
                f"{events[i]},{'high' if x[i] > 0 else 'low'}\n"
                for i in range(rows)
            )
        ).encode("utf-8")

    def setUp(self):
        self.client = app.app.test_client()
        response = self.client.post(
            "/api/upload",
            data={"file": (io.BytesIO(self.csv_bytes), "sample.csv")},
            headers={"X-Requested-With": "XMLHttpRequest"},
            content_type="multipart/form-data",
        )
        self.assertEqual(response.status_code, 200, response.get_json())
        self.font_family = self.client.get("/api/fonts").get_json()["fonts"][0]

    def post_json(self, path, body):
        return self.client.post(
            path,
            json=body,
            headers={"X-Requested-With": "XMLHttpRequest"},
        )

    def test_pages_font_catalogue_and_xlsx_upload(self):
        with self.client.get("/") as response:
            self.assertEqual(response.status_code, 200)
            self.assertIn(b"<!doctype html>", response.data.lower())
            self.assertIn(b'id="statistical-analysis"', response.data)
            self.assertIn(b'id="analysis-upload-button"', response.data)
            self.assertIn(b'aria-label="\xe7\xb5\xb1\xe8\xa8\x88\xe5\x88\x86\xe6\x9e\x90\xe5\xbf\xab\xe9\x80\x9f\xe5\xb0\x8e\xe8\xa6\xbd"', response.data)
            nav = response.data.split(b'<nav aria-label="', 1)[1].split(b'</nav>', 1)[0]
            self.assertEqual(nav.count(b'<a '), 5)
            for page in (b'descriptive', b'parametric', b'chi-square', b'survival', b'plots'):
                self.assertIn(b'href="#page-' + page + b'"', nav)
                self.assertIn(b'data-analysis-page-link="' + page + b'"', nav)
                self.assertIn(b'data-analysis-page="' + page + b'"', response.data)
            self.assertIn("有母數／無母數".encode(), nav)
            self.assertIn("存活率分析".encode(), nav)
            self.assertIn("投稿級繪圖".encode(), nav)
            self.assertIn(b'id="plot-preview-button"', response.data)
            self.assertIn(b'id="download-png-button"', response.data)
            self.assertIn(b'id="download-svg-button"', response.data)
            self.assertIn('高解析度 PNG'.encode(), response.data)
            self.assertIn('向量 SVG'.encode(), response.data)
            self.assertIn(b'id="cox-time"', response.data)
            self.assertIn(b'id="cox-event"', response.data)
            self.assertIn(b'id="cox-event-value"', response.data)
            self.assertIn(b'id="cox-covariates-summary"', response.data)
            self.assertIn(b'id="cox-reference-covariate"', response.data)
            self.assertIn(b'id="cox-reference-level"', response.data)
            self.assertIn(b'function updateCoxReferenceControls()', response.data)
            self.assertIn(b'id="cox-forest-plot"', response.data)
            self.assertIn(b'id="cox-forest-download-png"', response.data)
            self.assertIn(b'id="cox-forest-download-svg"', response.data)
            for control in (
                b'cox-forest-title', b'cox-forest-xlabel', b'cox-forest-font',
                b'cox-forest-font-size', b'cox-forest-color', b'cox-forest-scale',
                b'cox-forest-x-min', b'cox-forest-x-max', b'cox-forest-sort',
                b'cox-forest-marker-size', b'cox-forest-reference', b'cox-forest-grid',
                b'cox-forest-update',
            ):
                self.assertIn(b'id="' + control + b'"', response.data)
            self.assertIn(b'async function renderCoxForest(result, format = null)', response.data)
            self.assertIn('查看完整統計量與模型診斷'.encode(), response.data)
            self.assertIn('Schoenfeld'.encode(), response.data)
            for control in (
                b'surv-plot-title', b'surv-plot-xlabel', b'surv-plot-ylabel',
                b'surv-plot-font', b'surv-plot-font-size', b'surv-plot-palette',
                b'surv-plot-x-min', b'surv-plot-x-max', b'surv-plot-x-step',
                b'surv-plot-y-min', b'surv-plot-y-max', b'surv-plot-y-step',
                b'surv-plot-ci', b'surv-plot-censor', b'surv-plot-update',
                b'surv-plot-download-png', b'surv-plot-download-svg', b'survival-plot-preview',
            ):
                self.assertIn(b'id="' + control + b'"', response.data)
            self.assertIn(b'async function renderSurvivalPlot(format = null)', response.data)
            self.assertIn(b'function renderAnalysisPage()', response.data)
            self.assertIn(b"window.addEventListener('hashchange'", response.data)
            self.assertIn(b'id="missing-data-panel"', response.data)
            self.assertIn(b'id="missing-column-overview"', response.data)
            self.assertIn(b'id="missing-column-select"', response.data)
            self.assertIn(b'id="drop-missing-button"', response.data)
            for control in (
                b'scale-group-title', b'scale-group-source', b'scale-group-method',
                b'scale-group-cutpoints', b'scale-group-count', b'scale-group-name',
                b'scale-group-create', b'function createScaleGroups()',
            ):
                self.assertIn(control, response.data)
            for method in (b'value="cutpoints"', b'value="equal-width"', b'value="quantile"'):
                self.assertIn(method, response.data)
            self.assertIn(b'id="dataset-detail"', response.data)
            self.assertIn("資料明細（每頁 10 筆）".encode(), response.data)
            self.assertNotIn(b'id="dataset-detail-head"', response.data)
            self.assertNotIn(b'id="column-overview"', response.data)
            self.assertNotIn("欄位名稱會顯示".encode(), response.data)
            self.assertIn(b'id="dataset-previous-page"', response.data)
            self.assertIn(b'id="dataset-next-page"', response.data)
            self.assertNotIn("有缺失值的欄位".encode(), response.data)
            self.assertNotIn("缺失值筆數".encode(), response.data)
            self.assertIn(b'const datasetPageSize = 10', response.data)
            self.assertIn("一次選擇一個含缺失值的欄位".encode(), response.data)
            self.assertIn("刪除所選欄位缺失列".encode(), response.data)
            for label in (
                "Welch 不等變異數 t 檢定",
                "單因子變異數分析（ANOVA）",
                "曼－惠特尼 U 檢定",
                "克魯斯克爾－瓦利斯 H 檢定",
            ):
                self.assertIn(label.encode(), response.data)
            self.assertIn(b'function analyzeLocally(path, body)', response.data)
            self.assertIn(b'async function parseFile(file)', response.data)
            self.assertIn(b'function analyzeCox(body)', response.data)
            self.assertIn(b'body.reference_groups?.[name]', response.data)
            for action in (
                b'one-sample-t', b'one-sample-wilcoxon', b'paired-t', b'paired-wilcoxon',
                b'normality', b'variance', b'posthoc-anova', b'posthoc-dunn', b'fisher', b'mcnemar',
            ):
                self.assertIn(b'data-action="' + action + b'"', response.data)
            for method in (
                b'function analyzeOneSample(body)', b'function analyzePaired(body)',
                b'function analyzeDiagnostics(body)', b'function analyzePosthoc(body)',
                b'function analyzeFisher(body)', b'function analyzeMcNemar(body)',
            ):
                self.assertIn(method, response.data)
            for library in (
                b'assets/vendor/tailwindcss.js',
                b'assets/vendor/xlsx.full.min.js',
                b'assets/vendor/jstat.min.js',
                b'assets/vendor/plotly-2.35.2.min.js',
                b'assets/vendor/docx-8.5.0.umd.js',
            ):
                self.assertIn(library, response.data)
            self.assertNotIn(b'https://', response.data)
            for control in (
                b'handover-open-button', b'handover-dialog', b'handover-report-editor',
                b'handover-regenerate-button', b'handover-export-pdf-button',
                b'handover-export-word-button', b'async function generateHandoverReport()',
                b'async function exportHandoverWord()',
            ):
                self.assertIn(control, response.data)
            self.assertNotIn(b"fetch('/api/", response.data)
            self.assertIn("生統數據分析與繪圖平台".encode(), response.data)
            self.assertNotIn("銷售".encode(), response.data)
            for action in (b'welch', b'anova', b'mann-whitney', b'kruskal', b'pearson', b'spearman', b'logrank'):
                self.assertIn(b'data-action="' + action + b'"', response.data)
        response = self.client.get("/analysis")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers["Location"], "/#statistical-analysis")
        fonts = self.client.get("/api/fonts")
        self.assertEqual(fonts.status_code, 200)
        self.assertTrue(fonts.get_json()["fonts"])

        workbook = Workbook()
        worksheet = workbook.active
        worksheet.append(["group", "value"])
        worksheet.append(["A", 1])
        worksheet.append(["B", 2])
        content = io.BytesIO()
        workbook.save(content)
        response = self.client.post(
            "/api/upload",
            data={"file": (io.BytesIO(content.getvalue()), "sample.xlsx")},
            headers={"X-Requested-With": "XMLHttpRequest"},
            content_type="multipart/form-data",
        )
        self.assertEqual(response.status_code, 200, response.get_json())
        self.assertEqual(response.get_json()["rows"], 2)

    def test_api_rejects_cross_origin_upload_and_unsupported_files(self):
        response = self.client.post(
            "/api/upload",
            data={"file": (io.BytesIO(b"header,value\nA,1\n"), "sample.csv")},
            headers={"X-Requested-With": "XMLHttpRequest", "Origin": "https://example.com"},
            content_type="multipart/form-data",
        )
        self.assertEqual(response.status_code, 403)

        response = self.client.post(
            "/api/upload",
            data={"file": (io.BytesIO(b"not a workbook"), "sample.txt")},
            headers={"X-Requested-With": "XMLHttpRequest"},
            content_type="multipart/form-data",
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("不支援", response.get_json()["error"])

    def test_welch_reports_test_statistic_and_confidence_interval(self):
        response = self.post_json(
            "/api/analyze/continuous",
            {"value": "numeric", "group": "group", "method": "welch"},
        )
        self.assertEqual(response.status_code, 200, response.get_json())
        result = response.get_json()
        self.assertEqual(result["statistic_name"], "t")
        self.assertGreater(result["df"], 0)
        self.assertGreaterEqual(result["p"], 0)
        self.assertEqual(len(result["ci95"]), 2)

    def test_descriptive_statistics_include_sample_standard_deviation(self):
        response = self.post_json("/api/analyze/descriptive", {"value": "numeric", "group": "group"})
        self.assertEqual(response.status_code, 200, response.get_json())
        result = response.get_json()
        self.assertEqual(result["overall"]["n"], 72)
        self.assertEqual(len(result["grouped"]), 2)
        self.assertGreater(result["overall"]["sd"], 0)

    def test_drop_missing_rows_updates_current_dataset(self):
        response = self.client.post(
            "/api/upload",
            data={"file": (io.BytesIO(b"group,value,other\nA,1,2\nA,,3\nB,4,5\nB,NA,6\n"), "missing.csv")},
            headers={"X-Requested-With": "XMLHttpRequest"},
            content_type="multipart/form-data",
        )
        self.assertEqual(response.status_code, 200, response.get_json())
        self.assertEqual(response.get_json()["missing_rows"], 2)
        self.assertEqual(response.get_json()["missing_cells"], 2)

        response = self.post_json("/api/dataset/drop-missing", {})
        self.assertEqual(response.status_code, 200, response.get_json())
        result = response.get_json()
        self.assertEqual(result["removed_rows"], 2)
        self.assertEqual(result["rows"], 2)
        self.assertEqual(result["missing_rows"], 0)
        self.assertEqual(result["missing_cells"], 0)

        response = self.post_json("/api/analyze/descriptive", {"value": "value"})
        self.assertEqual(response.status_code, 200, response.get_json())
        self.assertEqual(response.get_json()["overall"]["n"], 2)

    def test_anova_and_nonparametric_tests_return_standard_fields(self):
        for method in ("anova", "mann_whitney", "kruskal"):
            group = "group_three" if method == "anova" else "group"
            response = self.post_json(
                "/api/analyze/continuous",
                {"value": "numeric", "group": group, "method": method},
            )
            self.assertEqual(response.status_code, 200, response.get_json())
            result = response.get_json()
            self.assertIn("statistic", result)
            self.assertIn("p", result)
            self.assertGreater(result["n"], 0)

    def test_chi_square_returns_expected_counts(self):
        response = self.post_json(
            "/api/analyze/categorical",
            {"row": "category", "column": "category2", "correction": True},
        )
        self.assertEqual(response.status_code, 200, response.get_json())
        result = response.get_json()
        self.assertGreaterEqual(result["df"], 1)
        self.assertIn("expected", result)
        self.assertEqual(result["n"], 72)

    def test_pearson_correlation_reports_confidence_interval(self):
        response = self.post_json(
            "/api/analyze/correlation",
            {"x": "x", "y": "y", "method": "pearson"},
        )
        self.assertEqual(response.status_code, 200, response.get_json())
        result = response.get_json()
        self.assertGreaterEqual(result["statistic"], -1)
        self.assertLessEqual(result["statistic"], 1)
        self.assertEqual(len(result["ci95"]), 2)

    def test_kaplan_meier_and_cox_return_survival_statistics(self):
        response = self.post_json(
            "/api/analyze/survival",
            {"time": "time", "event": "event", "event_value": "1", "group": "group_three", "timepoint": 12},
        )
        self.assertEqual(response.status_code, 200, response.get_json())
        self.assertEqual(len(response.get_json()["curves"]), 3)
        self.assertIsNotNone(response.get_json()["logrank"])
        self.assertEqual(response.get_json()["logrank"]["df"], 2)

        response = self.post_json(
            "/api/analyze/cox",
            {
                "time": "time", "event": "event", "event_value": "1",
                "covariates": ["x", "covariate"], "reference_groups": {"covariate": "low"},
            },
        )
        self.assertEqual(response.status_code, 200, response.get_json())
        result = response.get_json()
        self.assertIn("likelihood_ratio", result)
        self.assertIn("proportional_hazards_test", result)
        self.assertTrue(all("hr" in row and "p" in row for row in result["coefficients"]))
        categorical_row = next(row for row in result["coefficients"] if row["variable"].startswith("covariate ="))
        self.assertIn("參考組：low", categorical_row["variable"])

        response = self.post_json(
            "/api/analyze/cox",
            {
                "time": "time", "event": "event", "event_value": "1",
                "covariates": ["covariate"], "reference_groups": {"covariate": "unknown"},
            },
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("參考組", response.get_json()["error"])

    def test_logrank_can_be_run_as_a_separate_analysis(self):
        response = self.post_json(
            "/api/analyze/logrank",
            {"time": "time", "event": "event", "event_value": "1", "group": "group_three"},
        )
        self.assertEqual(response.status_code, 200, response.get_json())
        result = response.get_json()
        self.assertEqual(result["test"], "多組 log-rank 檢定")
        self.assertEqual(result["groups"], 3)
        self.assertEqual(result["n"], 72)
        self.assertIn("p", result)

    def test_seaborn_plot_exports_high_resolution_image(self):
        for kind, x, y in (("scatter", "x", "y"), ("box", "group", "numeric"), ("bar", "category", "numeric")):
            response = self.post_json(
                "/api/plot?format=png",
                {
                    "kind": kind,
                    "x": x,
                    "y": y,
                    "hue": "group",
                    "font_family": self.font_family,
                    "font_size": 11,
                    "palette": "colorblind",
                },
            )
            self.assertEqual(response.status_code, 200, response.get_json(silent=True) or response.data[:300])
            self.assertEqual(response.mimetype, "image/png")
            self.assertTrue(response.data.startswith(b"\x89PNG\r\n\x1a\n"))

        response = self.post_json(
            "/api/plot?format=svg",
            {
                "kind": "scatter",
                "x": "x",
                "y": "y",
                "font_family": self.font_family,
                "font_size": 11,
                "palette": "colorblind",
            },
        )
        self.assertEqual(response.status_code, 200, response.get_json(silent=True) or response.data[:300])
        self.assertEqual(response.mimetype, "image/svg+xml")
        self.assertIn(b"<svg", response.data[:1000])


if __name__ == "__main__":
    unittest.main()
