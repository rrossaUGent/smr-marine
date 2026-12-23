"""Matplotlib plots: route map, fleet timeline (Gantt) and cumulative spent fuel."""
from __future__ import annotations
import math, re
from functools import lru_cache
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Polygon
from .model import LAND_PATH, WATERWAYS, PORTS

VH = 586.6
_K = 1000 / (2 * math.pi)


def _my(p):
    p = max(-58, min(80, p))
    return math.log(math.tan(math.pi / 4 + p * math.pi / 360))


_Y0 = _my(80)
mx = lambda lon: (lon + 180) / 360 * 1000
my = lambda lat: (_Y0 - _my(lat)) * _K


@lru_cache(maxsize=1)
def _land():
    polys = []
    for sub in LAND_PATH.split("Z"):
        pts = re.findall(r"(-?\d+\.?\d*) (-?\d+\.?\d*)", sub)
        if len(pts) > 2:
            polys.append([(float(a), float(b)) for a, b in pts])
    return polys


def _segments(pts):
    """Mercator polylines, split where the route crosses the antimeridian."""
    segs, cur = [], []
    for lon, lat in pts:
        x, y = mx(lon), my(lat)
        if cur and abs(x - cur[-1][0]) > 500:
            segs.append(cur)
            cur = []
        cur.append((x, y))
    if cur:
        segs.append(cur)
    return segs


