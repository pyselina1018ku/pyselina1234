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
            self.assertIn(b'id="sales-dashboard"', response.data)
            self.assertIn(b'id="statistical-analysis"', response.data)
            self.assertIn(b'id="analysis-upload-button"', response.data)
            self.assertIn(b'id="drop-missing-button"', response.data)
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
            {"time": "time", "event": "event", "event_value": "1", "covariates": ["x", "covariate"]},
        )
        self.assertEqual(response.status_code, 200, response.get_json())
        result = response.get_json()
        self.assertIn("likelihood_ratio", result)
        self.assertIn("proportional_hazards_test", result)
        self.assertTrue(all("hr" in row and "p" in row for row in result["coefficients"]))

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
