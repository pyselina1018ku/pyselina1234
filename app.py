from __future__ import annotations

import base64
import io
import math
import secrets
import threading
import time
import zipfile
from typing import Any

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import seaborn as sns
from flask import Flask, jsonify, redirect, request, send_file, send_from_directory, session
from werkzeug.exceptions import HTTPException
from flask.json.provider import DefaultJSONProvider
from lifelines import CoxPHFitter, KaplanMeierFitter
from lifelines.exceptions import ConvergenceError
from lifelines.statistics import logrank_test, multivariate_logrank_test
from matplotlib.ticker import MultipleLocator
from scipy import stats
from xlrd.biffh import XLRDError


class AnalysisJSONProvider(DefaultJSONProvider):
    @staticmethod
    def default(value: Any) -> Any:
        if isinstance(value, (np.integer,)):
            return int(value)
        if isinstance(value, (np.floating,)):
            return None if not np.isfinite(value) else float(value)
        if isinstance(value, (np.bool_,)):
            return bool(value)
        if pd.isna(value):
            return None
        return super(AnalysisJSONProvider, AnalysisJSONProvider).default(value)


app = Flask(__name__)
app.json = AnalysisJSONProvider(app)
app.secret_key = secrets.token_bytes(32)
app.config.update(
    MAX_CONTENT_LENGTH=16 * 1024 * 1024,
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
)

_datasets: dict[str, tuple[pd.DataFrame, float]] = {}
_datasets_lock = threading.Lock()
_dataset_ttl_seconds = 60 * 60


def prune_datasets(now: float) -> None:
    for stale_key, (_, last_used) in list(_datasets.items()):
        if now - last_used > _dataset_ttl_seconds:
            _datasets.pop(stale_key, None)


class AnalysisError(ValueError):
    pass


@app.before_request
def require_local_api_origin():
    if not request.path.startswith("/api/"):
        return None
    if request.host.split(":", 1)[0].lower() not in ("127.0.0.1", "localhost"):
        return jsonify(error="統計服務只允許透過本機位址存取。"), 403
    origin = request.headers.get("Origin")
    if origin and origin.rstrip("/") != request.host_url.rstrip("/"):
        return jsonify(error="統計服務只接受本機同源請求。"), 403
    if request.method != "GET" and request.headers.get("X-Requested-With") != "XMLHttpRequest":
        return jsonify(error="請從統計工作台送出分析要求。"), 403
    return None


@app.errorhandler(AnalysisError)
def handle_analysis_error(error: AnalysisError):
    return jsonify(error=str(error)), 400


@app.errorhandler(413)
def handle_large_upload(_error):
    return jsonify(error="檔案超過 16 MB 上限，請先縮小檔案。"), 413


@app.errorhandler(HTTPException)
def handle_http_error(error: HTTPException):
    return jsonify(error="找不到要求的本機頁面或資源。"), error.code


@app.errorhandler(500)
def handle_server_error(_error):
    return jsonify(error="分析服務發生內部錯誤；詳細資訊請查看本機服務日誌。"), 500


@app.route("/")
def home():
    return send_from_directory(app.root_path, "index.html")


@app.route("/analysis")
def analysis_page():
    return redirect("/#statistical-analysis")


def current_dataset() -> pd.DataFrame:
    key = session.get("dataset_key")
    if not key:
        raise AnalysisError("請先上傳 CSV 或 Excel 資料檔。")
    now = time.monotonic()
    with _datasets_lock:
        prune_datasets(now)
        stored = _datasets.get(key)
        if stored is not None:
            _datasets[key] = (stored[0], now)
    if stored is None:
        session.pop("dataset_key", None)
        raise AnalysisError("這份本機資料已逾時清除，請重新上傳。")
    return stored[0]


def numeric_series(frame: pd.DataFrame, column: str) -> pd.Series:
    require_column(frame, column)
    values = pd.to_numeric(frame[column], errors="coerce")
    return values.replace([np.inf, -np.inf], np.nan)


def require_column(frame: pd.DataFrame, column: str) -> None:
    if not isinstance(column, str) or column not in frame.columns:
        raise AnalysisError("請選擇有效的資料欄位。")


