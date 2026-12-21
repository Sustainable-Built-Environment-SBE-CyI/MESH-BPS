"""Thermal comfort (Fanger PPD) and heating / cooling coil electricity: baseline (withoutMESH) vs MESH current design
vs MESH ground intakes, Office 105 and Lab 005, 2023 + 2024 (adiabatic study).

Output (figures/plots/output_2023_2024_comfort_comparison/):
  comfort_comparison_monthly.png / .pdf                   monthly mean PPD (occupied hours), heating and cooling electricity
  comfort_comparison_totals.png / .pdf                    totals per case
  comfort_comparison_working_hours_monthly.png / .pdf     same, PPD only over the HVAC-controlled working hours
  comfort_comparison_working_hours_totals.png / .pdf      same, PPD only over the HVAC-controlled working hours
  comfort_comparison.xlsx                                 the numbers behind all figures
PPD is averaged over (a) the hours in which the zone is occupied (Zone People Occupant Count > 0) and (b) the occupied
hours inside the HVAC-controlled working window WORK_HOURS (06:00-17:00 clock time: heating setpoint 21 C from 06:00,
cooling setpoint 26 C from 09:00; outside the window the setpoints are the 14 C setback / 37 C cooling-off values).
Heating = DX heating coil + electric reheat coil, cooling = DX cooling coil (coil electricity only, no fans)."""
import json, warnings
from pathlib import Path
import numpy as np, pandas as pd
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
warnings.filterwarnings("ignore")

ROOT = Path(__file__).resolve().parents[2]
AD = ROOT / "adiabatic"
OUT = Path(__file__).resolve().parent / "output_2023_2024_comfort_comparison"; OUT.mkdir(exist_ok=True)
KWH = 1 / 3.6e6
YEARS = (2023, 2024)
WORK_HOURS = (6, 17)      # HVAC-controlled window, clock hours [start, end): 06:00-17:00 (time stamps are hour-ending)
# case -> (runs folder, model name); the withoutMESH baseline is the same model in both adiabatic versions
CASES = {"Baseline (without MESH)": ("runs_cutwalls_current_design", "Prefab2_withoutMesh1_cutwalls_current_design"),
         "MESH, current design": ("runs_cutwalls_current_design", "Prefab2_Mesh_multizonefacade_cutwalls_current_design"),
         "MESH, ground intakes": ("runs_cutwalls_ground_intakes", "Prefab2_Mesh_multizonefacade_cutwalls_ground_intakes")}
COLORS = {"Baseline (without MESH)": "0.45", "MESH, current design": "tab:blue", "MESH, ground intakes": "tab:green"}
ZONES = {"Office 105": dict(people="OFFICE105 PEOPLE 1", dx="1 SPD DX HTG COIL 11", el="ELEC HTG COIL 13",
                            clg="UNITARY - DX HEAT PUMP - CYCLING - 1 SPD DX CLG COIL 8"),
         "Lab 005": dict(people="WATERLAB005 PEOPLE 2", dx="1 SPD DX HTG COIL 14", el="ELEC HTG COIL 16",
                         clg="UNITARY - DX HEAT PUMP - CYCLING - 1 SPD DX CLG COIL 11")}
PPD_OCC, PPD_WRK = "PPD [%] (occupied hours)", "PPD [%] (working hours)"


def load(folder, model, year):
    d = json.load(open(AD / folder / f"{model}_{year}" / "run" / "eplusout_hourly.json"))
    d["Rows"] = d["Rows"][next(i for i, r in enumerate(d["Rows"]) if next(iter(r)).strip().startswith("01/01")):]  # drop design days
    cols = [c["Variable"] for c in d["Cols"]]
    keys = [next(iter(r)) for r in d["Rows"]]
    df = pd.DataFrame([next(iter(r.values())) for r in d["Rows"]], columns=cols)
    t = pd.Series(pd.to_datetime([f"{year} " + k.strip().replace(" 24:00:00", " 00:00:00") for k in keys], format="%Y %m/%d %H:%M:%S"))
    t[[k.strip().endswith("24:00:00") for k in keys]] += pd.Timedelta(days=1)
    df.index = pd.DatetimeIndex(t)
    return df


def occupant_column(df, people):
    zone = people.split(" PEOPLE")[0]
    cand = [c for c in df.columns if c.endswith("Zone People Occupant Count") and c.startswith(zone + " ")]
    if not cand:
        raise KeyError(f"no 'Zone People Occupant Count' column for {people}")
    return cand[0]


