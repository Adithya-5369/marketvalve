from datetime import date, timedelta

import pytest

from tools import mutual_funds as mf


def _daily_series(start: date, days: int, nav0: float, daily_growth: float, skip_weekends=True):
    rows, d, nav = [], start, nav0
    for _ in range(days):
        if not (skip_weekends and d.weekday() >= 5):
            rows.append((d, round(nav, 6)))
        nav *= 1 + daily_growth
        d += timedelta(days=1)
    return rows


def test_parse_nav_series_sorts_and_drops_bad_rows():
    raw = [{"date": "12-12-2026", "nav": "110.5"}, {"date": "bad", "nav": "1"},
           {"date": "10-12-2026", "nav": "100"}, {"date": "11-12-2026", "nav": "0"}]
    assert mf._parse_nav_series(raw) == [(date(2026, 12, 10), 100.0), (date(2026, 12, 12), 110.5)]


def test_one_year_cagr_equals_absolute_for_exact_year():
    series = [(date(2025, 12, 12), 100.0), (date(2026, 12, 12), 112.0)]
    r = mf.trailing_returns(series)
    assert r["1Y"] == pytest.approx(12.0, abs=0.01)
    assert r["3Y"] is None  # not enough history -> unavailable, not extrapolated


def test_three_year_cagr():
    series = [(date(2023, 12, 12), 100.0), (date(2026, 12, 11), 133.1)]
    r = mf.trailing_returns(series)
    # 133.1 over ~3 years -> ~10% CAGR
    assert r["3Y"] == pytest.approx(10.0, abs=0.05)


def test_short_periods_are_absolute_and_use_dates_not_rows():
    series = _daily_series(date(2026, 1, 1), 400, 100.0, 0.0005)
    r = mf.trailing_returns(series)
    end_d, end_nav = series[-1]
    start = mf._nav_on_or_before(series, end_d - timedelta(days=30))
    expected = (end_nav / start[1] - 1) * 100
    assert r["1M"] == pytest.approx(expected, abs=0.01)


def test_gap_larger_than_tolerance_is_unavailable():
    series = [(date(2025, 11, 1), 100.0), (date(2026, 12, 12), 120.0)]  # nothing near 12-12-2025
    assert mf.trailing_returns(series)["1Y"] is None


def test_get_fund_nav_rejects_non_numeric_code():
    assert mf.get_fund_nav("../etc")["status"] == "error"


def test_prefer_direct_growth_ordering():
    rows = [{"schemeName": "X Fund - Regular Plan - IDCW"}, {"schemeName": "X Fund - Direct Plan - Growth"},
            {"schemeName": "X Fund - Regular Plan - Growth"}]
    assert mf._prefer_direct_growth(rows)[0]["schemeName"].endswith("Direct Plan - Growth")
