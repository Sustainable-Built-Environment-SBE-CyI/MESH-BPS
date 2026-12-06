# -*- coding: utf-8 -*-
"""Calibrate the leakage openings of the non-facade zones in the AirflowNetwork model.

    python calibrate_afn_leakage.py        (re-run after changing windows, zones or infiltration)

With an AirflowNetwork EnergyPlus ignores the ZoneInfiltration objects, so the measure AddFacadeAirflowNetwork
represents the leakage of each zone as a very narrow permanent opening of its windows. This script runs the
measured periods with window ventilation switched OFF and adjusts one opening factor per zone until the mean
outdoor air entering the zone equals the former mean infiltration (design flow x infiltration schedule).
Result: <model>/measures/AddFacadeAirflowNetwork/resources/leak_factors.csv
"""
import re, sqlite3, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent   # repository root
sys.path.insert(0, str(ROOT / "optimisation"))
from common import ENERGYPLUS, OPENSTUDIO, WORK, clean_dir, load_config, prepare_base   # noqa: E402

FLOW = "AFN Linkage Node 2 to Node 1 Volume Flow Rate"     # node 1 = zone, node 2 = outdoors


def idf_objects(text):
    out = []
    for chunk in re.split(r";[^\n]*\n", text):
        fields = [line.split("!")[0].strip().rstrip(",") for line in chunk.split("\n") if line.split("!")[0].strip()]
        if fields:
            out.append(fields)
    return out


def model_info(text):
    """Windows of each calibrated zone, the program number of each zone and the infiltration schedule."""
    objs = idf_objects(text)
    wall_zone = {o[1].upper(): o[4] for o in objs if o[0] == "BuildingSurface:Detailed"}
    window_wall = {o[1].upper(): o[4].upper() for o in objs if o[0] == "FenestrationSurface:Detailed"}
    windows = {}
    for o in objs:
        if o[0] == "AirflowNetwork:MultiZone:Surface" and o[2] == "AFN window opening":
            windows.setdefault(wall_zone[window_wall[o[1].upper()]], []).append(o[1].upper())
    sensors = {o[1]: o[2] for o in objs if o[0] == "EnergyManagementSystem:Sensor"}
    number = {sensors[s]: int(s[5:]) for s in sensors if re.fullmatch(r"AfnTz\d+", s)}
    return windows, number, sensors.get("AfnInfilSch")


def set_program_value(text, variable, value):
    new, n = re.subn(rf"(SET {variable} = )[0-9.eE+-]+", rf"\g<1>{value:.6f}", text)
    if n != 1:
        raise ValueError(f"program line 'SET {variable}' not found")
    return new


def run(base, text, tag, schedule):
    folder = WORK / "runs" / f"calib_{tag}"
    clean_dir(folder)
    folder.mkdir(parents=True, exist_ok=True)
    text += f"\nOutput:Variable,\n  *,\n  {FLOW},\n  Hourly;\n"
    text += f"\nOutput:Variable,\n  {schedule},\n  Schedule Value,\n  Hourly;\n"
    (folder / "in.idf").write_text(text, encoding="utf-8")
    subprocess.run([str(ENERGYPLUS), "-w", str(base["epw"]), "-d", str(folder), str(folder / "in.idf")],
                   cwd=folder, capture_output=True)
    end = folder / "eplusout.end"
    if not end.exists() or "Completed Successfully" not in end.read_text(errors="ignore"):
        raise RuntimeError(f"EnergyPlus failed, see {folder / 'eplusout.err'}")
    con = sqlite3.connect(folder / "eplusout.sql")
    try:
        data = pd.read_sql_query(
            """SELECT d.Name var, d.KeyValue key, r.TimeIndex t, r.Value v FROM ReportData r
               JOIN ReportDataDictionary d USING (ReportDataDictionaryIndex) JOIN Time t USING (TimeIndex)
               JOIN EnvironmentPeriods e USING (EnvironmentPeriodIndex)
               WHERE e.EnvironmentType = 3 AND COALESCE(t.WarmupFlag, 0) = 0""", con)
    finally:
        con.close()
    design = {}
    for line in (folder / "eplusout.eio").read_text(errors="ignore").splitlines():
        if line.startswith(" ZoneInfiltration Airflow Stats Nominal"):
            f = [x.strip() for x in line.split(",")]
            design[f[4]] = design.get(f[4], 0.0) + float(f[7])       # zone name, design volume flow [m3/s]
    clean_dir(folder)
    return data, design


