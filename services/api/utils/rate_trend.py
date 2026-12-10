"""The Trend page: the detection rate over time, with its uncertainty.

The same statistic as the Trend page of the desktop AddaxAI
(backend/app/api/crud/rate_trend.py there). Keep the two in step.

The place is the sampling unit: a site, or a "Merged sites" group as one
place (PLACE_POOL_SQL in shared/independence_filter.py). Each place gets
its own rate against its own effort in a period, and the period is the
mean of those rates with a 95% confidence interval. A place with effort
and no detections is a rate of 0. Photos and deployments without a site
have no place and are left out.

Which places count in a period: those active on at least 80% of the
period's days (MIN_ACTIVE_SHARE), counted over the whole calendar period
even where the date filter cuts it. Cameras rarely start or stop on a
period's edge, and 1 detection over 1 trap-night would read as 7 per
week. A period no place ran long enough has no mean at all: a gap, not a
zero.

Effort follows shared/effort.py, like every rate in the app: per
deployment from its first to its last day, and cameras that stand at one
place on the same day add up.

Rates leave here per 100 trap-nights.
"""
from __future__ import annotations

import math
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Dict, List, Literal, NamedTuple, Optional, Tuple

from scipy import stats
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from shared import effort
from shared.independence_filter import PLACE_POOL_SQL

Granularity = Literal["week", "month"]

# A place counts in a period when it was active on at least this share of
# the period's days.
MIN_ACTIVE_SHARE = 0.8

# More lines than this cannot be told apart in one chart.
MAX_SPECIES_LINES = 4

# place -> day -> cameras running there that day
Nights = Dict[str, Dict[date, int]]
# (place, day, species) -> detections
Counts = Dict[Tuple[str, date, str], int]


class Period(NamedTuple):
    key: str  # "2024-W03" or "2024-01"
    start: date
    end: date  # inclusive


def period_of(day: date, granularity: Granularity) -> Period:
    """The ISO week (Monday to Sunday) or calendar month a day is in."""
    if granularity == "week":
        monday = day - timedelta(days=day.weekday())
        iso = day.isocalendar()
        return Period(f"{iso[0]:04d}-W{iso[1]:02d}", monday, monday + timedelta(days=6))
    first = day.replace(day=1)
    next_first = (first + timedelta(days=32)).replace(day=1)
    return Period(f"{day.year:04d}-{day.month:02d}", first, next_first - timedelta(days=1))


def build_periods(first: date, last: date, granularity: Granularity) -> List[Period]:
    """Every period from the one holding `first` to the one holding `last`,
    without gaps."""
    periods = [period_of(first, granularity)]
    while periods[-1].end < last:
        periods.append(period_of(periods[-1].end + timedelta(days=1), granularity))
    return periods


def pick_granularity(first: date, last: date) -> Granularity:
    """Weeks up to a year, months for more."""
    return "month" if (last - first).days + 1 > 365 else "week"


@dataclass(frozen=True)
class RateStats:
    """Mean, SD and 95% confidence interval of the rates of n places.

    One place has a mean and nothing to say about its spread. No place
    has nothing at all.
    """
    n_sites: int
    mean: Optional[float]
    sd: Optional[float]
    ci_low: Optional[float]
    ci_high: Optional[float]


def summarise_rates(rates: List[float]) -> RateStats:
    """mean ± t × SD / √n, with t from Student's distribution for n − 1
    degrees of freedom. A rate cannot be negative, so the lower bound
    stops at zero."""
    n = len(rates)
    if n == 0:
        return RateStats(0, None, None, None, None)
    mean = math.fsum(rates) / n
    if n == 1:
        return RateStats(1, mean, None, None, None)
    sd = math.sqrt(math.fsum((r - mean) ** 2 for r in rates) / (n - 1))
    margin = float(stats.t.ppf(0.975, n - 1)) * sd / math.sqrt(n)
    return RateStats(n, mean, sd, max(0.0, mean - margin), mean + margin)


