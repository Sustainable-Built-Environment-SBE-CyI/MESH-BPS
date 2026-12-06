"""MESH vs withoutMESH (optimised models, 2023 + 2024): energy and electricity of the zones apart from the facade zones.
Facade zones = SOUTHTOP, SOUTHBOTTOM, EASTTOP, EASTBOTTOM, CHIMMNEY (they exist only in the MESH model).
 - thermal: Zone Air System Sensible Heating/Cooling Energy of the non-facade zones (zone variables, matched zone by zone)
 - electricity: heating / cooling coil electricity (no coil serves a facade zone: their zone loads are zero) and
   the electric equipment (object level)."""
import json, re
from pathlib import Path
import numpy as np, pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

HERE = Path(__file__).resolve().parent.parent   # repository root
OUT = HERE / "results" / "comparison_nonfacade"; OUT.mkdir(exist_ok=True)
FAC = ("SOUTHTOP", "SOUTHBOTTOM", "EASTTOP", "EASTBOTTOM", "CHIMMNEY")
MESH, WO = "Prefab2_Mesh_multizonefacade", "Prefab2_withoutMesh1"
KWH = 1 / 3.6e6


def load(model, year):
    d = json.load(open(HERE / "runs_2y" / f"{model}_{year}" / "run" / "eplusout_hourly.json"))
    cols = [c["Variable"] for c in d["Cols"]]
    keys = [next(iter(r)) for r in d["Rows"]]
    df = pd.DataFrame([next(iter(r.values())) for r in d["Rows"]], columns=cols)
    t = pd.to_datetime([f"{year} " + k.strip().replace(" 24:00:00", " 00:00:00") for k in keys], format="%Y %m/%d %H:%M:%S")
    t = pd.Series(t)
    t[[k.strip().endswith("24:00:00") for k in keys]] += pd.Timedelta(days=1)
    df.index = pd.DatetimeIndex(t)
    return df


def pick(df, suffix, facade):
    cols = [c for c in df.columns if c.endswith(":" + suffix) and c.upper().startswith(FAC) == facade]
    return df[cols]


def tables(df):
    z = lambda s: pick(df, s, False)
    parts = {
        "Zone heating (thermal)": z("Zone Air System Sensible Heating Energy"),
        "Zone cooling (thermal)": z("Zone Air System Sensible Cooling Energy"),
        "Heating coils (electricity)": pick(df, "Heating Coil Electricity Energy", False),
        "Cooling coils (electricity)": pick(df, "Cooling Coil Electricity Energy", False),
        "Electric equipment (electricity)": pick(df, "Electric Equipment Electricity Energy", False),
    }
    return parts


data = {m: {y: load(m, y) for y in (2023, 2024)} for m in (MESH, WO)}
# facade-zone check
chk = {m: sum(pick(data[m][y], s, True).sum().sum() for y in (2023, 2024) for s in
              ("Zone Air System Sensible Heating Energy", "Zone Air System Sensible Cooling Energy")) * KWH for m in (MESH, WO)}
print("facade-zone sensible heating+cooling [kWh]:", chk)

rows = []
for label, years in (("2023", (2023,)), ("2024", (2024,)), ("2023+2024", (2023, 2024))):
    for q in tables(data[MESH][2023]):
        v = {m: sum(tables(data[m][y])[q].sum().sum() for y in years) * KWH for m in (MESH, WO)}
        rows.append({"period": label, "quantity": q, "MESH [kWh]": v[MESH], "withoutMESH [kWh]": v[WO],
                     "difference [kWh]": v[MESH] - v[WO], "saving [%]": (v[WO] - v[MESH]) / v[WO] * 100 if v[WO] else np.nan})
tab = pd.DataFrame(rows)
for label, g in tab.groupby("period", sort=False):
    el = g[g.quantity.str.contains("electricity")]
    hv = g[g.quantity.str.contains("coils")]
    for name, sel in (("HVAC electricity (coils)", hv), ("Electricity incl. equipment", el)):
        a, b = sel["MESH [kWh]"].sum(), sel["withoutMESH [kWh]"].sum()
        tab.loc[len(tab)] = {"period": label, "quantity": "TOTAL " + name, "MESH [kWh]": a, "withoutMESH [kWh]": b,
                             "difference [kWh]": a - b, "saving [%]": (b - a) / b * 100}
    th = g[g.quantity.str.contains("thermal")]
    a, b = th["MESH [kWh]"].sum(), th["withoutMESH [kWh]"].sum()
    tab.loc[len(tab)] = {"period": label, "quantity": "TOTAL thermal (heating + cooling)", "MESH [kWh]": a, "withoutMESH [kWh]": b,
                         "difference [kWh]": a - b, "saving [%]": (b - a) / b * 100}