def describe_columns(frame: pd.DataFrame):
    columns = []
    for column in frame.columns:
        series = frame[column]
        numeric_values = pd.to_numeric(series, errors="coerce")
        is_numeric = bool(numeric_values.notna().sum() >= 2 and numeric_values.notna().sum() >= series.notna().sum() * 0.8)
        distinct = series.dropna().unique().tolist()
        columns.append({
            "name": column,
            "kind": "numeric" if is_numeric else "categorical",
            "missing": int(series.isna().sum()),
            "unique_count": len(distinct),
            "values": [str(value) for value in distinct[:100]],
        })
    return columns


def tidy_numeric_groups(frame: pd.DataFrame, value_column: str, group_column: str):
    require_column(frame, group_column)
    values = numeric_series(frame, value_column)
    data = pd.DataFrame({"value": values, "group": frame[group_column]})
    data = data.dropna()
    if data.empty:
        raise AnalysisError("所選欄位沒有可分析的完整觀測值。")
    groups = sorted(data["group"].unique().tolist(), key=lambda value: str(value))
    samples = [data.loc[data["group"] == group, "value"].to_numpy(dtype=float) for group in groups]
    return data, groups, samples


def confidence_interval_difference(mean_difference: float, standard_error: float, df: float):
    if standard_error <= 0 or not np.isfinite(df):
        return [mean_difference, mean_difference]
    critical = stats.t.ppf(0.975, df)
    return [mean_difference - critical * standard_error, mean_difference + critical * standard_error]


@app.post("/api/upload")
def upload_dataset():
    file = request.files.get("file")
    if file is None or not file.filename:
        raise AnalysisError("請選擇 CSV、XLS 或 XLSX 檔案。")
    filename = file.filename.lower()
    try:
        if filename.endswith(".csv"):
            raw = file.read()
            frame = None
            for encoding in ("utf-8-sig", "utf-8", "cp950"):
                try:
                    frame = pd.read_csv(io.BytesIO(raw), encoding=encoding)
                    break
                except UnicodeDecodeError:
                    continue
            if frame is None:
                raise AnalysisError("無法解讀 CSV 編碼；請另存為 UTF-8 CSV 後再上傳。")
        elif filename.endswith(".xlsx"):
            frame = pd.read_excel(file, engine="openpyxl")
        elif filename.endswith(".xls"):
            frame = pd.read_excel(file, engine="xlrd")
        else:
            raise AnalysisError("不支援此檔案格式；請選擇 CSV、XLS 或 XLSX。")
    except AnalysisError:
        raise
    except (ValueError, OSError, ImportError, XLRDError, zipfile.BadZipFile) as error:
        raise AnalysisError(f"無法讀取檔案：{error}") from error

    frame.columns = [str(column).strip() for column in frame.columns]
    if frame.empty or len(frame.columns) < 2:
        raise AnalysisError("檔案必須至少包含兩個欄位與一筆資料。")
    if any(not column for column in frame.columns) or len(set(frame.columns)) != len(frame.columns):
        raise AnalysisError("欄位名稱不可空白或重複，請先整理資料表標題列。")

    key = secrets.token_urlsafe(24)
    with _datasets_lock:
        prune_datasets(time.monotonic())
        _datasets[key] = (frame, time.monotonic())
    session["dataset_key"] = key

    return jsonify(
        filename=file.filename,
        rows=len(frame),
        missing_rows=int(frame.isna().any(axis=1).sum()),
        missing_cells=int(frame.isna().sum().sum()),
        columns=describe_columns(frame),
    )


@app.post("/api/dataset/drop-missing")
def drop_missing_rows():
    frame = current_dataset()
    before = len(frame)
    clean_frame = frame.dropna(axis=0, how="any").copy()
    removed = before - len(clean_frame)
    key = session["dataset_key"]
    with _datasets_lock:
        _datasets[key] = (clean_frame, time.monotonic())
    return jsonify(
        rows=len(clean_frame),
        removed_rows=removed,
        missing_rows=int(clean_frame.isna().any(axis=1).sum()),
        missing_cells=int(clean_frame.isna().sum().sum()),
        columns=describe_columns(clean_frame),
    )


