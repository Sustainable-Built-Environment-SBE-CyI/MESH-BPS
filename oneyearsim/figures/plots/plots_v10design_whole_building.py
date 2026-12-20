# -*- coding: utf-8 -*-
"""
MESH vs withoutMESH comparison plots - FULL BUILDING with the v10 facade design (runs_v10design; withoutMESH from runs_2y).
Derived from the CUTWALLS version (optimised_2y_adiabatic/runs_cutwalls).
Heating coil 8 of the original model is DX heating coil 14 here (Lab005); coil 11 = Office105.

Data come from the EnergyPlus hourly JSON output of the 2023 and 2024 runs made by
run_two_years.py (ERA5 weather), stacked into one two-year series per model:
  - runs_2y/Prefab2_Mesh_multizonefacade_<year>/run/eplusout_hourly.json   (MESH)
  - runs_2y/Prefab2_withoutMesh1_<year>/run/eplusout_hourly.json           (withoutMESH)
"""
import json
import re
from pathlib import Path

import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

# Fixed project location (does not depend on __file__ / working directory, which differ
# between IDE "run cell", "run file" and command-line runs).
ROOT = Path(__file__).resolve().parents[2]
FILE_NAME = "eplusout_hourly.json"
YEARS = [2023]
RUNS_DIRS = {"Prefab2_Mesh_multizonefacade_v10design": ROOT / "runs_whole_building", "Prefab2_withoutMesh1_whole_building": ROOT / "runs_whole_building"}
MODEL_MESH = "Prefab2_Mesh_multizonefacade_v10design"
MODEL_WO = "Prefab2_withoutMesh1_whole_building"
J_TO_KWH = 1 / 3.6e6


OUT_DIR = ROOT / "figures" / "plots" / "output_tmy_v10design_whole_building"
OUT_DIR.mkdir(parents=True, exist_ok=True)
print("Writing outputs to:", OUT_DIR)
_fig_count = 0


def finish_fig():
    """Save the current figure as PDF and SVG in ./output, then show it."""
    global _fig_count
    _fig_count += 1
    fig = plt.gcf()
    title = fig._suptitle.get_text() if fig._suptitle is not None else fig.axes[0].get_title()
    slug = re.sub(r"[^A-Za-z0-9]+", "_", title).strip("_")[:60]
    for ext in ("pdf", "svg"):
        try:
            fig.savefig(OUT_DIR / f"{_fig_count:02d}_{slug}.{ext}", bbox_inches="tight")
        except PermissionError:
            print(f"Could not overwrite {slug}.{ext} - close it in your viewer and re-run.")
    plt.show()


def load_eplus_json(path, year):
    """Return DataFrame (datetime index, columns = 'Variable') from an E+ JSON."""
    with open(path, encoding="utf-8") as f:
        d = json.load(f)
    cols = [c["Variable"] for c in d["Cols"]]
    stamps, rows = [], []
    for r in d["Rows"]:
        (k, v), = r.items()
        stamps.append(k)
        rows.append(v)
    df = pd.DataFrame(rows, columns=cols)
    # Drop leading design-day / warm-up rows: keep from the first 'MM/DD' == 01/01
    start = next(i for i, s in enumerate(stamps) if s.startswith("01/01"))
    df, stamps = df.iloc[start:].reset_index(drop=True), stamps[start:]
    # Timestamps use 24:00 convention -> build index from hour counter
    df.index = pd.Timestamp(f"{year}-01-01 01:00") + pd.to_timedelta(range(len(df)), unit="h")
    df.index.name = "time"
    expected = 8784 if pd.Timestamp(year=year, month=1, day=1).is_leap_year else 8760
    if len(df) != expected:
        raise ValueError(f"{path}: {len(df)} hourly rows, expected {expected} for {year}")
    return df


def load_years(model):
    """Stack the yearly runs of one model into a single time series."""
    frames = [load_eplus_json(RUNS_DIRS[model] / f"{model}_{y}" / "run" / FILE_NAME, y) for y in YEARS]
    if any(set(f.columns) != set(frames[0].columns) for f in frames):
        raise ValueError(f"{model}: the yearly runs have different output variables")
    df = pd.concat(frames)
    return df