tab = tab.sort_values("period", kind="stable").reset_index(drop=True)
print(tab.round(1).to_string(index=False))

# per zone thermal (2 years)
zt = {}
for m in (MESH, WO):
    s = 0
    for y in (2023, 2024):
        p = tables(data[m][y])
        s = s + (p["Zone heating (thermal)"].sum().rename(lambda c: c.split(":")[0]) + p["Zone cooling (thermal)"].sum().rename(lambda c: c.split(":")[0])) * KWH
    zt[m] = s
zone = pd.DataFrame({"MESH [kWh]": zt[MESH], "withoutMESH [kWh]": zt[WO]}).dropna()
zone["difference [kWh]"] = zone["MESH [kWh]"] - zone["withoutMESH [kWh]"]
zone = zone.sort_values("difference [kWh]")

with pd.ExcelWriter(OUT / "comparison_nonfacade_zones.xlsx") as xw:
    tab.to_excel(xw, "totals", index=False); zone.to_excel(xw, "thermal_by_zone")

# plots
def monthly(m, key):
    out = []
    for y in (2023, 2024):
        s = tables(data[m][y])[key].sum(axis=1) * KWH
        out.append(s.resample("MS").sum())
    return pd.concat(out)

fig, axes = plt.subplots(2, 1, figsize=(13, 8), sharex=True)
for ax, key in zip(axes, ("Cooling coils (electricity)", "Heating coils (electricity)")):
    a, b = monthly(MESH, key), monthly(WO, key)
    x = np.arange(len(a)); w = 0.4
    ax.bar(x - w / 2, a.values, w, label="MESH"); ax.bar(x + w / 2, b.values, w, label="withoutMESH")
    ax.set_ylabel("kWh / month"); ax.set_title(key.replace(" (electricity)", " electricity") + " – non-facade zones"); ax.legend(); ax.grid(alpha=.3)
axes[1].set_xticks(np.arange(len(a))); axes[1].set_xticklabels([d.strftime("%b %y") for d in a.index], rotation=45)
fig.tight_layout(); fig.savefig(OUT / "01_monthly_HVAC_electricity_nonfacade.png", dpi=150); fig.savefig(OUT / "01_monthly_HVAC_electricity_nonfacade.pdf"); plt.close(fig)

fig, ax = plt.subplots(figsize=(11, 6))
ax.barh(zone.index, zone["difference [kWh]"], color=np.where(zone["difference [kWh]"] > 0, "tab:red", "tab:green"))
ax.axvline(0, color="k", lw=.8); ax.set_xlabel("MESH − withoutMESH, zone sensible heating + cooling, 2023+2024 [kWh] (>0: MESH uses more)")
ax.set_title("Thermal energy difference by zone (non-facade zones)"); ax.grid(alpha=.3, axis="x")
fig.tight_layout(); fig.savefig(OUT / "02_thermal_difference_by_zone.png", dpi=150); fig.savefig(OUT / "02_thermal_difference_by_zone.pdf"); plt.close(fig)

fig, ax = plt.subplots(figsize=(8, 5))
t = tab[tab.period == "2023+2024"].set_index("quantity")
names = [q for q in t.index if q.startswith("TOTAL")]
x = np.arange(len(names)); w = .4
ax.bar(x - w / 2, t.loc[names, "MESH [kWh]"], w, label="MESH"); ax.bar(x + w / 2, t.loc[names, "withoutMESH [kWh]"], w, label="withoutMESH")
ax.set_xticks(x); ax.set_xticklabels([n.replace("TOTAL ", "").replace(" (", "\n(") for n in names], fontsize=8)
ax.set_ylabel("kWh, 2023+2024"); ax.set_title("Totals, zones apart from the facade"); ax.legend(); ax.grid(alpha=.3, axis="y")
fig.tight_layout(); fig.savefig(OUT / "03_totals_nonfacade.png", dpi=150); fig.savefig(OUT / "03_totals_nonfacade.pdf"); plt.close(fig)
print("saved to", OUT)
