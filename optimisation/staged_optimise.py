# -*- coding: utf-8 -*-
"""Two-stage optimisation (faster than the 6-parameter GA).

Stage A  material properties (thickness, conductivity, density, specific heat) by Bayesian optimisation
         (Gaussian process + expected improvement) on the facade-temperature MSE. HVAC sizing cannot change
         the facade temperatures, so every point already simulated by the GA (any sizing factors) is reused.
Stage B  with the material fixed, a grid over the heating x cooling sizing factors, scored with the
         objective of config.json (MSE + energy + unmet hours, relative to the current model).

  python optimisation/staged_optimise.py --jobs 2
"""
import argparse, json, sys, time
from datetime import datetime

import numpy as np
import pandas as pd
from scipy.stats import norm
from sklearn.gaussian_process import GaussianProcessRegressor
from sklearn.gaussian_process.kernels import ConstantKernel, Matern, WhiteKernel

from common import Problem, load_config
from ga_optimise import Evaluator, RESULTS, derived, plot_results
from set_material import write_models

MATERIAL = ["thickness", "conductivity", "density", "specific_heat"]


def fit_gp(X, y):
    kernel = ConstantKernel(1.0, (1e-2, 1e2)) * Matern([0.5] * X.shape[1], (0.05, 5.0), nu=2.5) + WhiteKernel(1e-3, (1e-6, 1e-1))
    gp = GaussianProcessRegressor(kernel, normalize_y=True, n_restarts_optimizer=4, random_state=0)
    return gp.fit(X, y)


def propose(gp, X, y, n, rng, min_dist=0.12):
    cand = rng.random((20000, X.shape[1]))
    near = X[np.argsort(y)[:10]]                                  # also search around the best points
    cand = np.vstack([cand, np.clip(near[rng.integers(0, len(near), 5000)] + rng.normal(0, 0.05, (5000, X.shape[1])), 0, 1)])
    mu, sd = gp.predict(cand, return_std=True)
    z = (y.min() - mu) / np.maximum(sd, 1e-9)
    ei = (y.min() - mu) * norm.cdf(z) + sd * norm.pdf(z)
    chosen = []
    for i in np.argsort(-ei):
        if all(np.linalg.norm(cand[i] - cand[j]) > min_dist for j in chosen) and \
           np.min(np.linalg.norm(X - cand[i], axis=1)) > 0.02:
            chosen.append(i)
        if len(chosen) == n:
            break
    return cand[chosen], float(ei[chosen[0]]) if chosen else 0.0, float(mu[chosen[0]]) if chosen else np.nan


