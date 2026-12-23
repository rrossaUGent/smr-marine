"""Streamlit app:  streamlit run app.py"""
import pandas as pd
import streamlit as st
import matplotlib.pyplot as plt
from smr_marine import PORTS, REGIONS, SMR_TYPES, build_routes, analyse, hubs, nuclear_near, port_list, simulate, fmt1
from smr_marine.plots import plot_map, plot_timeline, plot_spent_fuel

st.set_page_config(page_title="SMRs for container shipping", layout="wide")
st.title("SMRs for container shipping")
st.caption("Indicative planning model. Published services come from carrier advisories up to Nov 2026; "
           "port stays, engine power, nuclear-facility distances and fuel figures are estimates.")

ports = port_list()
with st.sidebar:
    st.header("Settings")
    labels = {p["id"]: f"{p['name']} ({p['region']})" + (" *" if p["published"] else "") for p in ports}
    dep = st.selectbox("Departure port (* = published services)", list(labels), format_func=labels.get,
                       index=list(labels).index("ANR"))
    radius = st.slider("Nuclear facility radius (km)", 5, 150, 20, 5)
    load = st.slider("Average engine load at sea", 0.40, 0.85, 0.60, 0.05)
    red = st.checkbox("N+1 reactor redundancy")


@st.cache_data
def routes_for(d):
    return build_routes(d)


R = routes_for(dep)
A = [analyse(r, load, red) for r in R]
names = [f"{i + 1}. " + (r["id"] if r["real"] else r["n"]) for i, r in enumerate(R)]
tab1, tab2 = st.tabs(["Dashboard", "Scenario simulation"])

with tab1:
    n = st.slider("Routes shown", 1, len(R), min(5, len(R)))
    k = st.columns(4)
    k[0].metric("Ships to replace", sum(a["c"]["fleet"] for a in A[:n]))
    k[1].metric("Reactors required", sum(a["reac"] for a in A[:n]))
    k[2].metric("Refuelling events / year", fmt1(sum(a["ev"] for a in A[:n])))
    k[3].metric("Routes", f"{n} of {len(R)}")
    df = pd.DataFrame([dict(route=names[i], type="published" if R[i]["real"] else "modelled",
                            rotation_days=round(A[i]["c"]["tot"]), ships=A[i]["c"]["fleet"], reactors=A[i]["reac"],
                            mix=", ".join(f"{v}x{x}" for x, v in A[i]["mix"].items()), refuels_per_year=round(A[i]["ev"], 2))
                       for i in range(n)])
    sel = names.index(st.selectbox("Inspect route", names[:n], key="sel1"))
    c1, c2 = st.columns([3, 2])
    with c1:
        fig, ax = plt.subplots(figsize=(10, 6))
        plot_map(R[:n], sel, radius, dep, ax)
        st.pyplot(fig)
    with c2:
        st.dataframe(df, hide_index=True, width="stretch")
    r, a = R[sel], A[sel]
    c = a["c"]
    st.subheader(r["n"])
    st.write(f"**Calls:** {' → '.join(PORTS[i].name for i in r['calls'])}  \n"
             f"**Distance** {round(r['nm']):,} nm · **rotation** {round(c['tot'])} days "
             f"({fmt1(c['sea'])} d sailing at {fmt1(r['v'])} kn, {fmt1(c['port'])} d in port) · **{c['fleet']} ships**")
    if r.get("src"):
        st.caption("Source: " + r["src"] + (" · " + r["note"] if r.get("note") else ""))
    nuc = [dict(port=PORTS[i].name, facility=x[0], km=x[1], type=x[2]) for i in r["ports"] for x in nuclear_near(i, radius)]
    st.write(f"**Nuclear facilities within {radius} km of a port on this route**")
    st.dataframe(pd.DataFrame(nuc) if nuc else pd.DataFrame({"result": ["none within radius"]}), hide_index=True)
    for row in a["rows"]:
        st.write(f"**Ship class {row['cl'][0]}** · {row['k']} ships · ~{row['cl'][3]} MW engine")
        st.dataframe(pd.DataFrame([dict(smr=o["s"]["n"], status=o["s"]["s"], modules=o["n"], installed_MWe=o["inst"],
                                        load_factor=f"{o['lf']:.0%}", refuel_interval_years=round(o["ivl"], 1),
                                        verdict="RECOMMENDED" if o is row["b"] else "feasible" if o["ok"] else "too many modules")
                                   for o in row["o"]]), hide_index=True, width="stretch")
    h = hubs(r)
    if h:
        st.info(f"Suggested refuelling hub: **{h[0]['port']}** ({h[0]['facility']}, {h[0]['km']:g} km, {h[0]['type']}).")

