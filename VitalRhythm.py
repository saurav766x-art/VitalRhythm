#!/usr/bin/env python3
"""
VitalRhythm — Screen Time & Sleep Pattern Tracker (Python Desktop App)

A self-contained Python 3 desktop application using the standard library
(tkinter, json, datetime, math) with an eye-friendly, mind-soothing green
gradient dark bento UI, scrollable layout, customizable Hours:Minutes:Seconds
wheel pickers, and an interactive 24-hour circular sleep dial. Tracks:
  1. Continuous screen time with customizable eye-break reminders & 20s guided rest
  2. Elongated screen usage posture correction reminders with guided 30s posture reset
  3. Interactive 24-hour circular sleep dial & nightly sleep pattern logs
  4. Daily screen time sessions by category & time of day
  5. Personalized sleep pattern & wind-down recommendations using 90-minute sleep cycles

Run:
    python3 "VitalRhythm.py"
"""

from __future__ import annotations

import json
import math
import time
from datetime import date, datetime, timedelta
from pathlib import Path

try:
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk
except ImportError:
    tk = None
    filedialog = messagebox = ttk = None


DATA_FILE = Path.home() / ".vitalrhythm_data.json"

POSTURE_CHECKLIST = [
    "1. Sit tall — align ears over shoulders and gently tuck your chin.",
    "2. Drop and roll your shoulders back away from your ears.",
    "3. Keep your lower back supported, wrists neutral, and feet flat.",
    "4. Stand up or stretch your neck, chest, and upper back briefly.",
]


# =============================================================================
# Core Time, Color Gradient, Wheel Picker, Sleep Dial & Analytics Helpers
# =============================================================================

def interpolate_hex(color_a: str, color_b: str, t: float) -> str:
    """Linearly interpolate between two #RRGGBB hex colors for smooth gradients."""
    t_clamped = max(0.0, min(1.0, float(t)))
    a = color_a.lstrip("#")
    b = color_b.lstrip("#")
    r1, g1, b1 = int(a[0:2], 16), int(a[2:4], 16), int(a[4:6], 16)
    r2, g2, b2 = int(b[0:2], 16), int(b[2:4], 16), int(b[4:6], 16)
    r = int(round(r1 + (r2 - r1) * t_clamped))
    g = int(round(g1 + (g2 - g1) * t_clamped))
    bl = int(round(b1 + (b2 - b1) * t_clamped))
    return f"#{r:02x}{g:02x}{bl:02x}"


def get_offset_date_str(days_ago: int = 0) -> str:
    return (date.today() - timedelta(days=days_ago)).isoformat()


def short_date_label(date_str: str) -> str:
    try:
        d = datetime.strptime(date_str, "%Y-%m-%d")
        return d.strftime("%a, %b %d")
    except ValueError:
        return date_str


def time_str_to_minutes(t: str) -> int:
    try:
        parts = t.strip().split(":")
        h, m = int(parts[0]), int(parts[1])
        return (h * 60 + m) % 1440
    except (ValueError, IndexError, AttributeError):
        return 0


def minutes_to_hhmm(total_mins: float) -> str:
    norm = int(round(total_mins)) % 1440
    return f"{norm // 60:02d}:{norm % 60:02d}"


def minutes_to_12h(total_mins: float) -> str:
    norm = int(round(total_mins)) % 1440
    h = norm // 60
    m = norm % 60
    ampm = "PM" if h >= 12 else "AM"
    h12 = h % 12 or 12
    return f"{h12:02d}:{m:02d} {ampm}"


def minutes_to_12h_parts(total_mins: float) -> tuple[str, str]:
    """Return ('12:00', 'am') style tuple for the circular sleep dial readout."""
    norm = int(round(total_mins)) % 1440
    h = norm // 60
    m = norm % 60
    ampm = "pm" if h >= 12 else "am"
    h12 = h % 12 or 12
    return f"{h12}:{m:02d}", ampm


def minutes_to_dial_angle(total_mins: float) -> float:
    """Map 24-hour minutes (0..1440) to clockwise angle in degrees where 0 = top (00:00)."""
    return ((total_mins % 1440) / 1440.0) * 360.0


def dial_xy_to_minutes(dx: float, dy: float, snap_minutes: int = 5) -> int:
    """Convert vector (dx, dy) from dial center into snapped 24-hour minutes."""
    deg = math.degrees(math.atan2(dx, -dy)) % 360.0
    raw_mins = (deg / 360.0) * 1440.0
    return int(round(raw_mins / snap_minutes) * snap_minutes) % 1440


def hms_to_seconds(hours: int, minutes: int, seconds: int) -> int:
    return max(0, int(hours)) * 3600 + max(0, int(minutes)) * 60 + max(0, int(seconds))


