# -*- coding: utf-8 -*-
"""Genetic algorithm: find the 'I01 25mm insulation board' properties that minimise the mean squared
error (MSE) between measured and simulated air temperature in the four facade zones (MESH model).

  python optimisation/ga_optimise.py                         full run (settings in config.json)
  python optimisation/ga_optimise.py --population 6 --generations 2     quick test

Real-coded GA: Latin-hypercube start (+ current values), tournament selection, BLX-alpha crossover,
Gaussian mutation with decreasing step, elitism, early stopping. Every simulation is stored in
results/cache_<signature>.csv, so an interrupted or repeated run does not simulate the same point twice.
"""
import argparse, json, sys, time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from common import HERE, Problem, load_config
from set_material import write_models

RESULTS = HERE / "results"
DECIMALS = {"heating_sizing_factor": 3, "cooling_sizing_factor": 3, "thickness": 4, "conductivity": 4, "density": 1, "specific_heat": 0,
            "thermal_absorptance": 3, "solar_absorptance": 3, "visible_absorptance": 3}


class Evaluator:
    """Decode genes (0..1) to properties, simulate in parallel, cache every result on disk."""

    def __init__(self, problem, bounds, jobs):
        self.problem, self.bounds, self.jobs = problem, bounds, jobs
        self.names = list(bounds)
        RESULTS.mkdir(exist_ok=True)
        self.cache_file = RESULTS / f"cache_{problem.signature}.csv"
        self.cache = {}                 # key -> dict(mse, energy_kWh, unmet_h); the objective is computed on lookup
        if self.cache_file.exists():
            for _, r in pd.read_csv(self.cache_file).iterrows():
                self.cache[r["key"]] = {"mse": r["mse"], "energy_kWh": r["energy_kWh"], "unmet_h": r["unmet_h"]}

    def decode(self, genes):
        return {n: round(float(lo + g * (hi - lo)), DECIMALS[n])
                for g, (n, (lo, hi)) in zip(genes, self.bounds.items())}

    def encode(self, props):
        return np.array([np.clip((props[n] - lo) / (hi - lo), 0, 1) for n, (lo, hi) in self.bounds.items()])

    def key(self, props):
        full = {**self.problem.current, **props}
        return json.dumps(full, sort_keys=True)

    def _run(self, props):
        try:
            return self.problem.evaluate(props)[3]
        except RuntimeError as err:                 # a failed simulation is a very bad individual
            print("  ", err, flush=True)
            return None

    def fitness(self, k):
        x = self.cache[k]
        if x is None:
            return float("inf")
        return self.problem.objective(x["mse"], x["energy_kWh"], x["unmet_h"])

    def __call__(self, population):
        props = [self.decode(g) for g in population]
        todo = {self.key(p): p for p in props if self.key(p) not in self.cache}
        if todo:
            with ThreadPoolExecutor(max_workers=self.jobs) as pool:
                for (k, p), x in zip(todo.items(), pool.map(self._run, todo.values())):
                    self.cache[k] = x
                    if x is not None:
                        row = pd.DataFrame([{**p, **x, "key": k}])
                        row.to_csv(self.cache_file, mode="a", index=False, header=not self.cache_file.exists())
        return np.array([self.fitness(self.key(p)) for p in props])


def latin_hypercube(n, dim, rng):
    return np.column_stack([(rng.permutation(n) + rng.random(n)) / n for _ in range(dim)])


