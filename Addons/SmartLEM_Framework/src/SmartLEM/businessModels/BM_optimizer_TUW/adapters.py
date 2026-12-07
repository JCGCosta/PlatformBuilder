from __future__ import annotations

# Bridge code between SmartLEM Core objects and the TUW optimizer.
#
# This module is intentionally limited to data/model adaptation:
# - TUW dataset/config files -> SmartLEM Core EnergyCommunity
# - SmartLEM Core EnergyCommunity -> TUW EnergyCommunityModel
# - TUW planned buy/sell schedules -> generic SmartLEM bid rows
# - TUW native simulation output -> SmartLEM-shaped result tables
#
# It does not clear the market. Prepared bids are submitted through the LEM
# agent layer, which delegates UP/AUP clearing to the shared market backend.

from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Optional

import numpy as np
import pandas as pd

from src.SmartLEM.core.Asset import Asset
from src.SmartLEM.assets.BatteryAsset import BatteryAsset
from src.SmartLEM.assets.PVAsset import PVAsset
from src.SmartLEM.core.EnergyCommunity import EnergyCommunity
from src.SmartLEM.core.Member import Member
from src.SmartLEM.core.Utils.Tariffs import normalize_tariff_vector

from .agents import HouseholdType
from .config import ExcelConfig, load_excel_config
from .model import EnergyCommunityModel


DEFAULT_TUW_DATA_DIR = Path(__file__).resolve().parent / "data"


@dataclass
class CoreAdapterConfig:
    # Options used when converting a Core EnergyCommunity into a TUW optimizer
    # model. These values control the TUW planning problem, not SmartLEM market
    # clearing.
    dt_hours: Optional[float] = None
    timezone: Optional[str] = None
    include_member_types: Optional[set[str]] = None
    exclude_member_types: Optional[set[str]] = None
    default_member_objective: str = "cost"
    optimization_mode: str = "decentral"
    foresight_mode: str = "historical"
    lookahead_days: int = 2
    solver_name: str = "gurobi"
    use_optimization: bool = True
    battery_allow_grid_charge: bool = True
    battery_allow_grid_export: bool = True
    battery_allow_lem_trade: bool = True
    community_objective: str = "cost"
    lem_price: Optional[float] = None


@dataclass
class TUWDatasetCoreConfig:
    # Options used only for importing the bundled TUW dataset into Core. This is
    # useful for demos/tests where TUW's original CSV/XLSX inputs should become
    # a normal SmartLEM Core EnergyCommunity.
    data_dir: Path | str = DEFAULT_TUW_DATA_DIR
    config_filename: str = "config.xlsx"
    latitude: float = 44.4268
    longitude: float = 26.1025
    tou: Optional[float] = None
    fit: Optional[float] = None
    timezone: Optional[str] = None
    start: Optional[pd.Timestamp | str] = None
    end: Optional[pd.Timestamp | str] = None
    max_steps: Optional[int] = None
    member_type: str = "residential"


def infer_dt_hours(timestamps: Iterable) -> float:
    ts = pd.Series(pd.to_datetime(list(timestamps))).dropna().sort_values()
    if len(ts) < 2:
        return 1.0
    seconds = ts.diff().dropna().dt.total_seconds()
    median = float(seconds.median())
    if median <= 0:
        return 1.0
    return median / 3600.0


def normalize_timestamps(timestamps: Iterable, timezone: Optional[str] = None) -> pd.Series:
    ts = pd.Series(pd.to_datetime(list(timestamps)))
    if timezone:
        if ts.dt.tz is None:
            ts = ts.dt.tz_localize(timezone)
        else:
            ts = ts.dt.tz_convert(timezone)
    return ts


