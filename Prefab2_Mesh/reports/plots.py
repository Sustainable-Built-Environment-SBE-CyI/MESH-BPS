# -*- coding: utf-8 -*-
"""
Created on Thu Jan 15 17:21:27 2026

@author: p.papadopoulos
"""
import pandas as pd
import matplotlib.pyplot as plt

# Read CSVs
df_mesh = pd.read_csv("Prefab_MESH_Lab005_Office105.csv")        # [code_file:1]
df_wo   = pd.read_csv("Prefab_withoutMESH_Lab005_Office105.csv") # [code_file:1]

time_col = "Hours since 00:00 Jan 1"
temp_col = "Zone Air Temperature: OFFICE105 1 Run Period Hourly (C)"  # [code_file:1]

# Combined dataframe
df = pd.DataFrame({
    "time_h": df_mesh[time_col],
    "T_mesh": df_mesh[temp_col],
    "T_wo":   df_wo[temp_col],
}).set_index("time_h")  # [code_file:1]

# Choose a reference and compute errors (example: withoutMESH as reference)
df["err_mesh_minus_wo"] = df["T_mesh"] - df["T_wo"]   # [code_file:1]
df["err_wo_minus_mesh"] = df["T_wo"] - df["T_mesh"]   # [code_file:1]

# Optional datetime index
t0 = pd.Timestamp("2024-01-01 00:00")
df["time"] = t0 + pd.to_timedelta(df.index - 1, unit="h")  # [code_file:1]
df = df.set_index("time")                                  # [code_file:1]

# Subplots
fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(10, 6), sharex=True)
# Top: temperatures
df[["T_mesh", "T_wo"]].plot(ax=ax1, linewidth=1.1, style=['-','--'])
ax1.set_ylabel("Temp [°C]")
ax1.set_title("Zone Air Temperature OFFICE105 – MESH vs withoutMESH")
ax1.grid(True, alpha=0.3)
# Bottom: error (MESH − withoutMESH)
df["err_wo_minus_mesh"].plot(ax=ax2, color="tab:red", linewidth=1.1)
ax2.axhline(0, color="k", linewidth=0.8, linestyle="--")
ax2.set_ylabel("Error [°C]\n(without − MESH)")
ax2.set_xlabel("Time")
ax2.grid(True, alpha=0.3)
plt.tight_layout()
plt.show()


time_col = "Hours since 00:00 Jan 1"
temp_col = "Zone Air Temperature: WATERLAB005 1 Run Period Hourly (C)"  # [code_file:1]

# Combined dataframe
df = pd.DataFrame({
    "time_h": df_mesh[time_col],
    "T_mesh": df_mesh[temp_col],
    "T_wo":   df_wo[temp_col],
}).set_index("time_h")  # [code_file:1]

# Choose a reference and compute errors (example: withoutMESH as reference)
df["err_mesh_minus_wo"] = df["T_mesh"] - df["T_wo"]   # [code_file:1]
df["err_wo_minus_mesh"] = df["T_wo"] - df["T_mesh"]   # [code_file:1]

# Optional datetime index
t0 = pd.Timestamp("2024-01-01 00:00")
df["time"] = t0 + pd.to_timedelta(df.index - 1, unit="h")  # [code_file:1]
df = df.set_index("time")                                  # [code_file:1]


# Subplots
fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(10, 6), sharex=True)
# Top: temperatures
df[["T_mesh", "T_wo"]].plot(ax=ax1, linewidth=1.1, style=['-','--'])
ax1.set_ylabel("Temp [°C]")
ax1.set_title(" Zone Air Temperature Lab005 – MESH vs withoutMESH")
ax1.grid(True, alpha=0.3)
# Bottom: error (MESH − withoutMESH)
df["err_wo_minus_mesh"].plot(ax=ax2, color="tab:red", linewidth=1.1)
ax2.axhline(0, color="k", linewidth=0.8, linestyle="--")
ax2.set_ylabel("Error [°C]\n(without − MESH)")
ax2.set_xlabel("Time")
ax2.grid(True, alpha=0.3)
plt.tight_layout()
plt.show()

#%%

import pandas as pd
import matplotlib.pyplot as plt

# -----------------------------
# Read data
# -----------------------------
df_mesh = pd.read_csv("Prefab_MESH_Lab005_Office105.csv")        # [code_file:1]
df_wo   = pd.read_csv("Prefab_withoutMESH_Lab005_Office105.csv") # [code_file:1]

time_col = "Hours since 00:00 Jan 1"

# Cooling coil energy column names
cool11 = "Cooling Coil Total Cooling Energy: " \
         "UNITARY - DX HEAT PUMP - CYCLING - 1 SPD DX CLG COIL 11 Run Period Hourly (J)"
cool8  = "Cooling Coil Total Cooling Energy: " \
         "UNITARY - DX HEAT PUMP - CYCLING - 1 SPD DX CLG COIL 8 Run Period Hourly (J)"

# Heating coil energy column names
heat8  = "Heating Coil Heating Energy: 1 SPD DX HTG COIL 8 Run Period Hourly (J)"
heat11 = "Heating Coil Heating Energy: 1 SPD DX HTG COIL 11 Run Period Hourly (J)"  # [code_file:1]

