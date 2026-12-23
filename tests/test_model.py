"""Regression tests: reference values come from the web (JavaScript) version of the dashboard."""
from smr_marine import build_routes, analyse, simulate, port_list, PORTS


def test_ports_and_custom_lists():
    assert len(PORTS) >= 120
    assert len(build_routes("AAR")) == 13      # Aarhus shows exactly the 13 requested services
    assert len(build_routes("ZEE")) == 6
    assert len(build_routes("VLI")) == 6
    assert any(p["published"] for p in port_list())


def test_antwerp_first_route():
    r = build_routes("ANR")[0]
    a = analyse(r)
    assert r["id"] == "CONDOR/FE3"
    assert round(a["c"]["tot"]) == 70 and a["c"]["fleet"] == 10 and a["reac"] == 20 and a["mix"] == {"PWR": 20}


def test_scenarios_match_web_version():
    r = build_routes("ANR")[0]
    ref = {"C": (1011, 27, 206.8), "A": (789, 16, 122.4), "B": (884, 23, 176.4)}
    for scheme, (voy, ref_events, fuel) in ref.items():
        k = simulate(r, 20, scheme, 5)["kpi"]
        assert (k["voyages"], k["refuelings"]) == (voy, ref_events)
        assert abs(k["spent_fuel_discharged_t"] - fuel) < 0.05


def test_modelled_routes_for_unserved_port():
    R = build_routes("SYD")
    assert R and all(not r["real"] or r["id"] for r in R)
    assert all(analyse(r)["reac"] > 0 for r in R)
