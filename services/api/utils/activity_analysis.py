"""
Activity-pattern analysis: circular KDE, overlap coefficient, bootstrap CI,
diel classification.

Backs the Insights / Activity overlap page. Implements the same conventions
as the R `overlap` and `activity` packages so results are comparable to the
published camera-trap literature:

- Per-species smoothing: **von Mises kernel density** evaluated on a 240-
  point grid over [0, 24) hours. Reference: Ridout & Linkie 2009 (J Agric
  Biol Environ Stat 14:322-337); `overlap` R package vignette by
  Meredith & Ridout 2014.
- Pairwise overlap: Δ = ∫ min(f_a, f_b) dt over [0, 24].
- Bootstrap CI for Δ: BOOTSTRAP_REPS percentile-bootstrap reps (canonical
  is 10 000; fewer is sufficient for an interactive UI).
- Diel classification: Bennie et al. 2014 ≥ 0.70 density-in-phase rule.

Ported from AddaxAI WebUI's `app/ml/activity_analysis.py` so the two
products are comparable on the same inputs. One change: the KDE counts the
detection times per minute before it fits (see fit_circular_kde), which
moves the curve by less than the chart can show.
"""

from functools import lru_cache
from typing import Literal, Optional

import numpy as np
from pydantic import BaseModel


DielClass = Literal["diurnal", "nocturnal", "crepuscular", "cathemeral"]
DeltaEstimator = Literal["delta1", "delta4"]
SampleSizeWarning = Literal["low_n_30", "low_n_50", "low_n_75"]
TimeAxis = Literal["clock", "sun"]


class SunBands(BaseModel):
    """Fractional-hour dawn / sunrise / sunset / dusk for the reference date."""

    dawn: float
    sunrise: float
    sunset: float
    dusk: float


# Number of grid points used to evaluate the KDE on [0, 24).
KDE_GRID_SAMPLES: int = 240
# Default von Mises concentration parameter. ~5 corresponds to a roughly
# 1.7-hour-equivalent kernel bandwidth.
DEFAULT_KAPPA: float = 5.0
# Bootstrap reps for the Δ confidence interval. Canonical is 10 000 for
# publication-grade CIs; 200 keeps the interactive endpoint fast. CI widths typically agree
# with the 1000-rep result to within ~0.01, which is well inside the
# precision the chart shows.
BOOTSTRAP_REPS: int = 200
# Upper bound on per-rep resample size, so drawing the resamples does not
# grow with the dataset. The Δ point estimate is computed on the full
# dataset, not subsampled, and stays untouched.
MAX_BOOTSTRAP_N: int = 2000
# Bennie et al. 2014 density-in-phase threshold for diel classification.
DIEL_THRESHOLD: float = 0.70
# The KDE counts detection times per minute of the day, see fit_circular_kde.
MINUTES_PER_DAY: int = 1440


@lru_cache(maxsize=4)
def _minute_kernel(samples: int, kappa: float) -> np.ndarray:
    """The von Mises kernel from the middle of every minute of the day to
    every grid point, a MINUTES_PER_DAY by `samples` matrix. Made once per
    grid and kappa, and read-only, because the cache hands out this one copy."""
    minute_angles = (np.arange(MINUTES_PER_DAY) + 0.5) * (2.0 * np.pi / MINUTES_PER_DAY)
    grid_angles = np.linspace(0.0, 2.0 * np.pi, samples, endpoint=False)
    kernel = np.exp(kappa * np.cos(grid_angles[None, :] - minute_angles[:, None]))
    kernel.flags.writeable = False
    return kernel


def fit_circular_kde(
    times_hours: np.ndarray,
    *,
    samples: int = KDE_GRID_SAMPLES,
    kappa: float = DEFAULT_KAPPA,
) -> tuple[np.ndarray, np.ndarray]:
    """
    Fit a circular von Mises KDE to detection times in [0, 24).

    Returns (grid_hours, density) where density integrates to ~1.0 over
    [0, 24) when summed * (24/samples). Empty input returns a flat grid
    of zeros so the caller can render a "no data" state without crashing.

    The times are counted per minute of the day and each minute is fitted
    at its middle, weighted by its count. That moves a time by at most 30
    seconds against a kernel about 1.7 hours wide, so the curve is the same
    for all the chart shows, while the work and memory no longer grow with
    the number of detections: one count per minute, one product with a
    fixed matrix. A fit on every time once took over a gigabyte at 200,000
    detections, and the bootstrap runs hundreds of fits per request.
    """
    grid_hours = np.linspace(0.0, 24.0, samples, endpoint=False)
    if len(times_hours) == 0:
        return grid_hours, np.zeros(samples)

    minutes = np.floor(np.asarray(times_hours, dtype=np.float64) * 60.0).astype(np.int64) % MINUTES_PER_DAY
    counts = np.bincount(minutes, minlength=MINUTES_PER_DAY)
    raw = counts @ _minute_kernel(samples, kappa) / len(minutes)

    dx = 24.0 / samples
    integral = raw.sum() * dx
    if integral == 0.0:
        return grid_hours, np.zeros(samples)
    density_per_hour = raw / integral
    return grid_hours, density_per_hour