df_mesh = load_years(MODEL_MESH)
df_wo = load_years(MODEL_WO)

# The v10 design has three facade areas split into two thermal zones. For the comparison with the sensors (figures 15-18
# and the MSE table) each pair is merged again, weighted by zone volume [m3] (from eplusout.eio).
import sqlite3
_db = sqlite3.connect(RUNS_DIRS[MODEL_MESH] / f"{MODEL_MESH}_2023" / "run" / "eplusout.sql")
_vol = {n.upper(): v for n, v in _db.execute("select ZoneName, Volume from Zones")}
_db.close()
SPLIT_ZONES = {z: (_vol[z], _vol[z + "2"]) for z in ("SOUTHBOTTOM", "SOUTHTOP", "EASTTOP")}
print("split-zone volumes [m3]:", SPLIT_ZONES)
df_exp = df_mesh.copy()
for _z, (_v1, _v2) in SPLIT_ZONES.items():
    _a, _b = f"{_z}:Zone Mean Air Temperature", f"{_z}2:Zone Mean Air Temperature"
    df_exp[_a] = (df_mesh[_a] * _v1 + df_mesh[_b] * _v2) / (_v1 + _v2)
    df_exp = df_exp.drop(columns=_b)

# Variable names (E+ JSON format "KEY:Variable name")
T_OFFICE105 = "OFFICE105 1:Zone Air Temperature"
T_LAB005 = "WATERLAB005 1:Zone Air Temperature"
COOL11 = "UNITARY - DX HEAT PUMP - CYCLING - 1 SPD DX CLG COIL 11:Cooling Coil Total Cooling Energy"
COOL8 = "UNITARY - DX HEAT PUMP - CYCLING - 1 SPD DX CLG COIL 8:Cooling Coil Total Cooling Energy"
HEAT11 = "1 SPD DX HTG COIL 11:Heating Coil Heating Energy"
HEAT8 = "1 SPD DX HTG COIL 14:Heating Coil Heating Energy"
CELEC11 = "UNITARY - DX HEAT PUMP - CYCLING - 1 SPD DX CLG COIL 11:Cooling Coil Electricity Energy"
CELEC8 = "UNITARY - DX HEAT PUMP - CYCLING - 1 SPD DX CLG COIL 8:Cooling Coil Electricity Energy"
HELEC11 = "1 SPD DX HTG COIL 11:Heating Coil Electricity Energy"
HELEC8 = "1 SPD DX HTG COIL 14:Heating Coil Electricity Energy"


def compare(var, scale=1.0):
    """Combined frame with MESH, withoutMESH, error (MESH - without) and cumulative error."""
    df = pd.DataFrame({
        "MESH": df_mesh[var] * scale,
        "withoutMESH": df_wo[var] * scale,
    })
    df["err"] = df["MESH"] - df["withoutMESH"]
    df["cum_err"] = df["err"].cumsum()
    return df


def plot_temperature(var, title):
    df = compare(var)
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(10, 6), sharex=True)
    df[["MESH", "withoutMESH"]].plot(ax=ax1, linewidth=1.1, style=["-", "--"])
    ax1.set_ylabel("Temp [°C]")
    ax1.set_title(title)
    ax1.grid(True, alpha=0.3)
    df["err"].plot(ax=ax2, color="tab:red", linewidth=1.1)
    ax2.axhline(0, color="k", linewidth=0.8, linestyle="--")
    ax2.set_ylabel("Error [°C]\n(MESH − without)")
    ax2.set_xlabel("Time")
    ax2.grid(True, alpha=0.3)
    plt.tight_layout()
    finish_fig()