def effort_span(nights: Nights) -> Optional[Tuple[date, date]]:
    """First and last day any camera ran, or None without effort."""
    days = [day for per_day in nights.values() for day in per_day]
    return (min(days), max(days)) if days else None


@dataclass(frozen=True)
class TrendPeriod:
    period: str
    start: date
    end: date
    stats: RateStats


def trend_series(
    nights: Nights,
    counts: Counts,
    span: Tuple[date, date],
    granularity: Granularity,
    clip_start: Optional[date] = None,
    clip_end: Optional[date] = None,
    species: Optional[List[str]] = None,
) -> List[Tuple[Optional[str], List[TrendPeriod]]]:
    """Per series and period, the mean rate over the places that ran long
    enough.

    `species` None gives one series, every detection in `counts` summed
    (its name is None). A list gives one series per name, in that order.
    Which places count and their trap-nights are the same for every
    series: only the detections differ.
    """
    # (period key, place) -> totals within the period
    active_days: Counter = Counter()
    trap_nights: Counter = Counter()
    for place, per_day in nights.items():
        for day, cameras in per_day.items():
            key = (period_of(day, granularity).key, place)
            active_days[key] += 1
            trap_nights[key] += cameras

    # series name -> (period key, place) -> detections
    detections: Dict[Optional[str], Counter] = defaultdict(Counter)
    for (place, day, name), count in counts.items():
        series = name if species is not None else None
        detections[series][(period_of(day, granularity).key, place)] += count

    names: List[Optional[str]] = list(species) if species is not None else [None]
    periods = build_periods(*span, granularity)
    result = []
    for name in names:
        rows = []
        for p in periods:
            # The share is of the whole calendar period, also where the date
            # filter cuts it: a week cut to one day would otherwise count
            # every place on a single trap-night, the spike the rule is there
            # to stop. Such a piece is a gap. Its start and end still say
            # what was in view.
            needed = MIN_ACTIVE_SHARE * ((p.end - p.start).days + 1)
            rates = [
                detections[name][(p.key, place)] / trap_nights[(p.key, place)] * 100
                for place in nights
                if active_days[(p.key, place)] >= needed
            ]
            rows.append(TrendPeriod(
                period=p.key,
                start=max(p.start, clip_start) if clip_start else p.start,
                end=min(p.end, clip_end) if clip_end else p.end,
                stats=summarise_rates(rates),
            ))
        result.append((name, rows))
    return result


async def fetch_place_nights(
    db: AsyncSession,
    project_ids: List[int],
    site_ids: Optional[List[int]] = None,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
) -> Nights:
    """Per place and day, the number of cameras that ran there, within the
    date filter. A deployment without a site is not in it."""
    first, last = effort.first_day_sql("dep"), effort.last_day_sql("dep")
    sql = text(f"""
        SELECT {PLACE_POOL_SQL} AS place, CAST(days.d AS date) AS day, COUNT(*)::int AS cameras
        FROM deployments dep
        JOIN cameras c ON dep.camera_id = c.id
        JOIN sites s ON dep.site_id = s.id
        CROSS JOIN LATERAL generate_series(
            GREATEST({first}, COALESCE(CAST(:start_date AS date), {first})),
            LEAST({last}, COALESCE(CAST(:end_date AS date), {last})),
            INTERVAL '1 day'
        ) AS days(d)
        WHERE c.project_id = ANY(CAST(:project_ids AS integer[]))
          AND (
              CAST(:site_ids AS integer[]) IS NULL
              OR dep.site_id = ANY(CAST(:site_ids AS integer[]))
          )
        GROUP BY 1, 2
    """)
    result = await db.execute(sql, {
        "project_ids": project_ids,
        "site_ids": site_ids,
        "start_date": start_date,
        "end_date": end_date,
    })
    nights: Nights = defaultdict(dict)
    for row in result.all():
        nights[row.place][row.day] = row.cameras
    return nights
