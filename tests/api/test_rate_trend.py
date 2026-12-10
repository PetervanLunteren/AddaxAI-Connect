"""The Trend page maths: periods, the 80% rule and the mean of site rates.

Pure Python, no database. The cases and the expected numbers are those of
the desktop AddaxAI (backend/tests/api/test_statistics_trend.py and
backend/tests/test_rate_statistics.py there), so the two apps are pinned
to the same statistic.
"""
from __future__ import annotations

import os
import sys
from datetime import date, timedelta

import pytest

_api = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "services", "api"))
if _api not in sys.path:
    sys.path.insert(0, _api)

from utils.rate_trend import (  # noqa: E402
    build_periods,
    effort_span,
    period_of,
    pick_granularity,
    summarise_rates,
    trend_series,
)

# 1 January 2024 is a Monday, so the first two weeks are 1-7 and 8-14.
JAN_1 = date(2024, 1, 1)


def _days(first: int, last: int, cameras: int = 1) -> dict:
    """One or more cameras running from January `first` to `last`."""
    return {JAN_1 + timedelta(days=d - 1): cameras for d in range(first, last + 1)}


def _three_sites():
    """Sites A, B and C each run 1-14 January. Week 1: A sees 7, B sees 14.
    Week 2: A sees 14. C sees nothing."""
    nights = {"s1": _days(1, 14), "s2": _days(1, 14), "s3": _days(1, 14)}
    counts = {
        ("s1", date(2024, 1, 2), "deer"): 7,
        ("s2", date(2024, 1, 3), "deer"): 14,
        ("s1", date(2024, 1, 9), "deer"): 14,
    }
    return nights, counts


def _weeks(nights, counts, **kwargs):
    """The periods of the one summed line."""
    [(name, periods)] = trend_series(nights, counts, effort_span(nights), "week", **kwargs)
    assert name is None
    return periods


# Periods


def test_a_week_runs_monday_to_sunday_and_a_month_by_the_calendar():
    week = period_of(date(2024, 1, 17), "week")
    assert (week.key, week.start, week.end) == ("2024-W03", date(2024, 1, 15), date(2024, 1, 21))
    month = period_of(date(2024, 2, 10), "month")
    assert (month.key, month.start, month.end) == ("2024-02", date(2024, 2, 1), date(2024, 2, 29))


def test_periods_cross_a_year_without_gaps():
    weeks = build_periods(date(2024, 12, 25), date(2025, 1, 8), "week")
    assert [w.key for w in weeks] == ["2024-W52", "2025-W01", "2025-W02"]
    months = build_periods(date(2024, 11, 20), date(2025, 2, 1), "month")
    assert [m.key for m in months] == ["2024-11", "2024-12", "2025-01", "2025-02"]


def test_the_span_picks_the_period_size():
    assert pick_granularity(JAN_1, JAN_1 + timedelta(days=364)) == "week"
    assert pick_granularity(JAN_1, JAN_1 + timedelta(days=365)) == "month"


# The mean and its interval


def test_the_interval_is_mean_plus_minus_t_sd_over_root_n():
    # Rates 100, 200, 0: mean 100, SD 100, t(2) = 4.3027, margin 248.43.
    stats = summarise_rates([100.0, 200.0, 0.0])
    assert stats.n_sites == 3
    assert stats.mean == pytest.approx(100.0)
    assert stats.sd == pytest.approx(100.0)
    assert stats.ci_low == 0.0  # 100 - 248.43, stopped at zero
    assert stats.ci_high == pytest.approx(348.4138, abs=1e-3)


def test_one_site_has_a_mean_and_no_spread():
    stats = summarise_rates([50.0])
    assert (stats.n_sites, stats.mean, stats.sd, stats.ci_low, stats.ci_high) == (1, 50.0, None, None, None)


def test_no_site_has_nothing():
    stats = summarise_rates([])
    assert (stats.n_sites, stats.mean, stats.sd, stats.ci_low, stats.ci_high) == (0, None, None, None, None)


# The trend


def test_a_week_is_the_mean_of_its_site_rates():
    week_1, week_2 = _weeks(*_three_sites())
    # 7/7, 14/7 and 0/7 trap-nights: rates 100, 200 and 0.
    assert week_1.stats.n_sites == 3
    assert week_1.stats.mean == pytest.approx(100.0)
    assert week_1.stats.sd == pytest.approx(100.0)
    assert week_1.stats.ci_low == 0.0
    assert week_1.stats.ci_high == pytest.approx(348.4138, abs=1e-3)
    # 200, 0 and 0.
    assert week_2.stats.mean == pytest.approx(200 / 3)
    assert week_2.stats.sd == pytest.approx(115.4701, abs=1e-3)


