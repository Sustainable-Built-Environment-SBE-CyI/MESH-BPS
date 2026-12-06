# Calibration of "I01 25mm insulation board"

Run from the repository root. The original `.osm` files (in `models/`) are only read.

## 1. Set the material yourself

    python optimisation/set_material.py --show
    python optimisation/set_material.py --interactive
    python optimisation/set_material.py --thickness 0.05 --conductivity 0.04          # both models
    python optimisation/set_material.py --model without --density 60 --specific-heat 1300
    python optimisation/set_material.py --model mesh --thickness 0.05 --evaluate      # + error vs experiment

Inputs: roughness, thickness [m], conductivity [W/m-K], density [kg/m3], specific heat [J/kg-K],
thermal / solar / visible absorptance. Properties you do not give keep each model's own value.
Copies are written to `optimisation/models/<model>_custom.osm` (overwritten by the next call).

## 2. Genetic algorithm

    python optimisation/ga_optimise.py --population 8 --generations 2      # quick test, a few minutes
    python optimisation/ga_optimise.py                                    # full run (config.json)

A full run is at most about 575 simulations of each period; expect a few hours at most
(it stops earlier after `patience` generations without improvement). Lower `--jobs` if the PC is too busy.
Pausing OneDrive sync during long runs avoids file locks.

**Objective:** mean of the MSE of hourly zone air temperature over the 4 facade zones x 2 periods
(equal weights). Periods: 4-12 Dec 2023 and 24 Jul-7 Aug 2024, each with 14 days of spin-up.

**Outputs** (`results/run_<time>/`): `best.json`, `errors_by_zone.csv`, `history.csv`,
`convergence.png`, `fit_<period>.png/pdf`, and optimised copies of both models in `models/`.

Settings (bounds, which properties are optimised, periods, sensor mapping, time offset, GA) are in `config.json`.

## Limitations
- **Only the MESH multizone model is calibrated.** The withoutMESH model has no facade zones in the
  simulation, so there is nothing to compare with the measurements. Its "optimised" copy simply receives
  the same material values; this has not been validated. Both models currently use different values for
  this material.
- **Parameters are correlated.** In an opaque layer, the temperatures depend mainly on
  thickness/conductivity (R-value) and on thickness, density and specific heat (heat storage).
  Different combinations can give almost the same error, so compare the "derived" values in `best.json`
  and repeat with other `--seed` values before treating single properties as identified.
- **Optimised values are effective values.** They can compensate for other model errors (ventilation,
  openings, other materials, weather, sensor placement) and need not describe the real board.
  A value ending at a search bound is a warning sign.
- **Absorptances and roughness are fixed by default.** In walls and roofs the board lies between two
  metal sheets, so they only act where it is an outer layer (inner face of the exterior door).
- **No independent validation period.** Both periods are used for fitting. To check the result, change
  `periods` in `config.json` to other measurement files and use `set_material.py --from-json ... --evaluate`.
- **Measurement time:** logs are assumed to be UTC (+2 h), as in `plots.py`. The outdoor temperature
  comparison suggested a possible 1 h offset; check it, as it influences the fitted values.
- The material is changed in every construction of the model that uses it, not only in facade zones.
