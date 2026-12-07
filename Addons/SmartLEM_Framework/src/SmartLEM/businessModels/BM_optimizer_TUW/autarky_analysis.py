import pandas as pd
import os

def compute_autarky_analysis(base_dir: str, csv_filename: str = "real_agents.csv"):
    base_dir = os.fspath(base_dir)
    output_dir = os.path.join(base_dir, "output")
    analysis_dir = os.path.join(output_dir, "analysis")
    os.makedirs(analysis_dir, exist_ok=True)

    csv_path = os.path.join(output_dir, csv_filename)

    df = pd.read_csv(csv_path)

    # required columns
    for col in ["Load", "Grid Supply Load", "Charging battery Grid", "LEM Import Load"]:
        if col not in df.columns:
            raise ValueError(f"Missing column in real_agents.csv: '{col}'")
        df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0.0)

    # convenience totals
    df["Grid Supply Total"] = df["Grid Supply Load"] + df["Charging battery Grid"]

    # --- per household aggregation ---
    agg_h = df.groupby("Household", as_index=True).agg(
        total_load_kWh=("Load", "sum"),
        grid_supply_load_kWh=("Grid Supply Load", "sum"),
        grid_supply_batt_kWh=("Charging battery Grid", "sum"),
        grid_supply_total_kWh=("Grid Supply Total", "sum"),
        lem_import_kWh=("LEM Import Load", "sum"),
    )

    # --- LOAD AUTARKY (classic) ---
    # with LEM: grid supply to load already excludes LEM by construction
    agg_h["Load_Autarky_with_LEM_%"] = (
        (agg_h["total_load_kWh"] - agg_h["grid_supply_load_kWh"]) / agg_h["total_load_kWh"] * 100
    ).where(agg_h["total_load_kWh"] > 0, 0.0)

    # without LEM: add LEM import back to "needs to be covered externally"
    agg_h["grid_supply_load_without_LEM_kWh"] = agg_h["grid_supply_load_kWh"] + agg_h["lem_import_kWh"]
    agg_h["Load_Autarky_without_LEM_%"] = (
        (agg_h["total_load_kWh"] - agg_h["grid_supply_load_without_LEM_kWh"]) / agg_h["total_load_kWh"] * 100
    ).where(agg_h["total_load_kWh"] > 0, 0.0)

    # --- GRID DEPENDENCE TOTAL (optional, system view) ---
    # "How much energy did I take from the grid overall (incl. battery charging)?"
    agg_h["Grid_Dep_Total_with_LEM_%"] = (
        (agg_h["grid_supply_total_kWh"]) / agg_h["total_load_kWh"] * 100
    ).where(agg_h["total_load_kWh"] > 0, 0.0)

    agg_h["grid_supply_total_without_LEM_kWh"] = agg_h["grid_supply_total_kWh"] + agg_h["lem_import_kWh"]
    agg_h["Grid_Dep_Total_without_LEM_%"] = (
        (agg_h["grid_supply_total_without_LEM_kWh"]) / agg_h["total_load_kWh"] * 100
    ).where(agg_h["total_load_kWh"] > 0, 0.0)

    agg_h["System_Autarky_with_LEM_%"] = 100 - agg_h["Grid_Dep_Total_with_LEM_%"]
    agg_h["System_Autarky_without_LEM_%"] = 100 - agg_h["Grid_Dep_Total_without_LEM_%"]

    # household type (optional)
    if "Household Type" in df.columns:
        types = df.groupby("Household")["Household Type"].first()
        agg_h["Household Type"] = types

    if "Household Type Name" in df.columns:
        type_names = df.groupby("Household")["Household Type Name"].first()
        agg_h["Household Type Name"] = type_names

    autarky_df = agg_h.reset_index()

    # --- ALL HOUSEHOLDS row ---
    total_load_all = df["Load"].sum()
    grid_supply_load_all = df["Grid Supply Load"].sum()
    grid_supply_batt_all = df["Charging battery Grid"].sum()
    grid_supply_total_all = df["Grid Supply Total"].sum()
    lem_import_all = df["LEM Import Load"].sum()

    grid_supply_load_wo_lem_all = grid_supply_load_all + lem_import_all
    grid_supply_total_wo_lem_all = grid_supply_total_all + lem_import_all

    all_row = {
        "Household": "ALL_HOUSEHOLDS",
        "total_load_kWh": total_load_all,
        "grid_supply_load_kWh": grid_supply_load_all,
        "grid_supply_batt_kWh": grid_supply_batt_all,
        "grid_supply_total_kWh": grid_supply_total_all,
        "lem_import_kWh": lem_import_all,
        "grid_supply_load_without_LEM_kWh": grid_supply_load_wo_lem_all,
        "grid_supply_total_without_LEM_kWh": grid_supply_total_wo_lem_all,
        "Load_Autarky_with_LEM_%": (1 - (grid_supply_load_all / total_load_all)) * 100 if total_load_all > 0 else 0.0,
        "Load_Autarky_without_LEM_%": (1 - (grid_supply_load_wo_lem_all / total_load_all)) * 100 if total_load_all > 0 else 0.0,
        "Grid_Dep_Total_with_LEM_%": (grid_supply_total_all / total_load_all) * 100 if total_load_all > 0 else 0.0,
        "Grid_Dep_Total_without_LEM_%": (grid_supply_total_wo_lem_all / total_load_all) * 100 if total_load_all > 0 else 0.0,
    }

    all_row["System_Autarky_with_LEM_%"] = 100 - all_row["Grid_Dep_Total_with_LEM_%"]
    all_row["System_Autarky_without_LEM_%"] = 100 - all_row["Grid_Dep_Total_without_LEM_%"]

    if "Household Type Name" in df.columns:
        all_row["Household Type Name"] = "ALL"
    if "Household Type" in df.columns:
        all_row["Household Type"] = "ALL"

    autarky_df = pd.concat([autarky_df, pd.DataFrame([all_row])], ignore_index=True)

    out_path = os.path.join(analysis_dir, "autarky_analysis.csv") 
    autarky_df.to_csv(out_path, index=False)
    return out_path