def _read_tuw_timeseries(csv_path: Path, value_column_candidates: tuple[str, ...] = ("kWh", "value", "Value")) -> pd.DataFrame:
    csv_path = Path(csv_path)
    last_error = None
    for sep in (";", ",", "\t"):
        try:
            df = pd.read_csv(csv_path, sep=sep)
            if df.shape[1] < 2:
                raise ValueError("Expected at least timestamp and value columns")

            timestamp_col = None
            for candidate in ("Time", "time", "Timestamp", "timestamp", "Date", "date"):
                if candidate in df.columns:
                    timestamp_col = candidate
                    break
            if timestamp_col is None:
                timestamp_col = df.columns[0]

            value_col = None
            for candidate in value_column_candidates:
                if candidate in df.columns:
                    value_col = candidate
                    break
            if value_col is None:
                value_col = df.columns[1]

            out = pd.DataFrame(
                {
                    "Timestamp": pd.to_datetime(df[timestamp_col], dayfirst=True, errors="coerce"),
                    "value": pd.to_numeric(df[value_col], errors="coerce"),
                }
            ).dropna(subset=["Timestamp"])
            out["value"] = out["value"].ffill().fillna(0.0)
            if out.empty:
                raise ValueError(f"No parseable time-series rows in {csv_path}")
            return out
        except Exception as exc:
            last_error = exc
            continue
    raise ValueError(f"Failed to read TUW time series {csv_path}: {last_error}")


def _slice_tuw_frame(
    df: pd.DataFrame,
    *,
    start: Optional[pd.Timestamp | str],
    end: Optional[pd.Timestamp | str],
    max_steps: Optional[int],
    timezone: Optional[str],
) -> pd.DataFrame:
    out = df.copy()
    out["Timestamp"] = normalize_timestamps(out["Timestamp"], timezone=timezone)
    if start is not None:
        out = out[out["Timestamp"] >= pd.to_datetime(start)]
    if end is not None:
        out = out[out["Timestamp"] <= pd.to_datetime(end)]
    if max_steps is not None:
        out = out.head(int(max_steps))
    return out.reset_index(drop=True)


def _asset_from_profile(asset_name: str, asset_type: str, timestamps: pd.Series, power: np.ndarray) -> Asset:
    asset = Asset(asset_name=asset_name, asset_type=asset_type, controllable=False)
    asset.states = pd.DataFrame(
        {
            "Timestamp": timestamps,
            "consumption": np.where(power < 0, -power, 0.0),
            "generation": np.where(power > 0, power, 0.0),
            "power": power,
        }
    )
    return asset


def _default_core_prices_from_tuw_config(cfg: ExcelConfig, data_dir: Path) -> tuple[float, float]:
    price = cfg.price
    c_grid_ct = float(price.get("C_grid", price.get("C_grid_usage", 0.0)) or 0.0)
    da_file = str(price.get("da_price_profile_file", "")).strip()
    if da_file:
        da = _read_tuw_timeseries(data_dir / da_file, value_column_candidates=("ct/kWh", "price", "Price", "value"))
        fit = float(da["value"].mean()) / 100.0
    else:
        fit = 0.1
    tou = fit + c_grid_ct / 100.0
    return tou, fit