def overlap_coefficient(
    density_a: np.ndarray,
    density_b: np.ndarray,
    *,
    samples: int = KDE_GRID_SAMPLES,
) -> float:
    """
    Δ = ∫ min(f_a, f_b) dt over [0, 24]. Both inputs must be evaluated on
    the same uniform grid (use the output of fit_circular_kde with matching
    samples). When both densities each integrate to 1.0, Δ ∈ [0, 1] where
    1.0 = identical distributions and 0.0 = disjoint.
    """
    if density_a.shape != density_b.shape:
        raise ValueError(
            f"density shapes must match, got {density_a.shape} vs {density_b.shape}"
        )
    dx = 24.0 / samples
    return float(np.minimum(density_a, density_b).sum() * dx)


def bootstrap_overlap_ci(
    times_a: np.ndarray,
    times_b: np.ndarray,
    *,
    reps: int = BOOTSTRAP_REPS,
    samples: int = KDE_GRID_SAMPLES,
    kappa: float = DEFAULT_KAPPA,
    seed: int = 42,
    max_n: int = MAX_BOOTSTRAP_N,
) -> tuple[float, float, float]:
    """
    Δ point estimate plus percentile-bootstrap 95% CI.

    The point estimate uses every observation in `times_a` / `times_b`. Each
    bootstrap rep then resamples (with replacement) from at most `max_n`
    observations per species so the total cost stays bounded by
    reps × max_n × samples rather than scaling with the raw dataset size.
    For n ≤ max_n the rep matches the conventional non-parametric bootstrap
    sample size n exactly; above that, a one-time random pre-sample (drawn
    from the same seeded rng) trims each species to `max_n` points before
    the resampling loop. Fixed seed = deterministic results.
    """
    times_a = np.asarray(times_a, dtype=np.float64)
    times_b = np.asarray(times_b, dtype=np.float64)
    n_a = len(times_a)
    n_b = len(times_b)
    if n_a == 0 or n_b == 0:
        return 0.0, 0.0, 0.0

    _, density_a = fit_circular_kde(times_a, samples=samples, kappa=kappa)
    _, density_b = fit_circular_kde(times_b, samples=samples, kappa=kappa)
    delta_point = overlap_coefficient(density_a, density_b, samples=samples)

    rng = np.random.default_rng(seed)
    pool_a = times_a if n_a <= max_n else rng.choice(times_a, size=max_n, replace=False)
    pool_b = times_b if n_b <= max_n else rng.choice(times_b, size=max_n, replace=False)
    rep_n_a = len(pool_a)
    rep_n_b = len(pool_b)

    deltas = np.empty(reps, dtype=np.float64)
    for i in range(reps):
        sample_a = rng.choice(pool_a, size=rep_n_a, replace=True)
        sample_b = rng.choice(pool_b, size=rep_n_b, replace=True)
        _, da = fit_circular_kde(sample_a, samples=samples, kappa=kappa)
        _, db = fit_circular_kde(sample_b, samples=samples, kappa=kappa)
        deltas[i] = overlap_coefficient(da, db, samples=samples)

    ci_low, ci_high = np.percentile(deltas, [2.5, 97.5])
    return delta_point, float(ci_low), float(ci_high)


def estimator_label(min_n: int) -> DeltaEstimator:
    """Conventional Ridout & Linkie 2009 label. Δ4 ≥ 50, Δ1 below."""
    return "delta1" if min_n < 50 else "delta4"


def sample_size_warning(n: int) -> Optional[SampleSizeWarning]:
    """Map n to a UI warning bucket."""
    if n < 30:
        return "low_n_30"
    if n < 50:
        return "low_n_50"
    if n < 75:
        return "low_n_75"
    return None


def classify_diel(
    grid_hours: np.ndarray,
    density: np.ndarray,
    sun_bands: Optional[SunBands],
    *,
    threshold: float = DIEL_THRESHOLD,
) -> tuple[DielClass, dict[str, float]]:
    """
    Classify activity into diurnal / nocturnal / crepuscular / cathemeral.

    Bennie et al. 2014 rule: dominant phase if ≥ threshold of activity
    density falls in that phase; otherwise cathemeral. Without sun bands,
    falls back to a fixed 06:00 / 18:00 day window with no twilight phase.
    """
    if len(grid_hours) < 2:
        return "cathemeral", {"day": 0.0, "night": 0.0, "twilight": 0.0}

    dx = float(grid_hours[1] - grid_hours[0])

    if sun_bands is None:
        day_mask = (grid_hours >= 6.0) & (grid_hours < 18.0)
        day = float(density[day_mask].sum() * dx)
        night = max(0.0, 1.0 - day)
        density_by_phase = {"day": day, "night": night, "twilight": 0.0}
    else:
        def _in_window(hours: np.ndarray, start: float, end: float) -> np.ndarray:
            if start <= end:
                return (hours >= start) & (hours < end)
            return (hours >= start) | (hours < end)

        day_mask = _in_window(grid_hours, sun_bands.sunrise, sun_bands.sunset)
        twilight_mask = (
            _in_window(grid_hours, sun_bands.dawn, sun_bands.sunrise)
            | _in_window(grid_hours, sun_bands.sunset, sun_bands.dusk)
        )
        day = float(density[day_mask].sum() * dx)
        twilight = float(density[twilight_mask].sum() * dx)
        night = max(0.0, 1.0 - day - twilight)
        density_by_phase = {"day": day, "night": night, "twilight": twilight}

    max_phase = max(density_by_phase, key=density_by_phase.__getitem__)
    if density_by_phase[max_phase] >= threshold:
        if max_phase == "day":
            return "diurnal", density_by_phase
        if max_phase == "night":
            return "nocturnal", density_by_phase
        return "crepuscular", density_by_phase
    return "cathemeral", density_by_phase
