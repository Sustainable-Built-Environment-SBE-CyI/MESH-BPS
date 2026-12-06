# -*- coding: utf-8 -*-
"""
MESH vs withoutMESH comparison plots.

Data come from the EnergyPlus hourly JSON output of the 2023 and 2024 runs made by
run_two_years.py (ERA5 weather), stacked into one two-year series per model:
  - runs_2y/Prefab2_Mesh_multizonefacade_<year>/run/eplusout_hourly.json   (MESH)
  - runs_2y/Prefab2_withoutMesh1_<year>/run/eplusout_hourly.json           (withoutMESH)
"""
import json
import os
import re
from pathlib import Path

import pandas as pd
import matplotlib.pyplot as plt

# Fixed project location (does not depend on __file__ / working directory, which differ
# between IDE "run cell", "run file" and command-line runs).
ROOT = Path(__file__).resolve().parent.parent   # repository root
FILE_NAME = "eplusout_hourly.json"
YEARS = [2023, 2024]
RUNS_DIR = ROOT / "runs_2y"            # created by run_two_years.py
MODEL_MESH = "Prefab2_Mesh_multizonefacade"
MODEL_WO = "Prefab2_withoutMesh1"
J_TO_KWH = 1 / 3.6e6


OUT_DIR = ROOT / "results" / "plots_2023_2024"
OUT_DIR.mkdir(parents=True, exist_ok=True)
print("Writing outputs to:", OUT_DIR)
_fig_count = 0


def finish_fig():
    """Save the current figure as PDF and SVG in ./output, then show it."""
    global _fig_count
    _fig_count += 1
    fig = plt.gcf()
    title = fig._suptitle.get_text() if fig._suptitle is not None else fig.axes[0].get_title()
    slug = re.sub(r"[^A-Za-z0-9]+", "_", title).strip("_")[:110]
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
    frames = [load_eplus_json(RUNS_DIR / f"{model}_{y}" / "run" / FILE_NAME, y) for y in YEARS]
    if any(set(f.columns) != set(frames[0].columns) for f in frames):
        raise ValueError(f"{model}: the yearly runs have different output variables")
    df = pd.concat(frames)
    return df


df_mesh = load_years(MODEL_MESH)
df_wo = load_years(MODEL_WO)

# Variable names (E+ JSON format "KEY:Variable name")
T_OFFICE105 = "OFFICE105 1:Zone Air Temperature"
T_LAB005 = "WATERLAB005 1:Zone Air Temperature"
COOL11 = "UNITARY - DX HEAT PUMP - CYCLING - 1 SPD DX CLG COIL 11:Cooling Coil Total Cooling Energy"
COOL8 = "UNITARY - DX HEAT PUMP - CYCLING - 1 SPD DX CLG COIL 8:Cooling Coil Total Cooling Energy"
HEAT11 = "1 SPD DX HTG COIL 11:Heating Coil Heating Energy"
HEAT8 = "1 SPD DX HTG COIL 8:Heating Coil Heating Energy"
CELEC11 = "UNITARY - DX HEAT PUMP - CYCLING - 1 SPD DX CLG COIL 11:Cooling Coil Electricity Energy"
CELEC8 = "UNITARY - DX HEAT PUMP - CYCLING - 1 SPD DX CLG COIL 8:Cooling Coil Electricity Energy"
HELEC11 = "1 SPD DX HTG COIL 11:Heating Coil Electricity Energy"
HELEC8 = "1 SPD DX HTG COIL 8:Heating Coil Electricity Energy"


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
plot_energy(HEAT8, "Heating Coil 8 Energy – MESH vs withoutMESH", "Heating energy [kWh]")

# Coil electricity consumption [kWh]
plot_energy(CELEC11, "Cooling Coil 11 Electricity – MESH vs withoutMESH", "Electricity [kWh]")
plot_energy(CELEC8, "Cooling Coil 8 Electricity – MESH vs withoutMESH", "Electricity [kWh]")
plot_energy(HELEC11, "Heating Coil 11 Electricity – MESH vs withoutMESH", "Electricity [kWh]")
plot_energy(HELEC8, "Heating Coil 8 Electricity – MESH vs withoutMESH", "Electricity [kWh]")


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
plot_facade_mean_air_temperature(df_mesh, "Zone Mean Air Temperature – Facade zones (Prefab2_Mesh_multizonefacade)")

# Facade zones – July 24th to August 7th, 2024
plot_facade_mean_air_temperature(
    df_mesh, "Zone Mean Air Temperature – Facade zones (Prefab2_Mesh_multizonefacade), 24 Jul – 7 Aug 2024",
    start="2024-07-24", end="2024-08-07")

# Facade zones – Dec 04th to Dec 13th, each year
for _y in YEARS:
    plot_facade_mean_air_temperature(
        df_mesh, f"Zone Mean Air Temperature – Facade zones (Prefab2_Mesh_multizonefacade), 4 – 13 Dec {_y}",
        start=f"{_y}-12-04", end=f"{_y}-12-13")

