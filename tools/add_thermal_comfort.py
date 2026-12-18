"""Activate the Fanger thermal-comfort model (PMV / PPD) in every .osm of this folder.

Run from the final_results folder:
    "C:/Program Files/openstudio-3.11.0/bin/openstudio.exe" execute_python_script tools/add_thermal_comfort.py

For every People object it
  * adds "Fanger" to the thermal comfort model types of its People Definition,
  * sets work efficiency 0 (constant), air velocity 0.1 m/s (constant) and a clothing-insulation schedule
    (1.0 clo from 1 Nov to 31 Mar, 0.5 clo otherwise),
and it adds the hourly output variables "Zone Thermal Comfort Fanger Model PMV" and "... PPD" (all People objects).
Running it twice changes nothing more.
"""
import glob
import openstudio
om = openstudio.model

VARS = ["Zone Thermal Comfort Fanger Model PMV", "Zone Thermal Comfort Fanger Model PPD", "Zone People Occupant Count"]


def const(m, name, value, limits_type):
    for s in m.getScheduleRulesets():
        if s.nameString() == name:
            return s
    s = om.ScheduleRuleset(m, value)
    s.setName(name)
    return s


def clothing(m):
    for s in m.getScheduleRulesets():
        if s.nameString() == "Clothing insulation 0.5 summer 1.0 winter [clo]":
            return s
    s = om.ScheduleRuleset(m, 0.5)
    s.setName("Clothing insulation 0.5 summer 1.0 winter [clo]")
    for (m1, d1, m2, d2) in ((1, 1, 3, 31), (11, 1, 12, 31)):
        r = om.ScheduleRule(s)
        r.setName(f"winter {m1}/{d1}-{m2}/{d2}")
        r.setStartDate(m.getYearDescription().makeDate(m1, d1))
        r.setEndDate(m.getYearDescription().makeDate(m2, d2))
        for day in ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"):
            getattr(r, "setApply" + day)(True)
        r.daySchedule().addValue(openstudio.Time(0, 24, 0, 0), 1.0)
    return s


for f in sorted(glob.glob("*.osm") + glob.glob("adiabatic/*.osm")):
    m = om.Model.load(openstudio.path(f)).get()
    work, air, clo = const(m, "Work efficiency 0", 0.0, None), const(m, "Air velocity 0.1 m/s", 0.1, None), clothing(m)
    for p in m.getPeoples():
        p.setWorkEfficiencySchedule(work)
        p.setAirVelocitySchedule(air)
        p.setClothingInsulationSchedule(clo)
        p.setClothingInsulationCalculationMethod("ClothingInsulationSchedule")
        d = p.peopleDefinition()
        if "Fanger" not in [d.getThermalComfortModelType(i) for i in range(d.numThermalComfortModelTypes())]:
            d.pushThermalComfortModelType("Fanger")
    have = {o.variableName() for o in m.getOutputVariables()}
    for v in VARS:
        if v not in have:
            o = om.OutputVariable(v, m)
            o.setKeyValue("*")
            o.setReportingFrequency("Hourly")
    m.save(openstudio.path(f), True)
    print(f, len(m.getPeoples()), "People,", len(m.getOutputVariables()), "output variables")
