"""Route, fleet and SMR model (a direct port of the JavaScript dashboard logic).

Routes come from two sources:
  * published services (rotations from carrier advisories, see data.json "SV"), with real sea-lane legs;
  * modelled routes generated for regions with no published service (gravity-style model on a waypoint network).
"""
from __future__ import annotations
import json, math, os
from dataclasses import dataclass, field

_DATA = json.load(open(os.path.join(os.path.dirname(__file__), "data.json"), encoding="utf-8"))
STAY = _DATA["STAY"]            # port stay in days by port tier (index 1..3)
CL = _DATA["CL"]                # ship classes: TEU, DWT, main engine MW
MWT = _DATA["MWt"]              # TEU -> main engine MW interpolation table
REGIONS = _DATA["RG"]           # region id -> [name, demand weight]
SMR_TYPES = _DATA["S"]          # SMR options (id, n, mwe, efpy, cal, days, s)
LEGS = _DATA["LG"]              # "A|B" -> [nautical miles, [[lon, lat], ...]]
SERVICES = _DATA["SV"]          # published services
CUSTOM = _DATA["CUSTOM"]        # departure port -> list of service ids to show
LAND_PATH = _DATA["LANDD"]      # Natural Earth land in Mercator units (0..1000)
WATERWAYS = _DATA["WW"]         # canals / narrow straits drawn as water


def fmt1(x: float) -> str:
    """One decimal, halves rounded up like JavaScript toFixed(1) (so 0.25 -> 0.3)."""
    from decimal import Decimal, ROUND_HALF_UP
    return str(Decimal(x).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))


def js_round(x: float) -> int:
    """JavaScript Math.round (halves round up)."""
    return int(math.floor(x + 0.5))


@dataclass
class Port:
    id: str
    name: str
    lon: float
    lat: float
    region: str
    tier: int
    wp: str
    nuclear: list = field(default_factory=list)   # [(name, km, type), ...]


def _load_ports() -> dict:
    nuc = {**_DATA["N"], **_DATA["NNU"]}
    ports = {}
    for rec in (_DATA["PS"] + ";" + _DATA["NPS"]).split(";"):
        a = rec.split("|")
        n = [(x.split(",")[0], float(x.split(",")[1]), x.split(",")[2]) for x in nuc.get(a[0], [])]
        ports[a[0]] = Port(a[0], a[1], float(a[2]), float(a[3]), a[4], int(a[5]), a[6], n)
    return ports


PORTS = _load_ports()


def hv(a, b) -> float:
    """Great-circle distance in nautical miles between (lon, lat) points."""
    t = math.pi / 180
    p1, p2 = a[1] * t, b[1] * t
    x = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin((b[0] - a[0]) * t / 2) ** 2
    return 6880 * math.asin(math.sqrt(x))


# ---------------------------------------------------------------- waypoint network (modelled routes)
_WP = {k: tuple(map(float, v.split(","))) for k, v in (s.split(":") for s in _DATA["WS"].split(";"))}
_DM: dict = {}
_NX: dict = {}


def _floyd():
    ids = list(_WP)
    for a in ids:
        _DM[a] = {b: (0 if a == b else 1e9) for b in ids}
        _NX[a] = {b: b for b in ids}
    for e in _DATA["ES"].split(","):
        a, b = e.split("-")
        _DM[a][b] = _DM[b][a] = hv(_WP[a], _WP[b])
    for k in ids:
        for i in ids:
            dik = _DM[i][k]
            for j in ids:
                if dik + _DM[k][j] < _DM[i][j]:
                    _DM[i][j] = dik + _DM[k][j]
                    _NX[i][j] = _NX[i][k]


_floyd()


def _wpath(a, b):
    out = [a]
    while a != b:
        a = _NX[a][b]
        out.append(a)
    return out


def _pc(i):
    return (PORTS[i].lon, PORTS[i].lat)


def _lg(a, b):
    wa, wb = PORTS[a].wp, PORTS[b].wp
    return hv(_pc(a), _WP[wa]) + _DM[wa][wb] + hv(_WP[wb], _pc(b))


def _lp(a, b):
    return [list(_WP[w]) for w in _wpath(PORTS[a].wp, PORTS[b].wp)] + [list(_pc(b))]


# ---------------------------------------------------------------- ship helpers
def teu_label(t: float) -> str:
    return f"{t / 1000:.1f}".replace(".0", "") + "k TEU"


def mw_of(teu: float) -> float:
    for i in range(1, len(MWT)):
        if teu <= MWT[i][0]:
            a, b = MWT[i - 1], MWT[i]
            return a[1] + (b[1] - a[1]) * (teu - a[0]) / (b[0] - a[0])
    return 66


