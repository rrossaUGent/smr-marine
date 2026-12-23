"""Command-line interface:  python -m smr_marine <command> ..."""
from __future__ import annotations
import argparse, csv, sys
from .model import (PORTS, REGIONS, SMR_TYPES, build_routes, analyse, hubs, nuclear_near, port_list, fmt1)
from .scenario import simulate


def table(headers, rows):
    rows = [[str(c) for c in r] for r in rows]
    w = [max(len(str(h)), *(len(r[i]) for r in rows)) if rows else len(str(h)) for i, h in enumerate(headers)]
    line = lambda r: "  ".join(c.ljust(w[i]) for i, c in enumerate(r))
    return "\n".join([line(headers), line(["-" * x for x in w])] + [line(r) for r in rows])


def _common(p):
    p.add_argument("--load", type=float, default=0.6, help="average engine load at sea (0.4-0.85, default 0.6)")
    p.add_argument("--redundancy", action="store_true", help="add one spare reactor module per ship (N+1)")
    p.add_argument("--radius", type=float, default=20, help="nuclear facility search radius in km (default 20)")


def _routes(a):
    if a.dep not in PORTS:
        sys.exit(f"Unknown port id {a.dep!r}. Run: python -m smr_marine ports")
    return build_routes(a.dep)


def _pick(a):
    R = _routes(a)
    if not 1 <= a.route <= len(R):
        sys.exit(f"Route must be between 1 and {len(R)}")
    return R[a.route - 1]


def cmd_ports(a):
    rows = [(p["id"], p["name"], p["region"], "yes" if p["published"] else "") for p in port_list()
            if not a.region or a.region.lower() in p["region"].lower()]
    print(table(["id", "port", "region", "published services"], rows))


def cmd_routes(a):
    R = _routes(a)[: a.n]
    rows = []
    for i, r in enumerate(R, 1):
        x = analyse(r, a.load, a.redundancy)
        mix = ", ".join(f"{v}x{k}" for k, v in x["mix"].items())
        rows.append((i, (r["id"] + " " if r["real"] else "") + r["n"][:48], "published" if r["real"] else "modelled",
                     f"{round(x['c']['tot'])} d", x["c"]["fleet"], f"{x['reac']} ({mix})", fmt1(x["ev"])))
    print(f"Routes from {PORTS[a.dep].name}")
    print(table(["#", "service", "type", "rotation", "ships", "reactors", "refuels/yr"], rows))


def cmd_route(a):
    r = _pick(a)
    x = analyse(r, a.load, a.redundancy)
    c = x["c"]
    print(f"{r['n']}  [{'published' if r['real'] else 'modelled'}]")
    print(f"Calls: {' -> '.join(PORTS[i].name for i in r['calls'])}")
    print(f"Distance {round(r['nm']):,} nm | rotation {round(c['tot'])} d ({fmt1(c['sea'])} d sailing at {fmt1(r['v'])} kn, "
          f"{fmt1(c['port'])} d in port) | {c['fleet']} ships")
    if r.get("src"):
        print("Source:", r["src"])
    if r.get("note"):
        print("Note:", r["note"])
    print("\nNuclear facilities within", a.radius, "km of each port")
    rows = [(PORTS[i].name, f"{n[0]} ({n[1]:g} km, {n[2]})") for i in r["ports"] for n in nuclear_near(i, a.radius)]
    print(table(["port", "facility"], rows) if rows else "  none")
    for row in x["rows"]:
        cl = row["cl"]
        print(f"\nShip class {cl[0]}: {row['k']} ships, {cl[1]:,} TEU, ~{cl[3]} MW engine")
        print(table(["SMR type", "status", "modules", "MWe", "load factor", "refuel interval", "verdict"],
                    [(o["s"]["n"], o["s"]["s"], o["n"], o["inst"], f"{o['lf']:.0%}", f"{fmt1(o['ivl'])} y",
                      "RECOMMENDED" if o is row["b"] else ("feasible" if o["ok"] else "too many modules"))
                     for o in row["o"]]))
    mix = ", ".join(f"{v} x {k}" for k, v in x["mix"].items())
    print(f"\nRecommended: {x['reac']} reactors ({mix}); about {fmt1(x['ev'])} refuelling events per year")
    h = hubs(r)
    if h:
        print(f"Suggested refuelling hub: {h[0]['port']} ({h[0]['facility']}, {h[0]['km']:g} km, {h[0]['type']}); "
              "others: " + ", ".join(f"{y['port']}/{y['facility']} ({y['km']:g} km)" for y in h[1:4]))