def genetic_algorithm(evaluate, dim, ga, rng, seed_genes):
    pop = latin_hypercube(ga["population"], dim, rng)
    pop[0] = seed_genes                             # current model values take part from the start
    fit = evaluate(pop)
    history, best_so_far, stall = [], np.inf, 0
    for gen in range(ga["generations"] + 1):
        order = np.argsort(fit)
        pop, fit = pop[order], fit[order]
        stall = 0 if fit[0] < best_so_far - 1e-4 else stall + 1
        best_so_far = min(best_so_far, fit[0])
        finite = fit[np.isfinite(fit)]
        props = evaluate.decode(pop[0])
        history.append({"generation": gen, "best_mse": fit[0], "mean_mse": finite.mean(), **props})
        print(f"gen {gen:3d} | best MSE {fit[0]:.4f} | mean {finite.mean():.4f} | {props}", flush=True)
        if gen == ga["generations"] or stall >= ga["patience"]:
            break

        def select():
            contenders = rng.integers(0, len(pop), ga["tournament"])
            return pop[contenders.min()]            # population is sorted: lowest index = fittest

        sigma = ga["mutation_sigma"] * (1 - 0.8 * gen / max(ga["generations"], 1))
        children = [pop[i].copy() for i in range(ga["elite"])]
        while len(children) < len(pop):
            a, b = select(), select()
            if rng.random() < ga["crossover_probability"]:
                low, high = np.minimum(a, b), np.maximum(a, b)
                spread = ga["blx_alpha"] * (high - low)
                child = rng.uniform(low - spread, high + spread)
            else:
                child = a.copy()
            mutate = rng.random(dim) < 1.0 / dim
            child = np.clip(child + mutate * rng.normal(0, sigma, dim), 0, 1)
            children.append(child)
        pop = np.array(children)
        fit = evaluate(pop)
    return pop[0], pd.DataFrame(history)


def plot_results(problem, history, sims, out):
    fig, ax = plt.subplots(figsize=(8, 4))
    ax.plot(history.generation, history.best_mse, "o-", label="best")
    ax.plot(history.generation, history.mean_mse, ".--", label="population mean")
    ax.set(xlabel="Generation", ylabel="Objective (weighted MSE + energy + unmet hours)", title="GA convergence", yscale="log")
    ax.grid(True, alpha=0.3)
    ax.legend()
    fig.savefig(out / "convergence.png", dpi=150, bbox_inches="tight")
    plt.close(fig)
    for period, exp in problem.exp.items():
        fig, axes = plt.subplots(2, 2, figsize=(15, 8), sharex=True, sharey=True)
        for ax, zone in zip(axes.flat, exp.columns):
            ax.plot(exp.index, exp[zone], color="purple", lw=1.6, label="experimental")
            for label, style in (("current", dict(color="tab:gray", ls=":")), ("optimised", dict(color="k", ls="--"))):
                s = sims[label][period][zone].reindex(exp.index)
                ax.plot(s.index, s, lw=1.3, label=f"sim {label}", **style)
            ax.set_title(zone)
            ax.grid(True, alpha=0.3)
            ax.legend(fontsize=8)
            ax.tick_params(axis="x", rotation=30)
        for ax in axes[:, 0]:
            ax.set_ylabel("Air temperature [°C]")
        fig.suptitle(f"Facade zone air temperature, {period}: experiment vs simulation")
        fig.tight_layout()
        for ext in ("png", "pdf"):
            fig.savefig(out / f"fit_{period}.{ext}", dpi=150, bbox_inches="tight")
        plt.close(fig)


def derived(p):
    return {"R_value [m2K/W]": p["thickness"] / p["conductivity"],
            "areal heat capacity [kJ/m2K]": p["density"] * p["specific_heat"] * p["thickness"] / 1000}