def main():
    cfg = load_config()
    model = cfg["models"][cfg["calibration_model"]]
    bases = {p["name"]: prepare_base(cfg, p) for p in cfg["periods"]}
    texts = {name: b["idf"].read_text(encoding="utf-8") for name, b in bases.items()}
    # OpenStudio may number the zones differently in every translation: read each file's own numbering
    info = {name: model_info(text) for name, text in texts.items()}
    windows, _, schedule = next(iter(info.values()))
    if not windows or not schedule:
        sys.exit("The model has no AirflowNetwork windows / infiltration schedule to calibrate.")
    out = ROOT / "models" / model / "measures" / "AddFacadeAirflowNetwork" / "resources" / "leak_factors.csv"
    factors = {zone: 0.05 for zone in windows}
    if out.exists():                       # continue from the previous calibration
        saved = pd.read_csv(out).set_index("zone").opening_factor.to_dict()
        factors = {zone: max(saved.get(zone, 0.05), 1e-4) for zone in windows}

    iterations = int(sys.argv[1]) if len(sys.argv) > 1 else 8
    for iteration in range(1, iterations + 1):
        def one(name):
            text = set_program_value(texts[name], "VentOn", 0)
            for zone, value in factors.items():
                text = set_program_value(text, f"Leak{info[name][1][zone]}", value)
            return run(bases[name], text, name, schedule)

        with ThreadPoolExecutor() as pool:
            results = list(pool.map(one, bases))
        data = pd.concat([d for d, _ in results])
        design = results[0][1]
        mean_schedule = data[data["var"] == "Schedule Value"].v.mean()
        hours = int((data["var"] == "Schedule Value").sum())
        table = {}
        for zone, names in windows.items():
            target = design.get(zone.upper(), 0.0) * mean_schedule
            inflow = data[(data["var"] == FLOW) & data.key.str.upper().isin(names)].v.sum() / hours
            table[zone] = (target, inflow)
        error = {z: abs(m / t - 1) for z, (t, m) in table.items() if t > 0}
        total_t, total_m = (sum(v[i] for v in table.values()) for i in (0, 1))
        print(f"iteration {iteration}: total leakage {total_m:.4f} (target {total_t:.4f}) m3/s, "
              f"largest zone error {max(error.values()) * 100:.1f} %", flush=True)
        for zone in sorted(error, key=error.get, reverse=True)[:3]:
            t, m = table[zone]
            print(f"    {zone:14s} factor {factors[zone]:.6f}  target {t:.5f}  measured {m:.5f}", flush=True)
        if max(error.values()) < 0.03 or iteration == iterations:
            break                          # keep the factors that were actually measured
        for zone, (target, inflow) in table.items():
            ratio = target / max(inflow, 1e-6)
            factors[zone] = min(max(factors[zone] * min(max(ratio, 0.2), 5.0), 0.0), 1.0)

    print(f"\n{'zone':16s}{'target':>9s}{'achieved':>10s}{'opening factor':>16s}")
    for zone, (target, inflow) in table.items():
        print(f"{zone:16s}{target:9.4f}{inflow:10.4f}{factors[zone]:16.5f}")
    out.parent.mkdir(exist_ok=True)
    out.write_text("zone,opening_factor\n" + "".join(f"{z},{f:.6f}\n" for z, f in factors.items()), encoding="utf-8")
    subprocess.run([str(OPENSTUDIO), "measure", "--update", str(out.parent.parent)], capture_output=True)
    print(f"\nSaved {out}")


if __name__ == "__main__":
    main()