def cmd_scenario(a):
    r = _pick(a)
    sim = simulate(r, a.years, a.scheme.upper(), a.second_half_year, None if a.smr == "rec" else a.smr,
                   not a.no_stagger, a.load, a.redundancy)
    k = sim["kpi"]
    print(f"Scenario: {r['n']} | {a.years:g} years | scheme {sim['scheme']} | rotation {round(sim['rotation_days'])} d")
    print(table(["metric", "value"], [
        ("ships in service by end", f"{k['ships_in_service']} of {k['ships']}"), ("voyages completed", f"{k['voyages']:,}"),
        ("refuelling events", k["refuelings"]), ("outage ship-days", f"{round(k['outage_ship_days']):,}"),
        ("availability", f"{fmt1(k['availability_pct'])}%"), ("peak simultaneous refuelling", k["peak_simultaneous_refuelings"]),
        ("spent fuel discharged (tHM)", fmt1(k["spent_fuel_discharged_t"])), ("fuel left in cores (tHM)", fmt1(k["fuel_in_cores_t"]))]))
    print("\nPer ship")
    ship_rows = [(i + 1, fmt1(s["E"] / 365.25) + " y", s["cl"][0], f"{s['o']['n']} x {s['o']['s']['id']}",
                  fmt1(s["o"]["ivl"]) + " y", len(s["refs"]), round(s["outage_days"]), s["voyages"],
                  fmt1(s["spent_fuel_t"]), fmt1(s["in_core_t"])) for i, s in enumerate(sim["ships"])]
    hdr = ["ship", "in service", "class", "SMR", "interval", "refuels", "outage d", "voyages", "spent t", "in core t"]
    print(table(hdr, ship_rows))
    if sim["hub"]:
        h = sim["hub"]
        print(f"\nRefuelling hub: {h['port']} ({h['facility']}, {h['km']:g} km)")
    if a.csv:
        with open(a.csv + "_ships.csv", "w", newline="") as f:
            w = csv.writer(f); w.writerow(hdr); w.writerows(ship_rows)
        with open(a.csv + "_refuels.csv", "w", newline="") as f:
            w = csv.writer(f); w.writerow(["ship", "start_year", "outage_days", "spent_fuel_tHM"])
            for x in sim["refuels"]:
                w.writerow([x["ship"], fmt1(x["start"] / 365.25), round(x["end"] - x["start"]), fmt1(x["spent_fuel_t"])])
        print(f"Wrote {a.csv}_ships.csv and {a.csv}_refuels.csv")
    if a.plot:
        from .plots import scenario_figure
        scenario_figure(sim, a.window or None, a.start).savefig(a.plot, dpi=130)
        print("Wrote", a.plot)


def cmd_map(a):
    from .plots import plot_map
    import matplotlib.pyplot as plt
    R = _routes(a)[: a.n]
    fig, ax = plt.subplots(figsize=(12, 7))
    plot_map(R, min(a.route - 1, len(R) - 1), a.radius, a.dep, ax, zoom=not a.world)
    ax.set_title(f"Routes from {PORTS[a.dep].name}")
    fig.savefig(a.out, dpi=130, bbox_inches="tight")
    print("Wrote", a.out)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="smr_marine", description="SMRs for container shipping from any major port")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("ports", help="list departure ports"); p.add_argument("--region"); p.set_defaults(f=cmd_ports)
    p = sub.add_parser("routes", help="list routes from a port"); p.add_argument("dep"); p.add_argument("-n", type=int, default=10)
    _common(p); p.set_defaults(f=cmd_routes)
    p = sub.add_parser("route", help="details of one route"); p.add_argument("dep"); p.add_argument("route", type=int)
    _common(p); p.set_defaults(f=cmd_route)
    p = sub.add_parser("scenario", help="fleet scenario simulation"); p.add_argument("dep"); p.add_argument("route", type=int)
    p.add_argument("--years", type=float, default=20); p.add_argument("--scheme", choices=list("ABCabc"), default="C",
        help="A: one ship per year, B: half at year 0 and half later, C: all at year 0")
    p.add_argument("--second-half-year", type=float, default=5, help="scheme B: year the second half enters service")
    p.add_argument("--smr", default="rec", help="rec (recommended per ship class) or an SMR id: " + ", ".join(s["id"] for s in SMR_TYPES))
    p.add_argument("--no-stagger", action="store_true", help="all cores start new at the same time")
    p.add_argument("--plot", help="save timeline + spent-fuel figure (png/pdf)"); p.add_argument("--csv", help="CSV file prefix")
    p.add_argument("--window", type=float, default=0, help="timeline zoom window in days (0 = whole timeline)")
    p.add_argument("--start", type=float, default=0, help="timeline zoom start in years")
    _common(p); p.set_defaults(f=cmd_scenario)
    p = sub.add_parser("map", help="draw the routes on a map"); p.add_argument("dep"); p.add_argument("-n", type=int, default=5)
    p.add_argument("--route", type=int, default=1); p.add_argument("--out", default="routes.png"); p.add_argument("--world", action="store_true")
    _common(p); p.set_defaults(f=cmd_map)
    a = ap.parse_args(argv)
    a.f(a)


if __name__ == "__main__":
    main()