@app.get("/api/fonts")
def list_fonts():
    from matplotlib import font_manager

    names = sorted({font.name for font in font_manager.fontManager.ttflist})
    preferred_order = ("PingFang TC", "Heiti TC", "Noto Sans CJK TC", "Noto Serif CJK TC", "Arial Unicode MS", "STHeiti", "Arial", "DejaVu Sans")
    preferred = [name for target in preferred_order for name in names if name.casefold() == target.casefold()]
    remainder = [name for name in names if name not in preferred]
    return jsonify(fonts=(preferred + remainder)[:100])


@app.post("/api/analyze/descriptive")
def descriptive_statistics():
    frame = current_dataset()
    body = request.get_json(force=True)
    column = body.get("value")
    require_column(frame, column)
    values = numeric_series(frame, column).dropna()
    if values.empty:
        raise AnalysisError("所選欄位沒有有效數值。")

    def summarize(series: pd.Series):
        clean = series.dropna()
        return {
            "n": int(clean.size),
            "missing": int(len(series) - clean.size),
            "mean": float(clean.mean()),
            "sd": float(clean.std(ddof=1)) if clean.size > 1 else None,
            "se": float(clean.sem()) if clean.size > 1 else None,
            "median": float(clean.median()),
            "q1": float(clean.quantile(0.25)),
            "q3": float(clean.quantile(0.75)),
            "min": float(clean.min()),
            "max": float(clean.max()),
        }

    result = summarize(numeric_series(frame, column))
    group_column = body.get("group")
    grouped = []
    if group_column:
        require_column(frame, group_column)
        grouped_frame = pd.DataFrame({"value": numeric_series(frame, column), "group": frame[group_column]}).dropna()
        grouped = [
            {"group": str(group), **summarize(grouped_frame.loc[grouped_frame["group"] == group, "value"])}
            for group in sorted(grouped_frame["group"].unique().tolist(), key=lambda value: str(value))
        ]
    return jsonify(column=column, overall=result, grouped=grouped)


@app.post("/api/analyze/continuous")
def compare_continuous_groups():
    frame = current_dataset()
    body = request.get_json(force=True)
    _, groups, samples = tidy_numeric_groups(frame, body.get("value"), body.get("group"))
    method = body.get("method")
    if len(groups) < 2:
        raise AnalysisError("分組欄位至少需要兩個有效類別。")
    if method in ("welch", "mann_whitney") and len(groups) != 2:
        raise AnalysisError("Welch t 檢定與 Mann–Whitney U 檢定僅適用兩組資料。")
    if any(len(sample) < 2 for sample in samples) and method in ("welch", "anova"):
        raise AnalysisError("每組至少需要兩筆有效觀測值。")

    if method == "welch":
        first, second = samples
        variance_first, variance_second = np.var(first, ddof=1), np.var(second, ddof=1)
        standard_error = math.sqrt(variance_first / len(first) + variance_second / len(second))
        if standard_error == 0:
            raise AnalysisError("兩組資料沒有可估計的變異，無法計算 t 檢定。")
        df = (variance_first / len(first) + variance_second / len(second)) ** 2 / (
            (variance_first / len(first)) ** 2 / (len(first) - 1)
            + (variance_second / len(second)) ** 2 / (len(second) - 1)
        )
        statistic = (float(np.mean(first)) - float(np.mean(second))) / standard_error
        p_value = float(2 * stats.t.sf(abs(statistic), df))
        estimate = float(np.mean(first) - np.mean(second))
        result = {
            "test": "Welch 兩獨立樣本 t 檢定（雙尾、不假設等變異）",
            "statistic_name": "t",
            "statistic": statistic,
            "df": df,
            "p": p_value,
            "estimate_name": f"平均差（{groups[0]} − {groups[1]}）",
            "estimate": estimate,
            "standard_error": standard_error,
            "ci95": confidence_interval_difference(estimate, standard_error, df),
        }
    elif method == "anova":
        flattened = np.concatenate(samples)
        grand_mean = float(np.mean(flattened))
        total = float(np.sum((flattened - grand_mean) ** 2))
        if total == 0:
            raise AnalysisError("所有組別的數值都相同，無法計算 ANOVA。")
        statistic, p_value = stats.f_oneway(*samples)
        between = sum(len(sample) * (float(np.mean(sample)) - grand_mean) ** 2 for sample in samples)
        if not np.isfinite(statistic) or not np.isfinite(p_value):
            raise AnalysisError("目前資料無法產生有效的 ANOVA 檢定統計量。")
        result = {
            "test": "單因子變異數分析（One-way ANOVA）",
            "statistic_name": "F",
            "statistic": float(statistic),
            "df": [len(groups) - 1, len(flattened) - len(groups)],
            "p": float(p_value),
            "eta_squared": between / total if total else None,
        }
    elif method == "mann_whitney":
        output = stats.mannwhitneyu(samples[0], samples[1], alternative="two-sided", method="asymptotic")
        result = {
            "test": "Mann–Whitney U 檢定（雙尾、漸近法）",
            "statistic_name": "U",
            "statistic": float(output.statistic),
            "df": None,
            "p": float(output.pvalue),
            "method": "scipy.stats.mannwhitneyu，漸近常態近似與同值校正",
        }
    elif method == "kruskal":
        try:
            output = stats.kruskal(*samples, nan_policy="omit")
        except ValueError as error:
            raise AnalysisError(f"Kruskal–Wallis 檢定無法計算：{error}") from error
        result = {
            "test": "Kruskal–Wallis H 檢定（同值校正）",
            "statistic_name": "H",
            "statistic": float(output.statistic),
            "df": len(groups) - 1,
            "p": float(output.pvalue),
            "method": "scipy.stats.kruskal",
        }
    else:
        raise AnalysisError("不支援的檢定方法。")

    result["groups"] = [
        {"name": str(group), "n": len(sample), "mean": float(np.mean(sample)), "sd": float(np.std(sample, ddof=1)) if len(sample) > 1 else None, "median": float(np.median(sample))}
        for group, sample in zip(groups, samples)
    ]
    result["n"] = sum(len(sample) for sample in samples)
    return jsonify(result)