def build_core_ec_from_tuw_dataset(config: TUWDatasetCoreConfig | None = None) -> EnergyCommunity:
    # Build a regular Core EnergyCommunity from TUW's original config.xlsx and
    # profile CSV files. The resulting community can then follow the same app
    # path as uploaded/generated Core communities.
    config = config or TUWDatasetCoreConfig()
    data_dir = Path(config.data_dir)
    cfg = load_excel_config(data_dir / config.config_filename)

    default_tou, default_fit = _default_core_prices_from_tuw_config(cfg, data_dir)
    ec = EnergyCommunity(
        latitude=config.latitude,
        longitude=config.longitude,
        TOU=float(config.tou if config.tou is not None else default_tou),
        FIT=float(config.fit if config.fit is not None else default_fit),
    )
    ec.tuw_config = cfg
    ec.tuw_data_dir = data_dir

    for household in cfg.households:
        load_df = _read_tuw_timeseries(data_dir / household.load_profile_file, value_column_candidates=("kWh", "value", "Value"))
        load_df = _slice_tuw_frame(
            load_df,
            start=config.start,
            end=config.end,
            max_steps=config.max_steps,
            timezone=config.timezone,
        )
        if load_df.empty:
            raise ValueError(f"No load data selected for household {household.household_id}")

        timestamps = load_df["Timestamp"].reset_index(drop=True)
        load = load_df["value"].to_numpy(dtype=float)

        if household.pv_profile_file and float(household.pv_capacity_kwp) > 0:
            pv_df = _read_tuw_timeseries(data_dir / household.pv_profile_file, value_column_candidates=("kWh", "value", "Value"))
            pv_df = _slice_tuw_frame(
                pv_df,
                start=None,
                end=None,
                max_steps=None,
                timezone=config.timezone,
            )
            pv_values = pv_df["value"].to_numpy(dtype=float)
            if len(pv_values) < len(load):
                pv_values = np.pad(pv_values, (0, len(load) - len(pv_values)), constant_values=0.0)
            pv = pv_values[: len(load)] * float(household.pv_capacity_kwp)
        else:
            pv = np.zeros(len(load), dtype=float)

        member_id = household.household_name or household.household_id
        member = Member(
            member_id=member_id,
            member_type=config.member_type,
            assets=[],
        )
        member.set_member_attributes(
            {
                "source": "BM_optimizer_TUW",
                "source_household_id": household.household_id,
                "household_name": household.household_name,
                "household_type": household.household_type,
                "member_objective": household.member_objective,
                "pv_capacity_kwp": household.pv_capacity_kwp,
                "battery_capacity_kwh": household.battery_capacity_kwh,
                "battery_p_max_kw": household.battery_p_max_kw,
                "battery_eta": household.battery_eta,
                "battery_soc_init": household.battery_soc_init,
            }
        )

        load_asset = _asset_from_profile("tuw_load", "TUWLoad", timestamps, -load)
        member.add_asset(load_asset)
        if np.nanmax(pv) > 0:
            pv_asset = _asset_from_profile("tuw_pv", "TUWPV", timestamps, pv)
            member.add_asset(pv_asset)
        if float(household.battery_capacity_kwh) > 0:
            battery = BatteryAsset(
                asset_name="tuw_battery",
                capacity=float(household.battery_capacity_kwh),
                min_soc=0.0,
                max_soc=1.0,
                rated_power=float(household.battery_p_max_kw),
                efficiency=float(household.battery_eta),
            )
            battery.current_soc = float(household.battery_soc_init)
            member.add_asset(battery)

        member.all_assets_states = pd.concat(
            [
                asset.states.assign(asset_name=asset.asset_name, asset_type=asset.asset_type)
                for asset in member.assets
                if not asset.states.empty
            ],
            ignore_index=True,
        )
        member.states = pd.DataFrame(
            {
                "Timestamp": timestamps,
                "consumption": load,
                "generation": pv,
            }
        )
        member.states["net_balance"] = member.states["generation"] - member.states["consumption"]
        member.update_electricity_surplus_and_deficit()
        ec.add_member(member)

    ec.aggregate_members_states()
    ec.compute_aggregated_community_states()
    return ec


def _member_is_included(member: Member, config: CoreAdapterConfig) -> bool:
    member_type = str(member.member_type)
    if config.include_member_types is not None and member_type not in config.include_member_types:
        return False
    if config.exclude_member_types is not None and member_type in config.exclude_member_types:
        return False
    return True


def _member_asset_energy(member: Member, asset_cls: type | None = None, exclude_cls: type | None = None) -> pd.DataFrame:
    frames = []
    for asset in member.assets:
        if asset_cls is not None and not isinstance(asset, asset_cls):
            continue
        if exclude_cls is not None and isinstance(asset, exclude_cls):
            continue
        if getattr(asset, "states", pd.DataFrame()).empty:
            continue
        frames.append(asset.states.copy())

    if not frames:
        return pd.DataFrame(columns=["Timestamp", "consumption", "generation", "power"])

    df = pd.concat(frames, ignore_index=True)
    return (
        df.groupby("Timestamp", as_index=False)
        .agg({"consumption": "sum", "generation": "sum", "power": "sum"})
        .sort_values("Timestamp")
    )


def _battery_params(member: Member) -> tuple[float, float, float, float]:
    batteries = [asset for asset in member.assets if isinstance(asset, BatteryAsset)]
    if not batteries:
        return 0.0, 0.0, 1.0, 0.0

    capacity = sum(float(getattr(asset, "capacity", 0.0)) for asset in batteries)
    p_max = sum(float(getattr(asset, "rated_power", 0.0)) for asset in batteries)
    weighted_eta = [
        float(getattr(asset, "efficiency", 1.0)) * float(getattr(asset, "capacity", 0.0))
        for asset in batteries
    ]
    eta = sum(weighted_eta) / capacity if capacity > 0 else 1.0
    soc_init = sum(
        float(getattr(asset, "current_soc", getattr(asset, "min_soc", 0.0) * getattr(asset, "capacity", 0.0)))
        for asset in batteries
    )
    return capacity, p_max, eta, soc_init


