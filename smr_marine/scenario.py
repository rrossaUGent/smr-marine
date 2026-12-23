"""Fleet scenario simulation: voyages, refuelling outages and spent fuel over a timeline."""
from __future__ import annotations
from .model import SMR_TYPES, analyse, calc, hubs

# indicative thermal efficiency and discharge burn-up (MWd per kg heavy metal) by SMR type
SMR_FUEL = {"HP": (.33, 30), "MMR": (.33, 60), "LFR": (.37, 80), "PWR": (.27, 40), "MSR": (.42, 50)}


def simulate(r: dict, years: float = 20, scheme: str = "C", second_half_year: float = 5, smr: str | None = None,
             stagger: bool = True, load: float = 0.6, redundancy: bool = False) -> dict:
    """Simulate every ship of route `r`.

    scheme: "A" one ship enters service per year, "B" half at year 0 and the rest at `second_half_year`,
            "C" all ships at year 0.
    smr:    SMR type id to force for all ships, or None for the recommended option per ship class.
    Times are in days from the start of the scenario.
    """
    T = years * 365.25
    A = analyse(r, load, redundancy)
    tot = A["c"]["tot"]
    ships = []
    for x in A["rows"]:
        o = x["b"] if smr is None else next(q for q in x["o"] if q["s"]["id"] == smr)
        ships += [dict(cl=x["cl"], o=o) for _ in range(x["k"])]
    N = len(ships)
    half = -(-N // 2)
    yb = min(second_half_year, years)
    for i, sh in enumerate(ships):
        E, g, j = 0.0, N, i
        if scheme == "A":
            E, g, j = i * 365.25, 1, 0
        elif scheme == "B" and i >= half:
            E, g, j = yb * 365.25, N - half, i - half
        elif scheme == "B":
            g = half
        sh.update(E=E, g=g, j=j)

    refuels = []
    for i, sh in enumerate(ships):
        o = sh["o"]
        eff, burn = SMR_FUEL[o["s"]["id"]]
        ivd, out = o["ivl"] * 365.25, o["s"]["days"]
        t = sh["E"] + sh["j"] * tot / sh["g"]
        t0, seg_start = t, t
        last = sh["E"] - ((sh["j"] / sh["g"]) * ivd if stagger else 0)
        segs, refs = [], []
        if t < T:
            while True:
                te = t + tot
                if te > T:
                    segs.append((seg_start, T))
                    break
                t = te
                if t - last >= ivd:
                    segs.append((seg_start, t))
                    age = t - last
                    refs.append(dict(ship=i + 1, start=t, end=t + out, age_days=age,
                                     spent_fuel_t=o["pavg"] * age / eff / burn / 1000))
                    last = t + out
                    t += out
                    seg_start = t
                    if t >= T:
                        break
        sh.update(segs=segs, refs=refs,
                  voyages=sum(int((b - a) / tot + 1e-9) for a, b in segs),
                  outage_days=sum(max(0, min(x["end"], T) - x["start"]) for x in refs),
                  spent_fuel_t=sum(x["spent_fuel_t"] for x in refs),
                  in_core_t=(o["pavg"] * max(0, T - last) / eff / burn / 1000) if t0 < T else 0.0)
        refuels += refs
    refuels.sort(key=lambda x: x["start"])

    events = sorted([(x["start"], 1) for x in refuels] + [(x["end"], -1) for x in refuels])
    cur = peak = 0
    for _, d in events:
        cur += d
        peak = max(peak, cur)
    life = sum(max(0, T - s["E"]) for s in ships)
    out_days = sum(s["outage_days"] for s in ships)
    hub = (hubs(r) or [None])[0]
    kpi = dict(ships=N, ships_in_service=sum(s["E"] < T for s in ships), voyages=sum(s["voyages"] for s in ships),
               refuelings=len(refuels), outage_ship_days=out_days, availability_pct=100 * (1 - out_days / max(1, life)),
               peak_simultaneous_refuelings=peak, spent_fuel_discharged_t=sum(s["spent_fuel_t"] for s in ships),
               fuel_in_cores_t=sum(s["in_core_t"] for s in ships))
    return dict(route=r, T=T, years=years, rotation_days=tot, ships=ships, refuels=refuels, kpi=kpi, hub=hub,
                scheme=scheme)
