"""Summary of coil electricity savings (2023+2024) for the equal-insulation versions, before and after.
Reads eplusout.sql of every run, checks the comparison spreadsheets against it -> savings_summary_whole_building.xlsx"""
import sqlite3
from pathlib import Path
import pandas as pd
R = Path(__file__).resolve().parent
A = R / "adiabatic"
C = "UNITARY - DX HEAT PUMP - CYCLING - 1 SPD DX CLG COIL "
Z = {"Office 105": ("8", "11", "13"), "Lab 005": ("11", "14", "16")}

def run(base, model):
    out = {}
    for zn, n in Z.items():
        total = 0
        for y in (2023, 2024):
            db = sqlite3.connect(base / f"{model}_{y}" / "run" / "eplusout.sql")
            total += db.execute("""select sum(d.Value)/3.6e6 from ReportData d join ReportDataDictionary dd using(ReportDataDictionaryIndex)
                join Time t using(TimeIndex) join EnvironmentPeriods e using(EnvironmentPeriodIndex)
                where e.EnvironmentType=3 and dd.ReportingFrequency='Hourly' and dd.Name like '%Coil Electricity Energy' and dd.KeyValue in (?,?,?)""",
                (C + n[0], "1 SPD DX HTG COIL " + n[1], "ELEC HTG COIL " + n[2])).fetchone()[0]
        out[zn] = total
    out["Both rooms"] = sum(out.values())
    return out

def cut(v, mesh):
    n = {12: "current_design", 13: "ground_intakes"}.get(v, f"v{v}")
    return ((A if v >= 12 else R.parent / "optimised_2y_adiabatic") / f"runs_cutwalls_{n}", f"Prefab2_{'Mesh_multizonefacade' if mesh else 'withoutMesh1'}_cutwalls_{n}")
FULL = (R / "runs_whole_building", "Prefab2_Mesh_multizonefacade"); V10D = (R / "runs_whole_building", "Prefab2_Mesh_multizonefacade_v10design")
WO_OLD = (R.parent / "runs_2y", "Prefab2_withoutMesh1"); WO_NEW = (R / "runs_whole_building", "Prefab2_withoutMesh1_whole_building")
PAIRS = [  # label, old (mesh, without), new (mesh, without), spreadsheet of the new version
    ("Adiabatic, current design (earlier model, v10 → equal insulation)", (cut(10, 1), cut(10, 0)), (cut(12, 1), cut(12, 0)), A / "comparison_cutwalls_current_design/comparison_cutwalls_current_design.xlsx"),
    ("Adiabatic, ground intakes (earlier model, v11 → equal insulation)", (cut(11, 1), cut(11, 0)), (cut(13, 1), cut(13, 0)), A / "comparison_cutwalls_ground_intakes/comparison_cutwalls_ground_intakes.xlsx"),
    ("Full building, original facade", (FULL, WO_OLD), (FULL, WO_NEW), R / "comparison_multizonefacade_whole_building/comparison_multizonefacade_whole_building.xlsx"),
    ("Full building, v10 design", (V10D, WO_OLD), (V10D, WO_NEW), R / "comparison_v10design_whole_building/comparison_v10design_whole_building.xlsx")]
rows = []
for label, old, new, sheet in PAIRS:
    x = pd.read_excel(sheet, "summary")
    x = x[(x.period.astype(str) == "2023+2024") & (x.quantity == "TOTAL coils, heating+cooling (elec)")].set_index("zone")
    (mo, wo), (mn, wn) = (tuple(run(*p) for p in pair) for pair in (old, new))
    for zn in mn:
        if zn in x.index:
            assert abs(x.loc[zn, "MESH [kWh]"] - mn[zn]) < .05 and abs(x.loc[zn, "withoutMESH [kWh]"] - wn[zn]) < .05, (label, zn)
        rows.append({"model pair": label, "zone": zn, "MESH [kWh]": mn[zn], "without MESH [kWh]": wn[zn], "Saving [kWh]": wn[zn] - mn[zn],
                     "Saving [%]": 100 * (wn[zn] - mn[zn]) / wn[zn], "Saving before [kWh]": wo[zn] - mo[zn], "Saving before [%]": 100 * (wo[zn] - mo[zn]) / wo[zn]})
t = pd.DataFrame(rows).round(1)
t.to_excel(R / "savings_summary_whole_building.xlsx", index=False)
pd.set_option("display.width", 220); print(t.to_string(index=False)); print("spreadsheets agree with eplusout.sql")
