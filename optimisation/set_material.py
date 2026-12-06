# -*- coding: utf-8 -*-
"""Customise the properties of 'I01 25mm insulation board' in the MESH multizone and/or withoutMESH models.
The original .osm files are never modified: new copies are written to optimisation/models/.

Examples
  python optimisation/set_material.py --show
  python optimisation/set_material.py --thickness 0.05 --conductivity 0.04            (both models)
  python optimisation/set_material.py --model mesh --density 60 --specific-heat 1300 --evaluate
  python optimisation/set_material.py --from-json optimisation/results/<run>/best.json
  python optimisation/set_material.py --interactive                                   (asks for each value)
"""
import argparse, json, sys
from pathlib import Path

from common import FIELDS, HERE, MDIR, ROOT, Problem, load_config, read_material, set_material


def write_models(cfg, props, which, out_dir, suffix="custom"):
    """Write modified copies of the selected models; return their paths."""
    out_dir = Path(out_dir)
    if out_dir.resolve() == ROOT.resolve():
        raise ValueError("choose an output folder other than the project folder (originals are kept)")
    out_dir.mkdir(parents=True, exist_ok=True)
    written = []
    for key in which:
        name = cfg["models"][key]
        text = (MDIR / f"{name}.osm").read_text(encoding="utf-8")
        new = set_material(text, "OS:Material", cfg["material"], props)
        path = out_dir / f"{name}_{suffix}.osm"
        path.write_text(new, encoding="utf-8")
        before = read_material(text, "OS:Material", cfg["material"])
        after = read_material(new, "OS:Material", cfg["material"])
        print(f"\n{name}  ->  {path}")
        for f in FIELDS:
            mark = "  (changed)" if before[f] != after[f] else ""
            print(f"  {f:20s} {before[f]!s:>12} -> {after[f]!s:>12}{mark}")
        written.append(path)
    return written


def main():
    cfg = load_config()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--model", choices=["mesh", "without", "both"], default="both")
    ap.add_argument("--roughness")
    for f in FIELDS[1:]:
        ap.add_argument("--" + f.replace("_", "-"), type=float, dest=f)
    ap.add_argument("--from-json", help="JSON with a 'properties' dict (e.g. best.json of the GA)")
    ap.add_argument("--interactive", action="store_true", help="ask for each value (Enter = keep)")
    ap.add_argument("--show", action="store_true", help="only show the current values")
    ap.add_argument("--evaluate", action="store_true",
                    help="simulate the MESH model with these values and report the error vs experiment")
    ap.add_argument("--out", default=HERE / "models")
    args, unknown = ap.parse_known_args()
    if [u for u in unknown if not u.startswith("--f=")]:        # --f= is added by Jupyter
        ap.error(f"unrecognized arguments: {unknown}")
    which = ["mesh", "without"] if args.model == "both" else [args.model]

    if args.show:
        for key in which:
            text = (MDIR / f"{cfg['models'][key]}.osm").read_text(encoding="utf-8")
            print(cfg["models"][key], read_material(text, "OS:Material", cfg["material"]))
        return

    props = {}
    if args.from_json:
        props.update(json.loads(Path(args.from_json).read_text(encoding="utf-8"))["properties"])
    props.update({f: getattr(args, f) for f in FIELDS if getattr(args, f) is not None})
    if args.interactive:
        print("Enter new values (press Enter to keep each model's current value):")
        for f in FIELDS:
            value = input(f"  {f}: ").strip()
            if value:
                props[f] = value if f == "roughness" else float(value)
    if not props:
        sys.exit("No properties given. Use --help to see the options.")

    write_models(cfg, props, which, args.out)

    if args.evaluate:
        problem = Problem(cfg)
        # properties not given keep the current value of the calibration (MESH) model
        fitness, detail, _, extras = problem.evaluate(props)
        print("\nMESH model vs experiment with these values:")
        print(detail.round(3).to_string())
        print(f"Mean MSE over zones and periods: {fitness:.4f} degC^2 (RMSE {fitness ** 0.5:.3f} degC)")


if __name__ == "__main__":
    main()