def _household_type(member: Member, load: np.ndarray, pv: np.ndarray, battery_capacity: float) -> int:
    has_load = bool(np.nanmax(load) > 0) if len(load) else False
    has_pv = any(isinstance(asset, PVAsset) for asset in member.assets) or (bool(np.nanmax(pv) > 0) if len(pv) else False)
    has_battery = battery_capacity > 0

    if has_load and has_pv and has_battery:
        return HouseholdType.LOAD_PV_BATTERY
    if has_load and has_pv:
        return HouseholdType.LOAD_PV
    if has_load and has_battery:
        return HouseholdType.LOAD_BATTERY
    return HouseholdType.LOAD_ONLY


def core_member_profiles(member: Member) -> tuple[pd.Series, np.ndarray, np.ndarray]:
    # TUW optimization needs physical load and PV before battery dispatch. For
    # Core members with battery assets, use only non-battery asset states so the
    # TUW optimizer can decide battery behavior itself.
    if member.states.empty:
        raise ValueError(f"Member {member.member_id!r} has no states")

    member_states = member.states.copy().sort_values("Timestamp")
    timestamps = pd.to_datetime(member_states["Timestamp"])

    non_battery_assets = _member_asset_energy(member, exclude_cls=BatteryAsset)

    if non_battery_assets.empty:
        load = member_states["consumption"].to_numpy(dtype=float)
        generation = member_states["generation"].to_numpy(dtype=float)
    else:
        non_battery_by_ts = non_battery_assets.set_index("Timestamp")
        load_by_ts = non_battery_by_ts["consumption"]
        generation_by_ts = non_battery_by_ts["generation"]
        load = member_states["Timestamp"].map(load_by_ts).fillna(0.0).to_numpy(dtype=float)
        generation = member_states["Timestamp"].map(generation_by_ts).fillna(0.0).to_numpy(dtype=float)

    return timestamps, load, generation


