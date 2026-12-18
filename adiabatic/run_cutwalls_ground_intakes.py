# -*- coding: utf-8 -*-
"""Run both OpenStudio models with the ERA5 2023 and 2024 weather files (4 simulations, command line).

    python run_cutwalls_ground_intakes.py                 # all 4 runs, in parallel
    python run_cutwalls_ground_intakes.py --jobs 1        # one after the other
    python run_cutwalls_ground_intakes.py --years 2024    # only one year

Output: runs_cutwalls_ground_intakes/<model>_<year>/run/ (eplusout_hourly.json, eplusout.sql, eplustbl.htm, eplusout.err ...)
The original .osm files and model folders are not modified.
"""
import argparse, json, os, re, shutil, stat, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent


def find_root():
    """Project folder = the one containing the .osm models. __file__ cannot be trusted in Jupyter / VS Code
    Interactive: it may be missing or still point to a previously run script (e.g. figures/plots/plots.py)."""
    candidates = [Path(__file__).resolve().parent] if "__file__" in globals() else []
    for c in candidates + [PROJECT_DIR]:
        if (c / "Prefab2_withoutMesh1_cutwalls_ground_intakes.osm").exists():
            return c
    raise FileNotFoundError(f"Project folder with the .osm files not found (set PROJECT_DIR): {PROJECT_DIR}")


ROOT = find_root()
OPENSTUDIO = Path(os.environ.get("OPENSTUDIO_EXE") or shutil.which("openstudio") or r"C:\Program Files\openstudio-3.11.0\bin\openstudio.exe")
MODELS = ["Prefab2_Mesh_multizonefacade_cutwalls_ground_intakes", "Prefab2_withoutMesh1_cutwalls_ground_intakes"]
YEARS = [2023, 2024]
OUT = ROOT / "runs_cutwalls_ground_intakes"


def set_calendar_year(osm_text, year):
    """Set OS:YearDescription to the real calendar year (start weekday / leap year follow from it)."""
    block = re.search(r"OS:YearDescription,.*?;[^\n]*", osm_text, re.S)
    if not block:
        raise ValueError("OS:YearDescription not found in model")
    handle = re.search(r"\{[0-9a-f-]+\}", block.group(0)).group(0)
    new = f"OS:YearDescription,\n  {handle}, !- Handle\n  {year}; !- Calendar Year"
    return osm_text[:block.start()] + new + osm_text[block.end():]


def remove_folder(path):
    """Delete a previous run folder. OneDrive marks synced folders read-only, which makes rmtree fail
    with 'Access is denied', so clear that attribute first."""
    for item in [path, *path.rglob("*")]:
        os.chmod(item, stat.S_IWRITE | stat.S_IREAD)
    shutil.rmtree(path)


def run_one(model, year, force=True):
    work = OUT / f"{model}_{year}"
    if not force and (work / "run" / "eplusout_hourly.json").exists():
        print(f"[skip] {model} {year}: results already exist (use --force to re-run)", flush=True)
        return True
    epw = ROOT / f"CYP_NI_Nicosia_Aglantzia_ERA5_{year}.epw"
    # check all inputs before deleting any previous results
    for needed in (epw, ROOT / f"{model}.osm", ROOT / model / "workflow.osw"):
        if not needed.exists():
            raise FileNotFoundError(needed)
    if work.exists():
        remove_folder(work)          # only ever a folder previously created by this script
    work.mkdir(parents=True)
    shutil.copy2(epw, work / epw.name)
    osm = (ROOT / f"{model}.osm").read_text(encoding="utf-8")
    (work / "model.osm").write_text(set_calendar_year(osm, year), encoding="utf-8")
    # same measures and arguments as the original workflow
    steps = json.loads((ROOT / model / "workflow.osw").read_text(encoding="utf-8"))["steps"]
    osw = {"seed_file": "model.osm", "weather_file": epw.name, "file_paths": [str(work)],
           "measure_paths": [str(ROOT / model / "measures")], "steps": steps}
    (work / "workflow.osw").write_text(json.dumps(osw, indent=2), encoding="utf-8")

    print(f"[start] {model} {year}", flush=True)
    with open(work / "openstudio_cli.log", "w", encoding="utf-8") as log:
        code = subprocess.run([str(OPENSTUDIO), "run", "-w", str(work / "workflow.osw")],
                              cwd=work, stdout=log, stderr=subprocess.STDOUT).returncode
    end = work / "run" / "eplusout.end"
    status = end.read_text(errors="ignore").strip() if end.exists() else "no eplusout.end"
    ok = code == 0 and "Completed Successfully" in status and (work / "run" / "eplusout_hourly.json").exists()
    print(f"[{'ok' if ok else 'FAILED'}] {model} {year}: {status} (exit {code})", flush=True)
    return ok


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--years", type=int, nargs="+", default=YEARS)
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--force", action="store_true", help="re-run even if results already exist")
    # parse_known_args: Jupyter / VS Code Interactive adds its own "--f=<kernel>.json" argument
    args, unknown = ap.parse_known_args()
    unknown = [u for u in unknown if not u.startswith("--f=")]
    if unknown:
        ap.error(f"unrecognized arguments: {' '.join(unknown)}")
    if not OPENSTUDIO.exists():
        sys.exit(f"openstudio.exe not found: {OPENSTUDIO} (set OPENSTUDIO_EXE)")
    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        results = list(pool.map(lambda a: run_one(*a, force=args.force), [(m, y) for m in MODELS for y in args.years]))
    if not all(results):     # no sys.exit on success, so interactive sessions don't report SystemExit
        sys.exit("At least one simulation failed - see runs_cutwalls_ground_intakes/<model>_<year>/openstudio_cli.log")
    print("All simulations completed.")
