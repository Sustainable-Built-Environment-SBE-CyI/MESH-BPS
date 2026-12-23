"""v1 model assumptions, applied to every .osm of this folder (run once from the folder root).  They reproduce the
hand-edited in-SC_2.idf:

 1. Lights: 6 W/m2 (was 10.656) in the lighting definition of the offices / lab.
 2. Ground: Site:GroundTemperature:BuildingSurface with monthly values
    18, 19, 19, 19, 24, 24, 25, 25, 24, 24, 19, 18 degC (the models had none = EnergyPlus default 18 degC all year).
 3. Heat pump efficiency: DX heating COP 3.71, DX cooling COP (EER) 3.23 (electric heating coil, efficiency 1.0, unchanged).
 4. 'Part of Total Floor Area' = No for the facade / chimney zones (spaces).
 5. AirflowNetwork leakage of Office 105 and Lab 005 (EMS opening factor, resources/leak_factors.csv of the
    AddFacadeAirflowNetwork measure): 0.098833 and 0.068985 (were 0.048833 and 0.028985).
    EnergyPlus ignores the ZoneInfiltration objects of the MESH models (AirflowNetwork present), so this leakage is the
    infiltration of those zones; the baseline keeps its ZoneInfiltration objects (0.00030226 m3/s per m2 exterior area).
"""
import glob
import pathlib
import openstudio

LIGHTS_W_M2 = 6.0
COP_HEATING = 3.71
COP_COOLING = 3.23
GROUND = [18, 19, 19, 19, 24, 24, 25, 25, 24, 24, 19, 18]
LEAK = {"Office105 1": 0.098833, "WaterLab005 1": 0.068985}


def is_facade(name):
    n = name.lower()
    return n.startswith("facade") or n.startswith("chim") or n.split(" ")[0] in (
        "eastbottom", "easttop", "southbottom", "southtop", "southbottom2", "southtop2", "easttop2")


def process(path):
    m = openstudio.osversion.VersionTranslator().loadModel(openstudio.path(path)).get()

    # 1. lights
    n_l = 0
    for d in m.getLightsDefinitions():
        if d.designLevelCalculationMethod() == "Watts/Area" and d.wattsperSpaceFloorArea().is_initialized():
            d.setWattsperSpaceFloorArea(LIGHTS_W_M2)
            n_l += 1
    # 2. ground temperature
    g = m.getSiteGroundTemperatureBuildingSurface()
    for name, v in zip(["January", "February", "March", "April", "May", "June", "July", "August", "September",
                        "October", "November", "December"], GROUND):
        getattr(g, f"set{name}GroundTemperature")(float(v))
    # 3. COP
    for c in m.getCoilCoolingDXSingleSpeeds():
        c.setRatedCOP(COP_COOLING)
    for c in m.getCoilHeatingDXSingleSpeeds():
        c.setRatedCOP(COP_HEATING)
    # 4. floor area flag
    n_f = 0
    for s in m.getSpaces():
        if is_facade(s.name().get()):
            s.setPartofTotalFloorArea(False)
            n_f += 1
    m.save(openstudio.path(path), True)
    print(f"{path}: lights definitions {n_l} -> {LIGHTS_W_M2} W/m2; ground monthly set; COP set; {n_f} facade spaces not in total floor area")


def patch_leak(csv):
    rows = csv.read_text(encoding="utf-8").splitlines()
    out = []
    for r in rows:
        z = r.split(",")[0]
        out.append(f"{z},{LEAK[z]:.6f}" if z in LEAK else r)
    csv.write_text("\n".join(out) + "\n", encoding="utf-8")
    print("leak factors:", csv)


for f in sorted(glob.glob("*.osm") + glob.glob("adiabatic/*.osm")):
    process(f)
for c in glob.glob("**/AddFacadeAirflowNetwork/resources/leak_factors.csv", recursive=True):
    patch_leak(pathlib.Path(c))