data = {c: pd.concat([load(f, m, y) for y in YEARS]) for c, (f, m) in CASES.items()}
monthly, totals = {}, []
for zn, z in ZONES.items():
    for case, df in data.items():
        occ = df[occupant_column(df, z["people"])] > 0
        # time stamps are hour-ending: the hour 06:00-07:00 carries the stamp 07:00
        wrk = occ & (df.index.hour >= WORK_HOURS[0] + 1) & (df.index.hour <= WORK_HOURS[1])
        ppd = df[f"{z['people']}:Zone Thermal Comfort Fanger Model PPD"]
        pmv = df[f"{z['people']}:Zone Thermal Comfort Fanger Model PMV"]
        heat = (df[f"{z['dx']}:Heating Coil Electricity Energy"] + df[f"{z['el']}:Heating Coil Electricity Energy"]) * KWH
        cool = df[f"{z['clg']}:Cooling Coil Electricity Energy"] * KWH
        idx = ppd.resample("MS").mean().index
        monthly[(zn, case)] = pd.DataFrame({PPD_OCC: ppd[occ].resample("MS").mean().reindex(idx),
                                            PPD_WRK: ppd[wrk].resample("MS").mean().reindex(idx),
                                            "Heating electricity [kWh]": heat.resample("MS").sum(),
                                            "Cooling electricity [kWh]": cool.resample("MS").sum()})
        totals.append({"Zone": zn, "Case": case, "Occupied hours": int(occ.sum()),
                       "Mean PPD [%] (occupied)": ppd[occ].mean(), "Mean PMV [-] (occupied)": pmv[occ].mean(),
                       "Occupied hours with PPD > 10 % [%]": 100 * (ppd[occ] > 10).mean(),
                       "Working hours": int(wrk.sum()),
                       "Mean PPD [%] (working hours)": ppd[wrk].mean(), "Mean PMV [-] (working hours)": pmv[wrk].mean(),
                       "Working hours with PPD > 10 % [%]": 100 * (ppd[wrk] > 10).mean(),
                       "Heating electricity [kWh]": heat.sum(), "Cooling electricity [kWh]": cool.sum(),
                       "Heating + cooling [kWh]": heat.sum() + cool.sum()})
tot = pd.DataFrame(totals)


def fig_monthly(ppd_col, ppd_title, name, suptitle):
    quant = [ppd_col, "Heating electricity [kWh]", "Cooling electricity [kWh]"]
    fig, ax = plt.subplots(3, 2, figsize=(14, 10), sharex=True)
    for j, zn in enumerate(ZONES):
        for i, q in enumerate(quant):
            a = ax[i, j]
            if i == 0:
                for case in CASES:
                    s = monthly[(zn, case)][q]
                    a.plot(s.index, s.values, marker="o", ms=3, lw=1.6, color=COLORS[case], label=case)
                a.set_ylabel("mean PPD [%]")
            else:
                w = 8
                for k, case in enumerate(CASES):
                    s = monthly[(zn, case)][q]
                    a.bar(s.index + pd.Timedelta(days=(k - 1) * w + 15), s.values, width=w, color=COLORS[case], label=case)
                a.set_ylabel("kWh / month")
            a.grid(alpha=.3)
            a.set_title(f"{zn}: " + (ppd_title if i == 0 else q.replace(" [kWh]", "") + " per month"), fontsize=10)
    ax[0, 0].legend(fontsize=8)
    fig.suptitle(suptitle)
    plt.tight_layout()
    for ext in ("png", "pdf"):
        plt.savefig(OUT / f"{name}.{ext}", dpi=150)
    plt.close()


def fig_totals(ppd_col, ppd_label, name, suptitle):
    pan = [(ppd_col, ppd_label), ("Heating electricity [kWh]", "heating electricity 2023+2024 [kWh]"),
           ("Cooling electricity [kWh]", "cooling electricity 2023+2024 [kWh]")]
    fig, ax = plt.subplots(2, 3, figsize=(13, 7))
    for r, zn in enumerate(ZONES):
        t = tot[tot.Zone == zn].set_index("Case").loc[list(CASES)]
        for c, (col, lab) in enumerate(pan):
            a = ax[r, c]
            v = t[col]
            a.bar(range(3), v.values, color=[COLORS[k] for k in CASES])
            for k, x in enumerate(v.values):
                extra = ""
                if k and c:
                    extra = f"\n{(x / v.values[0] - 1) * 100:+.1f} %"
                elif k:
                    extra = f"\n{x - v.values[0]:+.1f}"
                a.text(k, x, f"{x:.1f}{extra}", ha="center", va="bottom", fontsize=8)
            a.set_xticks(range(3)); a.set_xticklabels(["Baseline", "Current\ndesign", "Ground\nintakes"], fontsize=9)
            a.set_ylim(0, v.max() * 1.25); a.grid(alpha=.3, axis="y"); a.set_title(f"{zn}: {lab}", fontsize=9)
    fig.suptitle(suptitle)
    plt.tight_layout()
    for ext in ("png", "pdf"):
        plt.savefig(OUT / f"{name}.{ext}", dpi=150)
    plt.close()


TT = "Thermal comfort and coil electricity, baseline vs MESH current design vs MESH ground intakes (2023 + 2024)"
fig_monthly(PPD_OCC, "PPD (occupied hours)", "comfort_comparison_monthly", TT)
fig_totals("Mean PPD [%] (occupied)", "mean PPD, occupied hours [%]", "comfort_comparison_totals",
           "Totals 2023 + 2024, PPD over occupied hours (percentages / differences are relative to the baseline)")
wh = f"{WORK_HOURS[0]:02d}:00-{WORK_HOURS[1]:02d}:00"
fig_monthly(PPD_WRK, f"PPD (HVAC-controlled working hours {wh})", "comfort_comparison_working_hours_monthly", TT + f"\nPPD only over the HVAC-controlled working hours ({wh})")
fig_totals("Mean PPD [%] (working hours)", f"mean PPD, working hours {wh} [%]", "comfort_comparison_working_hours_totals",
           f"Totals 2023 + 2024, PPD over the HVAC-controlled working hours {wh} (percentages / differences are relative to the baseline)")

with pd.ExcelWriter(OUT / "comfort_comparison.xlsx") as xw:
    tot.round(3).to_excel(xw, sheet_name="totals 2023 + 2024", index=False)
    for (zn, case), df in monthly.items():
        df.round(3).to_excel(xw, sheet_name=f"{zn} - {case}".replace("MESH, ", "")[:31].replace("(", "").replace(")", ""))
print(tot.round(2).to_string(index=False))
