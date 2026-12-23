# SMR Marine (Python version)

Small modular reactors (SMRs) for container shipping, for any of about 125 major departure ports.
This is the Python twin of the web dashboard: same data, same model, same numbers.

* **Routes:** published services from carrier advisories (to Nov 2026) with real sea-lane geometry, plus modelled
  routes for regions with no published service. Some ports (Antwerp, Aarhus, Vlissingen, Zeebrugge) show curated service lists.
* **Per route:** rotation time, port calls, ships (TEU, DWT, engine MW), nearby nuclear facilities (radius of your choice),
  five SMR types per ship (modules, refuel interval, outage), recommended mix, number of reactors, refuelling hub.
* **Scenario simulation:** voyages, refuelling outages and spent fuel per ship over 1-40 years, with three commissioning
  schemes (A one ship per year, B half at year 0 and half later, C all at year 0).

All estimates are indicative: port stays, engine power, nuclear-facility distances and fuel figures are assumptions.

## Install

```bash
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

## Streamlit app

```bash
streamlit run app.py
```

## Command line

```bash
python -m smr_marine ports --region "north europe"
python -m smr_marine routes ANR -n 10 --radius 20 --load 0.6
python -m smr_marine route ANR 1                           # details of route 1 from Antwerp
python -m smr_marine scenario ANR 1 --years 20 --scheme B --second-half-year 8 \
        --smr rec --plot scenario.png --csv scenario      # figure + CSV files
python -m smr_marine map AAR --route 1 --out map.png
```

Options: `--load` (average engine load), `--redundancy` (N+1 spare reactor), `--radius` (km),
`--smr` (`rec` or one of `HP, MMR, LFR, PWR, MSR`), `--no-stagger`, `--window DAYS --start YEARS` (timeline zoom).

## Use as a library

```python
from smr_marine import build_routes, analyse, simulate
routes = build_routes("ANR")
print(analyse(routes[0]))                       # rotation, fleet, SMR options, reactors
sim = simulate(routes[0], years=20, scheme="A")
print(sim["kpi"])                               # voyages, refuellings, availability, spent fuel ...
```

Ship vessel lists can be overridden (for example from Flexport Atlas, which cannot be queried automatically):
`build_routes("ANR", vessels={"EPIC": [("Vessel name", 9000), ...]})`.

## Model notes

* A ship refuels when its core age reaches the SMR refuel interval, at the end of the next rotation, and is out of service
  for the outage time of that SMR type (10-60 days). The hub port is assumed to be on the route.
* Spent fuel = energy delivered / thermal efficiency / burn-up (tHM, heavy metal only). Assumed efficiencies 0.33, 0.33,
  0.37, 0.27, 0.42 and burn-ups 30, 60, 80, 40, 50 MWd/kg for HP, MMR, LFR, PWR, MSR.
* Data: `smr_marine/data.json` (ports, services, sea-lane legs, nuclear facilities). Land outline: Natural Earth.

Run the tests with `pytest`.