@app.post("/api/analyze/categorical")
def chi_square_test():
    frame = current_dataset()
    body = request.get_json(force=True)
    row_column, column = body.get("row"), body.get("column")
    require_column(frame, row_column)
    require_column(frame, column)
    table = pd.crosstab(frame[row_column], frame[column], dropna=True)
    if table.shape[0] < 2 or table.shape[1] < 2:
        raise AnalysisError("卡方檢定需要兩個欄位都至少有兩個有效類別。")
    correction = bool(body.get("correction", True)) and table.shape == (2, 2)
    statistic, p_value, degrees, expected = stats.chi2_contingency(table.to_numpy(), correction=correction)
    return jsonify(
        test="Pearson 卡方獨立性檢定",
        statistic_name="χ²",
        statistic=float(statistic),
        df=int(degrees),
        p=float(p_value),
        n=int(table.to_numpy().sum()),
        correction="Yates 連續性校正" if correction else "未使用連續性校正",
        min_expected=float(np.min(expected)),
        expected_below_5=int(np.sum(expected < 5)),
        row_variable=row_column,
        column_variable=column,
        table={"rows": [str(value) for value in table.index], "columns": [str(value) for value in table.columns], "values": table.to_numpy().tolist()},
        expected=expected.tolist(),
    )


@app.post("/api/analyze/correlation")
def correlation_test():
    frame = current_dataset()
    body = request.get_json(force=True)
    x_name, y_name, method = body.get("x"), body.get("y"), body.get("method", "pearson")
    x = numeric_series(frame, x_name)
    y = numeric_series(frame, y_name)
    pair = pd.DataFrame({"x": x, "y": y}).dropna()
    if len(pair) < 3:
        raise AnalysisError("相關分析至少需要三組有效的成對觀測值。")
    x_values, y_values = pair["x"].to_numpy(), pair["y"].to_numpy()
    if np.ptp(x_values) == 0 or np.ptp(y_values) == 0:
        raise AnalysisError("常數欄位沒有可估計的相關係數。")
    if method == "pearson":
        correlation = stats.pearsonr(x_values, y_values)
        coefficient, p_value = float(correlation.statistic), float(correlation.pvalue)
        statistic_name = "r"
        n = len(pair)
        t_value = coefficient * math.sqrt((n - 2) / max(1 - coefficient**2, np.finfo(float).eps))
        ci = correlation.confidence_interval(confidence_level=0.95)
        ci95 = [float(ci.low), float(ci.high)]
        test_name = "Pearson 積差相關（雙尾）"
    elif method == "spearman":
        correlation = stats.spearmanr(x_values, y_values, alternative="two-sided")
        coefficient, p_value = float(correlation.statistic), float(correlation.pvalue)
        statistic_name = "ρ"
        n = len(pair)
        t_value = coefficient * math.sqrt((n - 2) / max(1 - coefficient**2, np.finfo(float).eps))
        ci95 = None
        test_name = "Spearman 等級相關（雙尾）"
    else:
        raise AnalysisError("不支援的相關分析方法。")
    return jsonify(
        test=test_name,
        method=method,
        statistic_name=statistic_name,
        statistic=coefficient,
        t=float(t_value),
        df=len(pair) - 2,
        p=p_value,
        ci95=ci95,
        n=len(pair),
        missing=int(len(frame) - len(pair)),
        x=x_name,
        y=y_name,
    )


