"""Air speed through the openings between the facade zones (and into the chimney), v10 design in the full building, 2023+2024.

speed [m/s] = gross volume flow through the opening (both directions) / geometric opening area
EnergyPlus AirflowNetwork gives flows, not a velocity field: this is the mean speed over the opening.
"""
import json, re, sqlite3
from pathlib import Path
import numpy as np, pandas as pd
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[2]
RUNS = ROOT / "runs_whole_building"
OUT = Path(__file__).resolve().parent / "output_2023_2024_multizonefacade_whole_building"
MODEL = "Prefab2_Mesh_multizonefacade"

# openings and the zones they join, as reported by the airflow-network measure
text = (RUNS / f"{MODEL}_2024" / "out.osw").read_text(errors="ignore")
links = {}
for name, a, b in re.findall(r'"([^":]+): (?:open link|outtake damper) (\w+) <-> (\w+)', text):
    if "chimneyfront" not in (a, b):
        links[name.upper()] = (name, a, b)

frames, areas = [], {}
for year in (2023, 2024):
    db = sqlite3.connect(RUNS / f"{MODEL}_{year}" / "run" / "eplusout.sql")
    areas.update({n.upper(): a for n, a in db.execute("select SurfaceName, Area from Surfaces")})
    d = pd.read_sql("""select d.KeyValue k, t.Month m, t.Day d, t.Hour h, sum(r.Value) q
        from ReportData r join ReportDataDictionary d using(ReportDataDictionaryIndex)
        join Time t using(TimeIndex) join EnvironmentPeriods e using(EnvironmentPeriodIndex)
        where e.EnvironmentType=3 and d.ReportingFrequency='Hourly' and d.Name like 'AFN Linkage%Volume Flow Rate'
        group by 1,2,3,4""", db)
    d["time"] = pd.to_datetime(dict(year=year, month=d.m, day=d.d)) + pd.to_timedelta(d.h - 1, unit="h")
    frames.append(d.pivot(index="time", columns="k", values="q"))
q = pd.concat(frames)
q.columns = q.columns.str.upper()
missing = [k for k in links if k not in q.columns]
assert not missing, f"no flow output for {missing}"

label = {k: f"{n.replace('Damper ', '').replace(' damper', '').removesuffix(' a')}  ({a} - {b})" for k, (n, a, b) in links.items()}
speed = pd.DataFrame({label[k]: q[k] / areas[k] for k in links})
to_chimney = [label[k] for k, (_, a, b) in links.items() if "chimmney" in (a, b)]
between = sorted(c for c in speed.columns if c not in to_chimney)
order = between + sorted(to_chimney)
speed = speed[order]


def save(fig, name):
    for ext in ("png", "pdf", "svg"):
        fig.savefig(OUT / f"{name}.{ext}", dpi=150, bbox_inches="tight")
    plt.close(fig)


# 1. mean speed per opening, summer and winter
seasons = {"June-August": speed[speed.index.month.isin([6, 7, 8])], "December-February": speed[speed.index.month.isin([12, 1, 2])]}
fig, ax = plt.subplots(figsize=(11, 9))
y = np.arange(len(order))
for off, (lab, s), c in zip((-.2, .2), seasons.items(), ("tab:orange", "tab:blue")):
    ax.barh(y + off, s.mean()[order], height=.4, label=lab, color=c)
ax.set_yticks(y, order, fontsize=8); ax.invert_yaxis()
ax.axhline(len(between) - .5, color="k", lw=1, ls="--")
ax.set_xlabel("mean air speed through opening [m/s]"); ax.legend(); ax.grid(alpha=.3, axis="x")
ax.set_title("original facade, full building: mean air speed per opening, 2023+2024\nabove the line: facade to facade; below: facade to chimney")
save(fig, "23_air_speed_mean_per_opening")

# 2. monthly mean speed
mon = speed.resample("MS").mean()
fig, ax = plt.subplots(figsize=(13, 9))
im = ax.imshow(mon.T, aspect="auto", cmap="viridis")
ax.set_yticks(y, order, fontsize=8)
ax.set_xticks(range(len(mon)), mon.index.strftime("%b %y"), rotation=90, fontsize=8)
ax.axhline(len(between) - .5, color="w", lw=2)
fig.colorbar(im, label="monthly mean air speed [m/s]")
ax.set_title("original facade, full building: monthly mean air speed through the openings (below the white line: into the chimney)")
save(fig, "24_air_speed_monthly")

# 3. hourly speed in the two measurement periods
for no, lab, a, b in ((25, "24 July to 7 August 2024", "2024-07-24", "2024-08-07"), (26, "4 to 12 December 2023", "2023-12-04", "2023-12-12")):
    w = speed.loc[a:b]
    n = len(order)
    fig, axes = plt.subplots((n + 2) // 3, 3, figsize=(16, 2.1 * ((n + 2) // 3)), sharex=True, sharey=True)
    for axx, c in zip(axes.flat, order):
        axx.plot(w.index, w[c], lw=.9, color="tab:green" if c in to_chimney else "tab:blue")
        axx.set_title(c, fontsize=8); axx.grid(alpha=.3); axx.tick_params(labelsize=7)
        axx.tick_params(axis="x", rotation=45)
    for axx in list(axes.flat)[n:]:
        axx.set_visible(False)
    fig.supylabel("air speed [m/s]")
    fig.suptitle(f"original facade, full building: hourly air speed through the openings, {lab} (blue: facade to facade, green: into the chimney)")
    fig.tight_layout()
    save(fig, f"{no}_air_speed_hourly_{a}")

table = pd.DataFrame({"mean Jun-Aug": seasons["June-August"].mean(), "mean Dec-Feb": seasons["December-February"].mean(),
                      "mean all": speed.mean(), "95th percentile": speed.quantile(.95), "max": speed.max(),
                      "area [m2]": {label[k]: areas[k] for k in links}})
with pd.ExcelWriter(OUT / "air_speed_openings_multizonefacade.xlsx") as xw:
    table.loc[order].round(3).to_excel(xw, sheet_name="summary")
    speed.round(4).to_excel(xw, sheet_name="hourly m per s")
print(table.loc[order].round(2).to_string())