def plot_energy(var, title, ylabel):
    """Energy in kWh. Left axes: hourly values / hourly error (MESH - without).
    Right axes: the corresponding cumulative energy / cumulative error."""
    df = compare(var, J_TO_KWH)
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(10, 7), sharex=True)

    # Top: hourly energy (left) + cumulative energy (right)
    ax1.plot(df.index, df["MESH"], "-", color="tab:blue", linewidth=1.0, label="MESH")
    ax1.plot(df.index, df["withoutMESH"], "--", color="tab:orange", linewidth=1.0, label="withoutMESH")
    ax1.set_ylabel(ylabel + " (hourly)")
    ax1.set_title(title)
    ax1.grid(True, alpha=0.3)
    ax1r = ax1.twinx()
    ax1r.plot(df.index, df["MESH"].cumsum(), "-", color="navy", linewidth=1.8, label="MESH cumulative")
    ax1r.plot(df.index, df["withoutMESH"].cumsum(), "--", color="darkred", linewidth=1.8,
              label="withoutMESH cumulative")
    ax1r.set_ylabel("Cumulative energy [kWh]")
    h1, l1 = ax1.get_legend_handles_labels()
    h2, l2 = ax1r.get_legend_handles_labels()
    ax1.legend(h1 + h2, l1 + l2, loc="upper left", fontsize=8)

    # Bottom: hourly error (left) + cumulative error (right)
    ax2.plot(df.index, df["err"], color="tab:red", linewidth=1.0, label="Error")
    ax2.axhline(0, color="k", linewidth=0.8, linestyle="--")
    ax2.set_ylabel("Error [kWh]\n(MESH − without)")
    ax2.set_xlabel("Time")
    ax2.grid(True, alpha=0.3)
    ax2r = ax2.twinx()
    ax2r.plot(df.index, df["cum_err"], color="tab:purple", linewidth=1.8, label="Cumulative error")
    ax2r.set_ylabel("Cumulative error [kWh]")
    h1, l1 = ax2.get_legend_handles_labels()
    h2, l2 = ax2r.get_legend_handles_labels()
    ax2.legend(h1 + h2, l1 + l2, loc="upper left", fontsize=8)
    plt.tight_layout()
    finish_fig()


# Zone air temperatures
plot_temperature(T_OFFICE105, "Zone Air Temperature OFFICE105 – MESH vs withoutMESH")
plot_temperature(T_LAB005, "Zone Air Temperature Lab005 – MESH vs withoutMESH")

# Coil thermal energy [kWh]
plot_energy(COOL11, "Cooling Coil 11 Energy – MESH vs withoutMESH", "Cooling energy [kWh]")
plot_energy(HEAT11, "Heating Coil 11 Energy – MESH vs withoutMESH", "Heating energy [kWh]")
plot_energy(COOL8, "Cooling Coil 8 Energy – MESH vs withoutMESH", "Cooling energy [kWh]")
plot_energy(HEAT8, "Heating Coil 14 Energy – MESH vs withoutMESH", "Heating energy [kWh]")

# Coil electricity consumption [kWh]
plot_energy(CELEC11, "Cooling Coil 11 Electricity – MESH vs withoutMESH", "Electricity [kWh]")
plot_energy(CELEC8, "Cooling Coil 8 Electricity – MESH vs withoutMESH", "Electricity [kWh]")
plot_energy(HELEC11, "Heating Coil 11 Electricity – MESH vs withoutMESH", "Electricity [kWh]")
plot_energy(HELEC8, "Heating Coil 14 Electricity – MESH vs withoutMESH", "Electricity [kWh]")


FACADE_PREFIXES = ("EASTTOP", "EASTBOTTOM", "SOUTHTOP", "SOUTHBOTTOM")  # multizone facade zones


def plot_facade_mean_air_temperature(df, title, start=None, end=None):
    """Zone Mean Air Temperature of all FACADE zones in one plot.
    Whole year by default; pass start/end (date strings) to limit the period."""
    suffix = ":Zone Mean Air Temperature"
    cols = [c for c in df.columns if c.upper().startswith(FACADE_PREFIXES) and c.endswith(suffix)]
    if not cols:
        raise ValueError("No FACADE zone 'Zone Mean Air Temperature' columns found")
    if start is not None or end is not None:
        # end date is inclusive (whole last day)
        end_ts = pd.Timestamp(end) + pd.Timedelta(days=1) if end is not None else None
        df = df.loc[start:end_ts - pd.Timedelta(hours=1) if end_ts is not None else None]
    fig, ax = plt.subplots(figsize=(12, 5))
    for c in cols:
        ax.plot(df.index, df[c], linewidth=0.8, label=c[: -len(suffix)])
    ax.set_ylabel("Zone Mean Air Temperature [°C]")
    ax.set_xlabel("Time")
    ax.set_title(title)
    ax.grid(True, alpha=0.3)
    ax.legend(fontsize=8, ncol=2)
    plt.tight_layout()
    finish_fig()


