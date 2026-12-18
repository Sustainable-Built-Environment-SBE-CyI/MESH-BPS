"""Full building. Energy savings MESH vs withoutMESH (original facade, full building, 2023+2024) -> comparison_original facade, full building/energy_savings.png"""
import json, warnings
from pathlib import Path
import numpy as np, pandas as pd
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
warnings.filterwarnings("ignore")
HERE = Path(__file__).resolve().parents[2]
OUT = HERE / "figures" / "plots" / "output_2023_2024_multizonefacade_whole_building"
MESH, WO = "Prefab2_Mesh_multizonefacade", "Prefab2_withoutMesh1_whole_building"
KWH = 1 / 3.6e6
Z = {"Office 105": dict(dx="1 SPD DX HTG COIL 11", el="ELEC HTG COIL 13", clg="UNITARY - DX HEAT PUMP - CYCLING - 1 SPD DX CLG COIL 8"),
     "Lab 005": dict(dx="1 SPD DX HTG COIL 14", el="ELEC HTG COIL 16", clg="UNITARY - DX HEAT PUMP - CYCLING - 1 SPD DX CLG COIL 11")}

def load(model, year):
    d = json.load(open(HERE / ("runs_whole_building" if "withoutMesh" not in model else "runs_whole_building") / f"{model}_{year}" / "run" / "eplusout_hourly.json"))
    d["Rows"] = d["Rows"][next(i for i, r in enumerate(d["Rows"]) if next(iter(r)).strip().startswith("01/01")):]  # drop sizing design days
    cols = [c["Variable"] for c in d["Cols"]]; keys = [next(iter(r)) for r in d["Rows"]]
    df = pd.DataFrame([next(iter(r.values())) for r in d["Rows"]], columns=cols)
    t = pd.Series(pd.to_datetime([f"{year} " + k.strip().replace(" 24:00:00", " 00:00:00") for k in keys], format="%Y %m/%d %H:%M:%S"))
    t[[k.strip().endswith("24:00:00") for k in keys]] += pd.Timedelta(days=1)
    df.index = pd.DatetimeIndex(t); return df

data = {m: {y: load(m, y) for y in (2023, 2024)} for m in (MESH, WO)}
def coils(m, z, parts):
    return pd.concat([sum(data[m][y][z[k] + ":" + ("Cooling" if k == "clg" else "Heating") + " Coil Electricity Energy"] for k in parts) for y in (2023, 2024)]).resample("MS").sum() * KWH

fig, ax = plt.subplots(2, 2, figsize=(13, 8), gridspec_kw=dict(width_ratios=[2.3, 1]))
for i, (zn, z) in enumerate(Z.items()):
    mesh, wo = coils(MESH, z, ("dx", "el", "clg")), coils(WO, z, ("dx", "el", "clg"))
    sav = wo - mesh
    a = ax[i, 0]
    a.bar(sav.index, sav.values, width=20, color=np.where(sav >= 0, "tab:green", "tab:red"))
    a.axhline(0, color="k", lw=.8); a.set_ylabel("saving [kWh/month]"); a.grid(alpha=.3)
    a.set_title(f"{zn}: monthly coil electricity saving (withoutMESH - MESH)")
    tot_s, tot_w = sav.sum(), wo.sum()
    a.text(.01, .95, f"2y total: {tot_s:.0f} kWh ({tot_s / tot_w * 100:.1f} %)", transform=a.transAxes, va="top", weight="bold")
    b = ax[i, 1]
    cats = {"Heating coils": ("dx", "el"), "Cooling coil": ("clg",)}
    names, vals = [], []
    for n, p in cats.items():
        s = (coils(WO, z, p) - coils(MESH, z, p)).sum(); names.append(n); vals.append(s)
    names.append("Total"); vals.append(sum(vals))
    b.bar(names, vals, color=["tab:green" if v >= 0 else "tab:red" for v in vals])
    for k, v in enumerate(vals): b.text(k, v, f"{v:.0f}", ha="center", va="bottom" if v >= 0 else "top")
    b.axhline(0, color="k", lw=.8); b.set_ylabel("saving 2023+2024 [kWh]"); b.grid(alpha=.3, axis="y"); b.set_title(f"{zn}: by coil type")
fig.suptitle("MESH energy savings vs. without MESH (original facade, full building, 2023+2024, positive = MESH saves)")
plt.tight_layout(); plt.savefig(OUT / "22_energy_savings_by_month_and_coil_type.png", dpi=150)