# ---------------------------------------------------------------------------
# Experimental (mesh_control_algo_Data, see plot_data.py) vs simulated FACADE zone
# ---------------------------------------------------------------------------
EXP_DIR = Path(os.environ.get("MESH_EXP_DIR", ROOT.parent / "mesh_control_algo_Data"))   # measured data (not in the repo)
EXP_UTC_OFFSET_H = 2  # measurements are UTC (plot_data.py); EPW/E+ uses Cyprus standard time (UTC+2)

# Sensor positions -> sensor numbers, as in plot_data.py
SENSOR_POSITIONS = {
    "east_top": [12, 17, 19],
    "east_bottom": [13, 14, 15, 16, 18],
    "south_top": [1, 2, 3, 4, 5, 7],
    "south_bottom": [6, 8],
}


def exp_air_temp_columns():
    """{position: [air-temperature ('TEMPeratur') sensor columns]} from Sensors_tracking.xlsx."""
    inst = pd.read_excel(EXP_DIR / "Sensors_tracking.xlsx", sheet_name="Sheet2")
    positions, names = inst["Position"].dropna(), inst["Name"].dropna()
    out = {}
    for pos, nums in SENSOR_POSITIONS.items():
        cols = []
        for n in nums:
            for ind in positions.index[positions == n]:
                if "TEMPeratur" in names[ind]:
                    cols.append(names[ind])
        out[pos] = cols
    return out


def load_exp(csv_name, cols):
    df = pd.read_csv(EXP_DIR / csv_name, usecols=["timestamp"] + cols)
    df.index = pd.to_datetime(df.pop("timestamp")) + pd.Timedelta(hours=EXP_UTC_OFFSET_H)
    return df.sort_index().resample("10min").mean()


def plot_exp_vs_sim(csv_name, exp_start, exp_end, sim_start, sim_end, title):
    """Single figure: experimental air temperatures (all positions) + simulated
    FACADE zone mean air temperature. If the experimental period is in a different
    year than the simulated one, experimental timestamps are shifted onto the
    simulated dates (so both are drawn on the same axis)."""
    pos_cols = exp_air_temp_columns()
    exp = load_exp(csv_name, sum(pos_cols.values(), []))
    shift = pd.Timestamp(sim_start) - pd.Timestamp(exp_start)
    exp = exp.loc[exp_start:pd.Timestamp(exp_end) + pd.Timedelta(hours=23, minutes=59)]
    exp.index = exp.index + shift

    sim = df_mesh.loc[sim_start:pd.Timestamp(sim_end) + pd.Timedelta(hours=23)]
    facade = [c for c in sim.columns if c.upper().startswith(FACADE_PREFIXES) and c.endswith(":Zone Mean Air Temperature")]

    fig, ax = plt.subplots(figsize=(12, 6))
    for pos, cols in pos_cols.items():
        for c in cols:
            ax.plot(exp.index, exp[c], linewidth=0.8, alpha=0.8, label=f"exp {pos} ({c})")
    all_cols = sum(pos_cols.values(), [])
    ax.plot(exp.index, exp[all_cols].mean(axis=1), color="purple", linestyle="--", linewidth=1.8,
            label="exp mean (all sensors)")
    for c in facade:
        ax.plot(sim.index, sim[c], "k--", linewidth=1.5, label=f"sim {c.split(':')[0]}")
    ax.set_ylabel("Temp [°C]")
    ax.set_xlabel("Time")
    ax.set_title(title)
    ax.grid(True, alpha=0.3)
    ax.legend(fontsize=7, ncol=2, loc="upper right")
    plt.tight_layout()
    finish_fig()


# Sensor position -> simulated multizone-facade zone
POS_TO_ZONE = {"east_top": "EASTTOP", "east_bottom": "EASTBOTTOM",
               "south_top": "SOUTHTOP", "south_bottom": "SOUTHBOTTOM"}


def plot_exp_vs_sim_subplots(csv_name, exp_start, exp_end, sim_start, sim_end, title):
    """2x2 subplots, one per facade position: experimental sensors of that position
    vs the matching simulated zone (EASTTOP, EASTBOTTOM, SOUTHTOP, SOUTHBOTTOM)."""
    pos_cols = exp_air_temp_columns()
    exp = load_exp(csv_name, sum(pos_cols.values(), []))
    shift = pd.Timestamp(sim_start) - pd.Timestamp(exp_start)
    exp = exp.loc[exp_start:pd.Timestamp(exp_end) + pd.Timedelta(hours=23, minutes=59)]
    exp.index = exp.index + shift
    sim = df_mesh.loc[sim_start:pd.Timestamp(sim_end) + pd.Timedelta(hours=23)]

    fig, axes = plt.subplots(2, 2, figsize=(14, 8), sharex=True, sharey=True)
    for ax, (pos, zone) in zip(axes.flat, POS_TO_ZONE.items()):
        for c in pos_cols[pos]:
            ax.plot(exp.index, exp[c], linewidth=0.7, alpha=0.6, label=f"exp ({c})")
        ax.plot(exp.index, exp[pos_cols[pos]].mean(axis=1), color="purple", linestyle="--",
                linewidth=1.8, label="exp mean")
        ax.plot(sim.index, sim[f"{zone}:Zone Mean Air Temperature"], "k-", linewidth=1.6, label=f"sim {zone}")
        ax.set_title(f"{pos} vs {zone}")
        ax.grid(True, alpha=0.3)
        ax.legend(fontsize=6, ncol=2, loc="upper right")
    for ax in axes[:, 0]:
        ax.set_ylabel("Temp [°C]")
    for ax in axes[1, :]:
        ax.set_xlabel("Time")
        ax.tick_params(axis="x", rotation=30)
    fig.suptitle(title)
    plt.tight_layout()
    finish_fig()


