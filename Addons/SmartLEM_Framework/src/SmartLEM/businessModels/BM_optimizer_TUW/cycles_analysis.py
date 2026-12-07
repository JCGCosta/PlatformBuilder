import pandas as pd
import os

def compute_cycles_analysis(base_dir: str, csv_filename: str = "real_agents.csv"):
    base_dir = os.fspath(base_dir)
    output_dir = os.path.join(base_dir, "output")
    analysis_dir = os.path.join(output_dir, "analysis")
    os.makedirs(analysis_dir, exist_ok=True)

    csv_path = os.path.join(output_dir, csv_filename)

    df = pd.read_csv(csv_path)

    # required columns
    required_cols = [
        "Household",
        "Battery Capacity kWh",
        "Charging battery PV",
        "Charging battery Grid",
        "Charging battery LEM",
        "Discharging battery Load",
        "Discharging battery Grid",
        "Discharging battery LEM",
    ]

    for col in required_cols:
        if col not in df.columns:
            raise ValueError(f"Missing column in {csv_filename}: '{col}'")

    numeric_cols = [
        "Battery Capacity kWh",
        "Charging battery PV",
        "Charging battery Grid",
        "Charging battery LEM",
        "Discharging battery Load",
        "Discharging battery Grid",
        "Discharging battery LEM",
    ]

    for col in numeric_cols:
        df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0.0)

    # convenience totals per timestep
    df["Battery Charge Total kWh"] = (
        df["Charging battery PV"]
        + df["Charging battery Grid"]
        + df["Charging battery LEM"]
    )

    df["Battery Discharge Total kWh"] = (
        df["Discharging battery Load"]
        + df["Discharging battery Grid"]
        + df["Discharging battery LEM"]
    )

    # --- per household aggregation ---
    agg_h = df.groupby("Household", as_index=True).agg(
        battery_capacity_kWh=("Battery Capacity kWh", "max"),
        charge_throughput_kWh=("Battery Charge Total kWh", "sum"),
        discharge_throughput_kWh=("Battery Discharge Total kWh", "sum"),
    )

    # --- cycle metrics per household ---
    agg_h["Cycles_Charge_Based"] = (
        agg_h["charge_throughput_kWh"] / agg_h["battery_capacity_kWh"]
    ).where(agg_h["battery_capacity_kWh"] > 0, 0.0)

    agg_h["Cycles_Discharge_Based"] = (
        agg_h["discharge_throughput_kWh"] / agg_h["battery_capacity_kWh"]
    ).where(agg_h["battery_capacity_kWh"] > 0, 0.0)

    agg_h["Cycles_Equivalent_Full"] = (
        (agg_h["charge_throughput_kWh"] + agg_h["discharge_throughput_kWh"])
        / (2 * agg_h["battery_capacity_kWh"])
    ).where(agg_h["battery_capacity_kWh"] > 0, 0.0)

    # household type (optional)
    if "Household Type" in df.columns:
        types = df.groupby("Household")["Household Type"].first()
        agg_h["Household Type"] = types

    if "Household Type Name" in df.columns:
        type_names = df.groupby("Household")["Household Type Name"].first()
        agg_h["Household Type Name"] = type_names

    cycles_df = agg_h.reset_index()

    # --- ALL HOUSEHOLDS row ---
    total_charge_all = df["Battery Charge Total kWh"].sum()
    total_discharge_all = df["Battery Discharge Total kWh"].sum()

    # capacities only once per household
    cap_per_household = df.groupby("Household")["Battery Capacity kWh"].max()
    total_capacity_all = cap_per_household.sum()

    all_row = {
        "Household": "ALL_HOUSEHOLDS",
        "battery_capacity_kWh": total_capacity_all,
        "charge_throughput_kWh": total_charge_all,
        "discharge_throughput_kWh": total_discharge_all,
        "Cycles_Charge_Based": (total_charge_all / total_capacity_all) if total_capacity_all > 0 else 0.0,
        "Cycles_Discharge_Based": (total_discharge_all / total_capacity_all) if total_capacity_all > 0 else 0.0,
        "Cycles_Equivalent_Full": ((total_charge_all + total_discharge_all) / (2 * total_capacity_all)) if total_capacity_all > 0 else 0.0,
    }

    if "Household Type Name" in df.columns:
        all_row["Household Type Name"] = "ALL"
    if "Household Type" in df.columns:
        all_row["Household Type"] = "ALL"

    cycles_df = pd.concat([cycles_df, pd.DataFrame([all_row])], ignore_index=True)

    out_path = os.path.join(analysis_dir, "cycles_analysis.csv")
    cycles_df.to_csv(out_path, index=False)
    return out_path