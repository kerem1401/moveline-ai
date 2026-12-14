"""Geometry for the dashboard's SVG charts.

Charts are drawn server-side as inline SVG. The page CSP forbids inline style
attributes, so every size here becomes an SVG attribute (x, y, width, height,
path data), which the CSP allows. Values come straight from
queries.capacity_summary(); nothing is estimated or smoothed.
"""

BAR_W = 22        # column width cap (<= 24px)
GAP = 2           # surface gap between stacked segments
RADIUS = 4        # rounded data-end, square at the baseline


def _top_rounded(x: float, y: float, w: float, h: float, r: float) -> str:
    """Path for a rect whose top corners are rounded and bottom is square."""
    r = min(r, h, w / 2)
    return (f"M{x:.1f},{y + h:.1f} V{y + r:.1f} Q{x:.1f},{y:.1f} {x + r:.1f},{y:.1f} "
            f"H{x + w - r:.1f} Q{x + w:.1f},{y:.1f} {x + w:.1f},{y + r:.1f} V{y + h:.1f} Z")


def capacity_columns(days: list[dict], width: int = 720, height: int = 196) -> dict:
    """Stacked columns per day: booked (bottom), bookable, closed to changes (top).

    Column height is proportional to that day's capacity, on one shared scale.
    """
    pad_l, pad_r, pad_t, pad_b = 52, 8, 10, 58  # bottom: day, date and booked-value rows
    plot_w, plot_h = width - pad_l - pad_r, height - pad_t - pad_b
    top = max((d["capacity"] for d in days), default=0)
    step = 1
    for candidate in (1, 2, 3, 4, 5, 6, 10, 15, 20, 25, 50, 100):
        if top / candidate <= 4:
            step = candidate
            break
    scale_max = max(step * -(-top // step), step)  # round up to a whole step
    ticks = [{"value": v, "y": pad_t + plot_h - plot_h * v / scale_max}
             for v in range(0, scale_max + 1, step)]

    band = plot_w / max(len(days), 1)
    bar_w = min(BAR_W, band * 0.6)
    cols = []
    for i, d in enumerate(days):
        x = pad_l + band * i + (band - bar_w) / 2
        baseline = pad_t + plot_h
        segments = []
        y = baseline
        parts = [("booked", d["booked"]), ("open", d["open"]), ("closed", d["closed"])]
        drawn = [(k, v) for k, v in parts if v > 0]
        for j, (kind, value) in enumerate(drawn):
            h = plot_h * value / scale_max
            seg_top = y - h
            is_last = j == len(drawn) - 1
            inset = GAP if j > 0 else 0  # gap sits below every segment but the first
            seg_h = max(h - inset, 0.5)
            if is_last:
                path = _top_rounded(x, seg_top, bar_w, seg_h, RADIUS)
            else:
                path = f"M{x:.1f},{seg_top:.1f} h{bar_w:.1f} v{seg_h:.1f} h{-bar_w:.1f} Z"
            segments.append({"kind": kind, "value": value, "d": path})
            y = seg_top
        cols.append({
            **d,
            "x": round(x, 1), "w": round(bar_w, 1),
            "cx": round(x + bar_w / 2, 1),
            "hit_x": round(pad_l + band * i, 1), "hit_w": round(band, 1),
            "segments": segments,
        })
    return {
        "width": width, "height": height,
        "plot_top": pad_t, "plot_bottom": pad_t + plot_h,
        "plot_left": pad_l, "plot_right": width - pad_r,
        "label_y": pad_t + plot_h + 17, "sublabel_y": pad_t + plot_h + 31,
        "value_y": pad_t + plot_h + 51, "value_rule_y": pad_t + plot_h + 39,
        "ticks": ticks, "cols": cols,
    }
