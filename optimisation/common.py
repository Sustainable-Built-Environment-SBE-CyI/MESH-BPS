# -*- coding: utf-8 -*-
"""Shared functions: edit the material in .osm / .idf, run EnergyPlus for the measured periods only,
load the experimental data and compute the mean squared error (MSE) of the facade-zone air temperatures."""
import hashlib, json, os, re, shutil, sqlite3, stat, subprocess, sys, uuid
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent                      # repository root
MDIR = ROOT / "models"                  # <name>.osm + <name>/ (workflow.osw, measures)
WORK = HERE / "work"                    # temporary simulation files
sys.path.insert(0, str(ROOT / "scripts"))
from run_two_years import OPENSTUDIO, set_calendar_year   # noqa: E402  (reuse the existing project code)

ENERGYPLUS = Path(os.environ.get("ENERGYPLUS_EXE", OPENSTUDIO.parent.parent / "EnergyPlus" / "energyplus.exe"))

# order of the fields that follow the material name, identical in OS:Material and Material
FIELDS = ["roughness", "thickness", "conductivity", "density", "specific_heat",
          "thermal_absorptance", "solar_absorptance", "visible_absorptance"]
ROUGHNESS = ["VeryRough", "Rough", "MediumRough", "MediumSmooth", "Smooth", "VerySmooth"]
# hard limits accepted for manual input (EnergyPlus validity), independent of the GA search bounds
LIMITS = {"thickness": (0.001, 1.0), "conductivity": (0.001, 10.0), "density": (1.0, 5000.0),
          "specific_heat": (100.0, 10000.0), "thermal_absorptance": (0.001, 0.99999),
          "solar_absorptance": (0.0, 1.0), "visible_absorptance": (0.0, 1.0),
          "heating_sizing_factor": (0.5, 5.0), "cooling_sizing_factor": (0.5, 5.0)}
# HVAC sizing parameters (object Sizing:Parameters): the autosized coil capacities and air flows scale with them
SIZING = {"heating_sizing_factor": "Heating Sizing Factor", "cooling_sizing_factor": "Cooling Sizing Factor"}


def load_config(path=None):
    return json.loads(Path(path or HERE / "config.json").read_text(encoding="utf-8"))


# ------------------------------------------------------------------ OSM / IDF text editing
def _code(line):
    return line.split("!")[0].strip()


def find_object(lines, obj_type, name=None):
    """Return the line numbers of the field lines of the first object of obj_type (with that name).
    Assumes one field per line, which is how OpenStudio writes both .osm and .idf files."""
    for i, line in enumerate(lines):
        if _code(line) != obj_type + ",":
            continue
        fields = []
        for j in range(i + 1, len(lines)):
            if _code(lines[j]):
                fields.append(j)
                if _code(lines[j]).endswith(";"):
                    break
        if name is None or any(_code(lines[j])[:-1].strip() == name for j in fields[:2]):
            return fields
    raise ValueError(f"{obj_type} object {name or ''} not found")


def _set_value(line, value):
    code = _code(line)
    sep = code[-1]                      # ',' or ';'
    indent = line[:len(line) - len(line.lstrip())]
    comment = "  !" + line.split("!", 1)[1] if "!" in line else ""
    return f"{indent}{value}{sep}{comment}"


def _material_lines(lines, obj_type, name):
    fields = find_object(lines, obj_type, name)
    k = next(n for n, j in enumerate(fields) if _code(lines[j])[:-1].strip() == name)
    props = fields[k + 1:k + 1 + len(FIELDS)]
    if len(props) != len(FIELDS):
        raise ValueError(f"Material '{name}' does not have the expected {len(FIELDS)} property fields")
    return dict(zip(FIELDS, props))


def read_material(text, obj_type, name):
    lines = text.split("\n")
    out = {k: _code(lines[j])[:-1].strip() for k, j in _material_lines(lines, obj_type, name).items()}
    return {k: (v if k == "roughness" else float(v)) for k, v in out.items()}


def check_properties(props):
    for key, value in props.items():
        if key == "roughness":
            if value not in ROUGHNESS:
                raise ValueError(f"roughness must be one of {ROUGHNESS}")
        elif key in LIMITS:
            lo, hi = LIMITS[key]
            if not lo <= float(value) <= hi:
                raise ValueError(f"{key}={value} outside the valid range [{lo}, {hi}]")
        else:
            raise ValueError(f"unknown material property: {key}")


def _sizing_lines(lines):
    start = next(i for i, l in enumerate(lines) if _code(l) in ("Sizing:Parameters,", "OS:Sizing:Parameters,"))
    return {k: next(j for j in range(start, start + 5) if "!- " + c in lines[j]) for k, c in SIZING.items()}