def main():
    cfg = load_config()
    ga = cfg["ga"]
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for name in ("population", "generations", "jobs", "seed", "patience"):
        ap.add_argument(f"--{name}", type=int, default=ga[name])
    args, unknown = ap.parse_known_args()
    if [u for u in unknown if not u.startswith("--f=")]:        # --f= is added by Jupyter
        ap.error(f"unrecognized arguments: {unknown}")
    ga.update(vars(args))
    if ga["population"] <= ga["elite"]:
        ap.error("population must be larger than the number of elite individuals")

    bounds = {n: (v["min"], v["max"]) for n, v in cfg["parameters"].items() if v["optimise"]}
    if not bounds:
        sys.exit("No parameter has 'optimise': true in config.json")
    t0 = time.time()
    problem = Problem(cfg)
    evaluate = Evaluator(problem, bounds, ga["jobs"])

    current = {n: problem.current[n] for n in bounds}
    _, base_detail, base_sims, base_x = problem.evaluate({})
    base_mse = base_x["mse"]
    problem.set_reference(base_x["energy_kWh"], base_x["unmet_h"])
    base_fit = problem.objective(base_mse, base_x["energy_kWh"], base_x["unmet_h"])
    print(f"Current values {current}\nCurrent mean MSE: {base_mse:.4f} degC^2, energy {base_x['energy_kWh']:.0f} kWh, "
          f"unmet hours {base_x['unmet_h']:.0f}, objective {base_fit:.4f}\n")
    outside = [n for n, (lo, hi) in bounds.items() if not lo <= current[n] <= hi]
    if outside:
        print("WARNING: current value outside the search bounds (clipped in the start population):", outside)

    rng = np.random.default_rng(ga["seed"])
    best_genes, history = genetic_algorithm(evaluate, len(bounds), ga, rng, evaluate.encode(current))
    best = evaluate.decode(best_genes)
    best_fit, best_detail, best_sims, best_x = problem.evaluate(best)
    best_mse = best_x["mse"]
    if best_fit > base_fit:                        # only possible if the current values are outside the bounds
        print("No candidate inside the bounds beats the current values; keeping the current values.")
        best, best_fit, best_x, best_mse, best_detail, best_sims = current, base_fit, base_x, base_mse, base_detail, base_sims

    out = RESULTS / datetime.now().strftime("run_%Y%m%d_%H%M%S")
    out.mkdir(parents=True)
    history.to_csv(out / "history.csv", index=False)
    pd.concat({"current": base_detail, "optimised": best_detail}, names=["case"]).to_csv(out / "errors_by_zone.csv")
    at_bound = [n for n, (lo, hi) in bounds.items() if min(best[n] - lo, hi - best[n]) <= 0.01 * (hi - lo)]
    full = {**problem.current, **best}
    summary = {"properties": best, "mse": best_mse, "rmse": best_mse ** 0.5,
               "objective": best_fit, "current_objective": base_fit, "weights": cfg.get("objective", {}),
               "energy_kWh": best_x["energy_kWh"], "unmet_h": best_x["unmet_h"],
               "current_energy_kWh": base_x["energy_kWh"], "current_unmet_h": base_x["unmet_h"],
               "current_properties": current, "current_mse": base_mse, "current_rmse": base_mse ** 0.5,
               "derived_optimised": derived(full), "derived_current": derived(problem.current),
               "parameters_at_bounds": at_bound, "bounds": bounds, "ga": ga,
               "periods": cfg["periods"], "experimental_utc_offset_hours": cfg["experimental_utc_offset_hours"],
               "data_signature": problem.signature}
    (out / "best.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    plot_results(problem, history, {"current": base_sims, "optimised": best_sims}, out)
    write_models(cfg, best, ["mesh", "without"], out / "models", suffix="optimised")

    print("\nError by zone [degC]:")
    print(pd.concat({"current": base_detail[["RMSE", "bias"]], "optimised": best_detail[["RMSE", "bias"]]},
                    axis=1).round(3).to_string())
    print(f"\nBest properties: {best}")
    print(f"Energy {base_x['energy_kWh']:.0f} -> {best_x['energy_kWh']:.0f} kWh, unmet hours "
          f"{base_x['unmet_h']:.0f} -> {best_x['unmet_h']:.0f}, objective {base_fit:.4f} -> {best_fit:.4f}")
    print(f"Mean MSE {base_mse:.4f} -> {best_mse:.4f} degC^2 "
          f"({(1 - best_mse / base_mse) * 100:.1f} % lower)")
    if at_bound:
        print("NOTE: these parameters ended at a search bound (the data push them further; "
              "check whether the model is compensating for something else):", at_bound)
    print(f"Results in {out}   ({(time.time() - t0) / 60:.1f} min)")


if __name__ == "__main__":
    main()