def seconds_to_hms(total_sec: int) -> tuple[int, int, int]:
    s = max(0, int(total_sec))
    return (s // 3600) % 100, (s % 3600) // 60, s % 60


def wrap_wheel_value(value: int, delta: int, modulus: int) -> int:
    return (int(value) + int(delta)) % int(modulus)


def calc_sleep_duration_hours(bedtime: str, waketime: str) -> float:
    b = time_str_to_minutes(bedtime)
    w = time_str_to_minutes(waketime)
    diff = w - b
    if diff <= 0:
        diff += 1440
    return round(diff / 60.0, 2)


def format_sleep_duration_prose(hours_float: float) -> str:
    total_mins = int(round(max(0.0, hours_float) * 60))
    hrs = total_mins // 60
    mins = total_mins % 60
    h_word = "hour" if hrs == 1 else "hours"
    if mins == 0:
        return f"Sleep time: {hrs} {h_word}"
    m_word = "min" if mins == 1 else "mins"
    return f"Sleep time: {hrs} {h_word} {mins} {m_word}"


def format_hours_mins(hours_float: float) -> str:
    if not math.isfinite(hours_float) or hours_float <= 0:
        return "0h 00m"
    total_mins = int(round(hours_float * 60))
    return f"{total_mins // 60}h {total_mins % 60:02d}m"


def format_duration_sec(total_sec: int) -> str:
    s = max(0, int(total_sec))
    hrs = s // 3600
    mins = (s % 3600) // 60
    secs = s % 60
    return f"{hrs:02d}:{mins:02d}:{secs:02d}"


def check_reminder_due(
    elapsed_seconds: int,
    threshold_seconds: int,
    snooze_until_seconds: int,
    alert_shown_for_cycle: bool,
    enabled: bool = True,
) -> bool:
    if not enabled:
        return False
    thresh = max(1, int(threshold_seconds))
    return (
        elapsed_seconds >= thresh
        and elapsed_seconds >= snooze_until_seconds
        and not alert_shown_for_cycle
    )


SAMPLE_SLEEP_IDS = {f"sl-{i}" for i in range(1, 8)}
SAMPLE_SCREEN_IDS = {f"sc-{i}" for i in range(1, 16)}


def create_default_state() -> dict:
    today = get_offset_date_str(0)
    return {
        "sound_enabled": True,
        "sample_data": {
            "sleep": True,
            "screen": True,
            "eye_timer": True,
            "posture_timer": True,
        },
        "timer": {
            "running": True,
            "continuous_seconds": 612,  # 10m 12s initial live demo state
            "threshold_minutes": 20,
            "threshold_seconds": 20 * 60,
            "snooze_until_seconds": 0,
            "breaks_today": 2,
            "longest_streak_minutes": 46,
            "alert_shown_for_cycle": False,
            # Posture reminder state (tracks elongated screen time across short eye breaks)
            "posture_enabled": True,
            "posture_seconds": 1512,  # 25m 12s accumulated posture stretch
            "posture_threshold_minutes": 45,
            "posture_threshold_seconds": 45 * 60,
            "posture_snooze_until_seconds": 0,
            "posture_checks_today": 1,
            "posture_alert_shown_for_cycle": False,
        },
        "preferences": {
            "wake_time": "06:45",
            "target_sleep_hours": 7.5,
            "wind_down_minutes": 45,
        },
        "sleep_logs": [
            {"id": "sl-1", "date": get_offset_date_str(6), "bedtime": "23:30", "waketime": "06:45", "quality": 4, "pre_bed_screen": 35, "is_sample": True},
            {"id": "sl-2", "date": get_offset_date_str(5), "bedtime": "00:15", "waketime": "06:50", "quality": 3, "pre_bed_screen": 65, "is_sample": True},
            {"id": "sl-3", "date": get_offset_date_str(4), "bedtime": "23:00", "waketime": "06:40", "quality": 5, "pre_bed_screen": 15, "is_sample": True},
            {"id": "sl-4", "date": get_offset_date_str(3), "bedtime": "00:30", "waketime": "07:00", "quality": 2, "pre_bed_screen": 80, "is_sample": True},
            {"id": "sl-5", "date": get_offset_date_str(2), "bedtime": "23:10", "waketime": "06:45", "quality": 4, "pre_bed_screen": 25, "is_sample": True},
            {"id": "sl-6", "date": get_offset_date_str(1), "bedtime": "23:50", "waketime": "06:55", "quality": 3, "pre_bed_screen": 50, "is_sample": True},
            {"id": "sl-7", "date": today, "bedtime": "23:20", "waketime": "06:45", "quality": 4, "pre_bed_screen": 30, "is_sample": True},
        ],
        "screen_logs": [
            {"id": "sc-1", "date": get_offset_date_str(6), "category": "Work & Study", "minutes": 240, "period": "Afternoon", "is_sample": True},
            {"id": "sc-2", "date": get_offset_date_str(6), "category": "Social Media", "minutes": 85, "period": "Evening", "is_sample": True},
            {"id": "sc-3", "date": get_offset_date_str(5), "category": "Work & Study", "minutes": 260, "period": "Afternoon", "is_sample": True},
            {"id": "sc-4", "date": get_offset_date_str(5), "category": "Entertainment", "minutes": 140, "period": "Late Night", "is_sample": True},
            {"id": "sc-5", "date": get_offset_date_str(4), "category": "Work & Study", "minutes": 220, "period": "Morning", "is_sample": True},
            {"id": "sc-6", "date": get_offset_date_str(4), "category": "Reading & News", "minutes": 55, "period": "Evening", "is_sample": True},
            {"id": "sc-7", "date": get_offset_date_str(3), "category": "Work & Study", "minutes": 275, "period": "Afternoon", "is_sample": True},
            {"id": "sc-8", "date": get_offset_date_str(3), "category": "Social Media", "minutes": 135, "period": "Late Night", "is_sample": True},
            {"id": "sc-9", "date": get_offset_date_str(2), "category": "Work & Study", "minutes": 210, "period": "Afternoon", "is_sample": True},
            {"id": "sc-10", "date": get_offset_date_str(2), "category": "Entertainment", "minutes": 90, "period": "Evening", "is_sample": True},
            {"id": "sc-11", "date": get_offset_date_str(1), "category": "Work & Study", "minutes": 250, "period": "Afternoon", "is_sample": True},
            {"id": "sc-12", "date": get_offset_date_str(1), "category": "Gaming", "minutes": 110, "period": "Late Night", "is_sample": True},
            {"id": "sc-13", "date": today, "category": "Work & Study", "minutes": 195, "period": "Morning", "is_sample": True},
            {"id": "sc-14", "date": today, "category": "Social Media", "minutes": 65, "period": "Afternoon", "is_sample": True},
            {"id": "sc-15", "date": today, "category": "Entertainment", "minutes": 45, "period": "Evening", "is_sample": True},
        ],
    }


def _is_sample_entry(entry: dict, sample_ids: set[str]) -> bool:
    if "is_sample" in entry:
        return bool(entry["is_sample"])
    return entry.get("id") in sample_ids


def clear_widget_sample_data(state: dict, widget: str) -> bool:
    """Clear sample data ONLY for the specific widget the user starts feeding data into."""
    flags = state.setdefault("sample_data", {
        "sleep": False,
        "screen": False,
        "eye_timer": False,
        "posture_timer": False,
    })

    if widget == "sleep":
        if flags.get("sleep"):
            state["sleep_logs"] = []
            flags["sleep"] = False
            return True
        has_stray = any(_is_sample_entry(s, SAMPLE_SLEEP_IDS) for s in state.get("sleep_logs", []))
        if has_stray:
            state["sleep_logs"] = [
                s for s in state.get("sleep_logs", [])
                if not _is_sample_entry(s, SAMPLE_SLEEP_IDS)
            ]
            return True
        return False

    if widget == "screen":
        if flags.get("screen"):
            state["screen_logs"] = []
            flags["screen"] = False
            return True
        has_stray = any(_is_sample_entry(sc, SAMPLE_SCREEN_IDS) for sc in state.get("screen_logs", []))
        if has_stray:
            state["screen_logs"] = [
                sc for sc in state.get("screen_logs", [])
                if not _is_sample_entry(sc, SAMPLE_SCREEN_IDS)
            ]
            return True
        return False

    if widget == "eye_timer":
        if flags.get("eye_timer"):
            t = state["timer"]
            t["continuous_seconds"] = 0
            t["breaks_today"] = 0
            t["longest_streak_minutes"] = 0
            t["snooze_until_seconds"] = 0
            t["alert_shown_for_cycle"] = False
            flags["eye_timer"] = False
            return True
        return False

    if widget == "posture_timer":
        if flags.get("posture_timer"):
            t = state["timer"]
            t["posture_seconds"] = 0
            t["posture_checks_today"] = 0
            t["posture_snooze_until_seconds"] = 0
            t["posture_alert_shown_for_cycle"] = False
            flags["posture_timer"] = False
            return True
        return False

    return False


def ensure_state_defaults(data: dict) -> dict:
    """Backfill any newly introduced keys into older saved state files."""
    defaults = create_default_state()
    data.setdefault("sound_enabled", defaults["sound_enabled"])

    timer = data.setdefault("timer", {})
    for key, default_val in defaults["timer"].items():
        if key not in timer:
            if key == "posture_seconds":
                timer[key] = int(timer.get("continuous_seconds", 0))
            elif key == "posture_checks_today":
                timer[key] = 0
            elif key == "threshold_seconds":
                timer[key] = max(1, int(timer.get("threshold_minutes", 20)) * 60)
            elif key == "posture_threshold_seconds":
                timer[key] = max(1, int(timer.get("posture_threshold_minutes", 45)) * 60)
            else:
                timer[key] = default_val

    prefs = data.setdefault("preferences", {})
    for key, default_val in defaults["preferences"].items():
        prefs.setdefault(key, default_val)

    data.setdefault("sleep_logs", [])
    data.setdefault("screen_logs", [])

    # Tag legacy sample items and backfill per-widget sample flags cleanly
    for s in data["sleep_logs"]:
        if "is_sample" not in s:
            s["is_sample"] = s.get("id") in SAMPLE_SLEEP_IDS
    for sc in data["screen_logs"]:
        if "is_sample" not in sc:
            sc["is_sample"] = sc.get("id") in SAMPLE_SCREEN_IDS

    flags = data.setdefault("sample_data", {})
    flags.setdefault("sleep", any(s.get("is_sample") for s in data["sleep_logs"]))
    flags.setdefault("screen", any(sc.get("is_sample") for sc in data["screen_logs"]))
    flags.setdefault("eye_timer", timer.get("breaks_today") == 2 and timer.get("longest_streak_minutes") == 46)
    flags.setdefault("posture_timer", timer.get("posture_checks_today") == 1 and timer.get("posture_seconds", 0) >= 1512)
    return data


def compute_metrics(state: dict) -> dict:
    sleep_logs = sorted(state.get("sleep_logs", []), key=lambda s: s["date"])
    recent_sleep = sleep_logs[-7:]

    avg_sleep_hours = (
        sum(calc_sleep_duration_hours(s["bedtime"], s["waketime"]) for s in recent_sleep) / len(recent_sleep)
        if recent_sleep
        else 0.0
    )
    avg_pre_bed = (
        round(sum(int(s.get("pre_bed_screen", 0)) for s in recent_sleep) / len(recent_sleep))
        if recent_sleep
        else 0
    )

    drift_mins = 0
    consistency_score = 100
    if len(recent_sleep) >= 2:
        shifted = []
        for s in recent_sleep:
            m = time_str_to_minutes(s["bedtime"])
            if m < 720:
                m += 1440
            shifted.append(m)
        mean = sum(shifted) / len(shifted)
        variance = sum((x - mean) ** 2 for x in shifted) / len(shifted)
        drift_mins = round(math.sqrt(variance))
        consistency_score = max(25, min(100, round(100 - drift_mins * 0.75)))

    all_dates = sorted({s["date"] for s in state.get("sleep_logs", [])} | {sc["date"] for sc in state.get("screen_logs", [])})
    dates = all_dates[-7:] if all_dates else [get_offset_date_str(6 - i) for i in range(7)]
    screen_by_date: dict[str, int] = {}
    for sc in state.get("screen_logs", []):
        screen_by_date[sc["date"]] = screen_by_date.get(sc["date"], 0) + int(sc.get("minutes", 0))

    recent_screen_hours = [round(screen_by_date.get(d, 0) / 60.0, 2) for d in dates]
    active_screen_days = [h for h in recent_screen_hours if h > 0]
    avg_screen_hours = sum(active_screen_days) / len(active_screen_days) if active_screen_days else 0.0

    today_str = get_offset_date_str(0)
    today_logged_mins = screen_by_date.get(today_str, 0)
    late_night_count = sum(1 for sc in state.get("screen_logs", []) if sc.get("period") == "Late Night")

    prefs = state["preferences"]
    wake_mins = time_str_to_minutes(prefs["wake_time"])
    target_sleep_hours = float(prefs["target_sleep_hours"])
    target_sleep_mins = round(target_sleep_hours * 60)
    rec_bed_mins = wake_mins - target_sleep_mins - 15
    extra_buffer = 15 if avg_pre_bed > 45 else 0
    wind_down_total = int(prefs["wind_down_minutes"]) + extra_buffer
    screens_off_mins = rec_bed_mins - wind_down_total

    duration_ratio = min(1.0, avg_sleep_hours / target_sleep_hours) if target_sleep_hours > 0 else 1.0
    pre_bed_penalty = min(25.0, max(0.0, (avg_pre_bed - 15) * 0.4))
    health_score = (
        max(20, min(100, round(duration_ratio * 50 + consistency_score * 0.5 - pre_bed_penalty)))
        if recent_sleep
        else 80
    )

    insights = []
    if avg_pre_bed >= 40:
        insights.append((
            "MOSS",
            f"High pre-bed screen time ({avg_pre_bed}m avg)",
            f"Cutting screens {wind_down_total} min before bed ({minutes_to_12h(screens_off_mins)}) helps melatonin rise naturally.",
        ))
    else:
        insights.append((
            "MINT",
            f"Healthy pre-bed screen buffer ({avg_pre_bed}m avg)",
            f"Evening screen exposure is well controlled. Keep dim lighting before {minutes_to_12h(rec_bed_mins)}.",
        ))

    if drift_mins > 35:
        insights.append((
            "SAGE",
            f"Bedtime varies by ±{drift_mins} minutes",
            f"Anchoring bedtime within 30 min of {minutes_to_12h(rec_bed_mins)} stabilizes your circadian rhythm.",
        ))
    elif len(recent_sleep) >= 2:
        insights.append((
            "MINT",
            f"Strong bedtime consistency (±{drift_mins}m)",
            "Your steady sleep onset timing supports deep-sleep efficiency and morning alertness.",
        ))

    if avg_sleep_hours > 0 and avg_sleep_hours < target_sleep_hours - 0.4:
        deficit_mins = round((target_sleep_hours - avg_sleep_hours) * 60)
        insights.append((
            "CORAL",
            f"Averaging {deficit_mins}m below sleep goal",
            "Shift your wind-down 20–30 minutes earlier tonight to recover sleep debt cleanly.",
        ))

    if late_night_count >= 2:
        insights.append((
            "MOSS",
            f"{late_night_count} late-night screen sessions logged",
            "Late-night scrolling and entertainment correlate with lower next-day sleep quality.",
        ))

    return {
        "recent_sleep": recent_sleep,
        "dates": dates,
        "screen_by_date": screen_by_date,
        "avg_sleep_hours": avg_sleep_hours,
        "avg_pre_bed": avg_pre_bed,
        "drift_mins": drift_mins,
        "consistency_score": consistency_score,
        "avg_screen_hours": avg_screen_hours,
        "today_logged_mins": today_logged_mins,
        "wake_mins": wake_mins,
        "rec_bed_mins": rec_bed_mins,
        "screens_off_mins": screens_off_mins,
        "wind_down_total": wind_down_total,
        "health_score": health_score,
        "insights": insights,
    }


def load_state(path: Path = DATA_FILE) -> dict:
    if path.exists():
        try:
            with path.open("r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict) and "sleep_logs" in data and "screen_logs" in data:
                return ensure_state_defaults(data)
        except (OSError, json.JSONDecodeError):
            pass
    return create_default_state()


def save_state(state: dict, path: Path = DATA_FILE) -> None:
    try:
        with path.open("w", encoding="utf-8") as f:
            json.dump(state, f, indent=2)
    except OSError:
        pass


# =============================================================================
# Mind-Soothing Botanical Green Gradient Palette & Rounded Canvas Helpers
# =============================================================================

PALETTE = {
    "bg": "#070c0a",
    "surface": "#111a16",
    "surface_alt": "#1a2822",
    "surface_hi": "#263a31",
    "border": "#283d33",
    "text": "#eef7f2",
    "muted": "#8faea0",
    # Soothing green gradient stops (top -> bottom) for bento tiles
    "hero_top": "#1c5440",
    "hero_bot": "#2d755a",
    "sleep_top": "#14382f",
    "sleep_bot": "#225748",
    "posture_top": "#23523c",
    "posture_bot": "#387558",
    "insight_top": "#194538",
    "insight_bot": "#2b6351",
    # Signature calming jade-sage accents (Sleep Dial, Wheel Picker, Progress Bars)
    "sage": "#5cb88a",
    "sage_deep": "#3d8c65",
    "mint_soft": "#96dbba",
    "mist": "#daf5e7",
    "moss": "#82bd87",
    "soft_coral": "#d97c6c",  # Gentle muted coral for overdue warnings
    "track": "#24362e",
    "dim_num": "#42574d",
}

_CanvasBase = tk.Canvas if tk is not None else object


def draw_rounded_rect(
    canvas: tk.Canvas,
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    radius: float = 22,
    **kwargs,
) -> int:
    r = max(0.0, min(radius, (x2 - x1) / 2.0, (y2 - y1) / 2.0))
    pts = [
        x1 + r, y1,
        x2 - r, y1,
        x2, y1,
        x2, y1 + r,
        x2, y2 - r,
        x2, y2,
        x2 - r, y2,
        x1 + r, y2,
        x1, y2,
        x1, y2 - r,
        x1, y1 + r,
        x1, y1,
    ]
    return canvas.create_polygon(pts, smooth=True, splinesteps=24, **kwargs)


def draw_rounded_gradient_rect(
    canvas: tk.Canvas,
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    color_top: str,
    color_bot: str,
    radius: float = 24,
    tags: str = "card_bg",
) -> None:
    """Draw a smooth vertical gradient clipped cleanly to a rounded rectangle."""
    h = max(1, int(round(y2 - y1)))
    r = max(0.0, min(radius, (x2 - x1) / 2.0, h / 2.0))
    step = 2
    for dy in range(0, h, step):
        y = y1 + dy
        t = dy / float(max(1, h - 1))
        col = interpolate_hex(color_top, color_bot, t)
        if dy < r:
            delta = r - math.sqrt(max(0.0, r * r - (r - dy) ** 2))
        elif dy > h - r:
            rem = dy - (h - r)
            delta = r - math.sqrt(max(0.0, r * r - rem * rem))
        else:
            delta = 0.0
        canvas.create_rectangle(
            x1 + delta, y, x2 - delta, min(y2, y + step),
            fill=col, outline="", tags=tags
        )


class RoundedCard(_CanvasBase):
    """Canvas-backed rounded container with soothing green gradient support."""

    def __init__(
        self,
        parent: tk.Widget,
        bg_color: str,
        grad_colors: tuple[str, str] | None = None,
        outer_bg: str = PALETTE["bg"],
        radius: int = 24,
        pad_x: int = 18,
        pad_y: int = 16,
        accent_art: str | None = None,
        on_click=None,
        **kwargs,
    ) -> None:
        super().__init__(parent, bg=outer_bg, highlightthickness=0, bd=0, **kwargs)
        self.bg_color = bg_color
        self.grad_colors = grad_colors
        self.outer_bg = outer_bg
        self.radius = radius
        self.pad_x = pad_x
        self.pad_y = pad_y
        self.accent_art = accent_art
        self.on_click = on_click

        # Inner container uses midpoint tone when gradient is active so text sits cleanly
        self.inner_bg = (
            interpolate_hex(grad_colors[0], grad_colors[1], 0.45)
            if grad_colors
            else bg_color
        )
        self.inner = tk.Frame(self, bg=self.inner_bg)
        self._win_id = self.create_window(pad_x, pad_y, window=self.inner, anchor="nw")
        self.bind("<Configure>", self._on_resize)
        if on_click:
            self.configure(cursor="hand2")
            self.inner.configure(cursor="hand2")
            self.bind("<Button-1>", lambda _e: on_click())
            self.inner.bind("<Button-1>", lambda _e: on_click())

    def bind_click_children(self, widget: tk.Widget | None = None) -> None:
        if not self.on_click:
            return
        root_w = widget or self.inner
        for child in root_w.winfo_children():
            if isinstance(child, (tk.Label, tk.Frame)):
                child.configure(cursor="hand2")
                child.bind("<Button-1>", lambda _e: self.on_click())
                self.bind_click_children(child)

    def _on_resize(self, event=None) -> None:
        w = max(20, self.winfo_width())
        h = max(20, self.winfo_height())
        self.delete("card_bg")
        if self.grad_colors:
            draw_rounded_gradient_rect(
                self, 1, 1, w - 1, h - 1,
                self.grad_colors[0], self.grad_colors[1],
                radius=self.radius, tags="card_bg"
            )
        else:
            draw_rounded_rect(self, 1, 1, w - 1, h - 1, radius=self.radius, fill=self.bg_color, outline="", tags="card_bg")
        self._draw_accent_art(w, h)
        self.tag_lower("card_bg")
        self.coords(self._win_id, self.pad_x, self.pad_y)
        self.itemconfigure(self._win_id, width=max(10, w - self.pad_x * 2), height=max(10, h - self.pad_y * 2))

    def _draw_accent_art(self, w: int, h: int) -> None:
        if not self.accent_art:
            return
        if self.accent_art == "energy":
            # Soft glowing jade-mint botanical orb in upper-right
            cx, cy = w - 66, 54
            self.create_oval(cx - 44, cy - 34, cx + 44, cy + 44, fill="#2e7d60", outline="", tags="card_bg")
            self.create_oval(cx - 32, cy - 22, cx + 32, cy + 36, fill="#4ca681", outline="", tags="card_bg")
            self.create_oval(cx - 21, cy - 6, cx + 21, cy + 30, fill="#7fd1ab", outline="", tags="card_bg")
            self.create_oval(cx - 11, cy + 5, cx + 11, cy + 23, fill="#daf5e7", outline="", tags="card_bg")
        elif self.accent_art == "sleep":
            # Tranquil forest dusk stars & soft mint crescent moon
            stars = [(w - 130, 26, 2), (w - 108, 52, 1.5), (w - 92, 22, 2), (w - 42, 92, 1.8), (w - 140, 78, 1.5), (w - 75, 85, 1.5)]
            for sx, sy, sr in stars:
                self.create_oval(sx - sr, sy - sr, sx + sr, sy + sr, fill="#a7e3c6", outline="", tags="card_bg")
            sx, sy = w - 28, 28
            self.create_line(sx - 8, sy, sx + 8, sy, fill="#daf5e7", width=1.6, tags="card_bg")
            self.create_line(sx, sy - 8, sx, sy + 8, fill="#daf5e7", width=1.6, tags="card_bg")
            mx, my = w - 54, 48
            self.create_oval(mx - 30, my - 30, mx + 30, my + 30, fill="#8cd4b2", outline="", tags="card_bg")
            self.create_oval(mx - 12, my - 34, mx + 38, my + 16, fill=self.inner_bg, outline="", tags="card_bg")
        elif self.accent_art == "posture":
            # Calming eucalyptus arc motif in upper-right
            cx, cy = w - 34, 42
            self.create_arc(cx - 46, cy - 46, cx + 46, cy + 46, start=165, extent=105, fill="#6cc497", outline="#daf5e7", width=2, tags="card_bg")
            self.create_arc(cx - 32, cy - 32, cx + 32, cy + 32, start=172, extent=90, fill="#499971", outline="", tags="card_bg")
        elif self.accent_art == "calm":
            # Concentric tranquil sage ripples in upper-right
            cx, cy = w - 58, 48
            self.create_oval(cx - 48, cy - 48, cx + 48, cy + 48, fill="#2e6b58", outline="", tags="card_bg")
            self.create_oval(cx - 32, cy - 32, cx + 32, cy + 32, fill="#478f76", outline="", tags="card_bg")
            self.create_oval(cx - 18, cy - 18, cx + 18, cy + 18, fill="#7bc9a5", outline="", tags="card_bg")


class PillButton(_CanvasBase):
    """Smooth pill-shaped clickable button."""

    def __init__(
        self,
        parent: tk.Widget,
        text: str,
        command,
        bg_color: str = PALETTE["surface_alt"],
        hover_color: str = PALETTE["surface_hi"],
        fg_color: str = PALETTE["text"],
        outer_bg: str = PALETTE["surface"],
        width: int = 120,
        height: int = 34,
        font=("Segoe UI", 9, "bold"),
    ) -> None:
        super().__init__(parent, width=width, height=height, bg=outer_bg, highlightthickness=0, bd=0, cursor="hand2")
        self.text = text
        self.command = command
        self.bg_color = bg_color
        self.hover_color = hover_color
        self.fg_color = fg_color
        self.font = font
        self._current_bg = bg_color
        self._draw()
        self.bind("<Enter>", lambda _e: self._set_fill(self.hover_color))
        self.bind("<Leave>", lambda _e: self._set_fill(self.bg_color))
        self.bind("<Button-1>", lambda _e: self.command() if self.command else None)
        self.bind("<Configure>", lambda _e: self._draw())

    def _set_fill(self, color: str) -> None:
        self._current_bg = color
        self._draw()

    def set_text(self, new_text: str) -> None:
        self.text = new_text
        self._draw()

    def set_colors(self, bg_color: str, hover_color: str | None = None, fg_color: str | None = None) -> None:
        self.bg_color = bg_color
        self._current_bg = bg_color
        if hover_color:
            self.hover_color = hover_color
        if fg_color:
            self.fg_color = fg_color
        self._draw()

    def _draw(self) -> None:
        self.delete("all")
        w = max(20, self.winfo_width() if self.winfo_width() > 1 else int(self["width"]))
        h = max(20, self.winfo_height() if self.winfo_height() > 1 else int(self["height"]))
        draw_rounded_rect(self, 1, 1, w - 1, h - 1, radius=h / 2.0, fill=self._current_bg, outline="")
        self.create_text(w / 2.0, h / 2.0, text=self.text, fill=self.fg_color, font=self.font)


# =============================================================================
# Customizable Hours : Minutes : Seconds Wheel Picker (Soothing Green)
# =============================================================================

class TimeWheelPicker(_CanvasBase):
    """Scrollable/draggable 3-column Hours:Minutes:Seconds drum picker with preset pills."""

    def __init__(
        self,
        parent: tk.Widget,
        total_seconds: int = 20 * 60,
        presets: list[int] | None = None,
        on_change=None,
        bg_color: str = PALETTE["surface"],
        width: int = 400,
        height: int = 280,
    ) -> None:
        super().__init__(parent, width=width, height=height, bg=bg_color, highlightthickness=0, bd=0, cursor="hand2")
        self.bg_color = bg_color
        self.on_change = on_change
        self.presets = presets or [600, 900, 1800]
        self.hours, self.minutes, self.seconds = seconds_to_hms(total_seconds)
        self._drag_col: int | None = None
        self._drag_last_y: float = 0.0
        self._preset_boxes: list[tuple[float, float, float, float, int]] = []

        self.bind("<Button-1>", self._on_press)
        self.bind("<B1-Motion>", self._on_drag)
        self.bind("<ButtonRelease-1>", self._on_release)
        self.bind("<MouseWheel>", self._on_mousewheel)
        self.bind("<Button-4>", lambda e: self._step_at_x(e.x, -1))
        self.bind("<Button-5>", lambda e: self._step_at_x(e.x, 1))
        self.bind("<Configure>", lambda _e: self.redraw())
        self.redraw()

    def set_total_seconds(self, total_sec: int, presets: list[int] | None = None) -> None:
        self.hours, self.minutes, self.seconds = seconds_to_hms(total_sec)
        if presets is not None:
            self.presets = presets
        self.redraw()

    def get_total_seconds(self) -> int:
        return hms_to_seconds(self.hours, self.minutes, self.seconds)

    def _col_centers(self, w: float) -> list[float]:
        return [w * 0.21, w * 0.50, w * 0.79]

    def _col_at_x(self, x: float) -> int:
        w = max(240, self.winfo_width() if self.winfo_width() > 1 else int(self["width"]))
        if x < w * 0.355:
            return 0
        if x < w * 0.645:
            return 1
        return 2

    def _step_column(self, col: int, delta: int) -> None:
        if col == 0:
            self.hours = wrap_wheel_value(self.hours, delta, 100)
        elif col == 1:
            self.minutes = wrap_wheel_value(self.minutes, delta, 60)
        else:
            self.seconds = wrap_wheel_value(self.seconds, delta, 60)
        self.redraw()
        if self.on_change:
            self.on_change(self.get_total_seconds())

    def _step_at_x(self, x: float, delta: int) -> str:
        self._step_column(self._col_at_x(x), delta)
        return "break"

    def _on_press(self, event) -> None:
        for x1, y1, x2, y2, sec_val in self._preset_boxes:
            if x1 <= event.x <= x2 and y1 <= event.y <= y2:
                self.hours, self.minutes, self.seconds = seconds_to_hms(sec_val)
                self.redraw()
                if self.on_change:
                    self.on_change(self.get_total_seconds())
                return

        h = max(220, self.winfo_height() if self.winfo_height() > 1 else int(self["height"]))
        center_y = h * 0.46
        col = self._col_at_x(event.x)
        self._drag_col = col
        self._drag_last_y = event.y

        if center_y - 78 <= event.y < center_y - 22:
            self._step_column(col, -1)
        elif center_y + 22 < event.y <= center_y + 78:
            self._step_column(col, 1)

    def _on_drag(self, event) -> None:
        if self._drag_col is None:
            return
        dy = event.y - self._drag_last_y
        if abs(dy) >= 22:
            step = -1 if dy > 0 else 1
            self._step_column(self._drag_col, step)
            self._drag_last_y = event.y

    def _on_release(self, _event) -> None:
        self._drag_col = None

    def _on_mousewheel(self, event) -> str:
        delta = -1 if event.delta > 0 else 1
        self._step_at_x(event.x, delta)
        return "break"

    def redraw(self) -> None:
        self.delete("all")
        w = max(280, self.winfo_width() if self.winfo_width() > 1 else int(self["width"]))
        h = max(240, self.winfo_height() if self.winfo_height() > 1 else int(self["height"]))

        cols = self._col_centers(w)
        center_y = h * 0.46
        top_y = center_y - 52
        bot_y = center_y + 52
        hdr_y = max(18, top_y - 40)

        draw_rounded_rect(
            self, 18, center_y - 28, w - 18, center_y + 28,
            radius=16, fill="#162b22", outline=PALETTE["sage"], width=1.2
        )

        labels = ["Hours", "Minutes", "Seconds"]
        vals = [self.hours, self.minutes, self.seconds]
        mods = [100, 60, 60]

        for idx, cx in enumerate(cols):
            val = vals[idx]
            mod = mods[idx]
            prev_v = wrap_wheel_value(val, -1, mod)
            next_v = wrap_wheel_value(val, 1, mod)

            self.create_text(cx, hdr_y, text=labels[idx], fill=PALETTE["muted"], font=("Segoe UI", 10))
            self.create_text(cx, top_y, text=f"{prev_v:02d}", fill=PALETTE["dim_num"], font=("Segoe UI", 22, "bold"))
            self.create_text(cx, center_y, text=f"{val:02d}", fill=PALETTE["text"], font=("Segoe UI", 30, "bold"))
            self.create_text(cx, bot_y, text=f"{next_v:02d}", fill=PALETTE["dim_num"], font=("Segoe UI", 22, "bold"))

        self.create_text((cols[0] + cols[1]) / 2.0, center_y - 2, text=":", fill=PALETTE["mint_soft"], font=("Segoe UI", 28, "bold"))
        self.create_text((cols[1] + cols[2]) / 2.0, center_y - 2, text=":", fill=PALETTE["mint_soft"], font=("Segoe UI", 28, "bold"))

        self._preset_boxes = []
        pill_y1 = h - 46
        pill_y2 = h - 8
        n = max(1, len(self.presets))
        gap = 10
        pill_w = min(116, (w - 32 - gap * (n - 1)) / n)
        total_w = pill_w * n + gap * (n - 1)
        start_x = (w - total_w) / 2.0
        cur_sec = self.get_total_seconds()

        for i, p_sec in enumerate(self.presets):
            x1 = start_x + i * (pill_w + gap)
            x2 = x1 + pill_w
            is_sel = (cur_sec == p_sec)
            fill = PALETTE["sage"] if is_sel else PALETTE["surface_alt"]
            fg = "#0a1c14" if is_sel else PALETTE["mist"]
            draw_rounded_rect(self, x1, pill_y1, x2, pill_y2, radius=(pill_y2 - pill_y1) / 2.0, fill=fill, outline=PALETTE["border"] if not is_sel else "")
            self.create_text((x1 + x2) / 2.0, (pill_y1 + pill_y2) / 2.0, text=format_duration_sec(p_sec), fill=fg, font=("Segoe UI", 9, "bold"))
            self._preset_boxes.append((x1, pill_y1, x2, pill_y2, p_sec))


# =============================================================================
# Interactive 24-Hour Circular Sleep Dial (Soothing Green Gradient Arc)
# =============================================================================

class SleepDialWidget(_CanvasBase):
    """Interactive 24-hour circular sleep schedule dial with a soothing sage-to-mint arc."""

    def __init__(
        self,
        parent: tk.Widget,
        bed_minutes: int = 23 * 60 + 15,
        wake_minutes: int = 6 * 60 + 45,
        on_change=None,
        bg_color: str = PALETTE["surface"],
        size: int = 310,
    ) -> None:
        super().__init__(parent, width=size, height=size + 42, bg=bg_color, highlightthickness=0, bd=0, cursor="hand2")
        self.bg_color = bg_color
        self.bed_minutes = bed_minutes % 1440
        self.wake_minutes = wake_minutes % 1440
        self.on_change = on_change
        self._dragging: str | None = None

        self.bind("<Button-1>", self._on_press)
        self.bind("<B1-Motion>", self._on_drag)
        self.bind("<ButtonRelease-1>", self._on_release)
        self.bind("<Configure>", lambda _e: self.redraw())
        self.redraw()

    def set_times(self, bedtime_str: str, waketime_str: str) -> None:
        self.bed_minutes = time_str_to_minutes(bedtime_str)
        self.wake_minutes = time_str_to_minutes(waketime_str)
        self.redraw()

    def get_times(self) -> tuple[str, str]:
        return minutes_to_hhmm(self.bed_minutes), minutes_to_hhmm(self.wake_minutes)

    def _geometry(self) -> tuple[float, float, float, float]:
        w = max(240, self.winfo_width() if self.winfo_width() > 1 else int(self["width"]))
        h = max(280, self.winfo_height() if self.winfo_height() > 1 else int(self["height"]))
        dial_area = min(w - 24, h - 48)
        r = max(84.0, dial_area / 2.0 - 16.0)
        cx = w / 2.0
        cy = (h - 38.0) / 2.0
        track_w = max(20.0, r * 0.21)
        return cx, cy, r, track_w

    def _point_on_ring(self, cx: float, cy: float, r: float, mins: float) -> tuple[float, float]:
        ang_rad = math.radians(minutes_to_dial_angle(mins))
        return cx + r * math.sin(ang_rad), cy - r * math.cos(ang_rad)

    def _on_press(self, event) -> None:
        cx, cy, r, _tw = self._geometry()
        bx, by = self._point_on_ring(cx, cy, r, self.bed_minutes)
        wx, wy = self._point_on_ring(cx, cy, r, self.wake_minutes)
        d_bed = math.hypot(event.x - bx, event.y - by)
        d_wake = math.hypot(event.x - wx, event.y - wy)
        if min(d_bed, d_wake) <= 32:
            self._dragging = "bed" if d_bed <= d_wake else "wake"
        else:
            dist_center = math.hypot(event.x - cx, event.y - cy)
            if abs(dist_center - r) <= 32:
                self._dragging = "bed" if d_bed <= d_wake else "wake"
                self._on_drag(event)

    def _on_drag(self, event) -> None:
        if not self._dragging:
            return
        cx, cy, _r, _tw = self._geometry()
        mins = dial_xy_to_minutes(event.x - cx, event.y - cy, snap_minutes=5)
        if self._dragging == "bed":
            self.bed_minutes = mins
        else:
            self.wake_minutes = mins
        self.redraw()
        if self.on_change:
            self.on_change(minutes_to_hhmm(self.bed_minutes), minutes_to_hhmm(self.wake_minutes))

    def _on_release(self, _event) -> None:
        self._dragging = None

    def _draw_bed_icon(self, cx: float, cy: float, color: str = "#eef7f2", scale: float = 1.0) -> None:
        s = scale
        self.create_line(cx - 7 * s, cy + 3 * s, cx + 7 * s, cy + 3 * s, fill=color, width=max(1.5, 2 * s))
        self.create_line(cx - 7 * s, cy - 2 * s, cx - 7 * s, cy + 5 * s, fill=color, width=max(1.5, 2 * s))
        self.create_line(cx + 7 * s, cy + 1 * s, cx + 7 * s, cy + 5 * s, fill=color, width=max(1.5, 2 * s))
        self.create_rectangle(cx - 5 * s, cy - 1 * s, cx - 1 * s, cy + 2 * s, fill=color, outline="")
        self.create_rectangle(cx, cy, cx + 6 * s, cy + 2 * s, fill=color, outline="")
        self.create_arc(cx + 1 * s, cy - 7 * s, cx + 7 * s, cy - 1 * s, start=40, extent=220, style="arc", outline=color, width=max(1.2, 1.5 * s))

    def _draw_alarm_icon(self, cx: float, cy: float, color: str = "#eef7f2", scale: float = 1.0) -> None:
        s = scale
        self.create_oval(cx - 5.5 * s, cy - 5 * s, cx + 5.5 * s, cy + 6 * s, outline=color, width=max(1.5, 1.8 * s))
        self.create_line(cx, cy + 0.5 * s, cx, cy - 2.5 * s, fill=color, width=max(1.2, 1.5 * s))
        self.create_line(cx, cy + 0.5 * s, cx + 2.5 * s, cy + 2 * s, fill=color, width=max(1.2, 1.5 * s))
        self.create_line(cx - 6 * s, cy - 5 * s, cx - 3 * s, cy - 7 * s, fill=color, width=max(1.4, 1.8 * s))
        self.create_line(cx + 3 * s, cy - 7 * s, cx + 6 * s, cy - 5 * s, fill=color, width=max(1.4, 1.8 * s))

    def redraw(self) -> None:
        self.delete("all")
        cx, cy, r, track_w = self._geometry()

        # 1. Outer deep forest-charcoal 24-hour track
        self.create_oval(cx - r, cy - r, cx + r, cy + r, outline=PALETTE["track"], width=track_w)

        # 2. Inner fine tick ring + 0 / 6 / 12 / 18 numerals
        inner_r = r - track_w / 2.0 - 7
        for i in range(96):
            if i % 24 == 0:
                continue
            ang = math.radians((i / 96.0) * 360.0)
            is_major = (i % 4 == 0)
            tick_len = 6 if is_major else 3.5
            col = "#567566" if is_major else "#374d42"
            x1 = cx + inner_r * math.sin(ang)
            y1 = cy - inner_r * math.cos(ang)
            x2 = cx + (inner_r - tick_len) * math.sin(ang)
            y2 = cy - (inner_r - tick_len) * math.cos(ang)
            self.create_line(x1, y1, x2, y2, fill=col, width=1.1 if is_major else 0.9)

        num_r = inner_r - 3
        for label, deg in [("0", 0), ("6", 90), ("12", 180), ("18", 270)]:
            rad = math.radians(deg)
            tx = cx + num_r * math.sin(rad)
            ty = cy - num_r * math.cos(rad)
            self.create_text(tx, ty, text=label, fill=PALETTE["muted"], font=("Segoe UI", 10, "bold"))

        # 3. Smooth soothing green gradient sleep arc (deep jade -> soft sage-mint)
        span_mins = (self.wake_minutes - self.bed_minutes) % 1440
        if span_mins == 0:
            span_mins = 1440
        start_cw = minutes_to_dial_angle(self.bed_minutes)
        span_deg = (span_mins / 1440.0) * 360.0

        segments = max(12, int(span_deg / 4.0))
        seg_deg = span_deg / float(segments)
        for i in range(segments):
            t = i / float(max(1, segments - 1))
            seg_col = interpolate_hex(PALETTE["sage_deep"], PALETTE["mint_soft"], t)
            seg_start = (90.0 - (start_cw + i * seg_deg)) % 360.0
            self.create_arc(
                cx - r, cy - r, cx + r, cy + r,
                start=seg_start, extent=-(seg_deg + 0.8),
                style="arc", outline=seg_col, width=track_w
            )

        # 4. Soft mist dotted midline inside the green gradient arc
        num_dots = max(6, int(span_deg / 3.8))
        for i in range(1, num_dots):
            frac = i / float(num_dots)
            dot_mins = (self.bed_minutes + span_mins * frac) % 1440
            dx, dy = self._point_on_ring(cx, cy, r, dot_mins)
            self.create_oval(dx - 1.5, dy - 1.5, dx + 1.5, dy + 1.5, fill=PALETTE["mist"], outline="")

        # 5. Rounded handles matching start/end of the green gradient
        hr = track_w / 2.0 + 1.5
        bx, by = self._point_on_ring(cx, cy, r, self.bed_minutes)
        self.create_oval(bx - hr, by - hr, bx + hr, by + hr, fill=PALETTE["sage_deep"], outline="")
        self._draw_bed_icon(bx, by, "#eef7f2", scale=0.95)

        wx, wy = self._point_on_ring(cx, cy, r, self.wake_minutes)
        self.create_oval(wx - hr, wy - hr, wx + hr, wy + hr, fill=PALETTE["mint_soft"], outline="")
        self._draw_alarm_icon(wx, wy, "#0a1c14", scale=0.95)

        # 6. Center digital time readout
        bed_str, bed_ampm = minutes_to_12h_parts(self.bed_minutes)
        wake_str, wake_ampm = minutes_to_12h_parts(self.wake_minutes)

        self._draw_bed_icon(cx - 54, cy - 18, PALETTE["muted"], scale=1.0)
        self.create_text(cx + 2, cy - 18, text=bed_str, fill=PALETTE["text"], font=("Segoe UI", 20, "bold"), anchor="center")
        self.create_text(cx + 50, cy - 14, text=bed_ampm, fill=PALETTE["muted"], font=("Segoe UI", 10), anchor="w")

        self._draw_alarm_icon(cx - 54, cy + 20, PALETTE["muted"], scale=1.0)
        self.create_text(cx + 2, cy + 20, text=wake_str, fill=PALETTE["text"], font=("Segoe UI", 20, "bold"), anchor="center")
        self.create_text(cx + 50, cy + 24, text=wake_ampm, fill=PALETTE["muted"], font=("Segoe UI", 10), anchor="w")

        # 7. Duration caption below dial in soft eucalyptus-mint
        hrs = span_mins / 60.0
        self.create_text(
            cx,
            cy + r + track_w / 2.0 + 20,
            text=format_sleep_duration_prose(hrs),
            fill=PALETTE["mint_soft"],
            font=("Segoe UI", 11, "bold"),
        )


# =============================================================================
# Main Desktop Application
# =============================================================================

class VitalRhythmApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("VitalRhythm — Screen Time & Sleep Pattern Tracker")
        try:
            ico_path = Path(__file__).resolve().parent / "icons" / "icon.ico"
            if ico_path.exists():
                self.root.iconbitmap(default=str(ico_path))
        except Exception:
            pass
        self.root.geometry("1080x760")
        self.root.minsize(880, 620)
        self.root.configure(bg=PALETTE["bg"])

        self.state = load_state()
        self.active_page = "home"
        self.active_timer_target = "eye"
        self.break_modal: tk.Toplevel | None = None
        self.rest_countdown_job: str | None = None
        self.posture_modal: tk.Toplevel | None = None
        self.posture_countdown_job: str | None = None
        self.timer_job: str | None = None

        self._configure_styles()
        self._build_header()
        self._build_alert_banners()
        self._build_scrollable_pages()
        self._build_bottom_dock()
        self._bind_scroll_events()
        self._show_page("home")
        self._refresh_all()
        self._tick_timer()

        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

    def _configure_styles(self) -> None:
        style = ttk.Style()
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass

        style.configure(
            "Dark.TCombobox",
            fieldbackground=PALETTE["surface_alt"],
            background=PALETTE["surface_hi"],
            foreground=PALETTE["text"],
            arrowcolor=PALETTE["mint_soft"],
            borderwidth=0,
        )
        style.configure(
            "Dark.Vertical.TScrollbar",
            background=PALETTE["surface_hi"],
            troughcolor=PALETTE["bg"],
            arrowcolor=PALETTE["muted"],
            borderwidth=0,
            relief="flat",
        )
        style.configure(
            "Treeview",
            background=PALETTE["surface"],
            fieldbackground=PALETTE["surface"],
            foreground=PALETTE["text"],
            rowheight=30,
            borderwidth=0,
            font=("Segoe UI", 9),
        )
        style.configure(
            "Treeview.Heading",
            background=PALETTE["surface_alt"],
            foreground=PALETTE["muted"],
            font=("Segoe UI", 9, "bold"),
            borderwidth=0,
        )
        style.map("Treeview", background=[("selected", PALETTE["sage_deep"])])

    def _build_header(self) -> None:
        hdr = tk.Frame(self.root, bg=PALETTE["bg"], height=56, padx=22)
        hdr.pack(fill="x", side="top", pady=(6, 2))
        hdr.pack_propagate(False)

        left = tk.Frame(hdr, bg=PALETTE["bg"])
        left.pack(side="left", fill="y")

        self.back_home_pill = PillButton(
            left, text="← Home", command=lambda: self._show_page("home"),
            bg_color=PALETTE["surface_alt"], hover_color=PALETTE["surface_hi"],
            fg_color=PALETTE["mint_soft"], outer_bg=PALETTE["bg"], width=86, height=32
        )

        self.brand_lbl = tk.Label(
            left, text="VitalRhythm", bg=PALETTE["bg"], fg=PALETTE["text"],
            font=("Segoe UI", 17, "bold")
        )
        self.brand_lbl.pack(side="left", pady=10)
        self.page_subtitle_lbl = tk.Label(
            left, text="  Today's Rhythm", bg=PALETTE["bg"], fg=PALETTE["muted"],
            font=("Segoe UI", 10)
        )
        self.page_subtitle_lbl.pack(side="left", pady=13)

        right = tk.Frame(hdr, bg=PALETTE["bg"])
        right.pack(side="right", fill="y", pady=10)

        self.mini_timer_pill = PillButton(
            right, text="00:00:00", command=self._toggle_timer,
            bg_color=PALETTE["surface_alt"], hover_color=PALETTE["surface_hi"],
            fg_color=PALETTE["mint_soft"], outer_bg=PALETTE["bg"], width=102, height=34,
            font=("Consolas", 10, "bold")
        )
        self.mini_timer_pill.pack(side="left", padx=(0, 8))

        self.sound_pill = PillButton(
            right, text="Sound: ON", command=self._toggle_sound,
            bg_color=PALETTE["surface_alt"], hover_color=PALETTE["surface_hi"],
            fg_color=PALETTE["text"], outer_bg=PALETTE["bg"], width=94, height=34
        )
        self.sound_pill.pack(side="left")

    def _build_alert_banners(self) -> None:
        self.banner_container = tk.Frame(self.root, bg=PALETTE["bg"], padx=22)
        self.banner_container.pack(fill="x", side="top")

        self.banner_frame = tk.Frame(self.banner_container, bg="#173327", padx=16, pady=8)
        self.banner_lbl = tk.Label(
            self.banner_frame, text="", bg="#173327", fg=PALETTE["mist"],
            font=("Segoe UI", 9, "bold")
        )
        self.banner_lbl.pack(side="left")
        eb_btns = tk.Frame(self.banner_frame, bg="#173327")
        eb_btns.pack(side="right")
        PillButton(
            eb_btns, text="20s Eye Rest", command=lambda: self._open_break_modal(auto_start=True),
            bg_color=PALETTE["sage"], hover_color=PALETTE["mint_soft"], fg_color="#0a1c14",
            outer_bg="#173327", width=106, height=28, font=("Segoe UI", 8, "bold")
        ).pack(side="left", padx=4)
        PillButton(
            eb_btns, text="Snooze 10m", command=self._snooze_reminder,
            bg_color="#234d3b", hover_color="#2d634c", fg_color=PALETTE["mist"],
            outer_bg="#173327", width=92, height=28, font=("Segoe UI", 8)
        ).pack(side="left", padx=4)

        self.posture_banner_frame = tk.Frame(self.banner_container, bg="#1a3b2e", padx=16, pady=8)
        self.posture_banner_lbl = tk.Label(
            self.posture_banner_frame, text="", bg="#1a3b2e", fg=PALETTE["mist"],
            font=("Segoe UI", 9, "bold")
        )
        self.posture_banner_lbl.pack(side="left")
        pb_btns = tk.Frame(self.posture_banner_frame, bg="#1a3b2e")
        pb_btns.pack(side="right")
        PillButton(
            pb_btns, text="30s Posture Reset", command=lambda: self._open_posture_modal(auto_start=True),
            bg_color=PALETTE["mint_soft"], hover_color=PALETTE["mist"], fg_color="#0a1c14",
            outer_bg="#1a3b2e", width=128, height=28, font=("Segoe UI", 8, "bold")
        ).pack(side="left", padx=4)
        PillButton(
            pb_btns, text="Snooze 15m", command=self._snooze_posture_reminder,
            bg_color="#285745", hover_color="#347059", fg_color=PALETTE["mist"],
            outer_bg="#1a3b2e", width=92, height=28, font=("Segoe UI", 8)
        ).pack(side="left", padx=4)

    def _build_scrollable_pages(self) -> None:
        """Vertically scrollable container so content below the fold is always reachable."""
        self.scroll_outer = tk.Frame(self.root, bg=PALETTE["bg"])
        self.scroll_outer.pack(fill="both", expand=True)

        self.scroll_canvas = tk.Canvas(self.scroll_outer, bg=PALETTE["bg"], highlightthickness=0, bd=0)
        self.v_scrollbar = ttk.Scrollbar(
            self.scroll_outer, orient="vertical", command=self.scroll_canvas.yview,
            style="Dark.Vertical.TScrollbar"
        )
        self.scroll_canvas.configure(yscrollcommand=self.v_scrollbar.set)

        self.v_scrollbar.pack(side="right", fill="y", padx=(0, 4), pady=4)
        self.scroll_canvas.pack(side="left", fill="both", expand=True)

        self.content_area = tk.Frame(self.scroll_canvas, bg=PALETTE["bg"], padx=22, pady=8)
        self._scroll_win_id = self.scroll_canvas.create_window((0, 0), window=self.content_area, anchor="nw")

        self.content_area.bind("<Configure>", self._sync_scroll_region)
        self.scroll_canvas.bind("<Configure>", self._sync_scroll_width)

        self.pages: dict[str, tk.Frame] = {
            "home": tk.Frame(self.content_area, bg=PALETTE["bg"]),
            "sleep": tk.Frame(self.content_area, bg=PALETTE["bg"]),
            "screen": tk.Frame(self.content_area, bg=PALETTE["bg"]),
            "coach": tk.Frame(self.content_area, bg=PALETTE["bg"]),
            "timers": tk.Frame(self.content_area, bg=PALETTE["bg"]),
        }

        self._build_home_page()
        self._build_sleep_page()
        self._build_screen_page()
        self._build_coach_page()
        self._build_timers_page()

    def _sync_scroll_region(self, _event=None) -> None:
        self.scroll_canvas.configure(scrollregion=self.scroll_canvas.bbox("all"))

    def _sync_scroll_width(self, event=None) -> None:
        if event is not None:
            self.scroll_canvas.itemconfigure(self._scroll_win_id, width=event.width)
        self._sync_scroll_region()

    def _bind_scroll_events(self) -> None:
        self.root.bind_all("<MouseWheel>", self._on_global_mousewheel)
        self.root.bind_all("<Button-4>", lambda e: self._on_global_linux_scroll(e, -1))
        self.root.bind_all("<Button-5>", lambda e: self._on_global_linux_scroll(e, 1))

    def _is_over_interactive_scroller(self, widget: tk.Widget | None) -> bool:
        w = widget
        while w is not None:
            if w is getattr(self, "time_wheel", None) or isinstance(w, ttk.Treeview):
                return True
            w = getattr(w, "master", None)
        return False

    def _on_global_mousewheel(self, event) -> None:
        if self._has_active_modal() or self._is_over_interactive_scroller(event.widget):
            return
        step = -1 if event.delta > 0 else 1
        self.scroll_canvas.yview_scroll(step * 3, "units")

    def _on_global_linux_scroll(self, event, direction: int) -> None:
        if self._has_active_modal() or self._is_over_interactive_scroller(event.widget):
            return
        self.scroll_canvas.yview_scroll(direction * 3, "units")

    def _build_bottom_dock(self) -> None:
        """Floating Home | Sleep | Screen | Coach dock — always visible inside every widget, hidden on Home."""
        self.dock_wrap = tk.Frame(self.root, bg=PALETTE["bg"], pady=10)

        center = tk.Frame(self.dock_wrap, bg=PALETTE["bg"])
        center.pack(anchor="center")

        self.dock_canvas = tk.Canvas(center, width=410, height=54, bg=PALETTE["bg"], highlightthickness=0)
        self.dock_canvas.pack(side="left", padx=(0, 12))
        draw_rounded_rect(self.dock_canvas, 1, 1, 409, 53, radius=26, fill=PALETTE["surface_alt"], outline=PALETTE["border"], width=1)

        self.nav_buttons: dict[str, PillButton] = {}
        nav_items = [
            ("home", "Home"),
            ("sleep", "Sleep"),
            ("screen", "Screen"),
            ("coach", "Coach"),
        ]
        nav_inner = tk.Frame(self.dock_canvas, bg=PALETTE["surface_alt"])
        self.dock_canvas.create_window(205, 27, window=nav_inner, anchor="center")

        for key, label in nav_items:
            btn = PillButton(
                nav_inner, text=label, command=lambda k=key: self._show_page(k),
                bg_color=PALETTE["surface_alt"], hover_color=PALETTE["surface_hi"],
                fg_color=PALETTE["muted"], outer_bg=PALETTE["surface_alt"],
                width=92, height=38, font=("Segoe UI", 10, "bold")
            )
            btn.pack(side="left", padx=3)
            self.nav_buttons[key] = btn

        self.quick_circle = tk.Canvas(center, width=54, height=54, bg=PALETTE["bg"], highlightthickness=0, cursor="hand2")
        self.quick_circle.pack(side="left")
        self._draw_quick_circle(PALETTE["surface_alt"])
        self.quick_circle.bind("<Enter>", lambda _e: self._draw_quick_circle(PALETTE["surface_hi"]))
        self.quick_circle.bind("<Leave>", lambda _e: self._draw_quick_circle(PALETTE["surface_alt"]))
        self.quick_circle.bind("<Button-1>", lambda _e: self._open_timers_page("posture"))

    def _draw_quick_circle(self, fill: str) -> None:
        c = self.quick_circle
        c.delete("all")
        c.create_oval(2, 2, 52, 52, fill=fill, outline=PALETTE["border"], width=1)
        c.create_line(19, 23, 19, 19, 23, 19, fill=PALETTE["text"], width=2)
        c.create_line(35, 23, 35, 19, 31, 19, fill=PALETTE["text"], width=2)
        c.create_line(19, 31, 19, 35, 23, 35, fill=PALETTE["text"], width=2)
        c.create_line(35, 31, 35, 35, 31, 35, fill=PALETTE["text"], width=2)
        c.create_oval(24, 24, 30, 30, fill=PALETTE["sage"], outline="")

    def _show_page(self, key: str) -> None:
        self.active_page = key
        for k, frame in self.pages.items():
            if k == key:
                frame.pack(fill="both", expand=True)
            else:
                frame.pack_forget()

        if key == "home":
            if self.dock_wrap.winfo_ismapped():
                self.dock_wrap.pack_forget()
            if self.back_home_pill.winfo_ismapped():
                self.back_home_pill.pack_forget()
        else:
            if not self.dock_wrap.winfo_ismapped():
                self.dock_wrap.pack(fill="x", side="bottom", before=self.scroll_outer)
            if not self.back_home_pill.winfo_ismapped():
                self.back_home_pill.pack(side="left", padx=(0, 12), pady=12, before=self.brand_lbl)

        subtitles = {
            "home": "  Today's Rhythm",
            "sleep": "  Sleep Dial & History",
            "screen": "  Screen Sessions",
            "coach": "  Sleep Coach & Cycles",
            "timers": "  Custom Reminder Timers",
        }
        self.page_subtitle_lbl.config(text=subtitles.get(key, ""))

        for k, btn in self.nav_buttons.items():
            if k == key:
                btn.set_colors(PALETTE["sage"], PALETTE["sage"], "#0a1c14")
            else:
                btn.set_colors(PALETTE["surface_alt"], PALETTE["surface_hi"], PALETTE["muted"])

        self.scroll_canvas.yview_moveto(0.0)
        self.root.after(20, self._sync_scroll_region)

        if key == "home":
            self.root.after(25, self._draw_eye_bar)
            self.root.after(25, self._draw_posture_bar)
        elif key == "sleep":
            self.root.after(25, self.sleep_dial.redraw)
        elif key == "screen":
            self.root.after(25, self._draw_correlation_chart)
        elif key == "timers":
            self.root.after(25, self.time_wheel.redraw)

    def _open_timers_page(self, target: str = "eye") -> None:
        self._select_timer_target(target)
        self._show_page("timers")

    # -------------------------------------------------------------------------
    # PAGE 1: HOME (Scrollable Soothing Green Gradient Bento Grid — No Bottom Bar)
    # -------------------------------------------------------------------------
    def _build_home_page(self) -> None:
        page = self.pages["home"]

        # Row 1: Hero "Rest & energy score" Card (Emerald -> Eucalyptus Gradient)
        hero = RoundedCard(
            page, bg_color=PALETTE["hero_top"], grad_colors=(PALETTE["hero_top"], PALETTE["hero_bot"]),
            height=140, accent_art="energy", on_click=lambda: self._show_page("coach")
        )
        hero.pack(fill="x", pady=(0, 12))
        hi = hero.inner
        hbg = hero.inner_bg

        top_h = tk.Frame(hi, bg=hbg)
        top_h.pack(fill="x")
        tk.Label(top_h, text="Rest & energy score", bg=hbg, fg=PALETTE["mist"], font=("Segoe UI", 11, "bold")).pack(side="left")

        mid_h = tk.Frame(hi, bg=hbg)
        mid_h.pack(fill="x", pady=(6, 0))
        self.lbl_hero_score = tk.Label(mid_h, text="82", bg=hbg, fg="#ffffff", font=("Segoe UI", 32, "bold"))
        self.lbl_hero_score.pack(side="left")
        tk.Label(mid_h, text="/100", bg=hbg, fg=PALETTE["mist"], font=("Segoe UI", 13, "bold")).pack(side="left", pady=(10, 0), padx=(2, 18))

        self.lbl_hero_desc = tk.Label(
            mid_h,
            text="Tap to open your Sleep Coach & personalized wind-down schedule.",
            bg=hbg, fg="#eefaf3", font=("Segoe UI", 10), justify="left"
        )
        self.lbl_hero_desc.pack(side="left", pady=(6, 0))
        hero.bind_click_children()

        # Row 2: Left: Screen Activity (Clean Bar, NO Circle) | Right: Sleep (Forest Dusk Gradient)
        row2 = tk.Frame(page, bg=PALETTE["bg"])
        row2.pack(fill="x", pady=(0, 12))
        row2.columnconfigure(0, weight=1, uniform="bento")
        row2.columnconfigure(1, weight=1, uniform="bento")

        act_card = RoundedCard(
            row2, bg_color=PALETTE["surface"], height=204,
            on_click=lambda: self._show_page("screen")
        )
        act_card.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        ai = act_card.inner

        a_hdr = tk.Frame(ai, bg=PALETTE["surface"])
        a_hdr.pack(fill="x")
        tk.Label(a_hdr, text="Screen activity", bg=PALETTE["surface"], fg=PALETTE["text"], font=("Segoe UI", 12, "bold")).pack(side="left")
        self.live_status_lbl = tk.Label(a_hdr, text="● LIVE", bg=PALETTE["surface"], fg=PALETTE["mint_soft"], font=("Segoe UI", 8, "bold"))
        self.live_status_lbl.pack(side="right")

        self.lbl_activity_timer = tk.Label(ai, text="00:10:12", bg=PALETTE["surface"], fg=PALETTE["text"], font=("Consolas", 26, "bold"))
        self.lbl_activity_timer.pack(anchor="w", pady=(8, 2))
        self.lbl_activity_sub = tk.Label(ai, text="00:09:48 until eye break", bg=PALETTE["surface"], fg=PALETTE["muted"], font=("Segoe UI", 9))
        self.lbl_activity_sub.pack(anchor="w", pady=(0, 8))

        self.eye_bar_canvas = tk.Canvas(ai, height=8, bg=PALETTE["surface_alt"], highlightthickness=0)
        self.eye_bar_canvas.pack(fill="x", pady=(0, 12))
        self.eye_bar_canvas.bind("<Configure>", lambda _e: self._draw_eye_bar())

        a_btns = tk.Frame(ai, bg=PALETTE["surface"])
        a_btns.pack(fill="x")
        self.toggle_btn = PillButton(
            a_btns, text="Pause", command=self._toggle_timer,
            bg_color=PALETTE["surface_alt"], hover_color=PALETTE["surface_hi"],
            fg_color=PALETTE["text"], outer_bg=PALETTE["surface"], width=82, height=32
        )
        self.toggle_btn.pack(side="left", padx=(0, 8))
        PillButton(
            a_btns, text="Eye Break", command=self._open_break_modal,
            bg_color="#18362a", hover_color="#224c3b",
            fg_color=PALETTE["mint_soft"], outer_bg=PALETTE["surface"], width=94, height=32
        ).pack(side="left", padx=(0, 8))
        self.lbl_today_screen = tk.Label(a_btns, text="Today: 5h 05m", bg=PALETTE["surface"], fg=PALETTE["muted"], font=("Segoe UI", 9, "bold"))
        self.lbl_today_screen.pack(side="right")
        act_card.bind_click_children()

        sleep_card = RoundedCard(
            row2, bg_color=PALETTE["sleep_top"], grad_colors=(PALETTE["sleep_top"], PALETTE["sleep_bot"]),
            height=204, accent_art="sleep", on_click=lambda: self._show_page("sleep")
        )
        sleep_card.grid(row=0, column=1, sticky="nsew", padx=(6, 0))
        si = sleep_card.inner
        sbg = sleep_card.inner_bg

        tk.Label(si, text="Sleep", bg=sbg, fg="#ffffff", font=("Segoe UI", 12, "bold")).pack(anchor="w")
        self.lbl_sleep_tile_window = tk.Label(si, text="11:00 PM – 06:45 AM", bg=sbg, fg="#eefaf3", font=("Segoe UI", 16, "bold"))
        self.lbl_sleep_tile_window.pack(anchor="w", pady=(18, 2))
        self.lbl_sleep_tile_meta = tk.Label(si, text="7-day avg: 7h 12m  ·  Screens off 10:15 PM", bg=sbg, fg=PALETTE["mist"], font=("Segoe UI", 9))
        self.lbl_sleep_tile_meta.pack(anchor="w")

        s_bottom = tk.Frame(si, bg=sbg)
        s_bottom.pack(fill="x", side="bottom", pady=(16, 0))
        PillButton(
            s_bottom, text="Track your sleep →", command=lambda: self._show_page("sleep"),
            bg_color="#2a6856", hover_color=PALETTE["sage"],
            fg_color="#ffffff", outer_bg=sbg, width=152, height=34
        ).pack(side="left")
        sleep_card.bind_click_children()

        # Row 3: Left: Posture & Custom Timers (Moss -> Sage Gradient) | Right: Quick Actions
        row3 = tk.Frame(page, bg=PALETTE["bg"])
        row3.pack(fill="x", pady=(0, 12))
        row3.columnconfigure(0, weight=1, uniform="bento")
        row3.columnconfigure(1, weight=1, uniform="bento")

        posture_card = RoundedCard(
            row3, bg_color=PALETTE["posture_top"], grad_colors=(PALETTE["posture_top"], PALETTE["posture_bot"]),
            height=196, accent_art="posture", on_click=lambda: self._open_timers_page("posture")
        )
        posture_card.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        pi = posture_card.inner
        pbg = posture_card.inner_bg

        p_top = tk.Frame(pi, bg=pbg)
        p_top.pack(fill="x")
        tk.Label(p_top, text="Posture & custom timers", bg=pbg, fg="#ffffff", font=("Segoe UI", 12, "bold")).pack(side="left")

        self.posture_enabled_var = tk.BooleanVar(value=bool(self.state["timer"]["posture_enabled"]))
        tk.Checkbutton(
            p_top, text="Active", variable=self.posture_enabled_var, command=self._on_posture_toggle,
            bg=pbg, fg=PALETTE["mist"], selectcolor="#183b2b",
            activebackground=pbg, activeforeground="#ffffff",
            font=("Segoe UI", 8, "bold"), cursor="hand2"
        ).pack(side="right", padx=(0, 74))

        self.lbl_posture_status = tk.Label(
            pi, text="00:25:12 / 00:45:00  ·  20m left",
            bg=pbg, fg="#eefaf3", font=("Segoe UI", 11, "bold")
        )
        self.lbl_posture_status.pack(anchor="w", pady=(10, 6))

        self.posture_bar_canvas = tk.Canvas(pi, height=8, bg="#183b2b", highlightthickness=0)
        self.posture_bar_canvas.pack(fill="x", pady=(0, 12))
        self.posture_bar_canvas.bind("<Configure>", lambda _e: self._draw_posture_bar())

        p_cfg = tk.Frame(pi, bg=pbg)
        p_cfg.pack(fill="x")
        self.btn_eye_preset = PillButton(
            p_cfg, text="Eye: 00:20:00", command=lambda: self._open_timers_page("eye"),
            bg_color="#1d4533", hover_color="#143325", fg_color="#eefaf3",
            outer_bg=pbg, width=116, height=30, font=("Segoe UI", 8, "bold")
        )
        self.btn_eye_preset.pack(side="left", padx=(0, 8))
        self.btn_posture_preset = PillButton(
            p_cfg, text="Posture: 00:45:00", command=lambda: self._open_timers_page("posture"),
            bg_color="#1d4533", hover_color="#143325", fg_color="#eefaf3",
            outer_bg=pbg, width=132, height=30, font=("Segoe UI", 8, "bold")
        )
        self.btn_posture_preset.pack(side="left", padx=(0, 8))
        PillButton(
            p_cfg, text="Reset Now", command=self._open_posture_modal,
            bg_color=PALETTE["mist"], hover_color="#ffffff", fg_color="#0f291e",
            outer_bg=pbg, width=90, height=30, font=("Segoe UI", 8, "bold")
        ).pack(side="right")
        posture_card.bind_click_children()

        qa_card = RoundedCard(row3, bg_color=PALETTE["surface"], height=196)
        qa_card.grid(row=0, column=1, sticky="nsew", padx=(6, 0))
        qi = qa_card.inner

        qa_left = tk.Frame(qi, bg=PALETTE["surface"])
        qa_left.pack(side="left", fill="y", padx=(4, 16))
        self._build_circle_action(qa_left, 0, 0, "Eye Rest", PALETTE["sage"], self._open_break_modal)
        self._build_circle_action(qa_left, 0, 1, "Posture", PALETTE["mint_soft"], self._open_posture_modal)
        self._build_circle_action(qa_left, 1, 0, "+15m Test", PALETTE["moss"], self._fast_forward_15m)
        self._build_circle_action(qa_left, 1, 1, "Timers", PALETTE["sage_deep"], lambda: self._open_timers_page("eye"))

        qa_stats = tk.Frame(qi, bg=PALETTE["surface"])
        qa_stats.pack(side="left", fill="both", expand=True, pady=6)
        tk.Label(qa_stats, text="Today's summary", bg=PALETTE["surface"], fg=PALETTE["text"], font=("Segoe UI", 10, "bold")).pack(anchor="w", pady=(0, 8))
        self.lbl_breaks = self._stat_line(qa_stats, "Eye breaks completed", "2")
        self.lbl_posture_checks = self._stat_line(qa_stats, "Posture resets today", "1")
        self.lbl_streak = self._stat_line(qa_stats, "Longest streak", "46m")
        self.lbl_consistency = self._stat_line(qa_stats, "Sleep consistency", "85%")

        # Row 4: Full-width Spruce -> Eucalyptus Insights Card
        calm_card = RoundedCard(
            page, bg_color=PALETTE["insight_top"], grad_colors=(PALETTE["insight_top"], PALETTE["insight_bot"]),
            height=128, accent_art="calm", on_click=lambda: self._show_page("coach")
        )
        calm_card.pack(fill="x", pady=(0, 12))
        ci = calm_card.inner
        cbg = calm_card.inner_bg

        tk.Label(ci, text="Rhythm & sleep insights", bg=cbg, fg="#ffffff", font=("Segoe UI", 11, "bold")).pack(anchor="w")
        self.lbl_calm_headline = tk.Label(ci, text="", bg=cbg, fg="#eefaf3", font=("Segoe UI", 12, "bold"), anchor="w")
        self.lbl_calm_headline.pack(fill="x", pady=(6, 2))
        self.lbl_calm_body = tk.Label(ci, text="", bg=cbg, fg=PALETTE["mist"], font=("Segoe UI", 9), anchor="w", justify="left")
        self.lbl_calm_body.pack(fill="x")
        calm_card.bind_click_children()

    def _build_circle_action(
        self, parent: tk.Frame, row: int, col: int, label: str, accent: str, command
    ) -> None:
        wrap = tk.Frame(parent, bg=PALETTE["surface"])
        wrap.grid(row=row, column=col, padx=8, pady=4)
        c = tk.Canvas(wrap, width=54, height=54, bg=PALETTE["surface"], highlightthickness=0, cursor="hand2")
        c.pack()

        def draw_btn(bg_fill: str) -> None:
            c.delete("all")
            c.create_oval(2, 2, 52, 52, fill=bg_fill, outline="")
            c.create_oval(16, 16, 38, 38, fill=accent, outline="")
            c.create_oval(21, 21, 33, 33, fill=bg_fill, outline="")

        draw_btn(PALETTE["surface_alt"])
        c.bind("<Enter>", lambda _e: draw_btn(PALETTE["surface_hi"]))
        c.bind("<Leave>", lambda _e: draw_btn(PALETTE["surface_alt"]))
        c.bind("<Button-1>", lambda _e: command())
        tk.Label(wrap, text=label, bg=PALETTE["surface"], fg=PALETTE["muted"], font=("Segoe UI", 8)).pack()

    def _stat_line(self, parent: tk.Frame, label: str, value: str) -> tk.Label:
        row = tk.Frame(parent, bg=PALETTE["surface"])
        row.pack(fill="x", pady=3)
        tk.Label(row, text=label, bg=PALETTE["surface"], fg=PALETTE["muted"], font=("Segoe UI", 9)).pack(side="left")
        val_lbl = tk.Label(row, text=value, bg=PALETTE["surface"], fg=PALETTE["text"], font=("Segoe UI", 10, "bold"))
        val_lbl.pack(side="right")
        return val_lbl

    # -------------------------------------------------------------------------
    # PAGE 2: SLEEP (Interactive 24h Dial + History)
    # -------------------------------------------------------------------------
    def _build_sleep_page(self) -> None:
        page = self.pages["sleep"]
        page.columnconfigure(0, weight=5)
        page.columnconfigure(1, weight=6)

        dial_card = RoundedCard(page, bg_color=PALETTE["surface"], radius=28, height=540)
        dial_card.grid(row=0, column=0, sticky="nsew", padx=(0, 8), pady=(0, 12))
        di = dial_card.inner

        self.sl_date = tk.StringVar(value=get_offset_date_str(0))
        self.sl_bed = tk.StringVar(value="23:15")
        self.sl_wake = tk.StringVar(value="06:45")
        self.sl_qual = tk.StringVar(value="4")
        self.sl_prebed = tk.StringVar(value="30")

        top_pill = tk.Frame(di, bg=PALETTE["surface"])
        top_pill.pack(pady=(2, 6))
        self.dial_date_pill = PillButton(
            top_pill, text="Today", command=self._cycle_sleep_date,
            bg_color=PALETTE["surface_alt"], hover_color=PALETTE["surface_hi"],
            fg_color=PALETTE["text"], outer_bg=PALETTE["surface"], width=136, height=34,
            font=("Segoe UI", 10, "bold")
        )
        self.dial_date_pill.pack()

        self.sleep_dial = SleepDialWidget(
            di,
            bed_minutes=time_str_to_minutes(self.sl_bed.get()),
            wake_minutes=time_str_to_minutes(self.sl_wake.get()),
            on_change=self._on_dial_changed,
            bg_color=PALETTE["surface"],
            size=310,
        )
        self.sleep_dial.pack(expand=True, fill="both")

        meta_row = tk.Frame(di, bg=PALETTE["surface"])
        meta_row.pack(fill="x", pady=(4, 10))
        tk.Label(meta_row, text="Quality (1-5):", bg=PALETTE["surface"], fg=PALETTE["muted"], font=("Segoe UI", 8)).pack(side="left", padx=(8, 4))
        ttk.Combobox(meta_row, textvariable=self.sl_qual, values=["1", "2", "3", "4", "5"], width=4, state="readonly", style="Dark.TCombobox").pack(side="left", padx=(0, 12))
        tk.Label(meta_row, text="Pre-bed screen (m):", bg=PALETTE["surface"], fg=PALETTE["muted"], font=("Segoe UI", 8)).pack(side="left", padx=(0, 4))
        tk.Entry(
            meta_row, textvariable=self.sl_prebed, width=5,
            bg=PALETTE["surface_alt"], fg=PALETTE["text"], insertbackground="#ffffff",
            relief="flat", font=("Segoe UI", 9)
        ).pack(side="left", ipady=3)

        action_wrap = tk.Frame(di, bg=PALETTE["surface"])
        action_wrap.pack(pady=(2, 4))
        bar = tk.Canvas(action_wrap, width=240, height=44, bg=PALETTE["surface"], highlightthickness=0)
        bar.pack()
        draw_rounded_rect(bar, 1, 1, 239, 43, radius=21, fill=PALETTE["surface_alt"], outline="")
        bar.create_line(120, 13, 120, 31, fill=PALETTE["border"], width=1.2)

        cancel_lbl = tk.Label(bar, text="Reset", bg=PALETTE["surface_alt"], fg=PALETTE["text"], font=("Segoe UI", 10, "bold"), cursor="hand2")
        save_lbl = tk.Label(bar, text="Save", bg=PALETTE["surface_alt"], fg=PALETTE["mint_soft"], font=("Segoe UI", 10, "bold"), cursor="hand2")
        cancel_lbl.bind("<Button-1>", lambda _e: self._reset_sleep_dial())
        save_lbl.bind("<Button-1>", lambda _e: self._add_sleep_log())
        bar.create_window(60, 22, window=cancel_lbl)
        bar.create_window(180, 22, window=save_lbl)

        hist_card = RoundedCard(page, bg_color=PALETTE["surface"], radius=24, height=540)
        hist_card.grid(row=0, column=1, sticky="nsew", padx=(8, 0), pady=(0, 12))
        hi = hist_card.inner

        hdr = tk.Frame(hi, bg=PALETTE["surface"])
        hdr.pack(fill="x", pady=(0, 10))
        self.lbl_sleep_history_hdr = tk.Label(hdr, text="Recorded sleep history", bg=PALETTE["surface"], fg=PALETTE["text"], font=("Segoe UI", 12, "bold"))
        self.lbl_sleep_history_hdr.pack(side="left")
        PillButton(
            hdr, text="Delete Selected", command=self._delete_sleep_log,
            bg_color="#382220", hover_color="#4f2f2c", fg_color="#f5b7ad",
            outer_bg=PALETTE["surface"], width=118, height=30, font=("Segoe UI", 8, "bold")
        ).pack(side="right")

        tk.Label(
            hi,
            text="Drag the soothing green bed or alarm handles on the 24-hour dial to log or adjust sleep.",
            bg=PALETTE["surface"], fg=PALETTE["muted"], font=("Segoe UI", 9)
        ).pack(anchor="w", pady=(0, 10))

        cols = ("date", "window", "duration", "prebed", "quality")
        self.sleep_tree = ttk.Treeview(hi, columns=cols, show="headings")
        for col, text, w in [
            ("date", "Date", 110),
            ("window", "Sleep Window", 180),
            ("duration", "Duration", 85),
            ("prebed", "Pre-Bed", 75),
            ("quality", "Quality", 70),
        ]:
            self.sleep_tree.heading(col, text=text)
            self.sleep_tree.column(col, width=w, anchor="w")
        self.sleep_tree.pack(fill="both", expand=True)

    # -------------------------------------------------------------------------
    # PAGE 3: SCREEN TIME & CORRELATION
    # -------------------------------------------------------------------------
    def _build_screen_page(self) -> None:
        page = self.pages["screen"]

        form_card = RoundedCard(page, bg_color=PALETTE["surface"], height=120)
        form_card.pack(fill="x", pady=(0, 12))
        fi = form_card.inner

        f_hdr = tk.Frame(fi, bg=PALETTE["surface"])
        f_hdr.pack(fill="x", pady=(0, 6))
        tk.Label(f_hdr, text="Log screen session", bg=PALETTE["surface"], fg=PALETTE["text"], font=("Segoe UI", 11, "bold")).pack(side="left")
        PillButton(
            f_hdr, text="Customize Reminder Timers", command=lambda: self._open_timers_page("eye"),
            bg_color=PALETTE["surface_alt"], hover_color=PALETTE["surface_hi"],
            fg_color=PALETTE["mint_soft"], outer_bg=PALETTE["surface"], width=186, height=28,
            font=("Segoe UI", 8, "bold")
        ).pack(side="right")

        row = tk.Frame(fi, bg=PALETTE["surface"])
        row.pack(fill="x")

        self.sc_date = tk.StringVar(value=get_offset_date_str(0))
        self.sc_cat = tk.StringVar(value="Work & Study")
        self.sc_mins = tk.StringVar(value="45")
        self.sc_period = tk.StringVar(value="Afternoon")

        for lbl, widget_fn in [
            ("Date", lambda p: tk.Entry(p, textvariable=self.sc_date, width=12, bg=PALETTE["surface_alt"], fg=PALETTE["text"], insertbackground="#ffffff", relief="flat", font=("Segoe UI", 9))),
            ("Category", lambda p: ttk.Combobox(p, textvariable=self.sc_cat, values=["Work & Study", "Social Media", "Entertainment", "Gaming", "Reading & News"], width=15, state="readonly", style="Dark.TCombobox")),
            ("Minutes", lambda p: tk.Entry(p, textvariable=self.sc_mins, width=7, bg=PALETTE["surface_alt"], fg=PALETTE["text"], insertbackground="#ffffff", relief="flat", font=("Segoe UI", 9))),
            ("Period", lambda p: ttk.Combobox(p, textvariable=self.sc_period, values=["Morning", "Afternoon", "Evening", "Late Night"], width=11, state="readonly", style="Dark.TCombobox")),
        ]:
            col = tk.Frame(row, bg=PALETTE["surface"])
            col.pack(side="left", padx=(0, 12))
            tk.Label(col, text=lbl, bg=PALETTE["surface"], fg=PALETTE["muted"], font=("Segoe UI", 8)).pack(anchor="w")
            widget_fn(col).pack(pady=(2, 0), ipady=2)

        PillButton(
            row, text="Add Session", command=self._add_screen_log,
            bg_color=PALETTE["sage"], hover_color=PALETTE["mint_soft"],
            fg_color="#0a1c14", outer_bg=PALETTE["surface"], width=112, height=34
        ).pack(side="right", pady=(8, 0))

        chart_card = RoundedCard(page, bg_color=PALETTE["surface"], height=210)
        chart_card.pack(fill="x", pady=(0, 12))
        ci = chart_card.inner
        tk.Label(ci, text="Sleep duration (bars) vs. screen time (line) — last 7 days", bg=PALETTE["surface"], fg=PALETTE["text"], font=("Segoe UI", 10, "bold")).pack(anchor="w")
        self.chart_canvas = tk.Canvas(ci, bg=PALETTE["surface"], highlightthickness=0, height=154)
        self.chart_canvas.pack(fill="both", expand=True, pady=(6, 0))
        self.chart_canvas.bind("<Configure>", lambda _e: self._draw_correlation_chart())

        tbl_card = RoundedCard(page, bg_color=PALETTE["surface"], height=280)
        tbl_card.pack(fill="x", pady=(0, 12))
        ti = tbl_card.inner

        hdr = tk.Frame(ti, bg=PALETTE["surface"])
        hdr.pack(fill="x", pady=(0, 8))
        self.lbl_screen_summary = tk.Label(hdr, text="Logged screen sessions", bg=PALETTE["surface"], fg=PALETTE["text"], font=("Segoe UI", 11, "bold"))
        self.lbl_screen_summary.pack(side="left")
        PillButton(
            hdr, text="Delete Selected", command=self._delete_screen_log,
            bg_color="#382220", hover_color="#4f2f2c", fg_color="#f5b7ad",
            outer_bg=PALETTE["surface"], width=118, height=30, font=("Segoe UI", 8, "bold")
        ).pack(side="right")

        cols = ("date", "category", "period", "duration")
        self.screen_tree = ttk.Treeview(ti, columns=cols, show="headings")
        for col, text, w in [
            ("date", "Date", 140),
            ("category", "Category", 210),
            ("period", "Time of Day", 140),
            ("duration", "Duration", 120),
        ]:
            self.screen_tree.heading(col, text=text)
            self.screen_tree.column(col, width=w, anchor="w")
        self.screen_tree.pack(fill="both", expand=True)

    # -------------------------------------------------------------------------
    # PAGE 4: SLEEP COACH
    # -------------------------------------------------------------------------
    def _build_coach_page(self) -> None:
        page = self.pages["coach"]
        page.columnconfigure(0, weight=4)
        page.columnconfigure(1, weight=7)

        pref_card = RoundedCard(page, bg_color=PALETTE["surface"], height=560)
        pref_card.grid(row=0, column=0, sticky="nsew", padx=(0, 8), pady=(0, 12))
        pi = pref_card.inner

        tk.Label(pi, text="Personalize schedule", bg=PALETTE["surface"], fg=PALETTE["text"], font=("Segoe UI", 12, "bold")).pack(anchor="w")
        tk.Label(pi, text="Recalculate 90-minute sleep cycles & screen cutoff.", bg=PALETTE["surface"], fg=PALETTE["muted"], font=("Segoe UI", 9)).pack(anchor="w", pady=(2, 14))

        self.pref_wake = tk.StringVar(value=self.state["preferences"]["wake_time"])
        self.pref_target = tk.DoubleVar(value=float(self.state["preferences"]["target_sleep_hours"]))

        tk.Label(pi, text="Desired wake-up time (HH:MM)", bg=PALETTE["surface"], fg=PALETTE["muted"], font=("Segoe UI", 9)).pack(anchor="w")
        tk.Entry(pi, textvariable=self.pref_wake, bg=PALETTE["surface_alt"], fg=PALETTE["text"], insertbackground="#ffffff", relief="flat", font=("Segoe UI", 10)).pack(fill="x", pady=(4, 12), ipady=6)

        tk.Label(pi, text="Target sleep duration (hours)", bg=PALETTE["surface"], fg=PALETTE["muted"], font=("Segoe UI", 9)).pack(anchor="w")
        tk.Scale(
            pi, from_=6.0, to=9.0, resolution=0.5, orient="horizontal", variable=self.pref_target,
            bg=PALETTE["surface"], fg=PALETTE["text"], troughcolor=PALETTE["surface_alt"], highlightthickness=0,
            activebackground=PALETTE["sage"],
            command=lambda _v: self._apply_preferences()
        ).pack(fill="x", pady=(2, 12))

        tk.Label(pi, text="Pre-bed screen cutoff buffer", bg=PALETTE["surface"], fg=PALETTE["muted"], font=("Segoe UI", 9)).pack(anchor="w")
        self.btn_wind_custom = PillButton(
            pi, text="Wind-down: 00:45:00  (Customize)", command=lambda: self._open_timers_page("wind_down"),
            bg_color=PALETTE["surface_alt"], hover_color=PALETTE["surface_hi"],
            fg_color=PALETTE["mint_soft"], outer_bg=PALETTE["surface"], width=230, height=34
        )
        self.btn_wind_custom.pack(anchor="w", pady=(4, 14))

        PillButton(
            pi, text="Apply Schedule", command=self._apply_preferences,
            bg_color=PALETTE["sage"], hover_color=PALETTE["mint_soft"],
            fg_color="#0a1c14", outer_bg=PALETTE["surface"], width=180, height=36
        ).pack(anchor="w", pady=(0, 22))

        tk.Label(pi, text="Data management", bg=PALETTE["surface"], fg=PALETTE["muted"], font=("Segoe UI", 9, "bold")).pack(anchor="w", pady=(4, 8))
        dm_row = tk.Frame(pi, bg=PALETTE["surface"])
        dm_row.pack(fill="x")
        PillButton(
            dm_row, text="Export JSON", command=self._export_json,
            bg_color=PALETTE["surface_alt"], hover_color=PALETTE["surface_hi"],
            fg_color=PALETTE["text"], outer_bg=PALETTE["surface"], width=112, height=32
        ).pack(side="left", padx=(0, 8))
        PillButton(
            dm_row, text="Reset Sample", command=self._reset_sample,
            bg_color=PALETTE["surface_alt"], hover_color=PALETTE["surface_hi"],
            fg_color=PALETTE["text"], outer_bg=PALETTE["surface"], width=112, height=32
        ).pack(side="left")

        right_card = RoundedCard(page, bg_color=PALETTE["surface"], height=560)
        right_card.grid(row=0, column=1, sticky="nsew", padx=(8, 0), pady=(0, 12))
        ri = right_card.inner

        tk.Label(ri, text="Recommended sleep pattern (90-min cycles + 15m onset)", bg=PALETTE["surface"], fg=PALETTE["text"], font=("Segoe UI", 11, "bold")).pack(anchor="w")
        self.cycles_frame = tk.Frame(ri, bg=PALETTE["surface"])
        self.cycles_frame.pack(fill="x", pady=(10, 14))

        tk.Label(ri, text="Evening wind-down routine", bg=PALETTE["surface"], fg=PALETTE["muted"], font=("Segoe UI", 9, "bold")).pack(anchor="w")
        self.routine_frame = tk.Frame(ri, bg=PALETTE["surface"])
        self.routine_frame.pack(fill="x", pady=(6, 14))

        tk.Label(ri, text="Personalized coaching insights", bg=PALETTE["surface"], fg=PALETTE["muted"], font=("Segoe UI", 9, "bold")).pack(anchor="w")
        self.coach_insights_box = tk.Frame(ri, bg=PALETTE["surface"])
        self.coach_insights_box.pack(fill="both", expand=True, pady=(6, 0))

    # -------------------------------------------------------------------------
    # PAGE 5: CUSTOM REMINDER TIMERS (Hours : Minutes : Seconds Wheel Picker)
    # -------------------------------------------------------------------------
    def _build_timers_page(self) -> None:
        page = self.pages["timers"]
        page.columnconfigure(0, weight=6)
        page.columnconfigure(1, weight=5)

        wheel_card = RoundedCard(page, bg_color=PALETTE["surface"], radius=28, height=520)
        wheel_card.grid(row=0, column=0, sticky="nsew", padx=(0, 8), pady=(0, 12))
        wi = wheel_card.inner

        sel_row = tk.Frame(wi, bg=PALETTE["surface"])
        sel_row.pack(pady=(2, 10))
        self.timer_tab_btns: dict[str, PillButton] = {}
        for key, lbl in [("eye", "Eye Break"), ("posture", "Posture Check"), ("wind_down", "Wind-Down")]:
            b = PillButton(
                sel_row, text=lbl, command=lambda k=key: self._select_timer_target(k),
                bg_color=PALETTE["surface_alt"], hover_color=PALETTE["surface_hi"],
                fg_color=PALETTE["muted"], outer_bg=PALETTE["surface"], width=124, height=34
            )
            b.pack(side="left", padx=4)
            self.timer_tab_btns[key] = b

        self.lbl_wheel_hint = tk.Label(
            wi, text="Scroll, drag, or tap numbers to customize your timer",
            bg=PALETTE["surface"], fg=PALETTE["muted"], font=("Segoe UI", 9)
        )
        self.lbl_wheel_hint.pack(pady=(0, 6))

        self.time_wheel = TimeWheelPicker(
            wi,
            total_seconds=self.state["timer"]["threshold_seconds"],
            presets=[600, 900, 1800],
            bg_color=PALETTE["surface"],
            width=440,
            height=300,
        )
        self.time_wheel.pack(fill="both", expand=True, pady=(4, 10))

        act_wrap = tk.Frame(wi, bg=PALETTE["surface"])
        act_wrap.pack(pady=(2, 4))
        bar = tk.Canvas(act_wrap, width=260, height=44, bg=PALETTE["surface"], highlightthickness=0)
        bar.pack()
        draw_rounded_rect(bar, 1, 1, 259, 43, radius=21, fill=PALETTE["surface_alt"], outline="")
        bar.create_line(130, 13, 130, 31, fill=PALETTE["border"], width=1.2)

        rst_lbl = tk.Label(bar, text="Default", bg=PALETTE["surface_alt"], fg=PALETTE["text"], font=("Segoe UI", 10, "bold"), cursor="hand2")
        apl_lbl = tk.Label(bar, text="Apply Timer", bg=PALETTE["surface_alt"], fg=PALETTE["mint_soft"], font=("Segoe UI", 10, "bold"), cursor="hand2")
        rst_lbl.bind("<Button-1>", lambda _e: self._reset_active_timer_wheel())
        apl_lbl.bind("<Button-1>", lambda _e: self._apply_active_timer_wheel())
        bar.create_window(65, 22, window=rst_lbl)
        bar.create_window(195, 22, window=apl_lbl)

        info_card = RoundedCard(page, bg_color=PALETTE["surface"], radius=24, height=520)
        info_card.grid(row=0, column=1, sticky="nsew", padx=(8, 0), pady=(0, 12))
        ii = info_card.inner

        tk.Label(ii, text="Active reminder intervals", bg=PALETTE["surface"], fg=PALETTE["text"], font=("Segoe UI", 12, "bold")).pack(anchor="w", pady=(0, 12))
        self.lbl_sum_eye = self._stat_line(ii, "Eye break reminder", "00:20:00")
        self.lbl_sum_posture = self._stat_line(ii, "Posture correction reminder", "00:45:00")
        self.lbl_sum_wind = self._stat_line(ii, "Pre-bed wind-down buffer", "00:45:00")

        tk.Label(ii, text="Posture correction checklist", bg=PALETTE["surface"], fg=PALETTE["mint_soft"], font=("Segoe UI", 10, "bold")).pack(anchor="w", pady=(20, 8))
        box = tk.Frame(ii, bg=PALETTE["surface_alt"], padx=14, pady=12, highlightbackground=PALETTE["sage"], highlightthickness=1)
        box.pack(fill="x", pady=(0, 16))
        for item in POSTURE_CHECKLIST:
            tk.Label(box, text=item, bg=PALETTE["surface_alt"], fg=PALETTE["text"], font=("Segoe UI", 9), anchor="w", justify="left").pack(fill="x", pady=3)

        btn_row = tk.Frame(ii, bg=PALETTE["surface"])
        btn_row.pack(fill="x", pady=(4, 0))
        PillButton(
            btn_row, text="Start Posture Reset", command=lambda: self._open_posture_modal(auto_start=True),
            bg_color=PALETTE["sage"], hover_color=PALETTE["mint_soft"], fg_color="#0a1c14",
            outer_bg=PALETTE["surface"], width=158, height=36
        ).pack(side="left", padx=(0, 8))
        PillButton(
            btn_row, text="Start Eye Rest", command=lambda: self._open_break_modal(auto_start=True),
            bg_color=PALETTE["surface_alt"], hover_color=PALETTE["surface_hi"], fg_color=PALETTE["text"],
            outer_bg=PALETTE["surface"], width=136, height=36
        ).pack(side="left")

        self._select_timer_target("eye")

    def _select_timer_target(self, target: str) -> None:
        self.active_timer_target = target
        t = self.state["timer"]
        if target == "eye":
            sec = int(t["threshold_seconds"])
            presets = [600, 1200, 1800]
            hint = "Customize your continuous screen eye-break interval (HH:MM:SS)"
        elif target == "posture":
            sec = int(t["posture_threshold_seconds"])
            presets = [1800, 2700, 3600]
            hint = "Customize your elongated screen posture-check interval (HH:MM:SS)"
        else:
            sec = int(self.state["preferences"]["wind_down_minutes"]) * 60
            presets = [1800, 2700, 3600]
            hint = "Customize your pre-bed screen cutoff wind-down buffer (HH:MM:SS)"

        self.lbl_wheel_hint.config(text=hint)
        self.time_wheel.set_total_seconds(sec, presets=presets)
        for k, btn in self.timer_tab_btns.items():
            if k == target:
                btn.set_colors(PALETTE["sage"], PALETTE["sage"], "#0a1c14")
            else:
                btn.set_colors(PALETTE["surface_alt"], PALETTE["surface_hi"], PALETTE["muted"])

    def _reset_active_timer_wheel(self) -> None:
        defaults = {"eye": 1200, "posture": 2700, "wind_down": 2700}
        self.time_wheel.set_total_seconds(defaults[self.active_timer_target])

    def _apply_active_timer_wheel(self) -> None:
        chosen = max(10, self.time_wheel.get_total_seconds())
        t = self.state["timer"]
        if self.active_timer_target == "eye":
            clear_widget_sample_data(self.state, "eye_timer")
            t["threshold_seconds"] = chosen
            t["threshold_minutes"] = max(1, round(chosen / 60))
            t["alert_shown_for_cycle"] = False
        elif self.active_timer_target == "posture":
            clear_widget_sample_data(self.state, "posture_timer")
            t["posture_threshold_seconds"] = chosen
            t["posture_threshold_minutes"] = max(1, round(chosen / 60))
            t["posture_alert_shown_for_cycle"] = False
        else:
            self.state["preferences"]["wind_down_minutes"] = max(5, round(chosen / 60))
        save_state(self.state)
        self._refresh_all()

    # -------------------------------------------------------------------------
    # Rendering & Drawing
    # -------------------------------------------------------------------------
    def _draw_eye_bar(self) -> None:
        t = self.state["timer"]
        c = self.eye_bar_canvas
        c.delete("all")
        w = c.winfo_width()
        h = c.winfo_height()
        if w < 10 or h < 2:
            return
        draw_rounded_rect(c, 0, 0, w, h, radius=h / 2.0, fill=PALETTE["surface_alt"], outline="")
        ratio = min(1.0, t["continuous_seconds"] / max(1, t["threshold_seconds"]))
        fill_col = PALETTE["soft_coral"] if ratio >= 1.0 else PALETTE["sage"]
        if ratio > 0:
            draw_rounded_rect(c, 0, 0, max(h, int(w * ratio)), h, radius=h / 2.0, fill=fill_col, outline="")

    def _draw_posture_bar(self) -> None:
        t = self.state["timer"]
        c = self.posture_bar_canvas
        c.delete("all")
        w = c.winfo_width()
        h = c.winfo_height()
        if w < 10 or h < 2:
            return
        draw_rounded_rect(c, 0, 0, w, h, radius=h / 2.0, fill="#183b2b", outline="")
        if not t["posture_enabled"]:
            return
        ratio = min(1.0, t["posture_seconds"] / max(1, t["posture_threshold_seconds"]))
        fill_col = "#fef3c7" if ratio >= 1.0 else PALETTE["mist"]
        if ratio > 0:
            draw_rounded_rect(c, 0, 0, max(h, int(w * ratio)), h, radius=h / 2.0, fill=fill_col, outline="")

    def _draw_correlation_chart(self) -> None:
        c = self.chart_canvas
        c.delete("all")
        w = c.winfo_width()
        h = c.winfo_height()
        if w < 100 or h < 70:
            return

        m = compute_metrics(self.state)
        sample_flags = self.state.get("sample_data", {})
        hide_sample_sleep = (not sample_flags.get("screen")) and bool(sample_flags.get("sleep"))
        if hide_sample_sleep:
            screen_dates = sorted({sc["date"] for sc in self.state.get("screen_logs", [])})
            dates = screen_dates[-7:] if screen_dates else [get_offset_date_str(0)]
            sleep_vals = [0.0 for _ in dates]
        else:
            dates = m["dates"]
            sleep_by_date = {s["date"]: calc_sleep_duration_hours(s["bedtime"], s["waketime"]) for s in self.state["sleep_logs"]}
            sleep_vals = [sleep_by_date.get(d, 0.0) for d in dates]
        screen_vals = [round(m["screen_by_date"].get(d, 0) / 60.0, 2) for d in dates]

        pad_l, pad_r, pad_t, pad_b = 36, 18, 12, 24
        plot_w = w - pad_l - pad_r
        plot_h = h - pad_t - pad_b
        max_y = max(10.0, max(sleep_vals + screen_vals + [8.0]))

        for step in range(0, int(max_y) + 1, 2):
            y = pad_t + plot_h - (step / max_y) * plot_h
            c.create_line(pad_l, y, w - pad_r, y, fill=PALETTE["border"], dash=(2, 3))
            c.create_text(pad_l - 8, y, text=f"{step}h", fill=PALETTE["muted"], font=("Segoe UI", 8), anchor="e")

        n = max(1, len(dates))
        slot = plot_w / n
        line_pts = []
        for idx, d in enumerate(dates):
            cx = pad_l + slot * idx + slot / 2
            sh = (sleep_vals[idx] / max_y) * plot_h
            bw = min(28, slot * 0.44)
            if sh > 2:
                draw_rounded_rect(c, cx - bw / 2, pad_t + plot_h - sh, cx + bw / 2, pad_t + plot_h, radius=6, fill=PALETTE["sage"], outline="")
            c.create_text(cx, h - 10, text=short_date_label(d).split(",")[0], fill=PALETTE["muted"], font=("Segoe UI", 8))
            sy = pad_t + plot_h - (screen_vals[idx] / max_y) * plot_h
            line_pts.append((cx, sy))

        for i in range(len(line_pts) - 1):
            c.create_line(line_pts[i][0], line_pts[i][1], line_pts[i + 1][0], line_pts[i + 1][1], fill=PALETTE["mist"], width=2.5)
        for px, py in line_pts:
            c.create_oval(px - 4, py - 4, px + 4, py + 4, fill=PALETTE["mist"], outline=PALETTE["surface"], width=1.5)

    def _refresh_timer_ui(self) -> None:
        t = self.state["timer"]
        formatted = format_duration_sec(t["continuous_seconds"])
        self.mini_timer_pill.set_text(formatted)
        self.lbl_activity_timer.config(text=formatted)
        self.toggle_btn.set_text("Pause" if t["running"] else "Resume")

        threshold_sec = max(1, int(t["threshold_seconds"]))
        posture_thresh_sec = max(1, int(t["posture_threshold_seconds"]))
        posture_due = t["posture_enabled"] and t["posture_seconds"] >= posture_thresh_sec

        rem_eye = threshold_sec - t["continuous_seconds"]
        if not t["running"]:
            self.live_status_lbl.config(text="● PAUSED", fg=PALETTE["muted"])
            self.lbl_activity_sub.config(text="Session paused", fg=PALETTE["muted"])
        elif rem_eye <= 0:
            self.live_status_lbl.config(text="● EYE BREAK DUE", fg=PALETTE["soft_coral"])
            self.lbl_activity_sub.config(text="Eye break recommended now!", fg=PALETTE["soft_coral"])
        elif posture_due:
            self.live_status_lbl.config(text="● POSTURE DUE", fg=PALETTE["mint_soft"])
            self.lbl_activity_sub.config(text=f"{format_duration_sec(rem_eye)} until eye break", fg=PALETTE["muted"])
        else:
            self.live_status_lbl.config(text="● LIVE", fg=PALETTE["mint_soft"])
            self.lbl_activity_sub.config(text=f"{format_duration_sec(rem_eye)} until eye break", fg=PALETTE["muted"])

        self.btn_eye_preset.set_text(f"Eye: {format_duration_sec(threshold_sec)}")
        self.btn_posture_preset.set_text(f"Posture: {format_duration_sec(posture_thresh_sec)}")
        self.lbl_sum_eye.config(text=format_duration_sec(threshold_sec))
        self.lbl_sum_posture.config(text=format_duration_sec(posture_thresh_sec))
        wind_sec = int(self.state["preferences"]["wind_down_minutes"]) * 60
        self.lbl_sum_wind.config(text=format_duration_sec(wind_sec))
        self.btn_wind_custom.set_text(f"Wind-down: {format_duration_sec(wind_sec)}  (Customize)")

        if not t["posture_enabled"]:
            self.lbl_posture_status.config(text="Posture reminder paused")
        else:
            p_rem = posture_thresh_sec - t["posture_seconds"]
            if p_rem > 0:
                self.lbl_posture_status.config(
                    text=f"{format_duration_sec(t['posture_seconds'])} / {format_duration_sec(posture_thresh_sec)}  ·  {math.ceil(p_rem / 60)}m left"
                )
            else:
                self.lbl_posture_status.config(text=f"{t['posture_seconds'] // 60}m elapsed — Time to straighten up!")

        sample_flags = self.state.get("sample_data", {})
        self.lbl_breaks.config(text=str(t["breaks_today"]))
        self.lbl_posture_checks.config(text=str(t["posture_checks_today"]))
        eye_mins = t["continuous_seconds"] // 60
        posture_mins = 0 if (not sample_flags.get("eye_timer") and sample_flags.get("posture_timer")) else (t["posture_seconds"] // 60)
        live_streak = max(t["longest_streak_minutes"], eye_mins, posture_mins)
        self.lbl_streak.config(text=f"{live_streak}m")

        m = compute_metrics(self.state)
        include_live_mins = (not sample_flags.get("eye_timer")) or bool(sample_flags.get("screen"))
        total_today = m["today_logged_mins"] + (eye_mins if include_live_mins else 0)
        self.lbl_today_screen.config(text=f"Today: {format_hours_mins(total_today / 60.0)}")

        if t["continuous_seconds"] >= threshold_sec:
            mins = t["continuous_seconds"] // 60
            self.banner_lbl.config(text=f"Continuous screen use: {mins}m — Take a 20-second eye rest.")
            if not self.banner_frame.winfo_ismapped():
                self.banner_frame.pack(fill="x", pady=(0, 6))
        elif self.banner_frame.winfo_ismapped():
            self.banner_frame.pack_forget()

        if posture_due:
            p_mins = t["posture_seconds"] // 60
            self.posture_banner_lbl.config(text=f"Elongated screen time: {p_mins}m — Check your neck, back & shoulders.")
            if not self.posture_banner_frame.winfo_ismapped():
                self.posture_banner_frame.pack(fill="x", pady=(0, 6))
        elif self.posture_banner_frame.winfo_ismapped():
            self.posture_banner_frame.pack_forget()

        self._draw_eye_bar()
        self._draw_posture_bar()

    def _refresh_all(self) -> None:
        m = compute_metrics(self.state)
        self.sound_pill.set_text(f"Sound: {'ON' if self.state['sound_enabled'] else 'OFF'}")
        self._refresh_timer_ui()

        self.lbl_hero_score.config(text=str(m["health_score"]))
        self.lbl_hero_desc.config(
            text=(
                f"7-day avg sleep {format_hours_mins(m['avg_sleep_hours'])}  ·  "
                f"Avg screen {format_hours_mins(m['avg_screen_hours'])}  ·  "
                f"Screens off at {minutes_to_12h(m['screens_off_mins'])}"
            )
        )

        self.lbl_sleep_tile_window.config(text=f"{minutes_to_12h(m['rec_bed_mins'])} – {minutes_to_12h(m['wake_mins'])}")
        self.lbl_sleep_tile_meta.config(
            text=f"7-day avg: {format_hours_mins(m['avg_sleep_hours'])}  ·  Pre-bed screen: {m['avg_pre_bed']}m"
        )
        self.lbl_consistency.config(text=f"{m['consistency_score']}%")

        if m["insights"]:
            _tone, headline, body = m["insights"][0]
            self.lbl_calm_headline.config(text=headline)
            self.lbl_calm_body.config(text=body)

        sample_flags = self.state.get("sample_data", {})
        sleep_sample_suffix = "  ·  Sample data" if sample_flags.get("sleep") else ""
        self.lbl_sleep_history_hdr.config(text=f"Recorded sleep history{sleep_sample_suffix}")

        self.sleep_tree.delete(*self.sleep_tree.get_children())
        for s in sorted(self.state["sleep_logs"], key=lambda x: x["date"], reverse=True):
            hrs = calc_sleep_duration_hours(s["bedtime"], s["waketime"])
            window = f"{minutes_to_12h(time_str_to_minutes(s['bedtime']))} – {minutes_to_12h(time_str_to_minutes(s['waketime']))}"
            self.sleep_tree.insert("", "end", iid=s["id"], values=(short_date_label(s["date"]), window, format_hours_mins(hrs), f"{s['pre_bed_screen']}m", f"{s['quality']}/5"))

        self.screen_tree.delete(*self.screen_tree.get_children())
        total_mins = 0
        for sc in sorted(self.state["screen_logs"], key=lambda x: x["date"], reverse=True):
            total_mins += int(sc["minutes"])
            self.screen_tree.insert("", "end", iid=sc["id"], values=(short_date_label(sc["date"]), sc["category"], sc["period"], format_hours_mins(sc["minutes"] / 60.0)))
        screen_sample_suffix = "  ·  Sample data" if sample_flags.get("screen") else ""
        self.lbl_screen_summary.config(text=f"Logged screen sessions{screen_sample_suffix}  (Total: {format_hours_mins(total_mins / 60.0)})")

        for child in self.cycles_frame.winfo_children():
            child.destroy()
        for col, (count, hrs, tag) in enumerate([(4, 6.0, "Minimum"), (5, 7.5, "Optimal"), (6, 9.0, "Deep Rest")]):
            self.cycles_frame.columnconfigure(col, weight=1)
            bed = minutes_to_12h(m["wake_mins"] - hrs * 60 - 15)
            selected = abs(float(self.state["preferences"]["target_sleep_hours"]) - hrs) < 0.3
            bg = PALETTE["sage"] if selected else PALETTE["surface_alt"]
            fg_top = "#0e291d" if selected else PALETTE["muted"]
            fg_main = "#081710" if selected else "#ffffff"
            card = tk.Frame(self.cycles_frame, bg=bg, padx=12, pady=10)
            card.grid(row=0, column=col, sticky="nsew", padx=(0 if col == 0 else 8, 0))
            tk.Label(card, text=f"{count} Cycles · {hrs}h ({tag})", bg=bg, fg=fg_top, font=("Segoe UI", 8, "bold")).pack(anchor="w")
            tk.Label(card, text=bed, bg=bg, fg=fg_main, font=("Segoe UI", 14, "bold")).pack(anchor="w", pady=(4, 0))

        for child in self.routine_frame.winfo_children():
            child.destroy()
        routine_steps = [
            (minutes_to_12h(m["screens_off_mins"] - 30), "Dim displays & enable warm night shift"),
            (minutes_to_12h(m["screens_off_mins"]), f"Screens off ({m['wind_down_total']}m screen-free buffer)"),
            (minutes_to_12h(m["rec_bed_mins"]), f"Lights out ({format_hours_mins(self.state['preferences']['target_sleep_hours'])})"),
            (minutes_to_12h(m["wake_mins"]), "Target wake-up & natural daylight"),
        ]
        for tm, desc in routine_steps:
            row = tk.Frame(self.routine_frame, bg=PALETTE["surface_alt"], padx=10, pady=6)
            row.pack(fill="x", pady=(0, 5))
            tk.Label(row, text=tm, bg=PALETTE["surface_alt"], fg=PALETTE["mint_soft"], font=("Consolas", 9, "bold"), width=10, anchor="w").pack(side="left")
            tk.Label(row, text=desc, bg=PALETTE["surface_alt"], fg=PALETTE["text"], font=("Segoe UI", 9)).pack(side="left")

        for child in self.coach_insights_box.winfo_children():
            child.destroy()
        tone_colors = {
            "MINT": PALETTE["mint_soft"],
            "MOSS": PALETTE["moss"],
            "SAGE": PALETTE["sage"],
            "CORAL": PALETTE["soft_coral"],
        }
        for tone, title, body in m["insights"]:
            accent = tone_colors.get(tone, PALETTE["sage"])
            box = tk.Frame(self.coach_insights_box, bg=PALETTE["surface_alt"], padx=10, pady=8, highlightbackground=accent, highlightthickness=1)
            box.pack(fill="x", pady=(0, 8))
            tk.Label(box, text=title, bg=PALETTE["surface_alt"], fg=accent, font=("Segoe UI", 9, "bold"), anchor="w").pack(fill="x")
            tk.Label(box, text=body, bg=PALETTE["surface_alt"], fg=PALETTE["text"], font=("Segoe UI", 8), wraplength=420, justify="left", anchor="w").pack(fill="x", pady=(2, 0))

        self._draw_correlation_chart()
        self.root.after(20, self._sync_scroll_region)

    # -------------------------------------------------------------------------
    # Actions & Live Timer Loop
    # -------------------------------------------------------------------------
    def _has_active_modal(self) -> bool:
        return self.break_modal is not None or self.posture_modal is not None

    def _tick_timer(self) -> None:
        t = self.state["timer"]
        if t["running"]:
            t["continuous_seconds"] += 1
            if t["posture_enabled"]:
                t["posture_seconds"] += 1

            if (
                check_reminder_due(
                    t["continuous_seconds"],
                    t["threshold_seconds"],
                    t["snooze_until_seconds"],
                    t["alert_shown_for_cycle"],
                )
                and not self._has_active_modal()
            ):
                t["alert_shown_for_cycle"] = True
                self._open_break_modal()
            elif (
                check_reminder_due(
                    t["posture_seconds"],
                    t["posture_threshold_seconds"],
                    t["posture_snooze_until_seconds"],
                    t["posture_alert_shown_for_cycle"],
                    enabled=t["posture_enabled"],
                )
                and not self._has_active_modal()
            ):
                t["posture_alert_shown_for_cycle"] = True
                self._open_posture_modal()

            if t["continuous_seconds"] % 15 == 0:
                save_state(self.state)
            self._refresh_timer_ui()
        self.timer_job = self.root.after(1000, self._tick_timer)

    def _toggle_timer(self) -> None:
        self.state["timer"]["running"] = not self.state["timer"]["running"]
        save_state(self.state)
        self._refresh_timer_ui()

    def _toggle_sound(self) -> None:
        self.state["sound_enabled"] = not self.state["sound_enabled"]
        save_state(self.state)
        self.sound_pill.set_text(f"Sound: {'ON' if self.state['sound_enabled'] else 'OFF'}")

    def _on_posture_toggle(self) -> None:
        self.state["timer"]["posture_enabled"] = bool(self.posture_enabled_var.get())
        self.state["timer"]["posture_alert_shown_for_cycle"] = False
        save_state(self.state)
        self._refresh_timer_ui()

    def _fast_forward_15m(self) -> None:
        t = self.state["timer"]
        t["continuous_seconds"] += 15 * 60
        if t["posture_enabled"]:
            t["posture_seconds"] += 15 * 60
        save_state(self.state)
        self._refresh_timer_ui()
        if (
            t["posture_enabled"]
            and t["posture_seconds"] >= t["posture_threshold_seconds"]
            and not t["posture_alert_shown_for_cycle"]
            and not self._has_active_modal()
        ):
            t["posture_alert_shown_for_cycle"] = True
            self._open_posture_modal()
        elif t["continuous_seconds"] >= t["threshold_seconds"] and not self._has_active_modal():
            t["alert_shown_for_cycle"] = True
            self._open_break_modal()

    def _complete_break_reset(self) -> None:
        clear_widget_sample_data(self.state, "eye_timer")
        t = self.state["timer"]
        t["longest_streak_minutes"] = max(t["longest_streak_minutes"], t["continuous_seconds"] // 60)
        t["continuous_seconds"] = 0
        t["breaks_today"] += 1
        t["alert_shown_for_cycle"] = False
        t["snooze_until_seconds"] = 0
        save_state(self.state)
        self._refresh_timer_ui()

    def _complete_posture_reset(self) -> None:
        clear_widget_sample_data(self.state, "posture_timer")
        t = self.state["timer"]
        if not self.state.get("sample_data", {}).get("eye_timer"):
            t["longest_streak_minutes"] = max(t["longest_streak_minutes"], t["posture_seconds"] // 60)
        t["posture_seconds"] = 0
        t["posture_checks_today"] += 1
        t["posture_alert_shown_for_cycle"] = False
        t["posture_snooze_until_seconds"] = 0
        save_state(self.state)
        self._refresh_timer_ui()

    def _snooze_reminder(self) -> None:
        t = self.state["timer"]
        t["snooze_until_seconds"] = t["continuous_seconds"] + 600
        t["alert_shown_for_cycle"] = False
        if self.banner_frame.winfo_ismapped():
            self.banner_frame.pack_forget()
        self._close_break_modal()
        save_state(self.state)

    def _snooze_posture_reminder(self) -> None:
        t = self.state["timer"]
        t["posture_snooze_until_seconds"] = t["posture_seconds"] + 900
        t["posture_alert_shown_for_cycle"] = False
        if self.posture_banner_frame.winfo_ismapped():
            self.posture_banner_frame.pack_forget()
        self._close_posture_modal()
        save_state(self.state)

    def _open_break_modal(self, auto_start: bool = False) -> None:
        if self._has_active_modal():
            return
        if self.state["sound_enabled"]:
            self.root.bell()

        modal = tk.Toplevel(self.root)
        self.break_modal = modal
        modal.title("Eye Break Reminder")
        modal.geometry("420x250")
        modal.configure(bg=PALETTE["surface"])
        modal.transient(self.root)
        modal.grab_set()
        modal.protocol("WM_DELETE_WINDOW", self._close_break_modal)

        mins = max(1, self.state["timer"]["continuous_seconds"] // 60)
        tk.Label(modal, text="Time for an Eye Break", bg=PALETTE["surface"], fg=PALETTE["mint_soft"], font=("Segoe UI", 14, "bold")).pack(pady=(20, 6))
        tk.Label(
            modal,
            text=f"Continuous screen use: {mins} minute(s).\nLook 20 feet away for 20 seconds to relax your eyes.",
            bg=PALETTE["surface"], fg=PALETTE["text"], font=("Segoe UI", 10), justify="center"
        ).pack(padx=18, pady=(0, 14))

        self.rest_lbl = tk.Label(modal, text="", bg=PALETTE["surface"], fg=PALETTE["sage"], font=("Consolas", 22, "bold"))
        self.rest_lbl.pack(pady=(0, 10))

        self.modal_btns = tk.Frame(modal, bg=PALETTE["surface"])
        self.modal_btns.pack(pady=(4, 14))
        PillButton(
            self.modal_btns, text="Start 20s Eye Rest", command=self._start_guided_rest,
            bg_color=PALETTE["sage"], hover_color=PALETTE["mint_soft"], fg_color="#0a1c14",
            outer_bg=PALETTE["surface"], width=148, height=36
        ).pack(side="left", padx=6)
        PillButton(
            self.modal_btns, text="Snooze 10m", command=self._snooze_reminder,
            bg_color=PALETTE["surface_alt"], hover_color=PALETTE["surface_hi"], fg_color=PALETTE["text"],
            outer_bg=PALETTE["surface"], width=116, height=36
        ).pack(side="left", padx=6)

        if auto_start:
            self._start_guided_rest()

    def _start_guided_rest(self) -> None:
        self.modal_btns.pack_forget()
        self._countdown_rest(20)

    def _countdown_rest(self, seconds_left: int) -> None:
        if self.break_modal is None:
            return
        if seconds_left <= 0:
            self._complete_break_reset()
            self._close_break_modal()
            return
        self.rest_lbl.config(text=f"{seconds_left}s")
        self.rest_countdown_job = self.root.after(1000, lambda: self._countdown_rest(seconds_left - 1))

    def _close_break_modal(self) -> None:
        if self.rest_countdown_job is not None:
            self.root.after_cancel(self.rest_countdown_job)
            self.rest_countdown_job = None
        if self.break_modal is not None:
            self.break_modal.destroy()
            self.break_modal = None

    def _open_posture_modal(self, auto_start: bool = False) -> None:
        if self._has_active_modal():
            return
        if self.state["sound_enabled"]:
            self.root.bell()

        modal = tk.Toplevel(self.root)
        self.posture_modal = modal
        modal.title("Posture Correction Reminder")
        modal.geometry("470x365")
        modal.configure(bg=PALETTE["surface"])
        modal.transient(self.root)
        modal.grab_set()
        modal.protocol("WM_DELETE_WINDOW", self._close_posture_modal)

        mins = max(1, self.state["timer"]["posture_seconds"] // 60)
        tk.Label(
            modal, text="Posture Check — Elongated Screen Use",
            bg=PALETTE["surface"], fg=PALETTE["mint_soft"], font=("Segoe UI", 14, "bold")
        ).pack(pady=(18, 4))
        tk.Label(
            modal,
            text=f"You've been at your screen for {mins} minute(s) since your last posture reset.",
            bg=PALETTE["surface"], fg=PALETTE["muted"], font=("Segoe UI", 9), justify="center"
        ).pack(padx=18, pady=(0, 10))

        checklist_box = tk.Frame(
            modal, bg=PALETTE["surface_alt"], padx=14, pady=10,
            highlightbackground=PALETTE["sage"], highlightthickness=1
        )
        checklist_box.pack(fill="x", padx=20, pady=(0, 10))
        for item in POSTURE_CHECKLIST:
            tk.Label(
                checklist_box, text=item, bg=PALETTE["surface_alt"], fg=PALETTE["text"],
                font=("Segoe UI", 9), anchor="w", justify="left"
            ).pack(fill="x", pady=2)

        self.posture_countdown_lbl = tk.Label(
            modal, text="", bg=PALETTE["surface"], fg=PALETTE["sage"],
            font=("Consolas", 20, "bold")
        )
        self.posture_countdown_lbl.pack(pady=(2, 6))

        self.posture_modal_btns = tk.Frame(modal, bg=PALETTE["surface"])
        self.posture_modal_btns.pack(pady=(4, 14))
        PillButton(
            self.posture_modal_btns, text="Start 30s Stretch", command=self._start_guided_posture,
            bg_color=PALETTE["sage"], hover_color=PALETTE["mint_soft"], fg_color="#0a1c14",
            outer_bg=PALETTE["surface"], width=136, height=36
        ).pack(side="left", padx=5)
        PillButton(
            self.posture_modal_btns, text="Posture Corrected", command=self._finish_posture_now,
            bg_color="#18362a", hover_color="#224c3b", fg_color=PALETTE["mint_soft"],
            outer_bg=PALETTE["surface"], width=136, height=36
        ).pack(side="left", padx=5)
        PillButton(
            self.posture_modal_btns, text="Snooze 15m", command=self._snooze_posture_reminder,
            bg_color=PALETTE["surface_alt"], hover_color=PALETTE["surface_hi"], fg_color=PALETTE["text"],
            outer_bg=PALETTE["surface"], width=102, height=36
        ).pack(side="left", padx=5)

        if auto_start:
            self._start_guided_posture()

    def _start_guided_posture(self) -> None:
        self.posture_modal_btns.pack_forget()
        self._countdown_posture(30)

    def _countdown_posture(self, seconds_left: int) -> None:
        if self.posture_modal is None:
            return
        if seconds_left <= 0:
            self._complete_posture_reset()
            self._close_posture_modal()
            return
        self.posture_countdown_lbl.config(text=f"{seconds_left}s")
        self.posture_countdown_job = self.root.after(1000, lambda: self._countdown_posture(seconds_left - 1))

    def _finish_posture_now(self) -> None:
        self._complete_posture_reset()
        self._close_posture_modal()

    def _close_posture_modal(self) -> None:
        if self.posture_countdown_job is not None:
            self.root.after_cancel(self.posture_countdown_job)
            self.posture_countdown_job = None
        if self.posture_modal is not None:
            self.posture_modal.destroy()
            self.posture_modal = None

    def _on_dial_changed(self, bedtime_str: str, waketime_str: str) -> None:
        self.sl_bed.set(bedtime_str)
        self.sl_wake.set(waketime_str)

    def _cycle_sleep_date(self) -> None:
        options = [
            (get_offset_date_str(0), "Today"),
            (get_offset_date_str(1), "Yesterday"),
            (get_offset_date_str(2), short_date_label(get_offset_date_str(2))),
        ]
        cur = self.sl_date.get()
        idx = next((i for i, (d, _lbl) in enumerate(options) if d == cur), 0)
        next_d, next_lbl = options[(idx + 1) % len(options)]
        self.sl_date.set(next_d)
        self.dial_date_pill.set_text(next_lbl)

    def _reset_sleep_dial(self) -> None:
        self.sl_date.set(get_offset_date_str(0))
        self.dial_date_pill.set_text("Today")
        self.sl_bed.set("23:15")
        self.sl_wake.set("06:45")
        self.sleep_dial.set_times("23:15", "06:45")

    def _add_sleep_log(self) -> None:
        try:
            datetime.strptime(self.sl_date.get().strip(), "%Y-%m-%d")
            qual = max(1, min(5, int(self.sl_qual.get())))
            pre = max(0, int(self.sl_prebed.get()))
        except ValueError:
            messagebox.showerror("Invalid Input", "Please enter a valid quality (1–5) and pre-bed minutes.")
            return
        clear_widget_sample_data(self.state, "sleep")
        bed_str, wake_str = self.sleep_dial.get_times()
        self.state["sleep_logs"].append({
            "id": f"sl-{int(time.time() * 1000)}",
            "date": self.sl_date.get().strip(),
            "bedtime": bed_str,
            "waketime": wake_str,
            "quality": qual,
            "pre_bed_screen": pre,
            "is_sample": False,
        })
        save_state(self.state)
        self._refresh_all()

    def _delete_sleep_log(self) -> None:
        sel = self.sleep_tree.selection()
        if not sel:
            return
        self.state["sleep_logs"] = [s for s in self.state["sleep_logs"] if s["id"] not in sel]
        save_state(self.state)
        self._refresh_all()

    def _add_screen_log(self) -> None:
        try:
            datetime.strptime(self.sc_date.get().strip(), "%Y-%m-%d")
            mins = max(1, int(self.sc_mins.get()))
        except ValueError:
            messagebox.showerror("Invalid Input", "Please enter a valid date (YYYY-MM-DD) and duration in minutes.")
            return
        clear_widget_sample_data(self.state, "screen")
        self.state["screen_logs"].append({
            "id": f"sc-{int(time.time() * 1000)}",
            "date": self.sc_date.get().strip(),
            "category": self.sc_cat.get(),
            "minutes": mins,
            "period": self.sc_period.get(),
            "is_sample": False,
        })
        save_state(self.state)
        self._refresh_all()

    def _delete_screen_log(self) -> None:
        sel = self.screen_tree.selection()
        if not sel:
            return
        self.state["screen_logs"] = [s for s in self.state["screen_logs"] if s["id"] not in sel]
        save_state(self.state)
        self._refresh_all()

    def _apply_preferences(self) -> None:
        self.state["preferences"]["wake_time"] = self.pref_wake.get().strip() or "06:45"
        self.state["preferences"]["target_sleep_hours"] = float(self.pref_target.get())
        save_state(self.state)
        self._refresh_all()

    def _export_json(self) -> None:
        path = filedialog.asksaveasfilename(
            defaultextension=".json",
            filetypes=[("JSON files", "*.json")],
            initialfile=f"vitalrhythm-backup-{get_offset_date_str(0)}.json",
        )
        if path:
            save_state(self.state, Path(path))
            messagebox.showinfo("Exported", f"Saved backup to:\n{path}")

    def _reset_sample(self) -> None:
        self.state = create_default_state()
        self.pref_wake.set(self.state["preferences"]["wake_time"])
        self.pref_target.set(float(self.state["preferences"]["target_sleep_hours"]))
        self.posture_enabled_var.set(bool(self.state["timer"]["posture_enabled"]))
        self._reset_sleep_dial()
        self._select_timer_target(self.active_timer_target)
        save_state(self.state)
        self._refresh_all()

    def _on_close(self) -> None:
        if self.timer_job is not None:
            self.root.after_cancel(self.timer_job)
        if self.rest_countdown_job is not None:
            self.root.after_cancel(self.rest_countdown_job)
        if self.posture_countdown_job is not None:
            self.root.after_cancel(self.posture_countdown_job)
        save_state(self.state)
        self.root.destroy()


def main() -> None:
    if tk is None:
        raise SystemExit(
            "Tkinter is required for the desktop UI. "
            "On Debian/Ubuntu install it with: sudo apt install python3-tk"
        )
    root = tk.Tk()
    VitalRhythmApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