def read_sizing(text):
    lines = text.split("\n")
    return {k: float(_code(lines[j]).rstrip(",;")) for k, j in _sizing_lines(lines).items()}


def set_material(text, obj_type, name, props):
    """Return a copy of the .osm/.idf text with the given material properties (and HVAC sizing factors) replaced."""
    check_properties(props)
    lines = text.split("\n")
    sizing = {k: v for k, v in props.items() if k in SIZING}
    if sizing:
        where_s = _sizing_lines(lines)
        for key, value in sizing.items():
            lines[where_s[key]] = _set_value(lines[where_s[key]], value)
    props = {k: v for k, v in props.items() if k not in SIZING}
    if not props:
        return "\n".join(lines)
    where = _material_lines(lines, obj_type, name)
    for key, value in props.items():
        lines[where[key]] = _set_value(lines[where[key]], value)
    return "\n".join(lines)


def remove_objects(text, prefixes):
    out, skipping = [], False
    for line in text.split("\n"):
        code = _code(line)
        if not skipping and code.endswith((",", ";")) and code[:-1].startswith(prefixes):
            skipping = not code.endswith(";")
            continue
        if skipping:
            skipping = not code.endswith(";")
            continue
        out.append(line)
    return "\n".join(out)


# ------------------------------------------------------------------ files
def clean_dir(path):
    """Delete a work folder (OneDrive may set folders read-only or briefly lock them)."""
    path = Path(path)
    if WORK.resolve() not in path.resolve().parents:
        raise ValueError(f"refusing to delete a folder outside {WORK}: {path}")
    if not path.exists():
        return
    for item in [path, *path.rglob("*")]:
        try:
            os.chmod(item, stat.S_IWRITE | stat.S_IREAD)
        except OSError:
            pass
    shutil.rmtree(path, ignore_errors=True)


def epw_for(cfg, year):
    epw = ROOT / "weather" / cfg["weather_file"].format(year=year)
    if not epw.exists():
        raise FileNotFoundError(f"{epw} (create it with make_era5_epw.py)")
    return epw


# ------------------------------------------------------------------ base IDF (one per measured period)
def prepare_base(cfg, period):
    """Translate the calibration .osm (+ its workflow measures) into an IDF that only simulates
    'spinup_days' + the measured period and only writes the zone temperatures. Cached until inputs change."""
    model = cfg["models"][cfg["calibration_model"]]
    start = pd.Timestamp(period["start"]) - pd.Timedelta(days=cfg["spinup_days"])
    end = pd.Timestamp(period["end"])
    if start.year != end.year:
        raise ValueError(f"period {period['name']}: spin-up + period must lie within one calendar year")
    epw = epw_for(cfg, end.year)
    osm_path, osw_path = MDIR / f"{model}.osm", MDIR / model / "workflow.osw"
    measures = sorted(f for f in (MDIR / model / "measures").rglob("*") if f.suffix in (".rb", ".csv"))
    digest = hashlib.sha1()
    for f in [osm_path, osw_path, epw, *measures]:
        digest.update(f.read_bytes())
    digest.update(f"{start}{end}v3".encode())
    key = digest.hexdigest()[:12]
    base = WORK / "base" / f"{model}_{period['name']}_{key}.idf"
    if base.exists():
        return {"idf": base, "epw": epw, "key": key, "start": pd.Timestamp(period["start"])}

    print(f"Preparing base IDF for {period['name']} ({start.date()} to {end.date()}) ...", flush=True)
    tmp = WORK / "prepare" / f"{period['name']}_{uuid.uuid4().hex[:6]}"
    tmp.mkdir(parents=True)
    osm = set_calendar_year(osm_path.read_text(encoding="utf-8"), end.year)
    lines = osm.split("\n")
    rp = find_object(lines, "OS:RunPeriod")          # handle, name, begin month/day, end month/day
    for j, value in zip(rp[2:6], (start.month, start.day, end.month, end.day)):
        lines[j] = _set_value(lines[j], value)
    (tmp / "model.osm").write_text("\n".join(lines), encoding="utf-8")
    shutil.copyfile(epw, tmp / epw.name)
    steps = json.loads(osw_path.read_text(encoding="utf-8"))["steps"]
    (tmp / "workflow.osw").write_text(json.dumps(
        {"seed_file": "model.osm", "weather_file": epw.name, "file_paths": [str(tmp)],
         "measure_paths": [str(MDIR / model / "measures")], "steps": steps}, indent=2), encoding="utf-8")
    with open(tmp / "openstudio_cli.log", "w", encoding="utf-8") as log:
        code = subprocess.run([str(OPENSTUDIO), "run", "-w", str(tmp / "workflow.osw")],
                              cwd=tmp, stdout=log, stderr=subprocess.STDOUT).returncode
    idf_path = tmp / "run" / "in.idf"
    if code != 0 or not idf_path.exists():
        raise RuntimeError(f"OpenStudio failed, see {tmp / 'openstudio_cli.log'}")

    idf = remove_objects(idf_path.read_text(encoding="utf-8"),
                         ("Output:", "OutputControl:"))
    zones = list(cfg["sensor_positions"])
    idf += "\nOutput:SQLite,\n  Simple;\n"
    for z in zones:
        idf += f"\nOutput:Variable,\n  {z},\n  Zone Mean Air Temperature,\n  Hourly;\n"
    # energy and comfort terms of the objective (whole building, hourly)
    idf += "\nOutput:Meter,\n  Electricity:HVAC,\n  Hourly;\n"
    for var in ("Zone Heating Setpoint Not Met Time", "Zone Cooling Setpoint Not Met Time"):
        idf += f"\nOutput:Variable,\n  *,\n  {var},\n  Hourly;\n"
    base.parent.mkdir(parents=True, exist_ok=True)
    base.write_text(idf, encoding="utf-8")
    clean_dir(tmp)
    return {"idf": base, "epw": epw, "key": key, "start": pd.Timestamp(period["start"])}