def plot_map(routes, selected=0, radius_km=20, dep=None, ax=None, zoom=True):
    """World map with the given routes; red ports have a nuclear facility within `radius_km`."""
    if ax is None:
        _, ax = plt.subplots(figsize=(11, 6.5))
    for poly in _land():
        ax.add_patch(Polygon(poly, closed=True, fc="#cdd5ca", ec="#9aa49a", lw=.3))
    for w in WATERWAYS:
        xs, ys = zip(*[(mx(a), my(b)) for a, b in w])
        ax.plot(xs, ys, color="#e4eef2", lw=1.5, solid_capstyle="round", zorder=2)
    cmap = plt.get_cmap("tab10")
    for i, r in enumerate(routes):
        for seg in _segments(r["pts"]):
            if len(seg) > 1:
                xs, ys = zip(*seg)
                ax.plot(xs, ys, color=cmap(i % 10), lw=2.2 if i == selected else 1.0,
                        alpha=1 if i == selected else .5, zorder=3)
    ports = list(dict.fromkeys(p for r in routes for p in r["ports"]))
    sel_ports = set(routes[selected]["ports"]) if routes else set()
    for pid in ports:
        p = PORTS[pid]
        near = any(x[1] <= radius_km for x in p.nuclear)
        ax.scatter(mx(p.lon), my(p.lat), s=60 if pid == dep else 14, c="#dc2626" if near else "#0b6e8a",
                   edgecolors="white", linewidths=.6, zorder=4)
        if pid in sel_ports:
            ax.annotate(p.name, (mx(p.lon), my(p.lat)), xytext=(3, 3), textcoords="offset points", fontsize=7, zorder=5)
    ax.set_facecolor("#e4eef2")
    ax.set_aspect("equal")
    ax.set_xlim(0, 1000)
    ax.set_ylim(VH, 0)
    if zoom and routes:
        xs = [mx(a) for a, _ in routes[selected]["pts"]]
        ys = [my(b) for _, b in routes[selected]["pts"]]
        if xs and max(xs) - min(xs) < 500:
            w = max((max(xs) - min(xs)) * 1.2, (max(ys) - min(ys)) * 1.2 * 1000 / VH, 60)
            cx, cy = (max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2
            ax.set_xlim(max(0, cx - w / 2), min(1000, cx + w / 2))
            ax.set_ylim(min(VH, cy + w * VH / 2000), max(0, cy - w * VH / 2000))
    ax.set_xticks([])
    ax.set_yticks([])
    return ax


def plot_timeline(sim, window_days=None, start_years=0.0, ax=None, max_ships=30):
    """Gantt: sailing (blue, alternating voyages when zoomed in) and refuelling outages (red)."""
    T, tot = sim["T"], sim["rotation_days"]
    win = min(window_days, T) if window_days else T
    x0 = min(start_years * 365.25, T - win)
    ships = sim["ships"][:max_ships]
    if ax is None:
        _, ax = plt.subplots(figsize=(11, 0.35 * len(ships) + 1.5))
    for i, sh in enumerate(ships):
        y = len(ships) - i
        if sh["E"] > x0:
            ax.plot([x0, min(sh["E"], x0 + win)], [y, y], ls=":", color="grey", lw=1)
        for a, b in sh["segs"]:
            lo, hi = max(a, x0), min(b, x0 + win)
            if hi <= lo:
                continue
            if (hi - lo) / tot <= 400:       # draw individual voyages
                j = int((lo - a) // tot)
                bars = []
                while a + j * tot < hi:
                    v0, v1 = max(a + j * tot, x0), min(a + (j + 1) * tot, b, x0 + win)
                    if v1 > v0:
                        bars.append((j, (v0, v1 - v0)))
                    j += 1
                for par in (0, 1):
                    ax.broken_barh([bb for j, bb in bars if j % 2 == par], (y - .4, .8), color="#0b6e8a",
                                   alpha=.85 if par == 0 else .5, lw=0)
            else:
                ax.broken_barh([(lo, hi - lo)], (y - .4, .8), color="#0b6e8a", alpha=.75, lw=0)
        ax.broken_barh([(max(x["start"], x0), min(x["end"], x0 + win) - max(x["start"], x0)) for x in sh["refs"]
                        if min(x["end"], x0 + win) > max(x["start"], x0)], (y - .45, .9), color="#dc2626", lw=0)
    ax.set_yticks(range(len(ships), 0, -1))
    ax.set_yticklabels([f"Ship {i + 1}" for i in range(len(ships))], fontsize=8)
    ax.set_xlim(x0, x0 + win)
    if win >= 730:
        step = max(1, round(win / 365.25 / 10))
        ticks = [t * 365.25 for t in range(0, int(T / 365.25) + 1, step) if x0 <= t * 365.25 <= x0 + win]
        ax.set_xticks(ticks)
        ax.set_xticklabels([f"{t / 365.25:.0f} y" for t in ticks])
    else:
        ax.set_xlabel("days from start of scenario")
    ax.set_title("Fleet timeline: sailing (blue) and refuelling outages (red)", fontsize=10)
    return ax


def plot_spent_fuel(sim, ax=None):
    """Cumulative spent fuel discharged by the whole fleet."""
    if ax is None:
        _, ax = plt.subplots(figsize=(11, 2.8))
    xs, ys, cum = [0], [0], 0.0
    for x in sim["refuels"]:
        xs += [x["start"] / 365.25, x["start"] / 365.25]
        ys += [cum, cum + x["spent_fuel_t"]]
        cum += x["spent_fuel_t"]
    xs.append(sim["T"] / 365.25)
    ys.append(cum)
    ax.plot(xs, ys, color="#dc2626")
    ax.set_xlim(0, sim["T"] / 365.25)
    ax.set_ylim(bottom=0)
    ax.set_xlabel("years")
    ax.set_ylabel("tonnes heavy metal")
    ax.set_title("Cumulative spent fuel (whole fleet)", fontsize=10)
    ax.grid(alpha=.3)
    return ax


def scenario_figure(sim, window_days=None, start_years=0.0):
    n = min(len(sim["ships"]), 30)
    fig, (a1, a2) = plt.subplots(2, 1, figsize=(11, 0.35 * n + 5.5), gridspec_kw=dict(height_ratios=[max(n, 3), 6]))
    plot_timeline(sim, window_days, start_years, ax=a1)
    plot_spent_fuel(sim, ax=a2)
    fig.tight_layout()
    return fig
