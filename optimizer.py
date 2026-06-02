"""
PV Smart Start – Optimizer.

Pure Python, no Home Assistant dependency.
Can be unit-tested stand-alone.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

_LOGGER = logging.getLogger(__name__)


@dataclass
class Program:
    """A single appliance program to schedule."""

    device_type: str
    name: str
    duration: int          # minutes
    energy: float          # kWh
    earliest_start: str    # "HH:MM"
    latest_end: str        # "HH:MM"
    priority: int = 3      # 1 = highest, 5 = lowest


@dataclass
class TimeSlot:
    """A candidate start slot with its evaluation score."""

    start: datetime
    end: datetime
    score: float = 0.0
    pv_coverage: float = 0.0   # 0.0 – 1.0
    available_pv_kwh: float = 0.0
    recommendation: str = ""


@dataclass
class ForecastPoint:
    """One data point from the PV forecast."""

    dt: datetime
    power_w: float   # Watts expected at this moment


def _parse_hhmm(time_str: str, reference_date: datetime.date) -> datetime:
    """Parse 'HH:MM' into a datetime on reference_date."""
    hh, mm = time_str.split(":")
    return datetime(
        reference_date.year,
        reference_date.month,
        reference_date.day,
        int(hh),
        int(mm),
    )


def _integrate_power(
    forecast: list[ForecastPoint],
    window_start: datetime,
    window_end: datetime,
) -> float:
    """
    Integrate forecast power over [window_start, window_end] → kWh.

    Uses trapezoidal rule between forecast points that fall inside the window.
    Points outside the window are clamped to the boundary.
    """
    if not forecast:
        return 0.0

    # Filter relevant points + add boundary interpolations
    points: list[tuple[datetime, float]] = []

    sorted_fc = sorted(forecast, key=lambda p: p.dt)

    def _interpolate(t: datetime) -> float:
        """Linear interpolation of power at time t."""
        # Before first point
        if t <= sorted_fc[0].dt:
            return sorted_fc[0].power_w
        # After last point
        if t >= sorted_fc[-1].dt:
            return sorted_fc[-1].power_w
        for i in range(len(sorted_fc) - 1):
            p0, p1 = sorted_fc[i], sorted_fc[i + 1]
            if p0.dt <= t <= p1.dt:
                ratio = (t - p0.dt).total_seconds() / (p1.dt - p0.dt).total_seconds()
                return p0.power_w + ratio * (p1.power_w - p0.power_w)
        return 0.0

    points.append((window_start, _interpolate(window_start)))
    for p in sorted_fc:
        if window_start < p.dt < window_end:
            points.append((p.dt, max(0.0, p.power_w)))
    points.append((window_end, _interpolate(window_end)))

    # Trapezoidal integration
    kwh = 0.0
    for i in range(len(points) - 1):
        t0, w0 = points[i]
        t1, w1 = points[i + 1]
        hours = (t1 - t0).total_seconds() / 3600.0
        kwh += (w0 + w1) / 2.0 * hours / 1000.0  # W → kW

    return max(0.0, kwh)


def score_slot(
    slot_start: datetime,
    program: Program,
    forecast: list[ForecastPoint],
) -> TimeSlot:
    """
    Score a candidate start time for a program.

    Score components (all 0–1, higher = better):
    - pv_coverage  : fraction of program energy covered by PV (capped at 1.0)
    - time_bonus   : slight preference for midday slots (peak PV hours)
    - priority_factor: higher-priority programs score higher
    """
    slot_end = slot_start + timedelta(minutes=program.duration)
    available_kwh = _integrate_power(forecast, slot_start, slot_end)

    pv_coverage = min(1.0, available_kwh / program.energy) if program.energy > 0 else 1.0

    # Time-of-day bonus: prefer 10:00–14:00
    hour = slot_start.hour + slot_start.minute / 60.0
    if 10.0 <= hour <= 14.0:
        time_bonus = 1.0
    elif 8.0 <= hour < 10.0 or 14.0 < hour <= 16.0:
        time_bonus = 0.7
    else:
        time_bonus = 0.3

    priority_factor = (6 - program.priority) / 5.0  # priority 1 → 1.0, 5 → 0.2

    score = (
        0.65 * pv_coverage
        + 0.20 * time_bonus
        + 0.15 * priority_factor
    )

    # Human-readable recommendation
    pct = round(pv_coverage * 100)
    if pv_coverage >= 0.9:
        rec = f"Ausgezeichnet – {pct}% PV-Deckung"
    elif pv_coverage >= 0.6:
        rec = f"Gut – {pct}% PV-Deckung"
    elif pv_coverage >= 0.3:
        rec = f"Mäßig – {pct}% PV-Deckung"
    else:
        rec = f"Ungünstig – nur {pct}% PV-Deckung"

    return TimeSlot(
        start=slot_start,
        end=slot_end,
        score=round(score, 4),
        pv_coverage=round(pv_coverage, 4),
        available_pv_kwh=round(available_kwh, 3),
        recommendation=rec,
    )


def find_best_slots(
    program: Program,
    forecast: list[ForecastPoint],
    planning_days: int = 3,
    time_step_minutes: int = 15,
    now: datetime | None = None,
    top_n: int = 5,
) -> list[TimeSlot]:
    """
    Find the best start slots for *program* over the next *planning_days* days.

    Returns up to *top_n* slots sorted by score descending.
    Slots that violate earliest_start / latest_end constraints are skipped.
    """
    if now is None:
        now = datetime.now()

    candidates: list[TimeSlot] = []
    step = timedelta(minutes=time_step_minutes)

    for day_offset in range(planning_days):
        day = (now + timedelta(days=day_offset)).date()

        try:
            earliest = _parse_hhmm(program.earliest_start, day)
            latest_end = _parse_hhmm(program.latest_end, day)
        except (ValueError, AttributeError):
            _LOGGER.warning(
                "Invalid time config for program '%s', skipping day %s",
                program.name,
                day,
            )
            continue

        # Latest possible start so the program finishes before latest_end
        latest_start = latest_end - timedelta(minutes=program.duration)
        if latest_start < earliest:
            # Program doesn't fit in the allowed window for this day
            continue

        # On today: don't suggest slots in the past
        cursor = max(earliest, now) if day_offset == 0 else earliest
        # Round up cursor to next time_step boundary
        remainder = cursor.minute % time_step_minutes
        if remainder:
            cursor += timedelta(minutes=time_step_minutes - remainder)
            cursor = cursor.replace(second=0, microsecond=0)

        while cursor <= latest_start:
            slot = score_slot(cursor, program, forecast)
            candidates.append(slot)
            cursor += step

    if not candidates:
        return []

    candidates.sort(key=lambda s: s.score, reverse=True)
    return candidates[:top_n]


def optimize_all_programs(
    devices: list[dict[str, Any]],
    forecast: list[ForecastPoint],
    planning_days: int = 3,
    time_step_minutes: int = 15,
    now: datetime | None = None,
) -> list[dict[str, Any]]:
    """
    Run find_best_slots for every program of every device.

    Returns a flat list of result dicts, one per (device, program),
    each containing the best slot and top-5 alternatives.
    """
    results = []

    for device_cfg in devices:
        device_type = device_cfg.get("device_type", "custom")
        programs_cfg = device_cfg.get("programs", [])

        for prog_cfg in programs_cfg:
            try:
                program = Program(
                    device_type=device_type,
                    name=prog_cfg.get("name", "Unbekannt"),
                    duration=int(prog_cfg.get("duration", 60)),
                    energy=float(prog_cfg.get("energy", 1.0)),
                    earliest_start=prog_cfg.get("earliest_start", "06:00"),
                    latest_end=prog_cfg.get("latest_end", "22:00"),
                    priority=int(prog_cfg.get("priority", 3)),
                )
            except (TypeError, ValueError) as exc:
                _LOGGER.warning("Skipping invalid program config: %s – %s", prog_cfg, exc)
                continue

            slots = find_best_slots(
                program=program,
                forecast=forecast,
                planning_days=planning_days,
                time_step_minutes=time_step_minutes,
                now=now,
            )

            best = slots[0] if slots else None

            results.append(
                {
                    "device_type": device_type,
                    "program_name": program.name,
                    "best_start": best.start.isoformat() if best else None,
                    "best_end": best.end.isoformat() if best else None,
                    "score": best.score if best else 0.0,
                    "pv_coverage": best.pv_coverage if best else 0.0,
                    "available_pv_kwh": best.available_pv_kwh if best else 0.0,
                    "recommendation": best.recommendation if best else "Keine Daten",
                    "alternatives": [
                        {
                            "start": s.start.isoformat(),
                            "end": s.end.isoformat(),
                            "score": s.score,
                            "pv_coverage": s.pv_coverage,
                            "recommendation": s.recommendation,
                        }
                        for s in slots[1:]
                    ],
                }
            )

    return results