def dwt_of(teu: float) -> int:
    if teu < 1000:
        return 12000
    return js_round(teu * (9.8 if teu > 15000 else 11.5 if teu > 8000 else 13) / 1000) * 1000


def _vessel_groups(ov):
    g: dict = {}
    for name, teu in ov:
        k = js_round(teu / 1000) * 1000 or 1000
        g.setdefault(k, []).append(name)
    return [[f"{teu_label(k)} ({len(v)} ships)", k, dwt_of(k), js_round(mw_of(k)), len(v) / len(ov)]
            for k, v in g.items()]


# ---------------------------------------------------------------- published services
def published_routes(dep: str, vessels: dict | None = None) -> list[dict]:
    """Real services calling at `dep`. `vessels` = {service_id: [(name, teu), ...]} overrides ship mix."""
    vessels = vessels or {}
    out = []
    for s in SERVICES:
        rot = s[2].split(",")
        if dep not in rot:
            continue
        k = rot.index(dep)
        rr = rot[k:] + rot[:k]
        nm, pts, legs = 0.0, [], []
        for i, a in enumerate(rr):
            b = rr[(i + 1) % len(rr)]
            key = f"{a}|{b}" if a < b else f"{b}|{a}"
            leg = LEGS.get(key)
            if a == b or not leg:
                legs.append(0)
                continue
            pts += leg[1] if a < b else leg[1][::-1]
            nm += leg[0]
            legs.append(leg[0])
        port = sum(STAY[PORTS[p].tier] for p in rr)
        ov = vessels.get(s[0])
        avg, kn, note = s[4], s[3], ""
        extra = lambda i: s[i] if len(s) > i and s[i] else 0
        if ov:
            n0 = len(ov)
            vv = nm / (24 * max(1, n0 * 7 - port))
            avg = js_round(sum(t for _, t in ov) / n0)
            if 10 <= vv <= 22:
                kn = n0
                note = "Vessels supplied by you; fleet size and rotation follow from the vessel count."
            else:
                note = f"Vessel mix supplied by you ({n0} ships, treated as a sample); fleet size and rotation stay as estimated."
        tot = v = 0.0
        if kn:
            tot = kn * 7
            v = nm / (24 * max(1, tot - port))
            if v < 10:
                note = (f"The vessel count in the source ({kn}) reflects earlier routing around the Cape, "
                        "so the rotation was re-estimated for the current Suez routing.")
                kn = 0
        if extra(9):
            tot, kn = s[9], s[3]
            v = nm / (24 * max(1, tot - port))
        elif not kn:
            v = 17 if nm > 15000 else 16 if nm > 6000 else 14
            tot = math.ceil((nm / (v * 24) + port) / 7) * 7
        fleet = s[3] if extra(9) else js_round(tot / 7)
        ships = _vessel_groups(ov) if ov else [[teu_label(avg) + " avg", avg, extra(10) or dwt_of(avg),
                                                extra(8) or js_round(mw_of(avg)), 1]]
        out.append(dict(real=True, id=s[0], n=s[1], calls=rr, legs=legs, ports=list(dict.fromkeys(rr)), pts=pts,
                        nm=nm, v=v, f=(7 / tot if extra(9) else 1), tot=tot, port=port, fleet=fleet,
                        known=bool(kn), flag=s[5], src=s[6], note=note, ships=ships, score=fleet * avg))
    return sorted(out, key=lambda r: -r["score"])


# ---------------------------------------------------------------- modelled routes
def modelled_routes(dep: str) -> list[dict]:
    q = PORTS[dep]
    out = []
    dd = {i: _lg(dep, i) for i in PORTS if i != dep}
    for g, (gname, weight) in REGIONS.items():
        c = [i for i in PORTS if PORTS[i].region == g and i != dep]
        if g == q.region:
            c = [i for i in c if dd[i] < 1800]
        if not c:
            continue
        wt = lambda i: (4 - PORTS[i].tier) / (1 + dd[i] / 2500)
        c = sorted(sorted(c, key=lambda i: -wt(i))[:3], key=lambda i: dd[i])
        ports = [dep] + c
        nm, pts = 0.0, [list(_pc(dep))]
        for i in range(1, len(ports)):
            nm += _lg(ports[i - 1], ports[i])
            pts += _lp(ports[i - 1], ports[i])
        nm *= 1.05
        score = weight * sum(4 - PORTS[i].tier for i in c) / (1 + nm / 4500) ** 1.5 * [0, 1, .7, .45][q.tier]
        f = min(8, max(1, js_round(score * .7)))
        i0 = 0 if nm > 8500 else 1 if nm > 5000 else 2 if nm > 3500 else 3 if nm > 1800 else 4 if nm > 800 else 5
        ix = max(i0, *(PORTS[i].tier - 1 for i in ports))
        i2 = min(5, ix + 1)
        cl = lambda k, s: [teu_label(CL[k][0]) + " class", CL[k][0], CL[k][1], CL[k][2], s]
        out.append(dict(real=False, g=g, id=None, n=f"{q.name} - {gname}", ports=ports, pts=pts, nm=nm,
                        v=15.5 if nm > 8000 else 16 if nm > 3000 else 15 if nm > 1000 else 13, f=f, score=score,
                        ships=[cl(ix, .6), cl(i2, .4)] if i2 != ix else [cl(ix, 1)], note="", src="", calls=ports))
    return sorted(out, key=lambda r: -r["score"])


