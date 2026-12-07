import os
import pandas as pd

def _add_derived_trade_and_grid_cols(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()

    # numeric safety
    for c in [
        "Grid Supply Load", "Charging battery Grid",
        "Grid Feedin PV", "Discharging battery Grid",
        "LEM Import Load", "Charging battery LEM",
        "PV Export LEM", "Discharging battery LEM",
        "Day-Ahead price (ct/kWh)",
        "LEM buying price (ct/kWh)",
        "LEM selling price (ct/kWh)",
    ]:
        if c not in df.columns:
            raise ValueError(f"Missing column '{c}' in result_df")
        df[c] = pd.to_numeric(df[c], errors="coerce").fillna(0.0)

    df["Grid Supply"] = df["Grid Supply Load"] + df["Charging battery Grid"]
    df["Grid Feedin"] = df["Grid Feedin PV"] + df["Discharging battery Grid"]
    df["LEM Export"] = df["PV Export LEM"] + df["Discharging battery LEM"]
    df["LEM Import"] = df["LEM Import Load"] + df["Charging battery LEM"]

    return df


# 1) daily costs with LEM
def compute_daily_costs_with_LEM(result_df: pd.DataFrame, C_grid: float) -> pd.DataFrame:

    df = _add_derived_trade_and_grid_cols(result_df)

    df["cost_grid_supply"] = (
        df["Day-Ahead price (ct/kWh)"] + C_grid
    ) * df["Grid Supply"]

    df["cost_LEM_buy"] = (
        df["LEM buying price (ct/kWh)"] * df["LEM Import"]
    )

    df["rev_grid_feed"] = (
        df["Day-Ahead price (ct/kWh)"] * df["Grid Feedin"]
    )

    df["rev_LEM_sell"] = (
        df["LEM selling price (ct/kWh)"] * df["LEM Export"]
    )

    df["net_cost_ct"] = (
        df["cost_grid_supply"]
        + df["cost_LEM_buy"]
        - df["rev_grid_feed"]
        - df["rev_LEM_sell"]
    )

    daily_costs = (
        df.groupby(["Day", "Household"])["net_cost_ct"]
          .sum()
          .reset_index()
    )
    daily_costs["Cost_EUR"] = daily_costs["net_cost_ct"] / 100.0

    return daily_costs[["Day", "Household", "Cost_EUR"]]


# 2) daily costs without LEM
def compute_daily_costs_no_LEM(result_df: pd.DataFrame, C_grid: float) -> pd.DataFrame:

    df = _add_derived_trade_and_grid_cols(result_df)
    C_DA = df["Day-Ahead price (ct/kWh)"]

    cost_grid_only = (
        (df["Grid Supply"] + df["LEM Import"]) * (C_DA + C_grid)
        - df["LEM Export"] * C_DA
        - df["Grid Feedin"] * C_DA
    )
    df["net_cost_ct_no_LEM"] = cost_grid_only

    daily_costs_ref = (
        df.groupby(["Day", "Household"])["net_cost_ct_no_LEM"]
          .sum()
          .reset_index()
    )
    daily_costs_ref["Cost_EUR_no_LEM"] = (
        daily_costs_ref["net_cost_ct_no_LEM"] / 100.0
    )

    return daily_costs_ref[["Day", "Household", "Cost_EUR_no_LEM"]]

# 3) zentrale Funktion, die CSVs schreibt 
def run_cost_analysis(base_dir: str, C_grid: float, csv_filename: str = "real_agents.csv"):

    base_dir = os.fspath(base_dir)
    output_dir = os.path.join(base_dir, "output")
    analysis_dir = os.path.join(output_dir, "analysis")
    os.makedirs(analysis_dir, exist_ok=True)

    result_file = os.path.join(output_dir, csv_filename)
    result_df = pd.read_csv(result_file)

    hh_types = (
        result_df[["Household", "Household Type"]]
        .drop_duplicates(subset=["Household"])
        .rename(columns={"Household Type": "Household_Type"})
    )

    # tägliche Kosten mit / ohne LEM
    daily_costs_LEM = compute_daily_costs_with_LEM(result_df, C_grid)
    daily_costs_ref = compute_daily_costs_no_LEM(result_df, C_grid)

    # Savings berechnen
    merged = daily_costs_ref.merge(
        daily_costs_LEM,
        on=["Day", "Household"],
        how="inner",
    )
    merged = merged.merge(hh_types, on="Household", how="left")
    merged["Saving_EUR"] = (
        merged["Cost_EUR_no_LEM"] - merged["Cost_EUR"]
    )
    merged["Saving_%"] = (
        100.0 * merged["Saving_EUR"] / merged["Cost_EUR_no_LEM"].abs()
    )

    hh = merged["Household"].astype(str).str.extract(r"(\d+)", expand=False)
    merged["Household_number"] = pd.to_numeric(hh, errors="coerce").astype("Int64")

    merged = merged.sort_values(["Day", "Household_number"])
    merged = merged.drop(columns="Household_number")

    # tägliche CSV
    daily_path  = os.path.join(analysis_dir, "daily_savings_per_agent.csv")
    merged = merged[["Day", "Household", "Household_Type", "Cost_EUR_no_LEM", "Cost_EUR", "Saving_EUR", "Saving_%"]]
    merged.to_csv(daily_path, index=False)

    # jährliche Savings
    annual_savings = (
        merged.groupby(["Household", "Household_Type"])[["Cost_EUR_no_LEM", "Cost_EUR", "Saving_EUR"]]
              .sum()
              .reset_index()
    )
    annual_savings["Saving_%"] = (
        100.0 * annual_savings["Saving_EUR"] / annual_savings["Cost_EUR_no_LEM"].abs()
    )
    
    annual_savings["Household_number"] = (
        annual_savings["Household"].astype(str).str.extract(r"(\d+)", expand=False).astype(int)
    )

    annual_savings = annual_savings.sort_values("Household_number")
    annual_savings = annual_savings.drop(columns="Household_number")

    # jährliche CSV
    annual_path = os.path.join(analysis_dir, "annual_savings_per_agent.csv")
    annual_savings = annual_savings[["Household", "Household_Type", "Cost_EUR_no_LEM", "Cost_EUR", "Saving_EUR", "Saving_%"]]
    annual_savings.to_csv(annual_path, index=False)

    return merged, annual_savings

def compute_annual_total_costs_LEC_breakdown(result_df: pd.DataFrame, C_grid: float) -> pd.DataFrame:
    df = result_df.copy()

    # Preise
    p_DA = df["Day-Ahead price (ct/kWh)"]
    p_buy = df["LEM buying price (ct/kWh)"]
    p_sell = df["LEM selling price (ct/kWh)"]

    # --- Mengen (Totals) ---
    grid_supply_total = df["Grid Supply Load"] + df["Charging battery Grid"]
    grid_feedin_batt = df["Discharging battery Grid"]
    lem_export_batt = df["Discharging battery LEM"]
    lem_export_pv = df["PV Export LEM"]
    grid_feedin_pv = df["Grid Feedin PV"]
    lem_import_load = df["LEM Import Load"]
    lem_import_batt = df["Charging battery LEM"]
    

    # --- Mit LEM: Kosten & Erlöse ---
    cost_grid_supply = (p_DA + C_grid) * grid_supply_total
    cost_LEM_buy_load = p_buy * lem_import_load
    cost_LEM_buy_batt = p_buy * lem_import_batt
    cost_LEM_buy = cost_LEM_buy_load + cost_LEM_buy_batt

    rev_grid_feed_pv = p_DA * grid_feedin_pv
    rev_grid_feed_batt = p_DA * grid_feedin_batt

    rev_LEM_sell_pv = p_sell * lem_export_pv
    rev_LEM_sell_batt = p_sell * lem_export_batt

    total_costs_ct = cost_grid_supply.sum() + cost_LEM_buy.sum()
    total_revenues_ct = (
        rev_grid_feed_pv.sum()
        + rev_grid_feed_batt.sum()
        + rev_LEM_sell_pv.sum()
        + rev_LEM_sell_batt.sum()
    )
    net_cost_ct = total_costs_ct - total_revenues_ct

    # --- Ohne LEM (Baseline) ---
    # LEM Import würde vom Grid kommen
    cost_LEM_buy_as_grid_load = (p_DA + C_grid) * lem_import_load
    cost_LEM_buy_as_grid_batt = (p_DA + C_grid) * lem_import_batt
    cost_LEM_buy_as_grid = cost_LEM_buy_as_grid_load + cost_LEM_buy_as_grid_batt

    # PV/Battery LEM-Export würde stattdessen ins Grid gehen (zum DA Preis)
    rev_LEM_sell_as_grid_pv = p_DA * lem_export_pv
    rev_LEM_sell_as_grid_batt = p_DA * lem_export_batt

    total_costs_wo_lem_ct = cost_grid_supply.sum() + cost_LEM_buy_as_grid.sum()
    total_revenues_wo_lem_ct = (
        rev_grid_feed_pv.sum()
        + rev_grid_feed_batt.sum()
        + rev_LEM_sell_as_grid_pv.sum()
        + rev_LEM_sell_as_grid_batt.sum()
    )
    net_cost_wo_lem_ct = total_costs_wo_lem_ct - total_revenues_wo_lem_ct

    # Unterschiede
    diff_net_ct = net_cost_ct - net_cost_wo_lem_ct              # >0: mit LEM teurer als ohne
    savings_due_to_lem_ct = net_cost_wo_lem_ct - net_cost_ct    # >0: Einsparung durch LEM

    breakdown = pd.DataFrame(
        {
            "Component": [
                "Grid supply cost (Load+Battery)",
                "LEM buy cost (Load)",
                "LEM buy cost (Battery)",
                "LEM buy cost",
                "Grid feed-in revenue (PV)",
                "Grid feed-in revenue (Battery)",
                "LEM sell revenue (PV)",
                "LEM sell revenue (Battery)",
                "Total costs",
                "Total revenues",
                "Net cost",
                "LEM buy cost as grid (Load)",
                "LEM buy cost as grid (Battery)",
                "LEM buy cost (as grid)",
                "LEM sell revenue (as grid, PV)",
                "LEM sell revenue (as grid, Battery)",
                "Total costs without LEM",
                "Total revenues without LEM",
                "Net cost without LEM",
                "Difference net",
                "Savings due to LEM",
            ],
            "Value_ct": [
                cost_grid_supply.sum(),
                cost_LEM_buy_load.sum(),
                cost_LEM_buy_batt.sum(),
                cost_LEM_buy.sum(),
                rev_grid_feed_pv.sum(),
                rev_grid_feed_batt.sum(),
                rev_LEM_sell_pv.sum(),
                rev_LEM_sell_batt.sum(),
                total_costs_ct,
                total_revenues_ct,
                net_cost_ct,
                cost_LEM_buy_as_grid_load.sum(),
                cost_LEM_buy_as_grid_batt.sum(),
                cost_LEM_buy_as_grid.sum(),
                rev_LEM_sell_as_grid_pv.sum(),
                rev_LEM_sell_as_grid_batt.sum(),
                total_costs_wo_lem_ct,
                total_revenues_wo_lem_ct,
                net_cost_wo_lem_ct,
                diff_net_ct,
                savings_due_to_lem_ct,
            ],
        }
    )

    breakdown["Value_EUR"] = breakdown["Value_ct"] / 100.0
    return breakdown[["Component", "Value_ct", "Value_EUR"]]

def run_annual_total_costs_LEC_breakdown(base_dir: str, C_grid: float, csv_filename: str = "real_agents.csv"):
   
    base_dir = os.fspath(base_dir)
    output_dir = os.path.join(base_dir, "output")
    analysis_dir = os.path.join(output_dir, "analysis")
    os.makedirs(analysis_dir, exist_ok=True)

    result_file = os.path.join(output_dir, csv_filename)
    result_df = pd.read_csv(result_file)

    breakdown = compute_annual_total_costs_LEC_breakdown(result_df, C_grid)

    out_path = os.path.join(analysis_dir, "annual_total_costs.csv")
    breakdown.to_csv(out_path, index=False)

    return breakdown