def build_tuw_model_from_core_ec(
    ec: EnergyCommunity,
    config: CoreAdapterConfig | None = None,
) -> EnergyCommunityModel:
    # Convert an already-built Core EnergyCommunity into the TUW optimizer's
    # array-based EnergyCommunityModel. All selected members must share the same
    # timestamp index; this function validates that alignment instead of trying
    # to resample implicitly.
    config = config or CoreAdapterConfig()
    members = [member for member in ec.members if _member_is_included(member, config)]
    if not members:
        raise ValueError("No EnergyCommunity members selected for BM_optimizer_TUW")

    timestamps, first_load, first_pv = core_member_profiles(members[0])
    dt_hours = config.dt_hours or infer_dt_hours(timestamps)
    n_steps = len(first_load)

    load_profiles = [first_load]
    pv_profiles = [first_pv]
    agent_types = []
    battery_capacities = []
    battery_q_maxs = []
    battery_etas = []
    battery_soc_inits = []
    household_names = []
    member_objectives = []
    member_ids = []

    cap, p_max, eta, soc = _battery_params(members[0])
    agent_types.append(_household_type(members[0], first_load, first_pv, cap))
    battery_capacities.append(cap)
    battery_q_maxs.append(p_max)
    battery_etas.append(eta)
    battery_soc_inits.append(soc)
    household_names.append(str(members[0].member_id))
    member_objectives.append(getattr(members[0], "member_objective", config.default_member_objective))
    member_ids.append(members[0].member_id)

    for member in members[1:]:
        member_timestamps, load, pv = core_member_profiles(member)
        if len(load) != n_steps or not pd.Series(member_timestamps).reset_index(drop=True).equals(pd.Series(timestamps).reset_index(drop=True)):
            raise ValueError(
                f"Member {member.member_id!r} does not match the first member timestep index. "
                "Resampling/alignment should happen before building the TUW optimizer model."
            )
        cap, p_max, eta, soc = _battery_params(member)
        load_profiles.append(load)
        pv_profiles.append(pv)
        agent_types.append(_household_type(member, load, pv, cap))
        battery_capacities.append(cap)
        battery_q_maxs.append(p_max)
        battery_etas.append(eta)
        battery_soc_inits.append(soc)
        household_names.append(str(member.member_id))
        member_objectives.append(getattr(member, "member_objective", config.default_member_objective))
        member_ids.append(member.member_id)

    hourly_tariffs = getattr(ec, "hourly_tariffs", None)
    if hourly_tariffs is not None and not pd.DataFrame(hourly_tariffs).empty:
        # The Streamlit flow attaches an hourly tariff table to Core. Preserve
        # that time-varying tariff signal when building TUW price arrays.
        tariff_vector = normalize_tariff_vector(timestamps, hourly_tariffs)
        price_gridsupply = tariff_vector["ToU"].to_numpy(dtype=float)
        price_feedin = tariff_vector["FiT"].to_numpy(dtype=float)
        tou = float(tariff_vector["ToU"].mean())
        fit = float(tariff_vector["FiT"].mean())
    else:
        tou = float(ec.TOU)
        fit = float(ec.FIT)
        price_gridsupply = np.full(n_steps, tou, dtype=float)
        price_feedin = np.full(n_steps, fit, dtype=float)

    if config.lem_price is not None:
        # Optional override for TUW's internal LEM planning price. This is still
        # only a bid-preparation/planning price; the SmartLEM market can clear at
        # a different UP/AUP price later.
        price_lem_import = np.full(n_steps, float(config.lem_price), dtype=float)
        price_lem_export = np.full(n_steps, float(config.lem_price), dtype=float)
    else:
        price_lem_import = (price_gridsupply + price_feedin) / 2
        price_lem_export = (price_gridsupply + price_feedin) / 2
    price_da = price_feedin.copy()

    model = EnergyCommunityModel(
        load_profiles=load_profiles,
        pv_profiles=pv_profiles,
        agent_types=agent_types,
        price_da=price_da,
        price_gridsupply=price_gridsupply,
        price_feedin=price_feedin,
        price_lem_import=price_lem_import,
        price_lem_export=price_lem_export,
        dt_hours=dt_hours,
        battery_capacities=battery_capacities,
        battery_q_maxs=battery_q_maxs,
        battery_etas=battery_etas,
        battery_soc_inits=battery_soc_inits,
        use_optimization=config.use_optimization,
        foresight_mode=config.foresight_mode,
        lookahead_days=config.lookahead_days,
        optimization_mode=config.optimization_mode,
        solver_name=config.solver_name,
        household_names=household_names,
        battery_allow_grid_charge=config.battery_allow_grid_charge,
        battery_allow_grid_export=config.battery_allow_grid_export,
        battery_allow_lem_trade=config.battery_allow_lem_trade,
        C_grid=tou - fit,
        C_grid_reduced=0.0,
        member_objectives=member_objectives,
        community_objective=config.community_objective,
    )
    model.smartlem_member_ids = member_ids
    model.smartlem_timestamps = pd.Series(timestamps).reset_index(drop=True)
    model.smartlem_dt_hours = dt_hours
    # Keep Core identifiers/timestamps on the TUW model so planned bids and
    # result tables can be mapped back without depending on TUW agent indexes.
    return model


def planned_bids_from_tuw_model(model: EnergyCommunityModel, price_mode: str = "tou_fit") -> pd.DataFrame:
    # Translate TUW planned LEM quantities into the generic SmartLEM bid schema:
    # Timestamp, member_id, quantity, price, buying. The returned bids are not
    # cleared here; the LEM agent layer submits them and delegates UP/AUP
    # clearing to the shared backend later.
    rows = []
    timestamps = getattr(model, "smartlem_timestamps", pd.Series(range(model.T)))
    member_ids = getattr(model, "smartlem_member_ids", [a.unique_id for a in model.schedule.agents])

    for i, agent in enumerate(model.schedule.agents):
        member_id = member_ids[i]
        for step in range(model.T):
            timestamp = timestamps.iloc[step] if hasattr(timestamps, "iloc") else step
            buy_qty = max(0.0, agent.plan_lem_buy[step]) if step < len(agent.plan_lem_buy) else 0.0
            sell_qty = max(0.0, agent.plan_lem_sell[step]) if step < len(agent.plan_lem_sell) else 0.0
            if price_mode == "tou_fit":
                buy_price = float(model.price_gridsupply[step])
                sell_price = float(model.price_feedin[step])
            else:
                buy_price = float(model.price_lem_import[step])
                sell_price = float(model.price_lem_export[step])
            if buy_qty > 0:
                rows.append({"Timestamp": timestamp, "member_id": member_id, "quantity": buy_qty, "price": buy_price, "buying": True})
            if sell_qty > 0:
                rows.append({"Timestamp": timestamp, "member_id": member_id, "quantity": sell_qty, "price": sell_price, "buying": False})

    return pd.DataFrame(rows, columns=["Timestamp", "member_id", "quantity", "price", "buying"])


