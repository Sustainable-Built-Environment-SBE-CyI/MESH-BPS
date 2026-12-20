"""One-off: turn the two-year (ERA5 2023 + 2024) scripts of this folder into a one-year study with the TMYx 2011-2025 EPW.
Already applied in this folder; kept as a record. The simulated calendar year is the nominal 2023 (non-leap)."""
import re, glob
EPW = "CYP_NI_Nicosia.Aglantzia.176070_TMYx.2011-2025.epw"
for f in glob.glob("**/*.py", recursive=True):
    if f.endswith("make_oneyear.py"):
        continue
    s = open(f, encoding="utf-8").read()
    o = s
    if "plots_" in f and "airspeed" not in f:                  # drop the comparison with measurements (ERA5-year specific)
        lines = s.split("\n")
        a = next(i for i, l in enumerate(lines) if l.startswith("# Experimental (mesh_control_algo_Data")) - 1
        b = next(i for i, l in enumerate(lines) if l.startswith("# Indoor zone air temperature")) - 1
        s = "\n".join(lines[:a] + lines[b:])
        s = re.sub(r'# Facade zones – July 24th to August 7th, 2024\n.*?\n    start="2024-07-24", end="2024-08-07"\)', "", s, flags=re.S)
    s = s.replace("(2023, 2024)", "(2023,)").replace("[2023, 2024]", "[2023]")
    s = s.replace('for per, yrs in (("2023", (2023,)), ("2024", (2024,)), ("2023+2024", (2023, 2024))):', 'for per, yrs in (("TMY year", (2023,)),):')
    s = re.sub(r'f"CYP_NI_Nicosia_Aglantzia_ERA5_\{(year|y)\}\.epw"', f'"{EPW}"', s)
    s = s.replace('_2024" / "out.osw"', '_2023" / "out.osw"')
    s = s.replace("2024-07-24", "2023-07-24").replace("2024-08-07", "2023-08-07").replace("24 July to 7 August 2024", "24 July to 7 August")
    s = s.replace("24 Jul – 7 Aug 2024", "24 Jul – 7 Aug").replace("24 Jul - 7 Aug 2024", "24 Jul - 7 Aug")
    s = s.replace("output_2023_2024_", "output_tmy_")
    s = re.sub(r"2023 ?\+ ?2024", "TMY year", s)
    s = s.replace("ERA5 2023 and 2024", "TMYx 2011-2025")
    if s != o:
        open(f, "w", encoding="utf-8").write(s)
        print("updated", f)

# second pass (fixes applied by hand afterwards): compare_*.py period tuple, plots_v10design sql year, EPW legend label