# ------------------------------------------------------------------ simulation
def simulate(cfg, base, props):
    """Run EnergyPlus on a base IDF with the given material properties.
    Returns a DataFrame (hour-ending timestamps, one column per facade zone)."""
    run = WORK / "runs" / uuid.uuid4().hex[:10]
    run.mkdir(parents=True)
    idf = set_material(base["idf"].read_text(encoding="utf-8"), "Material", cfg["material"], props)
    (run / "in.idf").write_text(idf, encoding="utf-8")
    proc = subprocess.run([str(ENERGYPLUS), "-w", str(base["epw"]), "-d", str(run), str(run / "in.idf")],
                          cwd=run, capture_output=True, text=True, errors="ignore")
    end = run / "eplusout.end"
    if proc.returncode != 0 or not end.exists() or "Completed Successfully" not in end.read_text(errors="ignore"):
        raise RuntimeError(f"EnergyPlus failed for {props}; see {run / 'eplusout.err'}")
    con = sqlite3.connect(run / "eplusout.sql")
    try:
        df = pd.read_sql_query(
            """SELECT t.Year, t.Month, t.Day, t.Hour, t.Minute, d.KeyValue AS zone, r.Value
               FROM ReportData r
               JOIN ReportDataDictionary d USING (ReportDataDictionaryIndex)
               JOIN Time t USING (TimeIndex)
               JOIN EnvironmentPeriods e USING (EnvironmentPeriodIndex)
               WHERE e.EnvironmentType = 3 AND COALESCE(t.WarmupFlag, 0) = 0
                     AND d.Name = 'Zone Mean Air Temperature'""", con)
        extra = _energy_unmet(con, cfg, base)
    finally:
        con.close()
    df["time"] = (pd.to_datetime(df[["Year", "Month", "Day"]].rename(columns=str.lower))
                  + pd.to_timedelta(df["Hour"] * 60 + df["Minute"], unit="min"))
    out = df.pivot(index="time", columns="zone", values="Value")
    out.columns = [c.upper() for c in out.columns]
    clean_dir(run)                       # failed runs are kept for inspection
    out = out[list(cfg["sensor_positions"])]
    out.attrs.update(extra)
    return out


def _energy_unmet(con, cfg, base):
    """Whole-building electricity [kWh] and hours with unmet heating/cooling setpoint, measured period only."""
    q = """SELECT t.Year, t.Month, t.Day, t.Hour, t.Minute, d.Name AS name, d.KeyValue AS key, r.Value
           FROM ReportData r JOIN ReportDataDictionary d USING (ReportDataDictionaryIndex)
           JOIN Time t USING (TimeIndex) JOIN EnvironmentPeriods e USING (EnvironmentPeriodIndex)
           WHERE e.EnvironmentType = 3 AND COALESCE(t.WarmupFlag, 0) = 0
                 AND (d.Name = 'Electricity:HVAC' OR d.Name LIKE 'Zone % Setpoint Not Met Time')"""
    df = pd.read_sql_query(q, con)
    df["time"] = (pd.to_datetime(df[["Year", "Month", "Day"]].rename(columns=str.lower))
                  + pd.to_timedelta(df["Hour"] * 60 + df["Minute"], unit="min"))
    df = df[df["time"] > base["start"]]                              # drop the spin-up days
    elec = df[df["name"] == "Electricity:HVAC"]["Value"].sum() / 3.6e6   # J -> kWh
    unmet = df[df["name"] != "Electricity:HVAC"]
    return {"energy_kWh": float(elec), "unmet_h": float(unmet["Value"].sum())}


