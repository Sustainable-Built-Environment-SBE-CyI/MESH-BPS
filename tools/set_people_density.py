"""Set the people density (person/m2) of the People definition used by Office 105 and Lab 005 in every .osm.
Run from final_results:  openstudio.exe execute_python_script tools/set_people_density.py
(change DENSITY below; every other People definition, e.g. corridor/WC, is left alone)."""
import glob
import openstudio
om = openstudio.model
DENSITY = 0.11
for f in sorted(glob.glob("*.osm") + glob.glob("adiabatic/*.osm")):
    m = om.Model.load(openstudio.path(f)).get()
    done = {}
    for sp in m.getSpaces():
        if sp.nameString() not in ("Office105", "WaterLab005"):
            continue
        for p in (list(sp.spaceType().get().people()) if sp.spaceType().is_initialized() else []) + list(sp.people()):
            d = p.peopleDefinition()
            old = d.peopleperSpaceFloorArea()
            d.setPeopleperSpaceFloorArea(DENSITY)
            done[d.nameString()] = (old.get() if old.is_initialized() else None, d.peopleperSpaceFloorArea().get())
    m.save(openstudio.path(f), True)
    print(f, done)
