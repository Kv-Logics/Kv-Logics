#!/usr/bin/env python3
"""Generate an isometric 3D GitHub contribution skyline SVG (skyline-only view)."""

from __future__ import annotations

import datetime as dt
import json
import math
import os
import re
import sys
import urllib.request
from pathlib import Path

USERNAME = os.environ.get("GITHUB_USERNAME", "Kv-Logics")
OUT_DIR = Path(__file__).resolve().parent.parent / "assets"

MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
WEEKS = 53


def fetch_contributions_graphql(username: str, token: str) -> list[tuple[dt.date, int]]:
    """Fetch last year of daily contributions via GitHub GraphQL API."""
    query = """
    query($login: String!) {
      user(login: $login) {
        contributionsCollection {
          contributionCalendar {
            weeks {
              contributionDays {
                date
                contributionCount
              }
            }
          }
        }
      }
    }
    """
    body = json.dumps({"query": query, "variables": {"login": username}}).encode("utf-8")
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=body,
        headers={
            "Authorization": f"bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": "skyline-svg-generator",
        },
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    weeks = (
        payload.get("data", {})
        .get("user", {})
        .get("contributionsCollection", {})
        .get("contributionCalendar", {})
        .get("weeks", [])
    )
    result: list[tuple[dt.date, int]] = []
    for w in weeks:
        for day in w.get("contributionDays", []):
            result.append((dt.date.fromisoformat(day["date"]), int(day["contributionCount"])))
    result.sort(key=lambda x: x[0])
    return result


