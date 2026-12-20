"""New model versions with the same exterior wall/roof insulation everywhere (27 mm, k = 0.030) and without the
duplicate windows of the withoutMESH models. Source models are not modified. Run from the project folder:
    openstudio.exe execute_python_script make_whole_building.py
"""
import os, shutil, openstudio
om = openstudio.model
A = "optimised_2y_adiabatic/"
JOBS = [  # source, new version
    (A + "Prefab2_Mesh_multizonefacade_cutwalls_v10", A + "Prefab2_Mesh_multizonefacade_cutwalls_current_design"),
    (A + "Prefab2_withoutMesh1_cutwalls_v10", A + "Prefab2_withoutMesh1_cutwalls_current_design"),
    (A + "Prefab2_Mesh_multizonefacade_cutwalls_v11", A + "Prefab2_Mesh_multizonefacade_cutwalls_ground_intakes"),
    (A + "Prefab2_withoutMesh1_cutwalls_v11", A + "Prefab2_withoutMesh1_cutwalls_ground_intakes"),
    ("Prefab2_withoutMesh1", "Prefab2_withoutMesh1_whole_building"),
]
BOARD = "I01 25mm insulation board"
for src, new in JOBS:
    assert not os.path.exists(new + ".osm") and not os.path.exists(new), new + " already exists"
    m = om.Model.load(openstudio.path(os.path.abspath(src + ".osm"))).get()
    board = m.getStandardOpaqueMaterialByName(BOARD).get()
    board.setThickness(0.027); board.setThermalConductivity(0.030); board.setDensity(43.0); board.setSpecificHeat(1210.0)
    swapped = 0
    for c in m.getConstructions():
        for i, layer in enumerate(c.layers()):
            if layer.nameString() == "Wall Insulation [31]":
                assert c.setLayer(i, board); swapped += 1
    seen, removed = {}, []
    for ss in sorted(m.getSubSurfaces(), key=lambda s: s.nameString()):
        key = (ss.surface().get().space().get().nameString(),
               tuple(sorted((round(v.x(), 2), round(v.y(), 2), round(v.z(), 2)) for v in ss.vertices())))
        if key in seen:
            removed.append(ss.nameString()); ss.remove()
        else:
            seen[key] = ss.nameString()
    assert m.save(openstudio.path(os.path.abspath(new + ".osm")), False)
    os.makedirs(new)
    shutil.copy2(src + "/workflow.osw", new + "/workflow.osw")
    for sub in ("measures", "files"):
        if os.path.isdir(f"{src}/{sub}"):
            shutil.copytree(f"{src}/{sub}", f"{new}/{sub}")
    print(new, "| layers swapped:", swapped, "| duplicate windows removed:", removed)