def survival_arrays(frame: pd.DataFrame, body: dict[str, Any]):
    time_column, event_column = body.get("time"), body.get("event")
    require_column(frame, time_column)
    require_column(frame, event_column)
    durations = numeric_series(frame, time_column)
    raw_event = frame[event_column]
    observed_value = str(body.get("event_value", "")).strip()
    if not observed_value:
        raise AnalysisError("請指定事件欄位中代表事件發生的值（例如 1 或 1:DECEASED）。")
    events = raw_event.map(
        lambda value: np.nan if pd.isna(value) else float(str(value).strip() == observed_value)
    )
    data = pd.DataFrame({"duration": durations, "event": events})
    group_column = body.get("group")
    if group_column:
        require_column(frame, group_column)
        data["group"] = frame[group_column]
    data = data.replace([np.inf, -np.inf], np.nan).dropna()
    data = data[data["duration"] >= 0]
    if len(data) < 2:
        raise AnalysisError("生存分析至少需要兩筆有效觀測值。")
    if data["event"].sum() < 1:
        raise AnalysisError("資料中沒有指定事件值的發生個案。")
    return data, time_column, event_column, group_column


def make_survival_figure(data: pd.DataFrame, group_column: str | None, font_size: float = 11):
    fig, axis = plt.subplots(figsize=(7.4, 5.2), constrained_layout=True)
    kmfs = []
    if group_column:
        groups = sorted(data["group"].dropna().unique().tolist(), key=lambda value: str(value))
        for group in groups:
            subset = data[data["group"] == group]
            fitter = KaplanMeierFitter(label=str(group))
            fitter.fit(subset["duration"], event_observed=subset["event"])
            fitter.plot_survival_function(ax=axis, ci_show=True, show_censors=True, censor_styles={"marker": "+", "ms": 5})
            kmfs.append((group, fitter))
    else:
        fitter = KaplanMeierFitter(label="Overall survival")
        fitter.fit(data["duration"], event_observed=data["event"])
        fitter.plot_survival_function(ax=axis, ci_show=True, show_censors=True, censor_styles={"marker": "+", "ms": 5})
        kmfs.append(("Overall survival", fitter))
    axis.set(title="Overall survival", xlabel="Time", ylabel="Survival probability")
    axis.set_ylim(0, 1.03)
    axis.grid(True, color="#e5e7eb", linewidth=0.65)
    axis.legend(frameon=False)
    axis.tick_params(labelsize=font_size * 0.85)
    return fig, kmfs


def calculate_logrank(data: pd.DataFrame):
    groups = sorted(data["group"].dropna().unique().tolist(), key=lambda value: str(value))
    if len(groups) < 2:
        raise AnalysisError("Log-rank 檢定至少需要兩個有效分組。")
    if len(groups) == 2:
        first_group, second_group = groups
        first, second = data[data["group"] == first_group], data[data["group"] == second_group]
        result = logrank_test(
            first["duration"], second["duration"],
            event_observed_A=first["event"], event_observed_B=second["event"],
        )
        test_name, degrees = "兩組 log-rank 檢定", 1
    else:
        result = multivariate_logrank_test(data["duration"], data["group"], data["event"])
        test_name, degrees = "多組 log-rank 檢定", len(groups) - 1
    return {
        "test": test_name,
        "statistic_name": "χ²",
        "statistic": float(result.test_statistic),
        "df": degrees,
        "p": float(result.p_value),
        "groups": len(groups),
        "n": len(data),
        "events": int(data["event"].sum()),
    }


