"""Table of coil-electricity savings, Current design (current_design) -> Ground intakes (ground_intakes), 2023+2024 -> savings_current_design_ground_intakes.xlsx
Same layout as optimised_2y_adiabatic/savings_current_vs_ground_intakes.xlsx (v10 -> v11).
    python savings_current_design_ground_intakes.py            # current_design -> ground_intakes
    python savings_current_design_ground_intakes.py 10 11      # check: reproduces the v10 -> v11 table
"""
import sys
from pathlib import Path
import pandas as pd, openpyxl
HERE = Path(__file__).resolve().parent
A, B = (sys.argv[1:3] if len(sys.argv) > 2 else ("12", "13"))
TEMPLATE = HERE / "savings_current_vs_ground_intakes.xlsx"
OUT = HERE / ("savings_current_design_ground_intakes.xlsx" if (A, B) == ("12", "13") else f"check_savings_v{A}_v{B}.xlsx")
NA, NB = "Current design", "Ground intakes"

def folder(v):  # v10/v11 live in the project's optimised_2y_adiabatic folder, current_design/ground_intakes here
    n = {"12": "current_design", "13": "ground_intakes"}.get(str(v), f"v{v}")
    return (HERE if int(v) >= 12 else HERE.parent.parent / "optimised_2y_adiabatic") / f"comparison_cutwalls_{n}" / f"comparison_cutwalls_{n}.xlsx"

def load(v):
    t = pd.read_excel(folder(v), "summary")
    t = t[t.period.astype(str) == "2023+2024"].set_index(["zone", "quantity"])
    return t

ta, tb = load(A), load(B)
rows = []
for zone in ("Office 105", "Lab 005"):
    for use, q in (("Heating", "TOTAL heating coils (elec)"), ("Cooling", "Cooling coil (elec)"), ("Total", "TOTAL coils, heating+cooling (elec)")):
        a, b = ta.loc[(zone, q)], tb.loc[(zone, q)]
        assert abs(a["withoutMESH [kWh]"] - b["withoutMESH [kWh]"]) < 1e-6, "withoutMESH differs between the two versions"
        wo = a["withoutMESH [kWh]"]
        rows.append((zone, use, wo, a["MESH [kWh]"], wo - a["MESH [kWh]"], b["MESH [kWh]"], wo - b["MESH [kWh]"]))
tot = ["Both zones", "Total"] + [sum(r[i] for r in rows if r[1] == "Total") for i in (2, 3, 4, 5, 6)]
rows.append(tuple(tot))
num = pd.DataFrame(rows, columns=["Zone", "Use", "wo", "ma", "sa", "mb", "sb"])
num["pa"], num["pb"] = 100 * num.sa / num.wo, 100 * num.sb / num.wo

def f(x): return f"{x:.1f}".replace("-", "−")
wb = openpyxl.load_workbook(TEMPLATE)
ws1, ws2 = wb.worksheets
ws1.title = f"{NA} vs {NB}"[:31]
hdr = ["Zone", "Use", "Without MESH [kWh]", f"MESH [kWh] {NA} → {NB}", f"Saving [kWh] {NA} → {NB}", f"Saving [%] {NA} → {NB}"]
for j, h in enumerate(hdr, 1): ws1.cell(1, j, h)
for i, r in enumerate(num.itertuples(index=False), 2):
    vals = [r.Zone, r.Use, round(r.wo, 1), f"{f(r.ma)} → {f(r.mb)}", f"{f(r.sa)} → {f(r.sb)}", f"{f(r.pa)} → {f(r.pb)}"]
    for j, v in enumerate(vals, 1): ws1.cell(i, j, v)
hdr2 = ["Zone", "Use", "Without MESH [kWh]", f"{NA} MESH [kWh]", f"{NA} saving [kWh]", f"{NA} saving [%]",
        f"{NB} MESH [kWh]", f"{NB} saving [kWh]", f"{NB} saving [%]"]
for j, h in enumerate(hdr2, 1): ws2.cell(1, j, h)
for i, r in enumerate(num.itertuples(index=False), 2):
    for j, v in enumerate([r.Zone, r.Use, r.wo, r.ma, r.sa, r.pa, r.mb, r.sb, r.pb], 1): ws2.cell(i, j, v)
wb.save(OUT)
print(OUT); print(pd.DataFrame([ [r.Zone, r.Use, ws1.cell(i,3).value, ws1.cell(i,4).value, ws1.cell(i,5).value, ws1.cell(i,6).value] for i, r in enumerate(num.itertuples(index=False), 2)]).to_string(index=False, header=False))
if (A, B) == ("10", "11"):
    old = openpyxl.load_workbook(TEMPLATE)
    for w_old, w_new in zip(old.worksheets, wb.worksheets):
        for ro, rn in zip(w_old.iter_rows(min_row=2, max_row=8, values_only=True), w_new.iter_rows(min_row=2, max_row=8, values_only=True)):
            for x, y in zip(ro, rn):
                assert (abs(x - y) < 1e-6 if isinstance(x, float) else x == y), (x, y)
    print("v10 -> v11 reproduced exactly")
