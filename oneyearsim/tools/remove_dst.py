"""Remove the RunPeriodControl:DaylightSavingTime object from the withoutMESH models
(the MESH models have none, so both cases now share the same standard-time schedules)."""
import glob
import openstudio
files = glob.glob("*withoutMesh*.osm") + glob.glob("adiabatic/*withoutMesh*.osm")
for f in files:
    m = openstudio.osversion.VersionTranslator().loadModel(openstudio.path(f)).get()
    objs = m.getObjectsByType(openstudio.IddObjectType("OS:RunPeriodControl:DaylightSavingTime"))
    for o in objs:
        o.remove()
    m.save(openstudio.path(f), True)
    print(f, "removed", len(objs))