# Facade zones – 2023 and 2024, Prefab2_Mesh_multizonefacade simulation
plot_facade_mean_air_temperature(df_mesh, "Zone Mean Air Temperature – Facade zones (v10 design, full building)")



# Facade zones – Dec 04th to Dec 13th, each year
for _y in YEARS:
    plot_facade_mean_air_temperature(
        df_mesh, f"Zone Mean Air Temperature – Facade zones (v10 design, full building), 4 – 13 Dec {_y}",
        start=f"{_y}-12-04", end=f"{_y}-12-13")

# ---------------------------------------------------------------------------
# Indoor zone air temperature (MESH multizone vs withoutMESH) + outdoor air temperature from the EPW file
#   Office 105 and Lab 005; top: 4 - 12 Dec 2023, bottom: 24 Jul - 7 Aug
# ---------------------------------------------------------------------------
EPW_DIR = ROOT


def load_epw_drybulb(year):
    """Dry-bulb temperature [°C] of the ERA5 EPW used for that year's run (hour-ending time stamps, as E+ output)."""
    epw = EPW_DIR / "CYP_NI_Nicosia.Aglantzia.176070_TMYx.2011-2025.epw"
    d = pd.read_csv(epw, skiprows=8, header=None, usecols=[6])[6]        # EPW column 7 = dry bulb
    expected = 8784 if pd.Timestamp(year=year, month=1, day=1).is_leap_year else 8760
    if len(d) != expected:
        raise ValueError(f"{epw}: {len(d)} hourly rows, expected {expected}")
    d.index = pd.Timestamp(f"{year}-01-01 01:00") + pd.to_timedelta(range(len(d)), unit="h")
    return d


T_EPW = pd.concat([load_epw_drybulb(y) for y in YEARS])
ZONE_PERIODS = [("4 – 12 Dec 2023", "2023-12-04", "2023-12-12"),
                ("24 Jul – 7 Aug", "2023-07-24", "2023-08-07")]


def plot_zone_temp_with_outdoor(var, zone_name):
    """Two rows (one per period): indoor air temperature of the zone in both models + EPW outdoor air temperature."""
    fig, axes = plt.subplots(len(ZONE_PERIODS), 1, figsize=(12, 4.5 * len(ZONE_PERIODS)), squeeze=False)
    for ax, (label, start, end) in zip(axes[:, 0], ZONE_PERIODS):
        window = slice(pd.Timestamp(start) + pd.Timedelta(hours=1), pd.Timestamp(end) + pd.Timedelta(days=1))
        ax.plot(df_mesh[var].loc[window], color="tab:blue", linewidth=1.4, label="indoor – MESH multizonefacade")
        ax.plot(df_wo[var].loc[window], color="tab:orange", linewidth=1.4, linestyle="--", label="indoor – withoutMESH")
        ax.plot(T_EPW.loc[window], color="0.35", linewidth=1.2, linestyle=":", label="outdoor – EPW (TMYx)")
        ax.set_title(label, fontsize=10)
        ax.set_ylabel("Air temperature [°C]")
        ax.grid(True, alpha=0.3)
        ax.legend(fontsize=8, loc="upper right", ncol=3)
    axes[-1, 0].set_xlabel("Time")
    fig.suptitle(f"Zone air temperature {zone_name} with outdoor air temperature – MESH vs withoutMESH")
    plt.tight_layout()
    finish_fig()


plot_zone_temp_with_outdoor(T_OFFICE105, "OFFICE105")
plot_zone_temp_with_outdoor(T_LAB005, "Lab005")


