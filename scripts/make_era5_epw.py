# -*- coding: utf-8 -*-
"""Build EPW files for Aglantzia (Nicosia) from ERA5 reanalysis (via Open-Meteo archive API, model=era5),
using CYP_NI_Nicosia_Aglantzia.epw as template (header, extraterrestrial radiation, remaining fields)."""
import json, urllib.request
import numpy as np, pandas as pd
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent / "weather"
TEMPLATE = ROOT / "CYP_NI_Nicosia_Aglantzia.epw"
LAT, LON, UTC_OFFSET_H = 35.15, 33.40, 2     # EPW time = standard time UTC+2 (no DST)
VARS = ["temperature_2m", "dew_point_2m", "relative_humidity_2m", "surface_pressure", "wind_speed_10m",
        "wind_direction_10m", "cloud_cover", "shortwave_radiation", "direct_normal_irradiance",
        "diffuse_radiation", "precipitation"]
url = (f"https://archive-api.open-meteo.com/v1/archive?latitude={LAT}&longitude={LON}"
       f"&start_date=2022-12-31&end_date=2025-01-01&hourly={','.join(VARS)}&wind_speed_unit=ms&timezone=GMT&models=era5")
h = json.load(urllib.request.urlopen(url, timeout=300))["hourly"]
era = pd.DataFrame({v: h[v] for v in VARS}, index=pd.to_datetime(h["time"]))
era.index = era.index + pd.Timedelta(hours=UTC_OFFSET_H)    # -> local standard time, hour-ending stamps

lines = TEMPLATE.read_text(encoding="utf-8").splitlines()
header, tmpl = lines[:8], [l.split(",") for l in lines[8:]]
header[5] = ('COMMENTS 1,"ERA5 reanalysis (Copernicus/ECMWF, via Open-Meteo archive API, 0.25 deg grid cell 35.25N 33.50E); '
             'hourly data of year {y}. Extraterrestrial radiation and minor fields from template CYP_NI_Nicosia_Aglantzia.epw"')
ext = {(int(r[1]), int(r[2]), int(r[3])): r for r in tmpl}   # (month, day, hour) -> template row

def build_rows(year, keep_leap):
    d = era[(era.index > f"{year}-01-01 00:00") & (era.index <= f"{year + 1}-01-01 00:00")]
    if year == 2024 and not keep_leap:
        d = d[~((d.index.month == 2) & (d.index.day == 29) & (d.index.hour > 0)) &
              ~((d.index.month == 3) & (d.index.day == 1) & (d.index.hour == 0))]
    rows = []
    for t, r in d.iterrows():
        te = t - pd.Timedelta(hours=1)          # hour-ending: local 00:00 belongs to hour 24 of previous day
        hr = te.hour + 1
        base = list(ext[(te.month, min(te.day, 28) if (te.month, te.day) == (2, 29) else te.day, hr)])
        base[0:5] = [str(te.year), str(te.month), str(te.day), str(hr), "0"]
        base[6], base[7], base[8] = f"{r.temperature_2m:.1f}", f"{r.dew_point_2m:.1f}", f"{r.relative_humidity_2m:.0f}"
        base[9] = f"{r.surface_pressure * 100:.0f}"
        base[12] = "9999"                       # horizontal IR not in ERA5 -> E+ derives from sky cover
        base[13], base[14], base[15] = (f"{max(r.shortwave_radiation, 0):.0f}",
                                        f"{max(r.direct_normal_irradiance, 0):.0f}",
                                        f"{max(r.diffuse_radiation, 0):.0f}")
        base[16:20] = ["999999", "999999", "999999", "9999"]
        base[20], base[21] = f"{r.wind_direction_10m:.0f}", f"{r.wind_speed_10m:.1f}"
        base[22] = base[23] = f"{round(r.cloud_cover / 10):d}"
        base[33] = f"{r.precipitation:.1f}"
        rows.append(",".join(base))
    return rows


def write(name, rows, years_txt, leap="No", start_day="Sunday"):
    hdr = list(header); hdr[5] = hdr[5].format(y=years_txt)
    hdr[4] = f"HOLIDAYS/DAYLIGHT SAVINGS,{leap},0,0,0"          # 'Leap Year Observed'
    hdr[7] = f"DATA PERIODS,1,1,Data,{start_day},1/ 1,12/31"
    (ROOT / name).write_text(chr(10).join(hdr + rows) + chr(10), encoding="utf-8")
    print(name, len(rows), "rows")


# single-year files with the real calendar (2024 is a leap year: 8784 rows incl. 29 Feb)
for year, n, leap, start_day in ((2023, 8760, "No", "Sunday"), (2024, 8784, "Yes", "Monday")):
    rows = build_rows(year, keep_leap=True)
    assert len(rows) == n
    write(f"CYP_NI_Nicosia_Aglantzia_ERA5_{year}.epw", rows, str(year), leap, start_day)

# merged 2023+2024 (17544 rows, real calendar incl. 29 Feb 2024). Starts on Sunday 1 Jan 2023.
merged = build_rows(2023, True) + build_rows(2024, True)
assert len(merged) == 8760 + 8784
write("CYP_NI_Nicosia_Aglantzia_ERA5_2023_2024.epw", merged, "2023-2024")