def build_routes(dep: str, vessels: dict | None = None) -> list[dict]:
    """Routes shown for a departure port (same selection rules as the web version)."""
    pub = published_routes(dep, vessels)
    if dep in CUSTOM:
        keep = CUSTOM[dep]
        return [r for r in pub if r["id"] in keep]
    cov = {PORTS[i].region for r in pub for i in r["ports"]}
    return pub + [r for r in modelled_routes(dep) if r["g"] not in cov]


# ---------------------------------------------------------------- calculations
def calc(r: dict) -> dict:
    if r["real"]:
        sea = r["tot"] - r["port"]
        return dict(sea=sea, port=r["port"], tot=r["tot"], sf=sea / r["tot"], fleet=r["fleet"])
    sea = 2 * r["nm"] / (r["v"] * 24)
    n = len(r["ports"])
    port = 2 * sum(STAY[PORTS[p].tier] * (0.5 if i in (0, n - 1) else 1) for i, p in enumerate(r["ports"]))
    tot = sea + port
    return dict(sea=sea, port=port, tot=tot, sf=sea / tot, fleet=math.ceil(tot / 7 * r["f"]))


def options(c: dict, cl: list, load: float = 0.6, redundancy: bool = False) -> list[dict]:
    """One entry per SMR type: modules, installed MWe, load factor, refuel interval, feasibility."""
    mw = cl[3]
    pavg = mw * (load * c["sf"] + .04 * (1 - c["sf"]))
    req = mw * 1.1
    res = []
    for s in SMR_TYPES:
        n = math.ceil(req / s["mwe"]) + (1 if redundancy else 0)
        inst = n * s["mwe"]
        lf = min(1.0, pavg / inst)
        res.append(dict(s=s, n=n, inst=inst, lf=lf, ivl=min(s["cal"], s["efpy"] / lf), ok=n <= 6, req=req, pavg=pavg))
    return res


def best_option(opts: list[dict]) -> dict | None:
    ok = [o for o in opts if o["ok"]]
    return min(ok, key=lambda o: (o["inst"], -o["ivl"])) if ok else None


def analyse(r: dict, load: float = 0.6, redundancy: bool = False) -> dict:
    c = calc(r)
    rows, reac, ev, mix = [], 0, 0.0, {}
    for cl in r["ships"]:
        o = options(c, cl, load, redundancy)
        b = best_option(o)
        k = max(1, js_round(c["fleet"] * cl[4]))
        reac += k * b["n"]
        ev += k / b["ivl"]
        mix[b["s"]["id"]] = mix.get(b["s"]["id"], 0) + k * b["n"]
        rows.append(dict(cl=cl, k=k, b=b, o=o))
    return dict(c=c, rows=rows, reac=reac, ev=ev, mix=mix)


def nuclear_near(port_id: str, radius_km: float) -> list:
    return [x for x in PORTS[port_id].nuclear if x[1] <= radius_km]


def hubs(r: dict) -> list[dict]:
    """Candidate refuelling hubs on the route (operating facilities only), nearest first."""
    cand = [dict(port=PORTS[i].name, facility=x[0], km=x[1], type=x[2])
            for i in r["ports"] for x in PORTS[i].nuclear if x[2] not in ("Dec", "Plan")]
    return sorted(cand, key=lambda h: h["km"])


def port_list() -> list[dict]:
    """All departure ports with a flag for published services."""
    pub = {p for s in SERVICES for p in s[2].split(",")}
    return [dict(id=p.id, name=p.name, region=REGIONS[p.region][0], tier=p.tier, published=p.id in pub)
            for p in sorted(PORTS.values(), key=lambda p: (list(REGIONS).index(p.region), p.name))]