@app.post("/api/analyze/survival")
def survival_analysis():
    frame = current_dataset()
    body = request.get_json(force=True)
    data, time_column, event_column, group_column = survival_arrays(frame, body)
    timepoint = checked_float(body.get("timepoint", 12), "存活率估計時間點")
    if timepoint is None or timepoint < 0:
        raise AnalysisError("存活率估計時間點必須大於或等於 0。")
    fig, kmfs = make_survival_figure(data, group_column)
    output = io.BytesIO()
    fig.savefig(output, format="png", dpi=180, bbox_inches="tight")
    plt.close(fig)

    curves = []
    for label, fitter in kmfs:
        median = float(fitter.median_survival_time_)
        curves.append({
            "group": str(label),
            "n": int(fitter.event_table["at_risk"].iloc[0]),
            "events": int(fitter.event_table["observed"].sum()),
            "median_survival": None if not np.isfinite(median) else median,
            "survival_at_timepoint": float(fitter.predict(timepoint)),
        })
    logrank = None
    if body.get("include_logrank", True) and group_column and len(kmfs) >= 2:
        logrank = calculate_logrank(data)

    return jsonify(
        test="Kaplan–Meier 存活分析",
        time=time_column,
        event=event_column,
        event_value=str(body["event_value"]),
        timepoint=timepoint,
        n=len(data),
        events=int(data["event"].sum()),
        censored=int((1 - data["event"]).sum()),
        curves=curves,
        logrank=logrank,
        image="data:image/png;base64," + base64.b64encode(output.getvalue()).decode("ascii"),
    )


@app.post("/api/analyze/logrank")
def logrank_analysis():
    frame = current_dataset()
    body = request.get_json(force=True)
    group_column = body.get("group")
    if not group_column:
        raise AnalysisError("請選擇 Log-rank 檢定的分組欄位。")
    data, _, _, _ = survival_arrays(frame, body)
    require_column(frame, group_column)
    data["group"] = frame.loc[data.index, group_column]
    data = data.dropna(subset=["group"])
    result = calculate_logrank(data)
    result["group_variable"] = group_column
    return jsonify(result)