# ---------------------------------------------------------------------------
# Energy savings of MESH relative to withoutMESH (annual, per coil + total building)
#   one set of sheets per year + the TMY year total
#   saving [%] = (withoutMESH - MESH) / withoutMESH * 100   (negative = MESH uses more)
# ---------------------------------------------------------------------------
COIL_RE = re.compile(r"(.*COIL(?: \d+)?):(?:Cooling|Heating) Coil (Electricity|Total Cooling|Heating) Energy", re.I)


def _coil_sort_key(name):
    n = re.search(r"(\d+)$", name)
    return (0 if "CLG" in name else 1 if "DX HTG" in name else 2, int(n.group(1)) if n else 0)


def energy_savings_tables(year=None):
    """Return {'Electricity [kWh]': df, 'Thermal [kWh]': df}; last row = total building (sum of coils).
    year=None -> both years together."""
    dm, dw = df_mesh, df_wo
    # note: the 24:00 value of 31 Dec is stamped 1 Jan 00:00, so shift by 1 h before selecting a year
    if year is not None:
        dm = df_mesh[(df_mesh.index - pd.Timedelta(hours=1)).year == year]
        dw = df_wo[(df_wo.index - pd.Timedelta(hours=1)).year == year]
    sm, sw = dm.sum() * J_TO_KWH, dw.sum() * J_TO_KWH
    recs = []
    for var in sm.index:
        m = COIL_RE.match(var)
        if m and var in sw.index:
            recs.append({"coil": m.group(1), "quantity": "Electricity [kWh]" if m.group(2) == "Electricity"
                         else "Thermal [kWh]", "MESH [kWh]": sm[var], "withoutMESH [kWh]": sw[var]})
    allc = pd.DataFrame(recs)
    tables = {}
    for q, t in allc.groupby("quantity"):
        t = t.drop(columns="quantity").set_index("coil")
        t = t.loc[sorted(t.index, key=_coil_sort_key)]
        t.loc["TOTAL BUILDING"] = t.sum()
        t["Saving [%]"] = (t["withoutMESH [kWh]"] - t["MESH [kWh]"]) / t["withoutMESH [kWh]"] * 100
        tables[q] = t
    return tables


savings_by = {str(y): energy_savings_tables(y) for y in YEARS}
savings_by["TMY year"] = energy_savings_tables()
for label, tables in savings_by.items():
    for q, t in tables.items():
        print(f"\n=== {label}: Coil {q} - MESH vs withoutMESH (saving < 0: MESH uses more) ===")
        print(t.round(1).to_string())
xlsx_path = OUT_DIR / "energy_savings_MESH_vs_withoutMESH.xlsx"


def _summary_table(tables):
    """One row per quantity (TOTAL BUILDING) + combined electricity+thermal row."""
    rows = {q: t.loc["TOTAL BUILDING"] for q, t in tables.items()}
    summ = pd.DataFrame(rows).T[["MESH [kWh]", "withoutMESH [kWh]"]]
    summ.loc["Electricity + Thermal [kWh]"] = summ.sum()
    summ["Saving [kWh]"] = summ["withoutMESH [kWh]"] - summ["MESH [kWh]"]
    summ["Saving [%]"] = summ["Saving [kWh]"] / summ["withoutMESH [kWh]"] * 100
    return summ


def write_energy_savings_xlsx(tables_by_label, path):
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    with pd.ExcelWriter(path) as xw:
        for label, tables in tables_by_label.items():
            _summary_table(tables).round(2).to_excel(xw, sheet_name=f"Summary {label}")
        for label, tables in tables_by_label.items():
            for q, t in tables.items():
                t.round(2).to_excel(xw, sheet_name=f"{q.split(' ')[0]} {label}")
        for ws in xw.book.worksheets:  # auto-fit column widths
            for col in ws.columns:
                ws.column_dimensions[col[0].column_letter].width = \
                    max(len(str(c.value)) for c in col if c.value is not None) + 2


try:
    write_energy_savings_xlsx(savings_by, xlsx_path)
    print("\nSaved", xlsx_path)
except PermissionError:
    print(f"\nCould not write {xlsx_path} - close it in Excel and re-run.")
