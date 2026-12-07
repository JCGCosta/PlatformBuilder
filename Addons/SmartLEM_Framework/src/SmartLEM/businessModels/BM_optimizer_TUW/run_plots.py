from pathlib import Path
import pandas as pd

from .cost_analysis import run_cost_analysis, run_annual_total_costs_LEC_breakdown
from .autarky_analysis import compute_autarky_analysis
from .grid_analysis import compute_grid_analysis
from .cycles_analysis import compute_cycles_analysis
from .plot_autarky import plot_autarky_by_type
from .plot_agent_costs import plot_household_costs
from .plot_type_costs import plot_type_costs
from .plot_cost_paper import plot_paper_costs
from .plot_agent_savings import plot_household_savings
from .plot_type_savings import plot_type_savings
from .plot_total_costs import plot_annual_total_costs
from .plot_day_load_pv import plot_all_pv_load_stacked_from_csv
from .plot_day_battery import plot_all_battery_stacked_from_csv
from .plot_heatmap import plot_week_energyflow_heatmaps
from .plot_pie import plot_load_pie, plot_PV_pie
from .plot_energy import (
    plot_demand_per_household,
    plot_net_energy_per_household,
    plot_pv_use_per_household,
)


def _run_plot_step(label, func, *args, **kwargs):
    try:
        return func(*args, **kwargs)
    except Exception as exc:
        print(f"Skipping TUW plot step '{label}': {exc}")
        return None


def run_all_plots(
    base_dir,
    *,
    day: int = 20,
    week_start_day: int = 20,
    agg: str = "sum",
    csv_filename: str = "real_agents.csv",
    C_grid: float | None = None,
):
    """
    Runs all analyses and plots for ONE scenario.

    Writes:
      <base_dir>/output/analysis/
      <base_dir>/output/plots/
    """
    base_dir = Path(base_dir)

    output_dir = base_dir / "output"

    analysis_dir = output_dir / "analysis"    
    analysis_dir.mkdir(parents=True, exist_ok=True)
    
    plots_dir = output_dir / "plots"
    plots_dir.mkdir(parents=True, exist_ok=True)

    csv_path = output_dir / csv_filename
    if not csv_path.exists():
        raise FileNotFoundError(f"Missing CSV: {csv_path}")
    
    if C_grid is None:
        raise ValueError("C_grid must be provided to run_all_plots")

    df_real = pd.read_csv(csv_path)

    # -----------------------
    # ANALYSES
    # -----------------------
    _run_plot_step("cost analysis", run_cost_analysis, str(base_dir), C_grid=C_grid, csv_filename=csv_filename)
    _run_plot_step("annual total cost analysis", run_annual_total_costs_LEC_breakdown, str(base_dir), C_grid=C_grid, csv_filename=csv_filename)
    _run_plot_step("autarky analysis", compute_autarky_analysis, str(base_dir), csv_filename=csv_filename)
    _run_plot_step("grid analysis", compute_grid_analysis, str(base_dir), csv_filename=csv_filename)
    _run_plot_step("cycles analysis", compute_cycles_analysis, str(base_dir), csv_filename=csv_filename)

    # -----------------------
    # PLOTS
    # -----------------------
    # Day plots
    battery_plots_dir = output_dir / "plots" / "battery"
    battery_plots_dir.mkdir(parents=True, exist_ok=True)

    _run_plot_step(
        "battery day plots",
        plot_all_battery_stacked_from_csv,
        df_real,
        day,
        battery_plots_dir,
        C_grid,
    )

    pv_load_plots_dir = output_dir / "plots" / "pv_load"
    pv_load_plots_dir.mkdir(parents=True, exist_ok=True)

    _run_plot_step(
        "PV/load day plots",
        plot_all_pv_load_stacked_from_csv,
        df_real,
        day,
        pv_load_plots_dir,
        C_grid,
    )

    # Pie + energy plots
    _run_plot_step("PV pie", plot_PV_pie, str(base_dir))
    _run_plot_step("load pie", plot_load_pie, str(base_dir))

    _run_plot_step("demand per household", plot_demand_per_household, str(base_dir), to_mwh=False)
    _run_plot_step("PV use per household", plot_pv_use_per_household, str(base_dir), to_mwh=False)
    _run_plot_step("net energy per household", plot_net_energy_per_household, str(base_dir), to_mwh=False)

    # Cost & savings
    _run_plot_step("household savings", plot_household_savings, str(base_dir))
    _run_plot_step("household costs detailed", plot_household_costs, str(base_dir), C_grid=C_grid, sort_by_net=True, include_grid_battery=True)
    _run_plot_step("household costs simple", plot_household_costs, str(base_dir), C_grid=C_grid, sort_by_net=True, include_grid_battery=False)

    _run_plot_step("paper costs detailed", plot_paper_costs, str(base_dir), C_grid=C_grid, sort_by_net=True, include_grid_battery=True)
    _run_plot_step("paper costs simple", plot_paper_costs, str(base_dir), C_grid=C_grid, sort_by_net=True, include_grid_battery=False)
    _run_plot_step("annual total costs", plot_annual_total_costs, str(base_dir))
    
    _run_plot_step("type savings", plot_type_savings, str(base_dir))
    _run_plot_step("type costs total", plot_type_costs, str(base_dir), C_grid=C_grid, include_grid_battery=True)
    _run_plot_step("type costs load-only", plot_type_costs, str(base_dir), C_grid=C_grid, include_grid_battery=False)

    # Heatmaps + autarky
    _run_plot_step("weekly energy-flow heatmap", plot_week_energyflow_heatmaps, str(base_dir), week_start_day=week_start_day, agg=agg)
    _run_plot_step("autarky by type", plot_autarky_by_type, str(base_dir))
