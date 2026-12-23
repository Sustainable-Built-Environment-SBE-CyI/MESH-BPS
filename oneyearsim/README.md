# MESH facade: MESH vs without-MESH building energy simulation - ONE-YEAR VERSION (TMYx 2011-2025)

> This copy simulates one typical year with `CYP_NI_Nicosia.Aglantzia.176070_TMYx.2011-2025.epw` (nominal calendar year 2023) instead of ERA5 2023 + 2024.
> The comparison with measured sensor data and the before/after summary were removed (they are specific to the ERA5 years). `tools/make_oneyear.py` records the conversion.

OpenStudio 3.11 / EnergyPlus 25.2 models of the MESH facade and chimney (Cyprus Institute), simulated with ERA5
weather for 2023 and 2024. Each MESH model is compared with a matching *without MESH* model. Savings are
**coil electricity** (DX + electric reheat heating, DX cooling) of Office 105 and Lab 005; fans, lighting and equipment
are excluded. Positive saving = MESH uses less. MESH and withoutMESH models have the same wall and roof insulation
(27 mm, k = 0.030 W/mK) and the same windows.

## Run everything

```
pip install -r requirements.txt
set OPENSTUDIO_EXE=C:\Program Files\openstudio-3.11.0\bin\openstudio.exe    (or put `openstudio` on the PATH)
python main.py                 # run missing simulations, then build all tables and figures
python main.py --no-sim        # tables and figures only (needs the runs_* folders)
python main.py --force-sim     # re-run every simulation
python main.py --only whole    # or --only adiabatic
```
The 10 simulations take several hours; they write to `runs_whole_building/` and `adiabatic/runs_*/`
(not tracked by git). The committed tables and figures are the results of the last full run.

## Studies

| Study | Folder | MESH models | Without-MESH model |
|---|---|---|---|
| Whole building, original facade | `.` | `Prefab2_Mesh_multizonefacade` | `Prefab2_withoutMesh1_whole_building` |
| Whole building, v10 facade design | `.` | `Prefab2_Mesh_multizonefacade_v10design` | `Prefab2_withoutMesh1_whole_building` |
| Adiabatic (cut walls), **current design** | `adiabatic/` | `Prefab2_Mesh_multizonefacade_cutwalls_current_design` | `Prefab2_withoutMesh1_cutwalls_current_design` |
| Adiabatic (cut walls), **ground intakes** (air intakes at ground temperature) | `adiabatic/` | `Prefab2_Mesh_multizonefacade_cutwalls_ground_intakes` | `Prefab2_withoutMesh1_cutwalls_ground_intakes` |

Every model is an `.osm` plus a folder with `workflow.osw` and the measures (`AddFacadeAirflowNetwork`: AirflowNetwork
with EMS-controlled openings; `AddWindAndStackOpenArea`: ventilation of the without-MESH model).

## Layout

| Path | Content |
|---|---|
| `main.py` | runs everything |
| `run_whole_building.py`, `adiabatic/run_cutwalls_*.py` | OpenStudio simulations (2023, 2024) |
| `compare_*.py`, `plot_savings_*.py` | comparison tables (`comparison_*/`: xlsx + energy savings and monthly coil plots) |
| `adiabatic/savings_current_design_ground_intakes.py` | table current design → ground intakes (`adiabatic/savings_current_design_ground_intakes.xlsx`) |
| `figures/plots/plots_*.py` | all figures (PDF + SVG), MSE vs measurements, air speeds → `figures/plots/output_2023_2024_*` |
| `summary_whole_building.py` | before/after table `savings_summary_whole_building.xlsx` (only re-run if the earlier runs exist; otherwise the committed file is kept) |
| `experimental_data/` | measured facade sensor data used for the model-vs-measurement figures |
| `tools/make_whole_building.py` | record of how the equal-insulation models were derived from the earlier ones |
| `*.epw` | TMYx 2011-2025 weather files for Nicosia, 2023 and 2024 |

## v1 assumptions (this folder only)

Made by `tools/make_v1.py` on top of `oneyearsim` (they reproduce a hand-edited `in-SC_2.idf`):

1. **Lights**: 6 W/m2 (was 10.656).
2. **Ground temperature**: `Site:GroundTemperature:BuildingSurface` with the monthly values 18, 19, 19, 19, 24, 24, 25, 25, 24, 24, 19, 18 degC (the models had none, so EnergyPlus used 18 degC all year).
3. **Heat pump**: DX heating COP 3.71, DX cooling COP (EER) 3.23; electric heating coil (efficiency 1.0) unchanged.
4. **AirflowNetwork leakage** of Office 105 and Lab 005 (`resources/leak_factors.csv` of the AddFacadeAirflowNetwork measure): 0.098833 and 0.068985 (were 0.048833 and 0.028985). EnergyPlus ignores ZoneInfiltration objects in the MESH models (AirflowNetwork present), so this leakage is their infiltration; the baseline keeps its ZoneInfiltration objects.
5. "Part of Total Floor Area" = No for the facade / chimney spaces (reporting only).

Run with `python main.py` (OpenStudio 3.11 required).