def test_a_site_that_saw_nothing_pulls_the_mean_down():
    nights = {"s1": _days(1, 7), "s2": _days(1, 7)}
    counts = {("s1", date(2024, 1, 2), "deer"): 7}
    [week] = _weeks(nights, counts)
    assert week.stats.n_sites == 2
    assert week.stats.mean == pytest.approx(50.0)


@pytest.mark.parametrize("active_days, counted", [(5, 0), (6, 1)])
def test_a_site_counts_in_a_week_from_six_active_days(active_days, counted):
    # 80% of 7 days is 5.6, so 6 days is enough and 5 is not.
    nights = {"s1": _days(1, active_days)}
    [week] = _weeks(nights, {})
    assert week.stats.n_sites == counted


def test_two_cameras_at_one_site_are_one_site_with_double_effort():
    nights = {"s1": _days(1, 7, cameras=2)}
    counts = {("s1", date(2024, 1, 2), "deer"): 7}
    [week] = _weeks(nights, counts)
    assert week.stats.n_sites == 1
    assert week.stats.mean == pytest.approx(50.0)  # 7 / 14 trap-nights


def test_a_week_nobody_ran_long_enough_is_a_gap_not_a_zero():
    # A ran 1-7 and 15-21 January, so week 2 has no effort at all.
    nights = {"s1": {**_days(1, 7), **_days(15, 21)}}
    week_1, week_2, week_3 = _weeks(nights, {})
    assert week_1.stats.mean == 0.0
    assert (week_2.stats.n_sites, week_2.stats.mean) == (0, None)
    assert week_3.stats.mean == 0.0


def test_a_week_cut_by_the_date_filter_is_a_gap():
    # The filter starts on Thursday 4 January: 4 of the week's 7 days.
    nights = {"s1": _days(4, 14)}
    counts = {("s1", date(2024, 1, 5), "deer"): 3}
    week_1, week_2 = _weeks(nights, counts, clip_start=date(2024, 1, 4))
    assert (week_1.start, week_1.end) == (date(2024, 1, 4), date(2024, 1, 7))
    assert week_1.stats.mean is None
    assert week_2.stats.mean == 0.0


def test_months_are_drawn_on_request():
    nights = {"s1": {JAN_1 + timedelta(days=d): 1 for d in range(60)}}  # 1 Jan - 29 Feb
    counts = {("s1", date(2024, 1, 10), "deer"): 31}
    [(_, (january, february))] = trend_series(nights, counts, effort_span(nights), "month")
    assert january.period == "2024-01"
    assert january.stats.mean == pytest.approx(100.0)
    assert february.stats.mean == 0.0


# One line per species


def test_each_species_gets_its_own_line_against_the_same_effort():
    nights = {"s1": _days(1, 7), "s2": _days(1, 7)}
    counts = {
        ("s1", date(2024, 1, 2), "roe deer"): 7,
        ("s2", date(2024, 1, 2), "fallow deer"): 14,
    }
    series = trend_series(
        nights, counts, effort_span(nights), "week", species=["roe deer", "fallow deer", "fox"],
    )
    assert [name for name, _ in series] == ["roe deer", "fallow deer", "fox"]
    means = {name: periods[0].stats.mean for name, periods in series}
    # Both sites count for every species: the one that did not see it is a 0.
    assert means["roe deer"] == pytest.approx(50.0)
    assert means["fallow deer"] == pytest.approx(100.0)
    # A picked species nobody saw is a line at zero, not a missing line.
    assert means["fox"] == 0.0
    assert all(periods[0].stats.n_sites == 2 for _, periods in series)


def test_the_summed_line_is_the_sum_of_the_species_lines():
    nights = {"s1": _days(1, 7)}
    counts = {
        ("s1", date(2024, 1, 2), "roe deer"): 7,
        ("s1", date(2024, 1, 3), "fallow deer"): 14,
    }
    [week] = _weeks(nights, counts)
    assert week.stats.mean == pytest.approx(300.0)


def test_no_effort_has_no_span():
    assert effort_span({}) is None
