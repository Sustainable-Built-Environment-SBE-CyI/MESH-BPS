# Code repository for BPS of the Prefab2 MESH adaptive facade

Building-energy model (OpenStudio 3.11 / EnergyPlus 25.2) of the Prefab2 building with the MESH ventilated
facade (`Prefab2_Mesh_multizonefacade`) and the reference without the facade (`Prefab2_withoutMesh1`).

## Folder layout
| Folder | Content |
|---|---|
| `models/` | Current models: `<name>.osm` + `<name>/` (workflow, measures incl. `AddFacadeAirflowNetwork`). |
| `models/legacy/` | Earlier single-zone model `Prefab2_Mesh` (kept for reference; its old run output was removed). |
| `models/optimised/` | Models with the optimised insulation material and HVAC sizing. **Not for the MESH vs withoutMESH comparison**: the optimised material is in the MESH walls but not in the withoutMESH walls. |
| `weather/` | ERA5 2023/2024 and TMY weather files; `weather/TMYx/` holds the unused TMYx files. |
| `scripts/` | `run_two_years.py` (2023+2024 simulations), `plots.py`, `compare_nonfacade.py`, `zones_105_005.py`, `make_era5_epw.py`, `calibrate_afn_leakage.py`. |
| `optimisation/` | GA / staged optimisation of the insulation material and HVAC sizing factors (see its README). `results/` = final run, `results/archive/` = earlier runs. |
| `results/` | `plots_2023_2024/` (plots + energy table), `comparison_nonfacade/` (building, Office 105, Lab 005 savings; Excel summary), `data/`, `archive/` (older plots). |
| `docs/figures/` | Model images. |

## How to run (from the repository root)
    python scripts/run_two_years.py          # writes runs_2y/ (not tracked, several GB)
    python scripts/plots.py                  # needs the measured data (folder set with MESH_EXP_DIR)
    python scripts/compare_nonfacade.py      # building energy excluding the facade zones
    python scripts/zones_105_005.py          # Office 105 and Lab 005, incl. their coils

Results with the original models (2023+2024, facade zones excluded): MESH saves 2.3 % thermal and 0.6 % HVAC
electricity for the whole building, 8.1 % / 6.6 % in Office 105 and 15.2 % / 11.0 % in Lab 005
(`results/comparison_nonfacade/energy_savings_summary.xlsx`).
