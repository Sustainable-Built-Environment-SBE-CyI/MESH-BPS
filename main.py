# -*- coding: utf-8 -*-
"""Run the whole MESH vs withoutMESH study: simulations (OpenStudio / EnergyPlus) -> comparison tables -> figures.

    python main.py                 # run the simulations that are missing, then build all tables and figures
    python main.py --no-sim        # tables and figures only (needs the runs_* folders)
    python main.py --force-sim     # re-run every simulation
    python main.py --only whole    # only the whole-building study   (--only adiabatic: only the adiabatic study)
    python main.py --jobs 2        # simulations in parallel (default 4)

Needs OpenStudio 3.11 (EnergyPlus 25.2): set OPENSTUDIO_EXE or put `openstudio` on the PATH.
"""
import argparse, os, subprocess, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
AD, FIG = ROOT / "adiabatic", ROOT / "figures" / "plots"

SIMULATIONS = {"whole": ROOT / "run_whole_building.py",
               "adiabatic": [AD / "run_cutwalls_current_design.py", AD / "run_cutwalls_ground_intakes.py"]}

# (study, script) in execution order; every script is run from its own folder and writes next to itself
POST = [
    ("whole", ROOT / "compare_multizonefacade_whole_building.py"),
    ("whole", ROOT / "compare_v10design_whole_building.py"),
    ("whole", ROOT / "plot_savings_multizonefacade_whole_building.py"),
    ("whole", ROOT / "plot_savings_v10design_whole_building.py"),
    ("whole", FIG / "plots_multizonefacade_whole_building.py"),
    ("whole", FIG / "plots_v10design_whole_building.py"),
    ("whole", FIG / "plots_airspeed_multizonefacade_whole_building.py"),
    ("whole", FIG / "plots_airspeed_v10design_whole_building.py"),
    ("whole", FIG / "plot_savings_multizonefacade_whole_building.py"),
    ("whole", FIG / "plot_savings_v10design_whole_building.py"),
    ("adiabatic", AD / "compare_cutwalls_current_design.py"),
    ("adiabatic", AD / "compare_cutwalls_ground_intakes.py"),
    ("adiabatic", AD / "plot_savings_current_design.py"),
    ("adiabatic", AD / "plot_savings_ground_intakes.py"),
    ("adiabatic", AD / "savings_current_design_ground_intakes.py"),
    ("adiabatic", AD / "savings_table.py"),
    ("adiabatic", FIG / "plots_cutwalls_current_design.py"),
    ("adiabatic", FIG / "plots_cutwalls_ground_intakes.py"),
    ("adiabatic", FIG / "plots_airspeed_current_design.py"),
    ("adiabatic", FIG / "plots_airspeed_ground_intakes.py"),
    ("adiabatic", FIG / "plot_comfort_comparison.py"),
]
# before/after table; needs the earlier (pre-equal-insulation) runs, which are not part of this folder
OPTIONAL = [("both", ROOT / "summary_whole_building.py", ROOT.parent / "runs_2y")]


def run(script, extra=()):
    t = time.time()
    env = dict(os.environ, MPLBACKEND="Agg", PYTHONIOENCODING="utf-8")
    print(f"\n>>> {script.relative_to(ROOT)} {' '.join(extra)}", flush=True)
    code = subprocess.run([sys.executable, str(script), *extra], cwd=script.parent, env=env).returncode
    print(f"<<< {'ok' if code == 0 else 'FAILED (exit %d)' % code}  ({time.time() - t:.0f} s)", flush=True)
    return code == 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--only", choices=["whole", "adiabatic"], help="restrict to one study")
    ap.add_argument("--no-sim", action="store_true", help="skip the simulations")
    ap.add_argument("--force-sim", action="store_true", help="re-run simulations even if results exist")
    ap.add_argument("--jobs", type=int, default=4, help="parallel simulations (default 4)")
    a = ap.parse_args()
    failed = []
    if not a.no_sim:
        for study, scripts in SIMULATIONS.items():
            if a.only in (None, study):
                for s in (scripts if isinstance(scripts, list) else [scripts]):
                    extra = ["--jobs", str(a.jobs)] + (["--force"] if a.force_sim else [])
                    if not run(s, extra):
                        failed.append(s.name)
    for study, script in POST:
        if a.only in (None, study) and not run(script):
            failed.append(script.name)
    if a.only is None:
        for _, script, needs in OPTIONAL:
            if needs.exists():
                if not run(script):
                    failed.append(script.name)
            else:
                print(f"\n--- skipped {script.name}: earlier runs not found ({needs}); the committed savings_summary_whole_building.xlsx is kept")
    print("\nAll done." if not failed else f"\nFinished with failures: {', '.join(failed)}")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