def prepare_tuw_plans(model: EnergyCommunityModel) -> EnergyCommunityModel:
    # Run only TUW's planning/optimization routines. This prepares day-ahead
    # battery and LEM schedules without stepping through the TUW settlement loop.
    if not model.use_optimization:
        return model

    for day_start in range(0, model.T, model.day_length):
        if model.optimization_mode == "central":
            model.run_central_planning(day_start)
        else:
            for agent in model.schedule.agents:
                if getattr(agent, "use_optimization", False):
                    agent.optimize_schedule_for_day(day_start)
    return model


def tuw_results_to_smartlem_tables(model: EnergyCommunityModel) -> tuple[pd.DataFrame, pd.DataFrame]:
    # Convert TUW DataCollector output into Core-like member/community tables.
    # This is for reporting/inspection of a TUW native run, not for clearing
    # SmartLEM market bids.
    agent_df = model.datacollector.get_agent_vars_dataframe().reset_index()
    model_df = model.datacollector.get_model_vars_dataframe().reset_index()
    if agent_df.empty:
        return pd.DataFrame(), pd.DataFrame()

    timestamps = getattr(model, "smartlem_timestamps", pd.Series(range(model.T)))
    member_ids = getattr(model, "smartlem_member_ids", sorted(agent_df["AgentID"].unique()))
    member_id_map = {idx: member_id for idx, member_id in enumerate(member_ids)}
    agent_step_offset = 1 if int(agent_df["Step"].min()) == 1 else 0

    agent_df["Timestamp"] = agent_df["Step"].map(
        lambda step: timestamps.iloc[int(step) - agent_step_offset]
        if 0 <= int(step) - agent_step_offset < len(timestamps)
        else pd.NA
    )
    agent_df["member_id"] = agent_df["AgentID"].map(member_id_map)
    agent_df["consumption"] = agent_df["Load"]
    agent_df["generation"] = agent_df["PV_Generation"]
    agent_df["net_balance"] = agent_df["generation"] - agent_df["consumption"]
    agent_df["traded_deficit"] = agent_df["LEM_Import"]
    agent_df["traded_surplus"] = agent_df["LEM_Export"]
    agent_df["traded_quantity"] = agent_df[["LEM_Import", "LEM_Export"]].min(axis=1)
    agent_df["traded_price"] = np.where(agent_df["LEM_Import"] > 0, agent_df["Price_LEM_Import"], agent_df["Price_LEM_Export"])

    member_table = agent_df[
        [
            "Timestamp",
            "member_id",
            "consumption",
            "generation",
            "net_balance",
            "LEM_Import",
            "LEM_Export",
            "Grid_Supply",
            "Grid_Feedin",
            "Battery_SOC",
            "Battery_Charging",
            "Battery_Discharging",
            "traded_deficit",
            "traded_surplus",
            "traded_quantity",
            "traded_price",
        ]
    ].copy()

    model_df["Timestamp"] = model_df["index"].map(lambda step: timestamps.iloc[int(step)] if int(step) < len(timestamps) else pd.NA)
    ec_table = model_df.rename(
        columns={
            "Total_LEM_Import": "traded_deficit",
            "Total_LEM_Export": "traded_surplus",
            "Total_Grid_Supply": "grid_supply",
            "Total_Grid_Feedin": "grid_feedin",
            "Total_Self_Consumption": "self_consumption",
        }
    )
    return member_table, ec_table