# -----------------------------
# Combined dataframes
# -----------------------------
# Cooling
df_cool = pd.DataFrame({
    "time_h": df_mesh[time_col],
    "Qcool11_mesh": df_mesh[cool11],
    "Qcool11_wo":   df_wo[cool11],
    "Qcool8_mesh":  df_mesh[cool8],
    "Qcool8_wo":    df_wo[cool8],
}).set_index("time_h")  # [code_file:1]

df_cool["err_cool11_wo_minus_mesh"] = df_cool["Qcool11_wo"] - df_cool["Qcool11_mesh"]
df_cool["err_cool8_wo_minus_mesh"]  = df_cool["Qcool8_wo"]  - df_cool["Qcool8_mesh"]  # [code_file:1]

# Heating
df_heat = pd.DataFrame({
    "time_h": df_mesh[time_col],
    "Qheat8_mesh":  df_mesh[heat8],
    "Qheat8_wo":    df_wo[heat8],
    "Qheat11_mesh": df_mesh[heat11],
    "Qheat11_wo":   df_wo[heat11],
}).set_index("time_h")  # [code_file:1]

df_heat["err_heat8_wo_minus_mesh"]  = df_heat["Qheat8_wo"]  - df_heat["Qheat8_mesh"]
df_heat["err_heat11_wo_minus_mesh"] = df_heat["Qheat11_wo"] - df_heat["Qheat11_mesh"]  # [code_file:1]

# Add datetime index (reuse for both)
t0 = pd.Timestamp("2024-01-01 00:00")
df_cool["time"] = t0 + pd.to_timedelta(df_cool.index - 1, unit="h")
df_heat["time"] = t0 + pd.to_timedelta(df_heat.index - 1, unit="h")  # [code_file:1]
df_cool = df_cool.set_index("time")
df_heat = df_heat.set_index("time")                                  # [code_file:1]

# -----------------------------
# Cooling: values + error CC11
# -----------------------------
fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(10, 6), sharex=True)

# Total cooling energy (example: coil 11)
df_cool[["Qcool11_mesh", "Qcool11_wo"]].plot(ax=ax1, linewidth=1.1, style=['-','--'] )
ax1.set_ylabel("Cooling energy [J]")
ax1.set_title("Cooling Coil 11 Energy – MESH vs withoutMESH")
ax1.grid(True, alpha=0.3)

# Error (MESH − withoutMESH)
df_cool["err_cool11_wo_minus_mesh"].plot(ax=ax2, color="tab:red", linewidth=1.1)
ax2.axhline(0, color="k", linestyle="--", linewidth=0.8)
ax2.set_ylabel("Error [J]\n(without − MESH)")
ax2.set_xlabel("Time")
ax2.grid(True, alpha=0.3)

plt.tight_layout()
plt.show()

# -----------------------------
# Heating: values + error HC11
# -----------------------------
fig, (ax3, ax4) = plt.subplots(2, 1, figsize=(10, 6), sharex=True)

# Total heating energy (example: coil 11)
df_heat[["Qheat11_mesh", "Qheat11_wo"]].plot(ax=ax3, linewidth=1.1)
ax3.set_ylabel("Heating energy [J]")
ax3.set_title("Heating Coil 11 Energy – MESH vs withoutMESH")
ax3.grid(True, alpha=0.3)

# Error (MESH − withoutMESH)
df_heat["err_heat11_wo_minus_mesh"].plot(ax=ax4, color="tab:red", linewidth=1.1)
ax4.axhline(0, color="k", linestyle="--", linewidth=0.8)
ax4.set_ylabel("Error [J]\n(without − MESH)")
ax4.set_xlabel("Time")
ax4.grid(True, alpha=0.3)

plt.tight_layout()
plt.show()

# -----------------------------
# Cooling: values + error CC08
# -----------------------------
fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(10, 6), sharex=True)

# Total cooling energy (example: coil 11)
df_cool[["Qcool8_mesh", "Qcool8_wo"]].plot(ax=ax1, linewidth=1.1, style=['-','--'] )
ax1.set_ylabel("Cooling energy [J]")
ax1.set_title("Cooling Coil 8 Energy – MESH vs withoutMESH")
ax1.grid(True, alpha=0.3)

# Error (MESH − withoutMESH)
df_cool["err_cool8_wo_minus_mesh"].plot(ax=ax2, color="tab:red", linewidth=1.1)
ax2.axhline(0, color="k", linestyle="--", linewidth=0.8)
ax2.set_ylabel("Error [J]\n(without − MESH)")
ax2.set_xlabel("Time")
ax2.grid(True, alpha=0.3)

plt.tight_layout()
plt.show()

# -----------------------------
# Heating: values + error HC08
# -----------------------------
fig, (ax3, ax4) = plt.subplots(2, 1, figsize=(10, 6), sharex=True)

# Total heating energy (example: coil 11)
df_heat[["Qheat8_mesh", "Qheat8_wo"]].plot(ax=ax3, linewidth=1.1)
ax3.set_ylabel("Heating energy [J]")
ax3.set_title("Heating Coil 8 Energy – MESH vs withoutMESH")
ax3.grid(True, alpha=0.3)

# Error (MESH − withoutMESH)
df_heat["err_heat8_wo_minus_mesh"].plot(ax=ax4, color="tab:red", linewidth=1.1)
ax4.axhline(0, color="k", linestyle="--", linewidth=0.8)
ax4.set_ylabel("Error [J]\n(without − MESH)")
ax4.set_xlabel("Time")
ax4.grid(True, alpha=0.3)

plt.tight_layout()
plt.show()
