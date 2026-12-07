from __future__ import annotations
import json
from datetime import datetime
from pathlib import Path
import traceback
from .config import load_excel_config
from .dataloader import load_household_profiles, load_da_prices
from .model import EnergyCommunityModel, build_price_profiles
from .run_plots import run_all_plots
from .dataloader import infer_dt_hours_from_csv


def _as_bool_or_default(x, default: bool) -> bool:
    if x is None:
        return default
    return bool(x)


def main():
    root = Path(__file__).resolve().parent
    data_dir = root / "data"
    xlsx_path = data_dir / "config.xlsx"

    cfg = load_excel_config(xlsx_path)

    # --- price parameters ---
    price_params = cfg.price

    C_grid = float(price_params.get("C_grid_usage", price_params.get("C_grid", 0.0)))
    C_grid_reduced = float(price_params.get("C_grid_reduced", 0.0))
    lookahead_days = int(price_params.get("lookahead_days", 2))
    solver_name = str(price_params.get("solver_name", "gurobi"))
    use_optimization = bool(price_params.get("use_optimization", True))
    start_date = str(price_params.get("start_date", "01-01"))

    da_price_profile_file = str(price_params.get("da_price_profile_file", "")).strip()
    if not da_price_profile_file:
        raise ValueError("price_parameters.da_price_profile_file is empty in config.xlsx")
    
    dt = infer_dt_hours_from_csv(data_dir / da_price_profile_file)
    print(f"Detected timestep: {dt} hours ({int(dt*60)} min)")
    if dt <= 0:
        raise ValueError("Could not infer timestep from DA price file")

    if abs((24 / dt) - round(24 / dt)) > 1e-6:
        raise ValueError(f"Timestep {dt}h does not divide 24h cleanly")
    
    da_prices = load_da_prices(data_dir, da_price_profile_file)
    price_gridsupply, price_feedin, price_lem_import, price_lem_export = build_price_profiles(
        da_prices, C_grid=C_grid, C_grid_reduced=C_grid_reduced
    )

    foresight_mode_default = str(price_params.get("foresight_mode", "historical")).strip().lower()
    if foresight_mode_default not in ("historical", "perfect"):
        raise ValueError(f"Invalid price_parameters.foresight_mode: {foresight_mode_default!r}")

    # --- households ---
    household_names = [h.household_name for h in cfg.households]
    agent_types = [h.household_type for h in cfg.households]

    load_files = [h.load_profile_file for h in cfg.households]
    pv_files = [h.pv_profile_file for h in cfg.households]
    pv_kwp   = [h.pv_capacity_kwp for h in cfg.households]
    print("data_dir =", data_dir)
    print("load_files =", load_files)
    print("pv_files =", pv_files)
    print("resolved load paths =", [str(data_dir / lf) for lf in load_files])
    print("resolved pv paths =", [None if pf is None else str(data_dir / pf) for pf in pv_files])
    load_profiles, pv_profiles = load_household_profiles(data_dir, load_files, pv_files, pv_kwp)

    battery_caps = [h.battery_capacity_kwh for h in cfg.households]
    battery_pmax = [h.battery_p_max_kw for h in cfg.households]
    battery_etas = [h.battery_eta for h in cfg.households]
    battery_soc0 = [h.battery_soc_init for h in cfg.households]
    member_objectives = [h.member_objective for h in cfg.households]

    # per-household optional overrides (can be None)
    hh_allow_grid_charge = [h.allow_battery_grid_charge for h in cfg.households]
    hh_allow_batt_grid_export = [h.allow_battery_grid_export for h in cfg.households]
    hh_allow_batt_lem_trade  = [h.allow_battery_lem_trade for h in cfg.households]

    # --- results root ---
    results_root = root / "results"
    results_root.mkdir(exist_ok=True)

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

    for sc in cfg.scenarios:
        # Scenario flags (global defaults)
        sc_allow_grid_charge = sc.battery_allow_grid_charge
        sc_allow_batt_grid_export = sc.battery_allow_grid_export
        sc_allow_batt_lem_trade = sc.battery_allow_lem_trade
        community_objective = (sc.community_objective or "cost").strip().lower()
        # Combine: household override wins if not None, else scenario, else True
        allow_grid_charge_flags = [
            _as_bool_or_default(hh_allow_grid_charge[i], _as_bool_or_default(sc_allow_grid_charge, True))
            for i in range(len(cfg.households))
        ]
        allow_grid_export_flags = [
            _as_bool_or_default(
                hh_allow_batt_grid_export[i],
                _as_bool_or_default(sc_allow_batt_grid_export, True)
            )
            for i in range(len(cfg.households))
        ]

        allow_lem_trade_flags = [
            _as_bool_or_default(
                hh_allow_batt_lem_trade[i],
                _as_bool_or_default(sc_allow_batt_lem_trade, True)
            )
            for i in range(len(cfg.households))
        ]

        # --- scenario-specific foresight + lookahead (scenario overrides global defaults)
        scenario_foresight_mode = (sc.foresight_mode or foresight_mode_default).strip().lower()
        if scenario_foresight_mode not in ("historical", "perfect"):
            raise ValueError(f"Invalid foresight_mode for scenario {sc.scenario_id}: {scenario_foresight_mode!r}")

        scenario_lookahead_days = sc.lookahead_days if sc.lookahead_days is not None else lookahead_days

        scenario_dir = results_root / sc.scenario_name / timestamp
        out_dir = scenario_dir / "output"
        out_dir.mkdir(parents=True, exist_ok=True)

        # --- determine effective horizon description ---
        if scenario_foresight_mode == "perfect":
            horizon_info = {
                        "foresight_mode": "perfect",
                        "lookahead_days_configured": scenario_lookahead_days,
                        "effective_optimization_horizon_days": 1,
                        "reoptimization_frequency": "daily",
            }
        else:
            horizon_info = {
                "foresight_mode": "historical",
                "lookahead_days_configured": scenario_lookahead_days,
                "effective_optimization_horizon_days": scenario_lookahead_days,
            }

        # --- write resolved scenario config ---
        (scenario_dir / "scenario_resolved.json").write_text(
            json.dumps(
                {
                    "scenario_id": sc.scenario_id,
                    "scenario_name": sc.scenario_name,
                    **horizon_info,
                    "battery_allow_grid_charge": sc_allow_grid_charge,
                    "battery_allow_grid_export": sc_allow_batt_grid_export,
                    "battery_allow_lem_trade": sc_allow_batt_lem_trade,
                    "foresight_mode": scenario_foresight_mode,
                    "lookahead_days": scenario_lookahead_days,
                    "optimization_mode": (sc.optimization_mode or "decentral"),
                    "community_objective": community_objective,
                    "resolved_per_household": [
                        {
                            "household_name": household_names[i],
                            "member_objective": member_objectives[i], 
                            "allow_battery_grid_charge": allow_grid_charge_flags[i],
                            "allow_battery_grid_export": allow_grid_export_flags[i],
                            "allow_battery_lem_trade": allow_lem_trade_flags[i],
                        }
                        for i in range(len(cfg.households))
                    ],
                    "price_parameters": price_params,
                },
                indent=2,
            ),
            encoding="utf-8",
        )

        print(f"\n=== Running scenario: {sc.scenario_name} ===")

        model = EnergyCommunityModel(
            load_profiles=load_profiles,
            pv_profiles=pv_profiles,
            agent_types=agent_types,
            price_da=da_prices,
            price_gridsupply=price_gridsupply,
            price_feedin=price_feedin,
            price_lem_import=price_lem_import,
            price_lem_export=price_lem_export,
            dt_hours=dt,
            battery_capacities=battery_caps,
            battery_q_maxs=battery_pmax,
            battery_etas=battery_etas,
            battery_soc_inits=battery_soc0,
            use_optimization=use_optimization,
            foresight_mode=scenario_foresight_mode,
            lookahead_days=scenario_lookahead_days,
            optimization_mode=(sc.optimization_mode or "decentral"),
            solver_name=solver_name,
            household_names=household_names,
            battery_allow_grid_charge=allow_grid_charge_flags,
            battery_allow_grid_export=allow_grid_export_flags,
            battery_allow_lem_trade=allow_lem_trade_flags,
            community_objective=community_objective,
            member_objectives=member_objectives,
            C_grid=C_grid,
            C_grid_reduced=C_grid_reduced,
        )

        print("\n--- DEBUG: Battery configuration per household ---")
        from .agents import HouseholdAgent

        for a in model.schedule.agents:
            if isinstance(a, HouseholdAgent):
                print(
                    a.household_name,
                    a.agent_type,
                    "has_battery =", a.has_battery,
                    "cap =", a.battery_capacity_kwh,
                    "q_max =", a.battery_q_max_kwh,
                    "soc0 =", a.battery_soc,
                )
        print("--- END DEBUG ---\n")

        for _ in range(model.T):
            model.step()

        # ===== PLAN-DEVIATION EVALUATION (Schritt 7) =====
        agent_df = model.datacollector.get_agent_vars_dataframe().reset_index()
        model_df = model.datacollector.get_model_vars_dataframe().reset_index()

        mae_lem_buy = agent_df["Dev_LEM_Buy_Abs"].mean()
        mae_lem_sell = agent_df["Dev_LEM_Sell_Abs"].mean()
        mae_batt_ch = agent_df["Dev_Batt_Charge_Abs"].mean()
        mae_batt_dis = agent_df["Dev_Batt_Discharge_Abs"].mean()
        mae_self = agent_df["Dev_Self_Abs"].mean()
        total_dev_lem = model_df["Total_Abs_Dev_LEM_Buy"].sum()
        avg_dev_lem = model_df["Total_Abs_Dev_LEM_Buy"].mean()
        max_dev_lem = model_df["Total_Abs_Dev_LEM_Buy"].max()

        print("\n--- Plan deviation summary ---")
        print(f"MAE LEM Buy: {mae_lem_buy:.4f}")
        print(f"MAE LEM Sell: {mae_lem_sell:.4f}")
        print(f"MAE Battery Charge: {mae_batt_ch:.4f}")
        print(f"MAE Battery Discharge: {mae_batt_dis:.4f}")
        print(f"MAE Self Consumption: {mae_self:.4f}")
        print("Total absolute LEM deviation:", total_dev_lem)
        print("Average absolute LEM deviation per timestep:", avg_dev_lem)
        print("Max absolute LEM deviation in any timestep:", max_dev_lem)
        print("--- End summary ---\n")

        summary = {
            "MAE_LEM_Buy": float(mae_lem_buy),
            "MAE_LEM_Sell": float(mae_lem_sell),
            "MAE_Batt_Charge": float(mae_batt_ch),
            "MAE_Batt_Discharge": float(mae_batt_dis),
            "MAE_Self": float(mae_self),
            "Total_Abs_Dev_LEM_Buy": float(total_dev_lem),
            "Avg_Abs_Dev_LEM_Buy": float(avg_dev_lem),
            "Max_Abs_Dev_LEM_Buy": float(max_dev_lem),
        }

        with open(out_dir / "plan_deviation_summary.json", "w", encoding="utf-8") as f:
            json.dump(summary, f, indent=2)

        model.export_real_agents_csv(str(out_dir), filename="real_agents.csv", start_date=start_date)
        # Run all plots/analyses for this scenario and save into the same output folder
        try:
            run_all_plots(
                base_dir=scenario_dir,
                day=20,
                week_start_day=20,
                csv_filename="real_agents.csv",
                C_grid=C_grid,
            )
        except Exception as e:
            import traceback
            traceback.print_exc()   
            print(f"WARNING: Plot/analysis generation failed for scenario {sc.scenario_name}: {e}")

        print(f"Saved outputs to: {out_dir}")

if __name__ == "__main__":    
    main()