# (i) experimental and simulated 04/12/2023-12/12/2023
plot_exp_vs_sim("sensor_measurements6.csv", "2023-12-04", "2023-12-12", "2023-12-04", "2023-12-12",
                "Experimental vs simulated (4-12 Dec 2023) – Facade zone air temperature")
# (ii) experimental and simulated 24/07/2024-07/08/2024
plot_exp_vs_sim("sensor_measurements13.csv", "2024-07-24", "2024-08-07", "2024-07-24", "2024-08-07",
                "Experimental vs simulated (24 Jul - 7 Aug 2024) – Facade zone air temperature")

# Per-position subplots (EASTTOP, EASTBOTTOM, SOUTHTOP, SOUTHBOTTOM)
plot_exp_vs_sim_subplots("sensor_measurements6.csv", "2023-12-04", "2023-12-12", "2023-12-04", "2023-12-12",
                         "Experimental vs simulated (4-12 Dec 2023) – per facade zone")
plot_exp_vs_sim_subplots("sensor_measurements13.csv", "2024-07-24", "2024-08-07", "2024-07-24", "2024-08-07",
                         "Experimental vs simulated (24 Jul - 7 Aug 2024) – per facade zone")


# ---------------------------------------------------------------------------
# Outdoor dry-bulb: simulation (MESH multizone, ERA5 weather) vs measured ambient (AirTC_Avg)
# ---------------------------------------------------------------------------
T_OUT = "Environment:Site Outdoor Air Drybulb Temperature"


def plot_outdoor_temperature(periods, title):
    """One subplot per (csv_name, start, end, label): measured ambient air temperature AirTC_Avg
    (CAO met station, logged with the facade sensors) vs simulated site outdoor dry bulb.
    Mean bias / MAE / RMSE use hourly values (hour-ending, as in EnergyPlus)."""
    fig, axes = plt.subplots(len(periods), 1, figsize=(12, 4 * len(periods)), squeeze=False)
    for ax, (csv_name, start, end, label) in zip(axes[:, 0], periods):
        window = slice(pd.Timestamp(start), pd.Timestamp(end) + pd.Timedelta(days=1))
        exp = load_exp(csv_name, ["AirTC_Avg"])["AirTC_Avg"].loc[window]     # 10-min means, UTC+2
        sim = df_mesh[T_OUT].loc[window]
        exp_h = exp.resample("1h", closed="right", label="right").mean()
        diff = (sim - exp_h).dropna()                                        # only hours with both
        stats = (f"sim - exp: mean bias {diff.mean():+.2f} °C, MAE {diff.abs().mean():.2f} °C, "
                 f"RMSE {(diff ** 2).mean() ** 0.5:.2f} °C (n = {len(diff)} h)")
        print(f"Outdoor temperature, {label}: {stats}")
        ax.plot(exp.index, exp, color="purple", linewidth=1.5, label="exp ambient average (AirTC_Avg)")
        ax.plot(sim.index, sim, "k--", linewidth=1.5, label="sim site outdoor dry bulb (MESH multizone)")
        ax.set_title(f"{label}\n{stats}", fontsize=10)
        ax.set_ylabel("Temp [°C]")
        ax.grid(True, alpha=0.3)
        ax.legend(fontsize=8, loc="upper right")
    axes[-1, 0].set_xlabel("Time")
    fig.suptitle(title)
    plt.tight_layout()
    finish_fig()


plot_outdoor_temperature(
    [("sensor_measurements6.csv", "2023-12-04", "2023-12-12", "4 – 12 Dec 2023"),
     ("sensor_measurements13.csv", "2024-07-24", "2024-08-07", "24 Jul – 7 Aug 2024")],
    "Outdoor air temperature – simulated (MESH multizone) vs experimental ambient")


# ---------------------------------------------------------------------------
# Energy savings of MESH relative to withoutMESH (annual, per coil + total building)
#   one set of sheets per year + the 2023+2024 total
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
savings_by["2023+2024"] = energy_savings_tables()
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