# ------------------------------------------------------------------ experimental data and error
def load_experiment(cfg, period):
    """Hourly (hour-ending) measured air temperature per facade zone = mean of the 'TEMPeratur'
    sensors at the positions of that zone (same definition as figures/plots/plots.py)."""
    exp_dir = (HERE / cfg["experimental_dir"]).resolve()
    inst = pd.read_excel(exp_dir / "Sensors_tracking.xlsx", sheet_name="Sheet2")
    positions, names = inst["Position"].dropna(), inst["Name"].dropna()
    cols = {zone: [names[i] for n in nums for i in positions.index[positions == n] if "TEMPeratur" in names[i]]
            for zone, nums in cfg["sensor_positions"].items()}
    if not all(cols.values()):
        raise ValueError(f"no air-temperature sensor for some zone: {cols}")
    raw = pd.read_csv(exp_dir / period["csv"], usecols=["timestamp", *sorted(set(sum(cols.values(), [])))])
    raw.index = pd.to_datetime(raw.pop("timestamp")) + pd.Timedelta(hours=cfg["experimental_utc_offset_hours"])
    raw = raw.sort_index().resample("10min").mean()
    zones = pd.DataFrame({zone: raw[c].mean(axis=1) for zone, c in cols.items()})
    hourly = zones.resample("1h", closed="right", label="right").mean()
    first = pd.Timestamp(period["start"]) + pd.Timedelta(hours=1)
    last = pd.Timestamp(period["end"]) + pd.Timedelta(days=1)
    return hourly.loc[first:last]


def errors(sim, exp):
    """Per-zone error statistics for one period (only hours with both values)."""
    rows = {}
    for zone in exp.columns:
        d = (sim[zone] - exp[zone]).dropna()
        if len(d) < 24:
            raise ValueError(f"fewer than 24 common hours for {zone}")
        rows[zone] = {"MSE": float((d ** 2).mean()), "RMSE": float((d ** 2).mean() ** 0.5),
                      "bias": float(d.mean()), "hours": len(d)}
    return pd.DataFrame(rows).T


class Problem:
    """Objective function: mean of the MSE over all (period, facade zone) pairs, so that every
    zone and both seasons have the same weight."""

    def __init__(self, cfg):
        for exe in (OPENSTUDIO, ENERGYPLUS):
            if not Path(exe).exists():
                raise FileNotFoundError(exe)
        self.cfg = cfg
        self.exp = {p["name"]: load_experiment(cfg, p) for p in cfg["periods"]}
        self.base = {p["name"]: prepare_base(cfg, p) for p in cfg["periods"]}
        osm = (MDIR / f"{cfg['models'][cfg['calibration_model']]}.osm").read_text(encoding="utf-8")
        self.current = {**read_material(osm, "OS:Material", cfg["material"]), **read_sizing(osm)}
        self.reference = None            # (energy kWh, unmet h) of the current model, set by set_reference()
        data = hashlib.sha1("".join(b["key"] for b in self.base.values()).encode())
        for name, df in self.exp.items():
            data.update(name.encode() + df.to_csv().encode())
        self.signature = data.hexdigest()[:12]     # changes whenever model, weather or data change

    def set_reference(self, energy, unmet):
        self.reference = (energy, unmet)

    def objective(self, mse, energy, unmet):
        """Weighted sum of three normalised terms (weights in config 'objective'):
        MSE / MSE_ref-free (MSE itself is kept in degC^2), energy / energy of the current model,
        unmet hours / max(unmet hours of the current model, unmet_floor_h)."""
        w = self.cfg.get("objective", {})
        if self.reference is None or not (w.get("energy", 0) or w.get("unmet", 0)):
            return mse
        e0, u0 = self.reference
        return (w.get("mse", 1.0) * mse + w.get("energy", 0.0) * energy / e0
                + w.get("unmet", 0.0) * unmet / max(u0, w.get("unmet_floor_h", 10.0)))

    def evaluate(self, props):
        """props: dict of properties to change. Returns (fitness, detail table, simulated series, extras).
        fitness = the combined objective; extras = dict(mse, energy_kWh, unmet_h)."""
        tables, sims = {}, {}
        for name, base in self.base.items():
            sims[name] = simulate(self.cfg, base, props)
            tables[name] = errors(sims[name], self.exp[name])
        detail = pd.concat(tables, names=["period", "zone"])
        mse = float(detail["MSE"].mean())
        energy = sum(s.attrs["energy_kWh"] for s in sims.values())
        unmet = sum(s.attrs["unmet_h"] for s in sims.values())
        extras = {"mse": mse, "energy_kWh": energy, "unmet_h": unmet}
        return self.objective(mse, energy, unmet), detail, sims, extras
