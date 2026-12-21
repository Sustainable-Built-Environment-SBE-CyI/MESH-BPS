"""Savings table by zone and use (Heating / Cooling / Total; Office 105, Lab 005, both zones) for the adiabatic study,
one sheet per case (current design, ground intakes) -> savings_table.xlsx

Columns: Without MESH [kWh | kWh/m2/a], With MESH [kWh | kWh/m2/a], Savings [kWh | %].
kWh/m2/a = kWh / simulated years / REF_AREA_M2.  REF_AREA_M2 = 60 m2 is the reference area implied by the values of the
requested table (e.g. 2948.8 kWh over 2 years -> 24.6 kWh/m2/a); change it here if another area should be used.
Heating = DX heating coil + electric reheat; cooling = DX cooling coil (coil electricity, no fans/lights/equipment)."""
from pathlib import Path
import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill, Border, Side
from openpyxl.utils import get_column_letter

HERE = Path(__file__).resolve().parent
REF_AREA_M2 = 60.0
CASES = {"Current design": "comparison_cutwalls_current_design", "Ground intakes": "comparison_cutwalls_ground_intakes"}
USE = {"Heating": "TOTAL heating coils (elec)", "Cooling": "Cooling coil (elec)", "Total": "TOTAL coils, heating+cooling (elec)"}
ZONES = ["Office 105", "Lab 005"]

wb = Workbook(); wb.remove(wb.active)
ALL = {}                                           # case -> (rows, years)
thin = Side(style="thin", color="999999")
for case, folder in CASES.items():
    t = pd.read_excel(HERE / folder / f"{folder}.xlsx", "summary")
    period = "2023+2024" if (t.period.astype(str) == "2023+2024").any() else "TMY year"
    years = 2 if period == "2023+2024" else 1
    t = t[t.period.astype(str) == period].set_index(["zone", "quantity"])
    rows = []
    for z in ZONES:
        for u, q in USE.items():
            rows.append((z, u, t.loc[(z, q), "withoutMESH [kWh]"], t.loc[(z, q), "MESH [kWh]"]))
    for u in USE:
        rows.append(("Both zones", u, sum(r[2] for r in rows if r[1] == u and r[0] in ZONES), sum(r[3] for r in rows if r[1] == u and r[0] in ZONES)))
    ALL[case] = (rows, years)
    ws = wb.create_sheet(case)
    ws.append(["Zone", "Use", "Without MESH", None, "With MESH", None, "Savings", None])
    ws.append([None, None, "[kWh]", "[kWh/m2/a]", "[kWh]", "[kWh/m2/a]", "[kWh]", "[%]"])
    for c1, c2 in ((1, 1), (2, 2)):
        ws.merge_cells(start_row=1, start_column=c1, end_row=2, end_column=c2)
    for c in (3, 5, 7):
        ws.merge_cells(start_row=1, start_column=c, end_row=1, end_column=c + 1)
    for z, u, wo, me in rows:
        sav = wo - me
        ws.append([z, u, wo, wo / years / REF_AREA_M2, me, me / years / REF_AREA_M2, sav, sav / wo if wo else None])
    for row in ws.iter_rows(min_row=1, max_row=ws.max_row):
        for c in row:
            c.border = Border(top=thin, bottom=thin, left=thin, right=thin)
            c.alignment = Alignment(horizontal="center", vertical="center")
            if c.row <= 2:
                c.font = Font(bold=True); c.fill = PatternFill("solid", fgColor="DDE6F0")
            elif c.column >= 3:
                c.number_format = "0.0%" if c.column == 8 else ("0.0" if c.column in (3, 5, 7) else "0.00")
            if c.row > 2 and c.row % 3 == 1 and False: pass
    for r in range(3, ws.max_row + 1):                 # bold the Total rows
        if ws.cell(r, 2).value == "Total":
            for c in ws[r]: c.font = Font(bold=True)
    ws.cell(ws.max_row + 2, 1, f"Coil electricity, {'2023+2024' if years == 2 else 'TMY year (one simulated year)'}; positive saving = MESH uses less; "
                               f"fans, lighting and equipment not included. kWh/m2/a = kWh / {years} year(s) / {REF_AREA_M2:g} m2.")
    for j, w in enumerate((14, 10, 13, 13, 13, 13, 13, 10), 1):
        ws.column_dimensions[get_column_letter(j)].width = w
    print(case, period); print(pd.DataFrame(rows, columns=["zone", "use", "wo", "mesh"]).assign(sav=lambda d: d.wo - d.mesh).round(1).to_string(index=False))

# ---- third sheet: current design -> ground intakes in one table ("a -> b" in every changing cell) ----------------------
(ra, ya), (rb, yb) = ALL["Current design"], ALL["Ground intakes"]
assert ya == yb and all(abs(a[2] - b[2]) < 1e-6 for a, b in zip(ra, rb)), "withoutMESH baseline differs between the two cases"
ws = wb.create_sheet("Current design → Ground intakes")
ws.append(["Zone", "Use", "Without MESH", None, "With MESH", None, "Savings", None])
ws.append([None, None, "[kWh]", "[kWh/m2/a]", "[kWh]", "[kWh/m2/a]", "[kWh]", "[%]"])
for c1 in (1, 2):
    ws.merge_cells(start_row=1, start_column=c1, end_row=2, end_column=c1)
for c in (3, 5, 7):
    ws.merge_cells(start_row=1, start_column=c, end_row=1, end_column=c + 1)
arrow = lambda x, y, fmt: (f"{x:{fmt}} → {y:{fmt}}").replace("-", "−")
for a, b in zip(ra, rb):
    wo, ma, mb = a[2], a[3], b[3]
    k = ya * REF_AREA_M2
    ws.append([a[0], a[1], wo, wo / k, arrow(ma, mb, ".1f"), arrow(ma / k, mb / k, ".2f"), arrow(wo - ma, wo - mb, ".1f"),
               arrow(100 * (wo - ma) / wo, 100 * (wo - mb) / wo, ".1f")])
for row in ws.iter_rows(min_row=1, max_row=ws.max_row):
    for c in row:
        c.border = Border(top=thin, bottom=thin, left=thin, right=thin)
        c.alignment = Alignment(horizontal="center", vertical="center")
        if c.row <= 2:
            c.font = Font(bold=True); c.fill = PatternFill("solid", fgColor="DDE6F0")
        elif c.column in (3, 4):
            c.number_format = "0.0" if c.column == 3 else "0.00"
for r in range(3, ws.max_row + 1):
    if ws.cell(r, 2).value == "Total":
        for c in ws[r]: c.font = Font(bold=True)
ws.cell(ws.max_row + 2, 1, f"Values shown as 'current design → ground intakes'. Coil electricity, {'2023+2024' if ya == 2 else 'TMY year (one simulated year)'}; "
                           f"positive saving = MESH uses less; kWh/m2/a = kWh / {ya} year(s) / {REF_AREA_M2:g} m2.")
for j, w in enumerate((14, 10, 13, 13, 17, 17, 17, 15), 1):
    ws.column_dimensions[get_column_letter(j)].width = w
wb.save(HERE / "savings_table.xlsx")
print("written", HERE / "savings_table.xlsx")