@app.post("/api/analyze/cox")
def cox_regression():
    frame = current_dataset()
    body = request.get_json(force=True)
    covariates = body.get("covariates")
    if not isinstance(covariates, list) or not covariates:
        raise AnalysisError("Cox 迴歸至少需要選擇一個共變數。")
    reference_groups = body.get("reference_groups", {})
    if not isinstance(reference_groups, dict) or any(column not in covariates for column in reference_groups):
        raise AnalysisError("參考組設定必須對應至已選取的共變數。")
    data, time_column, event_column, _ = survival_arrays(frame, body)
    for column in covariates:
        require_column(frame, column)
    if time_column in covariates or event_column in covariates:
        raise AnalysisError("存活時間與事件狀態不可當作自身共變數。")

    data = pd.DataFrame({"__duration": data["duration"], "__event": data["event"]}, index=data.index)
    display_names = {}
    for index, column in enumerate(covariates):
        source = frame.loc[data.index, column]
        numeric = pd.to_numeric(source, errors="coerce")
        is_numeric = numeric.notna().sum() >= 2 and numeric.notna().sum() >= source.notna().sum() * 0.8
        if is_numeric:
            if column in reference_groups:
                raise AnalysisError(f"數值共變數「{column}」不可設定類別參考組。")
            encoded_name = f"x{index}"
            data[encoded_name] = numeric
            display_names[encoded_name] = column
        else:
            category_values = source.astype("category")
            levels = list(category_values.cat.categories)
            requested_reference = reference_groups.get(column)
            if column in reference_groups:
                reference_level = next((level for level in levels if str(level) == str(requested_reference)), None)
                if reference_level is None:
                    raise AnalysisError(f"類別共變數「{column}」的參考組「{requested_reference}」不在有效資料中。")
                levels = [reference_level, *(level for level in levels if level != reference_level)]
                category_values = category_values.cat.reorder_categories(levels)
            dummies = pd.get_dummies(category_values, prefix=f"x{index}", drop_first=True, dtype=float)
            if dummies.shape[1] == 0:
                continue
            reference = str(levels[0])
            for level in levels[1:]:
                encoded_name = f"x{index}_{level}"
                if encoded_name in dummies:
                    display_names[encoded_name] = f"{column} = {level}（參考組：{reference}）"
            data = pd.concat([data, dummies], axis=1)
    data = data.replace([np.inf, -np.inf], np.nan).dropna()
    model_columns = [column for column in data.columns if column not in ("__duration", "__event")]
    data = data.loc[:, ["__duration", "__event", *model_columns]]
    if len(data) < max(5, len(model_columns) + 2):
        raise AnalysisError("完整觀測值不足以估計所選 Cox 模型；請減少共變數或處理缺失值。")
    if data["__event"].sum() < 2:
        raise AnalysisError("Cox 迴歸至少需要兩個事件。")
    if not model_columns:
        raise AnalysisError("選取的共變數沒有可估計的變化。")
    constant_columns = [column for column in model_columns if data[column].nunique() < 2]
    if constant_columns:
        raise AnalysisError("有共變數在完整觀測值中為常數，請移除後再分析。")

    for column in model_columns:
        display_names.setdefault(column, column)

    fitter = CoxPHFitter()
    try:
        fitter.fit(data, duration_col="__duration", event_col="__event", show_progress=False)
    except (ValueError, np.linalg.LinAlgError, ZeroDivisionError, ConvergenceError) as error:
        raise AnalysisError(f"Cox 模型無法收斂或設計矩陣不可逆：{error}") from error

    table = fitter.summary.reset_index()
    rows = []
    for _, row in table.iterrows():
        rows.append({
            "variable": display_names.get(str(row["covariate"]), str(row["covariate"])),
            "coef": float(row["coef"]),
            "se": float(row["se(coef)"]),
            "z": float(row["z"]),
            "p": float(row["p"]),
            "hr": float(row["exp(coef)"]),
            "ci95_low": float(row["exp(coef) lower 95%"]),
            "ci95_high": float(row["exp(coef) upper 95%"]),
        })
    llr = fitter.log_likelihood_ratio_test()
    from lifelines.statistics import proportional_hazard_test

    ph_test = proportional_hazard_test(fitter, data, time_transform="rank")
    ph_rows = [
        {"variable": display_names.get(str(variable), str(variable)), "test_statistic": float(row["test_statistic"]), "p": float(row["p"])}
        for variable, row in ph_test.summary.iterrows()
    ]
    return jsonify(
        test="Cox proportional hazards regression（Efron ties）",
        n=len(data),
        events=int(data["__event"].sum()),
        censored=int((1 - data["__event"]).sum()),
        coefficients=rows,
        concordance=float(fitter.concordance_index_),
        log_likelihood=float(fitter.log_likelihood_),
        likelihood_ratio={"statistic_name": "χ²", "statistic": float(llr.test_statistic), "df": int(llr.degrees_freedom), "p": float(llr.p_value)},
        proportional_hazards_test={"method": "Schoenfeld residual test (rank time transform)", "rows": ph_rows},
        dropped_rows=int(len(frame) - len(data)),
    )


def checked_float(value: Any, label: str) -> float | None:
    if value in (None, ""):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError) as error:
        raise AnalysisError(f"{label} 必須是數值。") from error
    if not np.isfinite(result):
        raise AnalysisError(f"{label} 必須是有限數值。")
    return result


