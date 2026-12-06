"""MESH vs withoutMESH for Office 105 and Lab 005 (2023+2024): zone loads and the coils of their own air loops."""
import pandas as pd
exec(open(__import__("pathlib").Path(__file__).with_name("compare_nonfacade.py")).read().split("data = {m:")[0])
data = {m: {y: load(m, y) for y in (2023, 2024)} for m in (MESH, WO)}
Z = {"Office 105": dict(zone="OFFICE105 1", dx="1 SPD DX HTG COIL 11", el="ELEC HTG COIL 13", clg="UNITARY - DX HEAT PUMP - CYCLING - 1 SPD DX CLG COIL 8"),
     "Lab 005":    dict(zone="WATERLAB005 1", dx="1 SPD DX HTG COIL 14", el="ELEC HTG COIL 16", clg="UNITARY - DX HEAT PUMP - CYCLING - 1 SPD DX CLG COIL 11")}
def col(df, name, var):
    return df[name + ":" + var].sum() * KWH
rows = []
for per, yrs in (("2023", (2023,)), ("2024", (2024,)), ("2023+2024", (2023, 2024))):
    for zn, z in Z.items():
        qs = {"Zone sensible heating (thermal)": (z["zone"], "Zone Air System Sensible Heating Energy"),
              "Zone sensible cooling (thermal)": (z["zone"], "Zone Air System Sensible Cooling Energy"),
              "Heating coil - DX heat pump (elec)": (z["dx"], "Heating Coil Electricity Energy"),
              "Heating coil - electric reheat (elec)": (z["el"], "Heating Coil Electricity Energy"),
              "Cooling coil (elec)": (z["clg"], "Cooling Coil Electricity Energy")}
        v = {name: {m: sum(col(data[m][y], *k) for y in yrs) for m in (MESH, WO)} for name, k in qs.items()}
        v["TOTAL heating coils (elec)"] = {m: v["Heating coil - DX heat pump (elec)"][m] + v["Heating coil - electric reheat (elec)"][m] for m in (MESH, WO)}
        v["TOTAL coils, heating+cooling (elec)"] = {m: v["TOTAL heating coils (elec)"][m] + v["Cooling coil (elec)"][m] for m in (MESH, WO)}
        v["TOTAL zone thermal, heating+cooling"] = {m: v["Zone sensible heating (thermal)"][m] + v["Zone sensible cooling (thermal)"][m] for m in (MESH, WO)}
        for q, d in v.items():
            rows.append({"period": per, "zone": zn, "quantity": q, "MESH [kWh]": d[MESH], "withoutMESH [kWh]": d[WO],
                         "difference [kWh]": d[MESH] - d[WO], "saving [%]": (d[WO] - d[MESH]) / d[WO] * 100 if d[WO] else float("nan")})
t = pd.DataFrame(rows)
t.to_excel(str(HERE / "results" / "comparison_nonfacade" / "office105_lab005.xlsx"), index=False)
pd.set_option("display.width", 200)
print(t.round(1).to_string(index=False))
