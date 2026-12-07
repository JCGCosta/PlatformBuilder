import pandas as pd
import os

def compute_grid_analysis(base_dir: str, csv_filename: str = "real_agents.csv"):
    base_dir = os.fspath(base_dir)
    output_dir = os.path.join(base_dir, "output")
    analysis_dir = os.path.join(output_dir, "analysis")
    os.makedirs(analysis_dir, exist_ok=True)

    csv_path = os.path.join(output_dir, csv_filename)
    df = pd.read_csv(csv_path)

    # required columns
    required_cols = [
        "Key (no year)",
        "Household",
        "Grid Supply kW",
        "Grid Feedin kW",
    ]

    for col in required_cols:
        if col not in df.columns:
            raise ValueError(f"Missing column in {csv_filename}: '{col}'")

    # numeric conversion
    for col in ["Grid Supply kW", "Grid Feedin kW"]:
        df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0.0)

    # --- per household aggregation ---
    agg_h = df.groupby("Household", as_index=True).agg(
        peak_load_kW=("Grid Supply kW", "max"),
        peak_feedin_kW=("Grid Feedin kW", "max"),
        mean_load_kW=("Grid Supply kW", "mean"),
        mean_feedin_kW=("Grid Feedin kW", "mean"),
    )

    grid_df = agg_h.reset_index()

    # --- ALL HOUSEHOLDS (system perspective!) ---
    ts_all = df.groupby("Key (no year)", as_index=False).agg(
        grid_supply_kW=("Grid Supply kW", "sum"),
        grid_feedin_kW=("Grid Feedin kW", "sum"),
    )

    all_row = {
        "Household": "ALL_HOUSEHOLDS",
        "peak_load_kW": float(ts_all["grid_supply_kW"].max()),
        "peak_feedin_kW": float(ts_all["grid_feedin_kW"].max()),
        "mean_load_kW": float(ts_all["grid_supply_kW"].mean()),
        "mean_feedin_kW": float(ts_all["grid_feedin_kW"].mean()),
    }

    grid_df = pd.concat([grid_df, pd.DataFrame([all_row])], ignore_index=True)

    out_path = os.path.join(analysis_dir, "grid_analysis.csv")
    grid_df.to_csv(out_path, index=False)

    return out_path