@app.post("/api/plot")
def seaborn_plot():
    frame = current_dataset()
    body = request.get_json(force=True)
    kind = body.get("kind")
    x_name, y_name, hue_name = body.get("x"), body.get("y"), body.get("hue") or None
    require_column(frame, x_name)
    if kind not in ("box", "scatter", "bar"):
        raise AnalysisError("請選擇盒鬚圖、散佈圖或長條圖。")
    if kind in ("box", "bar"):
        require_column(frame, y_name)
    if kind == "scatter" and y_name == x_name:
        raise AnalysisError("散佈圖的 X 軸與 Y 軸必須選擇不同欄位。")
    if kind == "scatter":
        numeric_series(frame, x_name)
        numeric_series(frame, y_name)
    if hue_name:
        require_column(frame, hue_name)
    font_family = body.get("font_family") or "DejaVu Sans"
    from matplotlib import font_manager
    available_fonts = {font.name for font in font_manager.fontManager.ttflist}
    if font_family not in available_fonts:
        raise AnalysisError("所選字型未安裝，請改用字型清單中的選項。")
    try:
        font_size = float(body.get("font_size", 11))
    except (TypeError, ValueError) as error:
        raise AnalysisError("字級必須是數字。") from error
    if not 6 <= font_size <= 36:
        raise AnalysisError("字級請設為 6 至 36 pt。")
    palette = body.get("palette", "deep")
    if palette not in ("deep", "muted", "pastel", "bright", "dark", "colorblind"):
        raise AnalysisError("不支援的圖表配色。")

    data = frame.copy()
    if kind == "scatter":
        for column in (x_name, y_name):
            data[column] = pd.to_numeric(data[column], errors="coerce")
        data = data.replace([np.inf, -np.inf], np.nan)
    elif kind == "box":
        data[y_name] = pd.to_numeric(data[y_name], errors="coerce")
        data = data.replace([np.inf, -np.inf], np.nan)
    else:
        data[y_name] = pd.to_numeric(data[y_name], errors="coerce")
        data = data.replace([np.inf, -np.inf], np.nan)
    required = [x_name, *([y_name] if kind in ("scatter", "box", "bar") else []), *([hue_name] if hue_name else [])]
    data = data.dropna(subset=list(dict.fromkeys(required)))
    if data.empty:
        raise AnalysisError("所選欄位沒有可繪圖的完整觀測值。")

    with sns.axes_style("whitegrid"), plt.rc_context({"font.family": font_family, "font.size": font_size, "axes.titlesize": font_size + 2, "axes.labelsize": font_size, "svg.fonttype": "none"}):
        fig, axis = plt.subplots(figsize=(8, 5.5), constrained_layout=True)
        plot_options = {"data": data, "x": x_name, "y": y_name, "ax": axis}
        if hue_name:
            plot_options.update(hue=hue_name, palette=palette)
        else:
            plot_options["color"] = sns.color_palette(palette)[0]
        if kind == "box":
            sns.boxplot(**plot_options, showfliers=True)
        elif kind == "scatter":
            sns.scatterplot(**plot_options, s=48, alpha=0.8)
        else:
            sns.barplot(**plot_options, errorbar=("ci", 95), capsize=0.12)

        axis.set_title(body.get("title") or "", pad=12)
        axis.set_xlabel(body.get("xlabel") or x_name)
        axis.set_ylabel(body.get("ylabel") or y_name)
        for axis_name, target_axis in (("x", axis.xaxis), ("y", axis.yaxis)):
            low = checked_float(body.get(f"{axis_name}_min"), f"{axis_name.upper()} 軸下限")
            high = checked_float(body.get(f"{axis_name}_max"), f"{axis_name.upper()} 軸上限")
            step = checked_float(body.get(f"{axis_name}_step"), f"{axis_name.upper()} 軸刻度間距")
            if low is not None and high is not None and low >= high:
                raise AnalysisError(f"{axis_name.upper()} 軸下限必須小於上限。")
            if low is not None or high is not None:
                current = axis.get_xlim() if axis_name == "x" else axis.get_ylim()
                final_low = low if low is not None else current[0]
                final_high = high if high is not None else current[1]
                if final_low >= final_high:
                    raise AnalysisError(f"{axis_name.upper()} 軸下限必須小於上限。")
                if axis_name == "x":
                    axis.set_xlim(left=final_low, right=final_high)
                else:
                    axis.set_ylim(bottom=final_low, top=final_high)
            if step is not None:
                if step <= 0:
                    raise AnalysisError(f"{axis_name.upper()} 軸刻度間距必須大於 0。")
                target_axis.set_major_locator(MultipleLocator(step))
        sns.despine(ax=axis)
        output = io.BytesIO()
        file_format = request.args.get("format", "png").lower()
        if file_format not in ("png", "svg"):
            raise AnalysisError("圖檔格式僅支援 PNG 或 SVG。")
        fig.savefig(output, format=file_format, dpi=600 if file_format == "png" else None, bbox_inches="tight")
        plt.close(fig)
        output.seek(0)

    mimetype = "image/png" if file_format == "png" else "image/svg+xml"
    return send_file(output, mimetype=mimetype, as_attachment=True, download_name=f"statistical-plot.{file_format}")


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=8000, debug=False, threaded=True)
