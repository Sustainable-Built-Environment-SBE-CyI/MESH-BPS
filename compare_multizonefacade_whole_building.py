"""MESH vs withoutMESH, original full-building models (2023+2024): Office 105 and Lab 005 -> comparison_multizonefacade_whole_building/"""
import json, sys
from pathlib import Path
import numpy as np, pandas as pd
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt

HERE = Path(__file__).resolve().parent
OUT = HERE / (sys.argv[1] if len(sys.argv) > 1 else "comparison_multizonefacade_whole_building"); OUT.mkdir(exist_ok=True)
MESH, WO = "Prefab2_Mesh_multizonefacade", "Prefab2_withoutMesh1_whole_building"
KWH = 1 / 3.6e6
Z = {"Office 105": dict(zone="OFFICE105 1", dx="1 SPD DX HTG COIL 11", el="ELEC HTG COIL 13", clg="UNITARY - DX HEAT PUMP - CYCLING - 1 SPD DX CLG COIL 8"),
     "Lab 005": dict(zone="WATERLAB005 1", dx="1 SPD DX HTG COIL 14", el="ELEC HTG COIL 16", clg="UNITARY - DX HEAT PUMP - CYCLING - 1 SPD DX CLG COIL 11")}


def load(model, year):
    d = json.load(open(HERE / ("runs_whole_building" if "withoutMesh" in model else "runs_whole_building") / f"{model}_{year}" / "run" / "eplusout_hourly.json"))
    d["Rows"] = d["Rows"][next(i for i, r in enumerate(d["Rows"]) if next(iter(r)).strip().startswith("01/01")):]  # drop sizing design days
    cols = [c["Variable"] for c in d["Cols"]]
    keys = [next(iter(r)) for r in d["Rows"]]
    df = pd.DataFrame([next(iter(r.values())) for r in d["Rows"]], columns=cols)
    t = pd.Series(pd.to_datetime([f"{year} " + k.strip().replace(" 24:00:00", " 00:00:00") for k in keys], format="%Y %m/%d %H:%M:%S"))
    t[[k.strip().endswith("24:00:00") for k in keys]] += pd.Timedelta(days=1)
    df.index = pd.DatetimeIndex(t)
    return df


data = {m: {y: load(m, y) for y in (2023, 2024)} for m in (MESH, WO)}
rows, monthly = [], []
for per, yrs in (("2023", (2023,)), ("2024", (2024,)), ("2023+2024", (2023, 2024))):
    for zn, z in Z.items():
        q = {"Zone sensible heating (thermal)": (z["zone"], "Zone Air System Sensible Heating Energy"),
             "Zone sensible cooling (thermal)": (z["zone"], "Zone Air System Sensible Cooling Energy"),
             "Heating coil - DX heat pump (elec)": (z["dx"], "Heating Coil Electricity Energy"),
             "Heating coil - electric reheat (elec)": (z["el"], "Heating Coil Electricity Energy"),
             "Cooling coil (elec)": (z["clg"], "Cooling Coil Electricity Energy")}
        v = {n: {m: sum(data[m][y][k[0] + ":" + k[1]].sum() * KWH for y in yrs) for m in (MESH, WO)} for n, k in q.items()}
        v["TOTAL heating coils (elec)"] = {m: v["Heating coil - DX heat pump (elec)"][m] + v["Heating coil - electric reheat (elec)"][m] for m in (MESH, WO)}
        v["TOTAL coils, heating+cooling (elec)"] = {m: v["TOTAL heating coils (elec)"][m] + v["Cooling coil (elec)"][m] for m in (MESH, WO)}
        v["TOTAL zone thermal, heating+cooling"] = {m: v["Zone sensible heating (thermal)"][m] + v["Zone sensible cooling (thermal)"][m] for m in (MESH, WO)}
        for n, d in v.items():
            rows.append({"period": per, "zone": zn, "quantity": n, "MESH [kWh]": d[MESH], "withoutMESH [kWh]": d[WO],
                         "difference [kWh]": d[MESH] - d[WO], "saving [%]": (d[WO] - d[MESH]) / d[WO] * 100 if d[WO] else np.nan})
t = pd.DataFrame(rows)
# mean zone air temperature
temp = [{"zone": zn, "model": m, "mean T [C]": np.mean([data[m][y][z["zone"] + ":Zone Mean Air Temperature"].mean() for y in (2023, 2024)])}
        for zn, z in Z.items() for m in (MESH, WO)]
with pd.ExcelWriter(OUT / "comparison_multizonefacade_whole_building.xlsx") as xw:
    t.to_excel(xw, "summary", index=False); pd.DataFrame(temp).to_excel(xw, "mean_temperature", index=False)
pd.set_option("display.width", 220)
print(t[t.period == "2023+2024"].round(1).to_string(index=False)); print(pd.DataFrame(temp).round(2).to_string(index=False))

# figure: monthly coil electricity (all coils) per zone
fig, ax = plt.subplots(1, 2, figsize=(12, 4), sharey=True)
for a, (zn, z) in zip(ax, Z.items()):
    for m, lab, c in ((MESH, "MESH", "tab:green"), (WO, "withoutMESH", "tab:gray")):
        s = pd.concat([sum(data[m][y][z[k] + ":" + var] for k, var in (("dx", "Heating Coil Electricity Energy"), ("el", "Heating Coil Electricity Energy"), ("clg", "Cooling Coil Electricity Energy"))) for y in (2023, 2024)]) * KWH
        s = s.resample("MS").sum(); s.plot(ax=a, label=lab, color=c, marker="o", ms=3)
    a.set_title(zn); a.set_ylabel("coil electricity [kWh/month]"); a.legend(); a.grid(alpha=.3)
plt.tight_layout(); plt.savefig(OUT / "monthly_coil_electricity.png", dpi=150)
