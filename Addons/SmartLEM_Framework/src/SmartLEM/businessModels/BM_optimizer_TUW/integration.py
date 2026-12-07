from __future__ import annotations

# Standalone TUW optimizer entrypoint.
#
# This module builds and runs BM_optimizer_TUW directly from TUW's native
# config.xlsx and profile CSV files. It does not adapt an existing SmartLEM Core
# EnergyCommunity; instead, it constructs the EnergyCommunityModel directly from TUW-native inputs. This is used for standalone TUW runs, not for the app's Core-based community flow

from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from .config import ExcelConfig, ScenarioConfig, load_excel_config
from .dataloader import infer_dt_hours_from_csv, load_da_prices, load_household_profiles
from .model import EnergyCommunityModel, build_price_profiles


PACKAGE_DIR = Path(__file__).resolve().parent
DEFAULT_DATA_DIR = PACKAGE_DIR / "data"


@dataclass
class BMOptimizerInputs:
    # Normalized input bundle loaded from TUW-native files. build_model() uses
    # this to construct EnergyCommunityModel without touching SmartLEM Core.
    config: ExcelConfig
    data_dir: Path
    dt_hours: float
    da_prices: object
    load_profiles: list
    pv_profiles: list
    price_gridsupply: object
    price_feedin: object
    price_lem_import: object
    price_lem_export: object


def load_inputs(data_dir: Optional[Path | str] = None, config_filename: str = "config.xlsx") -> BMOptimizerInputs:
    # Load TUW-native Excel/CSV inputs and convert them into the arrays expected
    # by EnergyCommunityModel. This is the data-loading path for standalone TUW
    # runs, not for the app's Core-based community flow.
    data_dir = Path(data_dir) if data_dir is not None else DEFAULT_DATA_DIR
    config = load_excel_config(data_dir / config_filename)
    price = config.price

    da_price_file = str(price.get("da_price_profile_file", "")).strip()
    if not da_price_file:
        raise ValueError("price_parameters.da_price_profile_file is empty in config.xlsx")

    dt_hours = infer_dt_hours_from_csv(data_dir / da_price_file)
    da_prices = load_da_prices(data_dir, da_price_file)
    c_grid = float(price.get("C_grid_usage", price.get("C_grid", 0.0)))
    c_grid_reduced = float(price.get("C_grid_reduced", 0.0))
    price_gridsupply, price_feedin, price_lem_import, price_lem_export = build_price_profiles(
        da_prices,
        C_grid=c_grid,
        C_grid_reduced=c_grid_reduced,
    )

    load_profiles, pv_profiles = load_household_profiles(
        data_dir,
        [h.load_profile_file for h in config.households],
        [h.pv_profile_file for h in config.households],
        [h.pv_capacity_kwp for h in config.households],
    )

    return BMOptimizerInputs(
        config=config,
        data_dir=data_dir,
        dt_hours=dt_hours,
        da_prices=da_prices,
        load_profiles=load_profiles,
        pv_profiles=pv_profiles,
        price_gridsupply=price_gridsupply,
        price_feedin=price_feedin,
        price_lem_import=price_lem_import,
        price_lem_export=price_lem_export,
    )


def select_scenario(config: ExcelConfig, scenario_id: str | None = None, scenario_name: str | None = None) -> ScenarioConfig:
    # TUW config files may define multiple scenarios. If none is requested, keep
    # the original behavior and use the first configured scenario.
    if scenario_id is None and scenario_name is None:
        return config.scenarios[0]

    for scenario in config.scenarios:
        if scenario_id is not None and scenario.scenario_id == scenario_id:
            return scenario
        if scenario_name is not None and scenario.scenario_name == scenario_name:
            return scenario

    raise ValueError(f"Scenario not found: scenario_id={scenario_id!r}, scenario_name={scenario_name!r}")


def build_model(
    data_dir: Optional[Path | str] = None,
    *,
    scenario_id: str | None = None,
    scenario_name: str | None = None,
    config_filename: str = "config.xlsx",
) -> EnergyCommunityModel:
    # Build a TUW EnergyCommunityModel directly from TUW files. This bypasses
    # SmartLEM Core entirely, so member IDs, profiles, prices, objectives, and
    # battery permissions all come from config.xlsx and the referenced CSVs.
    inputs = load_inputs(data_dir=data_dir, config_filename=config_filename)
    config = inputs.config
    price = config.price
    scenario = select_scenario(config, scenario_id=scenario_id, scenario_name=scenario_name)

    c_grid = float(price.get("C_grid_usage", price.get("C_grid", 0.0)))
    c_grid_reduced = float(price.get("C_grid_reduced", 0.0))
    foresight_mode = (scenario.foresight_mode or str(price.get("foresight_mode", "historical"))).strip().lower()
    lookahead_days = scenario.lookahead_days if scenario.lookahead_days is not None else int(price.get("lookahead_days", 2))

    return EnergyCommunityModel(
        load_profiles=inputs.load_profiles,
        pv_profiles=inputs.pv_profiles,
        agent_types=[h.household_type for h in config.households],
        price_da=inputs.da_prices,
        price_gridsupply=inputs.price_gridsupply,
        price_feedin=inputs.price_feedin,
        price_lem_import=inputs.price_lem_import,
        price_lem_export=inputs.price_lem_export,
        dt_hours=inputs.dt_hours,
        battery_capacities=[h.battery_capacity_kwh for h in config.households],
        battery_q_maxs=[h.battery_p_max_kw for h in config.households],
        battery_etas=[h.battery_eta for h in config.households],
        battery_soc_inits=[h.battery_soc_init for h in config.households],
        use_optimization=bool(price.get("use_optimization", True)),
        foresight_mode=foresight_mode,
        lookahead_days=lookahead_days,
        optimization_mode=(scenario.optimization_mode or "decentral"),
        solver_name=str(price.get("solver_name", "gurobi")),
        household_names=[h.household_name for h in config.households],
        battery_allow_grid_charge=[
            h.allow_battery_grid_charge
            if h.allow_battery_grid_charge is not None
            else (scenario.battery_allow_grid_charge if scenario.battery_allow_grid_charge is not None else True)
            for h in config.households
        ],
        battery_allow_grid_export=[
            h.allow_battery_grid_export
            if h.allow_battery_grid_export is not None
            else (scenario.battery_allow_grid_export if scenario.battery_allow_grid_export is not None else True)
            for h in config.households
        ],
        battery_allow_lem_trade=[
            h.allow_battery_lem_trade
            if h.allow_battery_lem_trade is not None
            else (scenario.battery_allow_lem_trade if scenario.battery_allow_lem_trade is not None else True)
            for h in config.households
        ],
        community_objective=(scenario.community_objective or "cost"),
        member_objectives=[h.member_objective for h in config.households],
        C_grid=c_grid,
        C_grid_reduced=c_grid_reduced,
    )


def run_model(model: EnergyCommunityModel) -> EnergyCommunityModel:
    # Execute the TUW native simulation loop. In contrast, adapters.prepare_tuw_plans()
    # only prepares optimization schedules for bid generation.
    for _ in range(model.T):
        model.step()
    return model