def main():
    cfg = load_config()
    ap = argparse.ArgumentParser()
    ap.add_argument("--jobs", type=int, default=2)
    ap.add_argument("--max-batches", type=int, default=20)
    ap.add_argument("--patience", type=int, default=4, help="stop stage A after this many batches without improvement")
    ap.add_argument("--grid", type=int, default=5, help="points per sizing factor in stage B")
    args = ap.parse_args()
    t0 = time.time()
    P = cfg["parameters"]
    bounds_m = {n: (P[n]["min"], P[n]["max"]) for n in MATERIAL}
    problem = Problem(cfg)
    ev_m = Evaluator(problem, bounds_m, args.jobs)
    current = {n: problem.current[n] for n in MATERIAL}

    # baseline (also the reference of the energy / unmet-hours terms)
    _, base_detail, base_sims, base_x = problem.evaluate({})
    problem.set_reference(base_x["energy_kWh"], base_x["unmet_h"])
    base_fit = problem.objective(base_x["mse"], base_x["energy_kWh"], base_x["unmet_h"])
    print(f"Current: MSE {base_x['mse']:.4f}, energy {base_x['energy_kWh']:.0f} kWh, unmet {base_x['unmet_h']:.0f} h, "
          f"objective {base_fit:.4f}\n", flush=True)

    # ---------------- stage A
    lo = np.array([bounds_m[n][0] for n in MATERIAL]); hi = np.array([bounds_m[n][1] for n in MATERIAL])
    seed = pd.concat([pd.read_csv(f) for f in RESULTS.glob("cache_*.csv") if "energy_kWh" in pd.read_csv(f, nrows=0).columns])
    seed = seed[np.isfinite(seed["mse"])].drop_duplicates(subset=MATERIAL)
    X = ((seed[MATERIAL].to_numpy(float) - lo) / (hi - lo)).clip(0, 1)
    y = seed["mse"].to_numpy(float)
    new_rows = []
    print(f"Stage A: Bayesian optimisation of {MATERIAL}, starting from {len(y)} simulated points "
          f"(best MSE {y.min():.4f})", flush=True)
    rng = np.random.default_rng(1)
    best, stall = y.min(), 0
    for b in range(args.max_batches):
        gp = fit_gp(X, y)
        pts, ei, mu = propose(gp, X, y, args.jobs, rng)
        if len(pts) == 0:
            break
        ev_m(pts)                                              # simulates (and caches) the new points
        res = [ev_m.cache[ev_m.key(ev_m.decode(p))] for p in pts]
        ok = [(p, r["mse"]) for p, r in zip(pts, res) if r is not None]
        for p, m in ok:
            X = np.vstack([X, p]); y = np.append(y, m)
        stall = 0 if y.min() < best - 1e-3 else stall + 1
        best = min(best, y.min())
        print(f"  batch {b + 1:2d} | best MSE {y.min():.4f} | predicted {mu:.3f}, EI {ei:.4f} | "
              f"points {len(y)} | {(time.time() - t0) / 60:.0f} min", flush=True)
        if stall >= args.patience or ei < 1e-3:
            break
    i = int(np.argmin(y))
    mat = {n: round(float(lo[k] + X[i, k] * (hi[k] - lo[k])), 4 if n in ("thickness", "conductivity") else (1 if n == "density" else 0))
           for k, n in enumerate(MATERIAL)}
    print(f"Stage A best material: {mat}  (MSE {y[i]:.4f})\n", flush=True)

    # ---------------- stage B
    sz = {n: np.linspace(P[n]["min"], P[n]["max"], args.grid).round(3)
          for n in ("heating_sizing_factor", "cooling_sizing_factor")}
    bounds_s = {n: (P[n]["min"], P[n]["max"]) for n in sz}
    ev_s = Evaluator(problem, bounds_s, args.jobs)
    ev_s.problem = problem
    grid = [{"heating_sizing_factor": h, "cooling_sizing_factor": c} for h in sz["heating_sizing_factor"] for c in sz["cooling_sizing_factor"]]
    print(f"Stage B: {len(grid)} sizing-factor combinations with the material fixed", flush=True)
    # include the fixed material in every evaluation by evaluating through the problem directly
    from concurrent.futures import ThreadPoolExecutor

    def run(g):
        return problem.evaluate({**mat, **g})
    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        results = list(pool.map(run, grid))
    table = pd.DataFrame([{**g, "objective": r[0], **r[3]} for g, r in zip(grid, results)])
    print(table.round(3).to_string(index=False), flush=True)
    j = int(table["objective"].idxmin())
    best_props = {**mat, **grid[j]}
    best_fit, best_detail, best_sims, best_x = results[j]

    out = RESULTS / datetime.now().strftime("staged_%Y%m%d_%H%M%S")
    out.mkdir(parents=True)
    table.to_csv(out / "stage_B_sizing_grid.csv", index=False)
    pd.DataFrame(np.column_stack([lo + X * (hi - lo), y]), columns=MATERIAL + ["mse"]).to_csv(out / "stage_A_points.csv", index=False)
    pd.concat({"current": base_detail, "optimised": best_detail}, names=["case"]).to_csv(out / "errors_by_zone.csv")
    full = {**problem.current, **best_props}
    summary = {"properties": best_props, "objective": best_fit, "current_objective": base_fit,
               "mse": best_x["mse"], "current_mse": base_x["mse"], "energy_kWh": best_x["energy_kWh"],
               "current_energy_kWh": base_x["energy_kWh"], "unmet_h": best_x["unmet_h"], "current_unmet_h": base_x["unmet_h"],
               "weights": cfg.get("objective", {}), "derived_optimised": derived(full), "derived_current": derived(problem.current),
               "material_at_bounds": [n for n in MATERIAL if min(mat[n] - bounds_m[n][0], bounds_m[n][1] - mat[n]) <= 0.01 * (bounds_m[n][1] - bounds_m[n][0])],
               "periods": cfg["periods"], "data_signature": problem.signature}
    (out / "best.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    hist = pd.DataFrame({"generation": range(len(y)), "best_mse": np.minimum.accumulate(y), "mean_mse": y})
    plot_results(problem, hist, {"current": base_sims, "optimised": best_sims}, out)
    write_models(cfg, best_props, ["mesh", "without"], out / "models", suffix="optimised")
    print(f"\nBest: {best_props}")
    print(f"MSE {base_x['mse']:.3f} -> {best_x['mse']:.3f} | energy {base_x['energy_kWh']:.0f} -> {best_x['energy_kWh']:.0f} kWh | "
          f"unmet {base_x['unmet_h']:.0f} -> {best_x['unmet_h']:.0f} h | objective {base_fit:.3f} -> {best_fit:.3f}")
    print(f"Results in {out}   ({(time.time() - t0) / 60:.0f} min)")


if __name__ == "__main__":
    main()