def fetch_contributions_html(username: str) -> list[tuple[dt.date, int]]:
    """Fetch live daily contributions directly from github.com/users/<username>/contributions."""
    url = f"https://github.com/users/{username}/contributions"
    req = urllib.request.Request(url, headers={"User-Agent": "skyline-svg-generator"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        html = resp.read().decode("utf-8", "ignore")

    id_to_date: dict[str, dt.date] = {}
    for m in re.finditer(r"<td\b[^>]*>", html):
        tag = m.group(0)
        d_m = re.search(r'data-date="(\d{4}-\d{2}-\d{2})"', tag)
        id_m = re.search(r'id="(contribution-day-component-[^"]+)"', tag)
        if d_m and id_m:
            id_to_date[id_m.group(1)] = dt.date.fromisoformat(d_m.group(1))

    result: list[tuple[dt.date, int]] = []
    for cid, txt in re.findall(r'for="(contribution-day-component-[^"]+)"[^>]*>([^<]+)</tool-tip>', html):
        if cid not in id_to_date:
            continue
        cnt_m = re.match(r"(\d+|No)\s+contribution", txt.strip())
        if cnt_m:
            cnt = 0 if cnt_m.group(1) == "No" else int(cnt_m.group(1))
            result.append((id_to_date[cid], cnt))

    result.sort(key=lambda x: x[0])
    return result


def fetch_contributions(username: str) -> list[tuple[dt.date, int]]:
    """Fetch live daily contributions (GraphQL with token, otherwise live GitHub HTML, fallback jogruber)."""
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if token:
        try:
            res = fetch_contributions_graphql(username, token)
            if res:
                return res
        except Exception:
            pass

    try:
        res = fetch_contributions_html(username)
        if res:
            return res
    except Exception:
        pass

    url = f"https://github-contributions-api.jogruber.de/v4/{username}?y=last"
    req = urllib.request.Request(url, headers={"User-Agent": "skyline-svg-generator"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    items = payload.get("contributions", [])
    result: list[tuple[dt.date, int]] = []
    for it in items:
        d = dt.date.fromisoformat(it["date"])
        result.append((d, int(it.get("count", 0))))
    result.sort(key=lambda x: x[0])
    return result


def hex_to_rgb(h: str) -> tuple[int, int, int]:
    h = h.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def shade(h: str, k: float) -> str:
    r, g, b = hex_to_rgb(h)

    def f(c: int) -> int:
        val = c + (255 - c) * (k - 1.0) if k >= 1.0 else c * k
        return max(0, min(255, round(val)))

    return f"rgb({f(r)},{f(g)},{f(b)})"


def compute_grid(data: list[tuple[dt.date, int]]):
    if not data:
        end_day = dt.date.today()
    else:
        end_day = data[-1][0]
    counts_by_date = dict(data)
    # Sunday = 0 .. Saturday = 6 (Python weekday(): Mon=0..Sun=6)
    last_row = (end_day.weekday() + 1) % 7
    total_cells = (WEEKS - 1) * 7 + last_row + 1
    start = end_day - dt.timedelta(days=total_cells - 1)

    cells = []
    vals = []
    for i in range(total_cells):
        d = start + dt.timedelta(days=i)
        v = counts_by_date.get(d, 0)
        vals.append(v)
        cells.append({"w": i // 7, "d": i % 7, "v": v, "date": d, "lvl": 0})

    nz = sorted(v for v in vals if v > 0)
    def q(f: float) -> int:
        if not nz:
            return 1
        return nz[min(len(nz) - 1, int(len(nz) * f))]

    cut = [q(0.25), q(0.5), q(0.75)]
    for c in cells:
        v = c["v"]
        c["lvl"] = 0 if v <= 0 else 1 if v <= cut[0] else 2 if v <= cut[1] else 3 if v <= cut[2] else 4

    # Streaks
    longest = 0
    run = 0
    for c in cells:
        if c["v"] > 0:
            run += 1
            if run > longest:
                longest = run
        else:
            run = 0

    current = 0
    for c in reversed(cells):
        if c["v"] > 0:
            current += 1
        else:
            break

    best_idx = max(range(len(cells)), key=lambda i: cells[i]["v"]) if cells else 0
    best_cell = cells[best_idx]
    total = sum(vals)
    max_v = max(1, max(vals) if vals else 1)
    return cells, total, longest, current, best_cell, max_v


def render_svg(
    cells: list[dict],
    total: int,
    longest: int,
    current: int,
    best_cell: dict,
    max_v: int,
    dark: bool = False,
) -> str:
    if dark:
        bg = "#0d1117"
        card_border = "#30363d"
        title_col = "#f0f6fc"
        muted_col = "#8b949e"
        chip_bg = "#161b22"
        chip_border = "#30363d"
        chip_text = "#e6edf3"
        ground_col = "#161b22"
        shadow_col = "rgba(0,0,0,0.45)"
        palette = ["#161b22", "#0e4429", "#006d32", "#26a641", "#39d353"]
        accent_col = "#39d353"
        roof_edge = "rgba(255,255,255,0.28)"
    else:
        bg = "#ffffff"
        card_border = "#e5e7eb"
        title_col = "#1d1d1f"
        muted_col = "#6e6e73"
        chip_bg = "#f5f5f7"
        chip_border = "#e5e7eb"
        chip_text = "#1d1d1f"
        ground_col = "#f2f3f5"
        shadow_col = "rgba(0,0,0,0.12)"
        palette = ["#ebedf0", "#b7e4c4", "#6fcf8c", "#2fb35a", "#16803c"]
        accent_col = "#16803c"
        roof_edge = "rgba(255,255,255,0.55)"

    W, H = 960, 460
    chart_x, chart_y, chart_w, chart_h = 24, 72, W - 48, 326

    # Isometric camera matching ContributionSkyline at p = 1, yaw = 0
    a = math.radians(-14.0)
    b = math.radians(52.0)
    ca, sa = math.cos(a), math.sin(a)
    cb, sb = math.cos(b), math.sin(b)
    gx, gy = WEEKS / 2.0, 3.5

    def proj(x: float, y: float, z: float) -> tuple[float, float]:
        X, Y = x - gx, y - gy
        xr = X * ca - Y * sa
        yr = X * sa + Y * ca
        return xr, yr * cb - z * sb

    def depth(x: float, y: float) -> float:
        return (x - gx) * sa + (y - gy) * ca

    z_max = 4.9
    corners = [
        proj(0, 0, 0), proj(WEEKS, 0, 0), proj(0, 7, 0), proj(WEEKS, 7, 0),
        proj(0, 0, z_max), proj(WEEKS, 0, z_max), proj(0, 7, z_max), proj(WEEKS, 7, z_max),
    ]
    x0 = min(p[0] for p in corners)
    x1 = max(p[0] for p in corners)
    y0 = min(p[1] for p in corners)
    y1 = max(p[1] for p in corners)

    pad_l, pad_b = 20, 20
    S = min((chart_w - pad_l - 8) / (x1 - x0), (chart_h - pad_b - 8) / (y1 - y0))
    ox = chart_x + pad_l + (chart_w - pad_l - 8 - (x1 - x0) * S) / 2 - x0 * S
    oy = chart_y + 4 + (chart_h - pad_b - 8 - (y1 - y0) * S) / 2 - y0 * S

    def scr(x: float, y: float, z: float) -> tuple[float, float]:
        u, v = proj(x, y, z)
        return ox + u * S, oy + v * S

    def pts(ps: list[tuple[float, float]]) -> str:
        return " ".join(f"{x:.1f},{y:.1f}" for x, y in ps)

    parts: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" role="img" aria-label="Contribution Skyline for {USERNAME}">',
        "<defs>",
        f'  <filter id="groundShadow" x="-10%" y="-10%" width="120%" height="130%">',
        f'    <feDropShadow dx="0" dy="10" stdDeviation="12" flood-color="{shadow_col}" />',
        "  </filter>",
        "</defs>",
        f'<rect x="0.5" y="0.5" width="{W-1}" height="{H-1}" rx="22" fill="{bg}" stroke="{card_border}" />',
        # Header
        f'<text x="32" y="40" font-family="-apple-system,BlinkMacSystemFont,\'SF Pro Text\',system-ui,sans-serif" font-size="22" font-weight="600" letter-spacing="-0.4" fill="{title_col}">Contributions</text>',
        f'<text x="32" y="63" font-family="-apple-system,BlinkMacSystemFont,\'SF Pro Text\',system-ui,sans-serif" font-size="14" fill="{muted_col}">',
        f'  <tspan font-size="16" font-weight="700" fill="{accent_col}">{total:,}</tspan> <tspan font-weight="600" fill="{title_col}">total contributions</tspan> in the last year · @{USERNAME}',
        "</text>",
    ]

    # Ground plate
    ground = [scr(-0.4, -0.4, 0), scr(WEEKS + 0.4, -0.4, 0), scr(WEEKS + 0.4, 7.4, 0), scr(-0.4, 7.4, 0)]
    parts.append(f'<polygon points="{pts(ground)}" fill="{ground_col}" filter="url(#groundShadow)" opacity="0.85" />')

    # Painter's algorithm sort
    order = sorted(range(len(cells)), key=lambda i: depth(cells[i]["w"] + 0.5, cells[i]["d"] + 0.5))
    gap = 0.20
    faces = [(1, 0, 0.74), (-1, 0, 0.90), (0, 1, 0.62), (0, -1, 0.95)]

    parts.append("<g>")
    for i in order:
        c = cells[i]
        v = c["v"]
        hgt = (0.3 + (v / max_v) * 4.6) if v > 0 else 0.06
        xa, xb = c["w"] + gap / 2, c["w"] + 1 - gap / 2
        ya, yb = c["d"] + gap / 2, c["d"] + 1 - gap / 2
        base = palette[c["lvl"]]

        if hgt > 0.02:
            for nx, ny, k in faces:
                if nx * sa + ny * ca <= 0.001:
                    continue
                if nx == 1:
                    q = [scr(xb, ya, hgt), scr(xb, yb, hgt), scr(xb, yb, 0), scr(xb, ya, 0)]
                elif nx == -1:
                    q = [scr(xa, yb, hgt), scr(xa, ya, hgt), scr(xa, ya, 0), scr(xa, yb, 0)]
                elif ny == 1:
                    q = [scr(xb, yb, hgt), scr(xa, yb, hgt), scr(xa, yb, 0), scr(xb, yb, 0)]
                else:
                    q = [scr(xa, ya, hgt), scr(xb, ya, hgt), scr(xb, ya, 0), scr(xa, ya, 0)]
                parts.append(f'<polygon points="{pts(q)}" fill="{shade(base, k * 0.92)}" />')

        top = [scr(xa, ya, hgt), scr(xb, ya, hgt), scr(xb, yb, hgt), scr(xa, yb, hgt)]
        parts.append(f'<polygon points="{pts(top)}" fill="{shade(base, 1.08)}" />')
        if v > 0:
            parts.append(
                f'<polyline points="{top[3][0]:.1f},{top[3][1]:.1f} {top[0][0]:.1f},{top[0][1]:.1f} {top[1][0]:.1f},{top[1][1]:.1f}" '
                f'fill="none" stroke="{roof_edge}" stroke-width="0.7" />'
            )
    parts.append("</g>")

    # Month labels
    last_month = -1
    for c in cells:
        if c["d"] != 0 and not (c["w"] == 0 and c["d"] == cells[0]["d"]):
            continue
        m = c["date"].month - 1
        if m == last_month or c["w"] > WEEKS - 2:
            continue
        last_month = m
        mx, my = scr(c["w"] + 0.1, 8.0, 0)
        parts.append(
            f'<text x="{mx:.1f}" y="{my:.1f}" font-family="-apple-system,BlinkMacSystemFont,\'SF Pro Text\',system-ui,sans-serif" '
            f'font-size="11" fill="{muted_col}" opacity="0.8">{MON[m]}</text>'
        )

    # Bottom stat chips (tight width + circular icon badges matching ContributionSkyline)
    best_str = f"{best_cell['v']} on {MON[best_cell['date'].month - 1]} {best_cell['date'].day}"
    icon_paths = {
        "flame": "M173.79 51.48a221.3 221.3 0 0 0-41.67-34.34a8 8 0 0 0-8.24 0a221.3 221.3 0 0 0-41.67 34.34C54.59 80.48 40 112.47 40 144a88 88 0 0 0 176 0c0-31.53-14.59-63.52-42.21-92.52M96 184c0-27.67 22.53-47.28 32-54.3c9.48 7 32 26.63 32 54.3a32 32 0 0 1-64 0",
        "trophy": "M232 64h-24V48a8 8 0 0 0-8-8H56a8 8 0 0 0-8 8v16H24A16 16 0 0 0 8 80v16a40 40 0 0 0 40 40h3.65A80.13 80.13 0 0 0 120 191.61V216H96a8 8 0 0 0 0 16h64a8 8 0 0 0 0-16h-24v-24.42c31.94-3.23 58.44-25.64 68.08-55.58H208a40 40 0 0 0 40-40V80a16 16 0 0 0-16-16M48 120a24 24 0 0 1-24-24V80h24v32q0 4 .39 8Zm184-24a24 24 0 0 1-24 24h-.5a82 82 0 0 0 .5-8.9V80h24Z",
        "star": "M240 128a15.79 15.79 0 0 1-10.5 15l-63.44 23.07L143 229.5a16 16 0 0 1-30 0l-23.06-63.44L26.5 143a16 16 0 0 1 0-30l63.44-23.06L113 26.5a16 16 0 0 1 30 0l23.07 63.44L229.5 113a15.79 15.79 0 0 1 10.5 15",
    }
    icon_bg = "rgba(255,255,255,0.08)" if dark else "#ffffff"
    chips = [
        ("flame", "Current streak", f"{current} days", "#ff9f0a"),
        ("trophy", "Longest streak", f"{longest} days", "#ffcc00"),
        ("star", "Busiest day", best_str, "#30d158"),
    ]
    cx = 32
    cy = H - 48
    chip_h = 32
    for icon_key, label, val, col in chips:
        # Tight character-width estimate for 12px system font
        text_w = round((len(label) * 6.4) + 5 + (len(val) * 6.9))
        w = 34 + text_w + 14
        parts.append(
            f'<rect x="{cx}" y="{cy}" width="{w}" height="{chip_h}" rx="16" fill="{chip_bg}" stroke="{chip_border}" />'
        )
        parts.append(f'<circle cx="{cx + 16}" cy="{cy + chip_h / 2}" r="10" fill="{icon_bg}" />')
        parts.append(
            f'<g transform="translate({cx + 10.5:.1f},{cy + 10.5:.1f}) scale({11 / 256:.5f})">'
            f'<path d="{icon_paths[icon_key]}" fill="{col}" /></g>'
        )
        parts.append(
            f'<text x="{cx + 32}" y="{cy + 20.5}" font-family="-apple-system,BlinkMacSystemFont,\'SF Pro Text\',system-ui,sans-serif" '
            f'font-size="12" fill="{muted_col}">{label} <tspan font-weight="600" fill="{chip_text}">{val}</tspan></text>'
        )
        cx += w + 10

    # Legend on the right, vertically aligned with the chips
    lx = W - 160
    ly = cy + 20.5
    parts.append(
        f'<text x="{lx}" y="{ly}" font-family="-apple-system,BlinkMacSystemFont,\'SF Pro Text\',system-ui,sans-serif" font-size="11.5" fill="{muted_col}">Less</text>'
    )
    for idx, col in enumerate(palette):
        parts.append(f'<rect x="{lx + 32 + idx * 14}" y="{cy + 10.5}" width="11" height="11" rx="3" fill="{col}" />')
    parts.append(
        f'<text x="{lx + 32 + len(palette) * 14 + 5}" y="{ly}" font-family="-apple-system,BlinkMacSystemFont,\'SF Pro Text\',system-ui,sans-serif" font-size="11.5" fill="{muted_col}">More</text>'
    )

    parts.append("</svg>")
    return "\n".join(parts) + "\n"


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    data = fetch_contributions(USERNAME)
    cells, total, longest, current, best_cell, max_v = compute_grid(data)
    (OUT_DIR / "contribution-skyline.svg").write_text(
        render_svg(cells, total, longest, current, best_cell, max_v, dark=False),
        encoding="utf-8",
    )
    (OUT_DIR / "contribution-skyline-dark.svg").write_text(
        render_svg(cells, total, longest, current, best_cell, max_v, dark=True),
        encoding="utf-8",
    )
    print(f"Generated skyline SVGs for {USERNAME}: {total} contributions, longest={longest}d, current={current}d")
    return 0


if __name__ == "__main__":
    sys.exit(main())