with tab2:
    c = st.columns(4)
    ri = names.index(c[0].selectbox("Route", names, key="sel2"))
    smr = c[1].selectbox("SMR type", ["rec"] + [s["id"] for s in SMR_TYPES],
                         format_func=lambda i: "Recommended per ship class" if i == "rec" else
                         next(s["n"] for s in SMR_TYPES if s["id"] == i))
    smr = None if smr == "rec" else smr
    years = c[2].slider("Timeline (years)", 1, 40, 20)
    stagger = c[3].checkbox("Stagger initial core ages", True)
    scheme = st.radio("Commissioning scheme", ["A", "B", "C"], index=2, horizontal=True, format_func={
        "A": "A) one ship enters service per year", "B": "B) half at year 0, the rest later",
        "C": "C) all ships in service at year 0"}.get)
    yb = st.slider("Second half enters service in year", 1, years, min(5, years)) if scheme == "B" else 5
    sim = simulate(R[ri], years, scheme, yb, smr, stagger, load, red)
    k = sim["kpi"]
    m = st.columns(4)
    m[0].metric("Ships in service by end", f"{k['ships_in_service']} of {k['ships']}")
    m[1].metric("Voyages completed", f"{k['voyages']:,}")
    m[2].metric("Refuelling events", k["refuelings"])
    m[3].metric("Availability", fmt1(k["availability_pct"]) + "%")
    m = st.columns(4)
    m[0].metric("Outage (ship-days)", f"{round(k['outage_ship_days']):,}")
    m[1].metric("Peak simultaneous refuelling", k["peak_simultaneous_refuelings"])
    m[2].metric("Spent fuel discharged (tHM)", fmt1(k["spent_fuel_discharged_t"]))
    m[3].metric("Fuel left in cores (tHM)", fmt1(k["fuel_in_cores_t"]))
    zooms = {"Whole timeline": 0, "5 years": 1826, "1 year": 365, "90 days": 90, "3 weeks": 21}
    zoom = zooms[st.selectbox("Timeline zoom", list(zooms))]
    start = st.slider("Window start (years)", 0.0, float(years), 0.0, 0.05) if zoom else 0.0
    fig, ax = plt.subplots(figsize=(11, 0.35 * min(30, len(sim["ships"])) + 1.5))
    plot_timeline(sim, zoom or None, start, ax)
    st.pyplot(fig)
    fig, ax = plt.subplots(figsize=(11, 2.8))
    plot_spent_fuel(sim, ax)
    st.pyplot(fig)
    ships = pd.DataFrame([dict(ship=i + 1, in_service_from_year=round(s["E"] / 365.25, 1), ship_class=s["cl"][0],
                               smr=f"{s['o']['n']} x {s['o']['s']['id']}", refuel_interval_years=round(s["o"]["ivl"], 1),
                               refuels=len(s["refs"]), outage_days=round(s["outage_days"]), voyages=s["voyages"],
                               spent_fuel_tHM=round(s["spent_fuel_t"], 1), in_core_end_tHM=round(s["in_core_t"], 1))
                          for i, s in enumerate(sim["ships"])])
    st.subheader("Per-ship results")
    st.dataframe(ships, hide_index=True, width="stretch")
    ev = pd.DataFrame([dict(ship=x["ship"], year=round(x["start"] / 365.25, 2), outage_days=round(x["end"] - x["start"]),
                            spent_fuel_tHM=round(x["spent_fuel_t"], 1)) for x in sim["refuels"]])
    st.subheader("Refuelling events")
    st.dataframe(ev, hide_index=True, width="stretch")
    d = st.columns(2)
    d[0].download_button("Download ships CSV", ships.to_csv(index=False), "scenario_ships.csv")
    d[1].download_button("Download refuelling events CSV", ev.to_csv(index=False), "scenario_refuels.csv")
    st.caption("Refuelling at the hub: " + (f"{sim['hub']['port']} ({sim['hub']['facility']}, {sim['hub']['km']:g} km)"
               if sim["hub"] else "no operating facility in the database for this route"))
