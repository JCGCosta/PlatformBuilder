import datetime
import json
import random
import re
import warnings
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from src.SmartLEM.businessModels import (
    CoreAdapterConfig,
    build_tuw_model_from_core_ec,
    planned_bids_from_tuw_model,
    prepare_tuw_plans,
    run_BM_optimizer_TUW_model,
    run_lem_market,
)
from src.SmartLEM.businessModels.BM_optimizer_TUW.autarky_analysis import compute_autarky_analysis
from src.SmartLEM.businessModels.BM_optimizer_TUW.veryimportantplots import (
    plot_PV_pie,
    plot_autarky_per_agent,
    plot_load_pie,
    plot_paper_costs,
)
from src.SmartLEM.core.EnergyCommunity import EnergyCommunity
from src.SmartLEM.core.Utils import Metrics as metrics
from src.SmartLEM.core.Utils.DatasetUpload import (
    UploadedDatasetConfig,
    build_core_ec_from_uploaded_dataset,
)
from src.SmartLEM.core.Utils.SyntheticData import generate_synthetic_member
from src.SmartLEM.core.Utils.Tariffs import (
    attach_tariff_vector,
    clean_hourly_tariffs,
    tariff_averages,
    tariff_bounds,
    tariff_vector_from_hourly,
)
from src.SmartLEM.core.Visualization import plots as Plt


warnings.filterwarnings("ignore")

st.set_page_config(layout="wide", page_title="SMART-LEM Step App")
st.title("SMART-LEM Energy Community Simulator")


TUW_PLOT_CAPTIONS = {
    "PV_pie.png": "PV use mix",
    "load_pie.png": "Load supply mix",
    "paper_economic_plot.png": "Paper-style economic comparison",
    "autarky_rate_per_agent.png": "Autarky rate per household",
    "demand_per_agent.png": "Demand per household",
    "pv_use_per_agent.png": "PV use per household",
    "energy_balance_per_agent.png": "Net energy per household",
    "annual_savings_per_agent.png": "Annual savings per household",
    "annual_total_costs.png": "Annual total cost balance",
    "agents_economic_comparison_detailed.png": "Household economic comparison",
    "agents_economic_comparison_simple.png": "Household economic comparison, load-only battery accounting",
    "paper_economic_plot_detailed.png": "Paper-style economic comparison",
    "paper_economic_plot_simple.png": "Paper-style economic comparison, load-only battery accounting",
    "annual_costs_per_type_total.png": "Annual costs per household type",
    "annual_costs_per_type_loadonly.png": "Annual costs per household type, load-only battery accounting",
    "annual_savings_by_type.png": "Annual savings per household type",
    "autarky_rate_by_type.png": "Autarky rate by household type",
}


def safe_member_filename_part(value) -> str:
    text = str(value).strip()
    text = re.sub(r"[^A-Za-z0-9_.-]+", "_", text)
    return text.strip("_") or "member"


def get_context():
    return st.session_state.get("smartlem_context", {})


def set_context(**updates):
    context = get_context()
    context.update(updates)
    st.session_state["smartlem_context"] = context


def require_context(*keys) -> bool:
    context = get_context()
    missing = [key for key in keys if key not in context or context[key] is None]
    if missing:
        st.info("Complete the previous step first.")
        return False
    return True


def default_tariff_table(tou: float = 0.3, fit: float = 0.1) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "hour": list(range(24)),
            "ToU": [float(tou)] * 24,
            "FiT": [float(fit)] * 24,
        }
    )


def clean_tariff_table(table: pd.DataFrame) -> pd.DataFrame:
    return clean_hourly_tariffs(table)


def add_tariffs_by_hour(df: pd.DataFrame, tariff_table: pd.DataFrame) -> pd.DataFrame:
    return attach_tariff_vector(df, tariff_table)


def member_asset_summary(ec: EnergyCommunity) -> pd.DataFrame:
    rows = []
    member_json_dir = Path(getattr(ec, "member_attributes_dir", Path("data") / "members"))

    for member in ec.members:
        pv_assets = [
            asset for asset in member.assets
            if asset.__class__.__name__ == "PVAsset" or getattr(asset, "asset_type", "") in {"PVAsset", "UploadedPV", "TUWPV"}
        ]
        battery_assets = [
            asset for asset in member.assets
            if asset.__class__.__name__ == "BatteryAsset" or getattr(asset, "asset_type", "") == "BatteryAsset"
        ]
        member_attrs = getattr(member, "member_static_attributes", {}) or {}
        json_path = member_json_dir / f"member_{safe_member_filename_part(member.member_id)}.json"
        json_attrs = {}
        if json_path.exists():
            try:
                with json_path.open("r", encoding="utf-8") as file:
                    json_attrs = json.load(file)
            except Exception:
                json_attrs = {}

        pv_attr = getattr(
            member,
            "solar_panel_capacity",
            getattr(member, "pv_capacity_kwp", member_attrs.get("solar_panel_capacity", member_attrs.get("pv_capacity_kwp", 0.0))),
        )
        battery_capacity_attr = getattr(member, "battery_capacity", member_attrs.get("battery_capacity", 0.0))
        battery_capacity_attr = getattr(member, "battery_capacity_kwh", battery_capacity_attr)
        battery_power_attr = getattr(member, "battery_power", member_attrs.get("battery_power", 0.0))
        battery_power_attr = getattr(member, "battery_p_max_kw", battery_power_attr)

        rows.append(
            {
                "member_id": member.member_id,
                "member_type": member.member_type,
                "household_type": getattr(member, "household_type", None),
                "pv_capacity_kwp": float(pv_attr or 0.0),
                "pv_asset_rated_power_kwp": sum(float(getattr(asset, "rated_power", 0.0)) for asset in pv_assets),
                "battery_capacity_kwh": float(battery_capacity_attr or 0.0),
                "battery_asset_capacity_kwh": sum(float(getattr(asset, "capacity", 0.0)) for asset in battery_assets),
                "battery_power_kw": float(battery_power_attr or 0.0),
                "battery_asset_power_kw": sum(float(getattr(asset, "rated_power", 0.0)) for asset in battery_assets),
                "battery_eta": (
                    sum(float(getattr(asset, "efficiency", 1.0)) for asset in battery_assets) / len(battery_assets)
                    if battery_assets else 0.0
                ),
                "json_path": str(json_path) if json_attrs else None,
                "json_pv_capacity_kwp": json_attrs.get("solar_panel_capacity", json_attrs.get("pv_capacity_kwp")),
                "json_battery_capacity_kwh": json_attrs.get("battery_capacity", json_attrs.get("battery_capacity_kwh")),
                "json_battery_power_kw": json_attrs.get("battery_power", json_attrs.get("battery_p_max_kw")),
                "assets": ", ".join(getattr(asset, "asset_name", "") for asset in member.assets),
            }
        )
    return pd.DataFrame(rows)


def normalize_lem_results(all_states: pd.DataFrame, all_lem: pd.DataFrame) -> pd.DataFrame:
    keys = all_states[["Timestamp", "member_id"]].drop_duplicates()
    required_defaults = {
        "step": 0,
        "bid_quantity": 0.0,
        "bid_price": 0.0,
        "traded_deficit": 0.0,
        "traded_surplus": 0.0,
        "traded_quantity": 0.0,
        "traded_price": 0.0,
    }

    if all_lem is None or all_lem.empty:
        all_lem = keys.copy()

    for col, default in required_defaults.items():
        if col not in all_lem.columns:
            all_lem[col] = default

    all_lem = (
        all_lem[
            [
                "Timestamp",
                "member_id",
                "step",
                "bid_quantity",
                "bid_price",
                "traded_deficit",
                "traded_surplus",
                "traded_quantity",
                "traded_price",
            ]
        ]
        .groupby(["Timestamp", "member_id"], as_index=False)
        .agg(
            {
                "step": "max",
                "bid_quantity": "sum",
                "bid_price": metrics.mean_gt_zero,
                "traded_deficit": "sum",
                "traded_surplus": "sum",
                "traded_quantity": "sum",
                "traded_price": metrics.mean_gt_zero,
            }
        )
    )
    all_lem = keys.merge(all_lem, on=["Timestamp", "member_id"], how="left")
    for col, default in required_defaults.items():
        all_lem[col] = all_lem[col].fillna(default)
    return all_lem


def core_bids_from_final_surplus_deficit(all_states: pd.DataFrame, tariff_table: pd.DataFrame) -> pd.DataFrame:
    rows = []
    sorted_states = add_tariffs_by_hour(all_states, tariff_table).sort_values(["Timestamp", "member_id"])
    for _, row in sorted_states.iterrows():
        deficit = float(row.get("deficit", 0.0) or 0.0)
        surplus = float(row.get("surplus", 0.0) or 0.0)
        if deficit > 0:
            rows.append(
                {
                    "Timestamp": row["Timestamp"],
                    "member_id": row["member_id"],
                    "quantity": deficit,
                    "price": float(row["ToU"]),
                    "buying": True,
                }
            )
        if surplus > 0:
            rows.append(
                {
                    "Timestamp": row["Timestamp"],
                    "member_id": row["member_id"],
                    "quantity": surplus,
                    "price": float(row["FiT"]),
                    "buying": False,
                }
            )
    return pd.DataFrame(rows, columns=["Timestamp", "member_id", "quantity", "price", "buying"])


def core_bids_from_states(all_states: pd.DataFrame, tariff_table: pd.DataFrame) -> pd.DataFrame:
    return core_bids_from_final_surplus_deficit(all_states, tariff_table)


def optimization_results_from_core(ec: EnergyCommunity) -> pd.DataFrame:
    state_rows = []
    initial_state_rows = []
    battery_rows = []

    for member in ec.members:
        if hasattr(member, "pre_battery_states") and not member.pre_battery_states.empty:
            initial_states = member.pre_battery_states[
                ["Timestamp", "consumption", "generation", "net_balance", "deficit", "surplus"]
            ].copy()
            initial_states = initial_states.rename(
                columns={
                    "consumption": "initial_consumption",
                    "generation": "initial_generation",
                    "net_balance": "initial_net_balance",
                    "deficit": "initial_deficit",
                    "surplus": "initial_surplus",
                }
            )
            initial_states["member_id"] = member.member_id
            initial_state_rows.append(initial_states)

        if hasattr(member, "pre_battery_states") and not member.pre_battery_states.empty:
            member_states = member.pre_battery_states[
                ["Timestamp", "consumption", "generation", "net_balance", "deficit", "surplus"]
            ].copy()
        elif not member.states.empty:
            member_states = member.states[
                ["Timestamp", "consumption", "generation", "net_balance", "deficit", "surplus"]
            ].copy()
        else:
            member_states = pd.DataFrame()

        if not member_states.empty:
            member_states = member_states.rename(
                columns={
                    "consumption": "final_consumption",
                    "generation": "final_generation",
                    "net_balance": "final_net_balance",
                    "deficit": "final_deficit",
                    "surplus": "final_surplus",
                }
            )
            member_states["member_id"] = member.member_id
            state_rows.append(member_states)

        for asset in member.assets:
            if asset.__class__.__name__ != "BatteryAsset" and getattr(asset, "asset_type", "") != "BatteryAsset":
                continue
            operating_mode_states = getattr(asset, "operating_mode_states", pd.DataFrame())
            if operating_mode_states.empty:
                continue
            battery_state = operating_mode_states[["Timestamp"]].copy()
            battery_state["member_id"] = member.member_id
            raw_charge = (
                operating_mode_states["charge"]
                if "charge" in operating_mode_states.columns
                else pd.Series(0.0, index=operating_mode_states.index)
            )
            raw_discharge = (
                operating_mode_states["discharge"]
                if "discharge" in operating_mode_states.columns
                else pd.Series(0.0, index=operating_mode_states.index)
            )
            battery_state["battery_charge"] = pd.to_numeric(raw_charge, errors="coerce").abs()
            battery_state["battery_discharge"] = pd.to_numeric(raw_discharge, errors="coerce")
            raw_soc = (
                operating_mode_states["SOC"]
                if "SOC" in operating_mode_states.columns
                else pd.Series(index=operating_mode_states.index, dtype="float64")
            )
            battery_state["battery_soc"] = pd.to_numeric(raw_soc, errors="coerce")
            battery_rows.append(battery_state)

    if not state_rows:
        return pd.DataFrame()

    results = pd.concat(state_rows, ignore_index=True)
    if initial_state_rows:
        initial_results = pd.concat(initial_state_rows, ignore_index=True)
        results = initial_results.merge(results, on=["Timestamp", "member_id"], how="outer")

    if battery_rows:
        battery_results = (
            pd.concat(battery_rows, ignore_index=True)
            .groupby(["Timestamp", "member_id"], as_index=False)
            .agg(
                {
                    "battery_charge": "sum",
                    "battery_discharge": "sum",
                    "battery_soc": "sum",
                }
            )
        )
        results = results.merge(battery_results, on=["Timestamp", "member_id"], how="left")

    for col in ["battery_charge", "battery_discharge"]:
        if col not in results.columns:
            results[col] = 0.0
        results[col] = pd.to_numeric(results[col], errors="coerce").fillna(0.0)
    if "battery_soc" not in results.columns:
        results["battery_soc"] = None

    for col in [
        "initial_consumption",
        "initial_generation",
        "initial_net_balance",
        "initial_deficit",
        "initial_surplus",
        "final_consumption",
        "final_generation",
        "final_net_balance",
        "final_deficit",
        "final_surplus",
    ]:
        if col not in results.columns:
            results[col] = 0.0
        results[col] = pd.to_numeric(results[col], errors="coerce").fillna(0.0)

    results["final_consumption"] = results["initial_consumption"]
    results["final_generation"] = results["initial_generation"]
    results["final_surplus"] = (
        results["initial_surplus"] - results["battery_charge"] + results["battery_discharge"]
    ).clip(lower=0.0)
    results["final_deficit"] = (
        results["initial_deficit"] - results["battery_discharge"] + results["battery_charge"]
    ).clip(lower=0.0)
    results["final_net_balance"] = results["final_surplus"] - results["final_deficit"]

    return results.sort_values(["Timestamp", "member_id"]).reset_index(drop=True)


def tuw_plan_results_for_member(tuw_model, member_id) -> pd.DataFrame:
    if tuw_model is None:
        return pd.DataFrame()

    member_ids = list(getattr(tuw_model, "smartlem_member_ids", []))
    if member_id not in member_ids:
        return pd.DataFrame()

    idx = member_ids.index(member_id)
    agent = tuw_model.schedule.agents[idx]
    timestamps = pd.Series(getattr(tuw_model, "smartlem_timestamps", pd.Series(range(tuw_model.T)))).reset_index(drop=True)
    steps = range(min(tuw_model.T, len(timestamps)))

    rows = []
    soc = float(getattr(agent, "battery_soc", 0.0) or 0.0)
    capacity = float(getattr(agent, "battery_capacity_kwh", 0.0) or 0.0)
    eta = max(float(getattr(agent, "battery_eta", 1.0) or 1.0), 1e-9)
    for step in steps:
        charge_pv = float(agent.plan_batt_ch_pv[step]) if step < len(agent.plan_batt_ch_pv) else 0.0
        charge_grid = float(agent.plan_batt_ch_grid[step]) if step < len(agent.plan_batt_ch_grid) else 0.0
        charge_lem = float(agent.plan_batt_ch_lem[step]) if step < len(agent.plan_batt_ch_lem) else 0.0
        discharge_load = float(agent.plan_batt_dis_load[step]) if step < len(agent.plan_batt_dis_load) else 0.0
        discharge_grid = float(agent.plan_batt_dis_grid[step]) if step < len(agent.plan_batt_dis_grid) else 0.0
        discharge_lem = float(agent.plan_batt_dis_lem[step]) if step < len(agent.plan_batt_dis_lem) else 0.0
        charge_total = charge_pv + charge_grid + charge_lem
        discharge_total = discharge_load + discharge_grid + discharge_lem
        if capacity > 0:
            soc = min(capacity, max(0.0, soc + charge_total * eta - discharge_total / eta))

        load = float(agent.load_profile[step]) if step < len(agent.load_profile) else 0.0
        pv = float(agent.pv_profile[step]) if step < len(agent.pv_profile) else 0.0
        initial_net_balance = pv - load
        initial_deficit = max(0.0, -initial_net_balance)
        initial_surplus = max(0.0, initial_net_balance)
        final_surplus = max(0.0, initial_surplus - charge_pv + discharge_grid + discharge_lem)
        final_deficit = max(0.0, initial_deficit - discharge_load + charge_grid + charge_lem)
        final_net_balance = final_surplus - final_deficit
        rows.append(
            {
                "Timestamp": timestamps.iloc[step],
                "member_id": member_id,
                "load": load,
                "generation": pv,
                "residual_deficit": initial_deficit,
                "residual_surplus": initial_surplus,
                "initial_net_balance": initial_net_balance,
                "charge_pv": charge_pv,
                "charge_grid": charge_grid,
                "charge_lem": charge_lem,
                "discharge_load": discharge_load,
                "discharge_grid": discharge_grid,
                "discharge_lem": discharge_lem,
                "charge_total": charge_total,
                "discharge_total": discharge_total,
                "soc": soc if capacity > 0 else 0.0,
                "lem_buy": float(agent.plan_lem_buy[step]) if step < len(agent.plan_lem_buy) else 0.0,
                "lem_sell": float(agent.plan_lem_sell[step]) if step < len(agent.plan_lem_sell) else 0.0,
                "self_consumption": float(agent.plan_self[step]) if step < len(agent.plan_self) else 0.0,
                "final_net_balance": final_net_balance,
                "final_deficit": final_deficit,
                "final_surplus": final_surplus,
            }
        )

    return pd.DataFrame(rows)


def tuw_member_tracking_table(
    tuw_model,
    selected_member_id,
    all_states: pd.DataFrame,
    bids: pd.DataFrame,
) -> pd.DataFrame:
    plan_df = tuw_plan_results_for_member(tuw_model, selected_member_id)
    if plan_df.empty:
        return pd.DataFrame()

    tracking = plan_df.rename(
        columns={
            "load": "initial_load",
            "generation": "initial_generation",
            "residual_deficit": "initial_deficit",
            "residual_surplus": "initial_surplus",
            "soc": "planned_soc",
            "lem_buy": "planned_lem_buy",
            "lem_sell": "planned_lem_sell",
        }
    )
    tracking["initial_net_balance"] = tracking["initial_generation"] - tracking["initial_load"]
    tracking["computed_final_surplus"] = tracking["final_surplus"]
    tracking["computed_final_deficit"] = tracking["final_deficit"]
    tracking["computed_final_net_balance"] = tracking["final_net_balance"]

    if all_states is not None and not all_states.empty:
        core_states = all_states[all_states["member_id"] == selected_member_id][
            ["Timestamp", "consumption", "generation", "net_balance", "deficit", "surplus"]
        ].copy()
        core_states = core_states.rename(
            columns={
                "consumption": "core_consumption",
                "generation": "core_generation",
                "net_balance": "core_net_balance",
                "deficit": "core_deficit",
                "surplus": "core_surplus",
            }
        )
        tracking = tracking.merge(core_states, on="Timestamp", how="left")

    if bids is not None and not bids.empty:
        member_bids = bids[bids["member_id"] == selected_member_id].copy()
        if not member_bids.empty:
            member_bids["lem_bid_buy"] = member_bids["quantity"].where(member_bids["buying"], 0.0)
            member_bids["lem_bid_sell"] = member_bids["quantity"].where(~member_bids["buying"], 0.0)
            member_bids["lem_buy_price"] = member_bids["price"].where(member_bids["buying"])
            member_bids["lem_sell_price"] = member_bids["price"].where(~member_bids["buying"])
            bid_summary = (
                member_bids.groupby("Timestamp", as_index=False)
                .agg(
                    {
                        "lem_bid_buy": "sum",
                        "lem_bid_sell": "sum",
                        "lem_buy_price": metrics.mean_gt_zero,
                        "lem_sell_price": metrics.mean_gt_zero,
                    }
                )
            )
            tracking = tracking.merge(bid_summary, on="Timestamp", how="left")

    numeric_defaults = [
        "core_consumption",
        "core_generation",
        "core_net_balance",
        "core_deficit",
        "core_surplus",
        "lem_bid_buy",
        "lem_bid_sell",
        "lem_buy_price",
        "lem_sell_price",
    ]
    for col in numeric_defaults:
        if col not in tracking.columns:
            tracking[col] = 0.0
        tracking[col] = pd.to_numeric(tracking[col], errors="coerce").fillna(0.0)

    columns = [
        "Timestamp",
        "member_id",
        "initial_load",
        "initial_generation",
        "initial_net_balance",
        "initial_deficit",
        "initial_surplus",
        "self_consumption",
        "charge_pv",
        "charge_grid",
        "charge_lem",
        "charge_total",
        "discharge_load",
        "discharge_grid",
        "discharge_lem",
        "discharge_total",
        "planned_soc",
        "planned_lem_buy",
        "planned_lem_sell",
        "computed_final_net_balance",
        "computed_final_deficit",
        "computed_final_surplus",
        "core_consumption",
        "core_generation",
        "core_net_balance",
        "core_deficit",
        "core_surplus",
        "lem_bid_buy",
        "lem_bid_sell",
        "lem_buy_price",
        "lem_sell_price",
    ]
    return tracking[[col for col in columns if col in tracking.columns]].sort_values("Timestamp")


def render_tuw_optimization_plots(tuw_model, selected_member_id, target_date):
    plan_df = tuw_plan_results_for_member(tuw_model, selected_member_id)
    if plan_df.empty:
        st.info("No TUW optimization plan data available for the selected member.")
        return

    plan_df["Timestamp"] = pd.to_datetime(plan_df["Timestamp"])
    plan_df = plan_df[plan_df["Timestamp"].dt.date == target_date].sort_values("Timestamp")
    if plan_df.empty:
        st.info("No TUW optimization plan data available for the selected member/date.")
        return

    st.subheader("TUW Load and Generation Plan")
    fig_energy = go.Figure()
    fig_energy.add_trace(go.Scatter(x=plan_df["Timestamp"], y=plan_df["load"], mode="lines", name="Load", line=dict(width=2, color="#455A64")))
    fig_energy.add_trace(go.Scatter(x=plan_df["Timestamp"], y=plan_df["generation"], mode="lines", name="Generation", line=dict(width=2, color="#2E7D32")))
    fig_energy.add_trace(go.Bar(x=plan_df["Timestamp"], y=plan_df["residual_deficit"], name="Residual Deficit", marker_color="#C62828", opacity=0.35))
    fig_energy.add_trace(go.Bar(x=plan_df["Timestamp"], y=plan_df["residual_surplus"], name="Residual Surplus", marker_color="#1565C0", opacity=0.35))
    fig_energy.add_trace(go.Scatter(x=plan_df["Timestamp"], y=plan_df["self_consumption"], mode="lines", name="Self Consumption", line=dict(width=2, dash="dash", color="#F9A825")))
    fig_energy.update_layout(template="gridon", barmode="overlay", xaxis_title="Timestamp", yaxis_title="kWh", legend=dict(orientation="h", y=-0.25), height=430)
    st.plotly_chart(fig_energy, use_container_width=True, key=f"tuw-plan-load-generation-{selected_member_id}")

    st.subheader("TUW Battery Charge and Discharge Plan")
    fig_battery = go.Figure()
    fig_battery.add_trace(go.Bar(x=plan_df["Timestamp"], y=-plan_df["charge_pv"], name="Charge from PV", marker_color="#FF8C00"))
    fig_battery.add_trace(go.Bar(x=plan_df["Timestamp"], y=-plan_df["charge_grid"], name="Charge from Grid", marker_color="#795548"))
    fig_battery.add_trace(go.Bar(x=plan_df["Timestamp"], y=-plan_df["charge_lem"], name="Charge from LEM", marker_color="#E6B20A"))
    fig_battery.add_trace(go.Bar(x=plan_df["Timestamp"], y=plan_df["discharge_load"], name="Discharge to Load", marker_color="#1E88E5"))
    fig_battery.add_trace(go.Bar(x=plan_df["Timestamp"], y=plan_df["discharge_grid"], name="Discharge to Grid", marker_color="#2E7D32"))
    fig_battery.add_trace(go.Bar(x=plan_df["Timestamp"], y=plan_df["discharge_lem"], name="Discharge to LEM", marker_color="#6A1B9A"))
    fig_battery.add_trace(go.Scatter(x=plan_df["Timestamp"], y=plan_df["soc"], mode="lines", name="SOC", line=dict(width=3, color="#212121"), yaxis="y2"))
    fig_battery.update_layout(
        template="gridon",
        barmode="relative",
        xaxis_title="Timestamp",
        yaxis=dict(title="Charge / discharge (kWh)"),
        yaxis2=dict(title="SOC (kWh)", overlaying="y", side="right"),
        legend=dict(orientation="h", y=-0.28),
        height=520,
    )
    st.plotly_chart(fig_battery, use_container_width=True, key=f"tuw-plan-battery-{selected_member_id}")

    st.subheader("TUW Planned LEM Position")
    fig_lem = go.Figure()
    fig_lem.add_trace(go.Bar(x=plan_df["Timestamp"], y=plan_df["lem_buy"], name="Planned Buy", marker_color="#EF6C00"))
    fig_lem.add_trace(go.Bar(x=plan_df["Timestamp"], y=-plan_df["lem_sell"], name="Planned Sell", marker_color="#6A1B9A"))
    fig_lem.update_layout(template="gridon", barmode="relative", xaxis_title="Timestamp", yaxis_title="kWh", legend=dict(orientation="h", y=-0.25), height=360)
    st.plotly_chart(fig_lem, use_container_width=True, key=f"tuw-plan-lem-{selected_member_id}")


def prepare_tuw_plot_suite(tuw_model, target_date, c_grid, base_dir: Path):
    output_dir = base_dir / "output"
    output_dir.mkdir(parents=True, exist_ok=True)

    timestamps = pd.Series(getattr(tuw_model, "smartlem_timestamps", pd.Series(dtype="datetime64[ns]")))
    if timestamps.empty:
        return None

    start_date = pd.to_datetime(timestamps.iloc[0]).strftime("%Y-%m-%d")
    tuw_model.export_real_agents_csv(str(output_dir), filename="real_agents.csv", start_date=start_date)

    selected_day = max(1, (target_date - pd.to_datetime(timestamps.iloc[0]).date()).days + 1)
    compute_autarky_analysis(str(base_dir), csv_filename="real_agents.csv")
    plot_figures = [
        {"group": "pies", "name": "PV_pie.png", "figure": plot_PV_pie(str(base_dir), save=False)},
        {"group": "pies", "name": "load_pie.png", "figure": plot_load_pie(str(base_dir), save=False)},
        {"group": "costs", "name": "paper_economic_plot.png", "figure": plot_paper_costs(str(base_dir), C_grid=c_grid, save=False)},
        {"group": "autarky", "name": "autarky_rate_per_agent.png", "figure": plot_autarky_per_agent(str(base_dir), save=False)},
    ]
    plot_figures = [item for item in plot_figures if item["figure"] is not None]

    result_df = pd.read_csv(output_dir / "real_agents.csv")
    return {
        "base_dir": str(base_dir),
        "output_dir": str(output_dir),
        "plot_figures": plot_figures,
        "result_df": result_df,
        "selected_day": selected_day,
        "c_grid": c_grid,
    }


def render_tuw_plot_gallery(cache):
    if not cache:
        return

    plot_figures = [item for item in cache.get("plot_figures", []) if item.get("figure") is not None]
    if not plot_figures:
        st.info("No TUW plots were generated.")
        return

    st.subheader("TUW Important Plots")
    st.caption(f"Generated selected TUW plots for simulation day {cache['selected_day']}.")

    grouped = {}
    for item in plot_figures:
        grouped.setdefault(item["group"], []).append(item)

    tab_names = [name.replace("_", " ").title() for name in grouped]
    tabs = st.tabs(tab_names)
    for tab, (group, items) in zip(tabs, grouped.items()):
        with tab:
            for row_start in range(0, len(items), 2):
                cols = st.columns(2)
                for col, item in zip(cols, items[row_start:row_start + 2]):
                    caption = TUW_PLOT_CAPTIONS.get(item["name"], Path(item["name"]).stem.replace("_", " ").title())
                    col.pyplot(item["figure"])
                    col.caption(caption)


def reset_community_to_pre_battery(ec: EnergyCommunity):
    for member in ec.members:
        if hasattr(member, "reset_to_pre_battery_state"):
            member.reset_to_pre_battery_state()
    ec.all_states = pd.DataFrame()
    if hasattr(ec, "community_states"):
        ec.community_states = pd.DataFrame()


def apply_core_battery_dispatch(ec: EnergyCommunity):
    reset_community_to_pre_battery(ec)
    for member in ec.members:
        member.simulate_battery_assets_operation()
        member.aggregate_assets_states()
    ec.all_states = pd.DataFrame()
    ec.aggregate_members_states()
    ec.compute_aggregated_community_states()


def apply_tuw_battery_plan_to_core(ec: EnergyCommunity, tuw_model):
    reset_community_to_pre_battery(ec)
    member_ids = list(getattr(tuw_model, "smartlem_member_ids", []))
    timestamps = getattr(tuw_model, "smartlem_timestamps", pd.Series(range(tuw_model.T)))

    for idx, member_id in enumerate(member_ids):
        member_matches = [member for member in ec.members if member.member_id == member_id]
        if not member_matches:
            continue
        member = member_matches[0]
        battery_assets = [
            asset for asset in member.assets
            if asset.__class__.__name__ == "BatteryAsset" or getattr(asset, "asset_type", "") == "BatteryAsset"
        ]
        if not battery_assets:
            continue

        agent = tuw_model.schedule.agents[idx]
        charge = []
        discharge = []
        for step in range(tuw_model.T):
            charge.append(
                agent.plan_batt_ch_pv[step]
                + agent.plan_batt_ch_grid[step]
                + agent.plan_batt_ch_lem[step]
            )
            discharge.append(
                agent.plan_batt_dis_load[step]
                + agent.plan_batt_dis_grid[step]
                + agent.plan_batt_dis_lem[step]
            )

        battery = battery_assets[0]
        timestamp_values = pd.Series(timestamps).reset_index(drop=True)
        charge_series = pd.Series(charge, dtype=float)
        discharge_series = pd.Series(discharge, dtype=float)
        power = discharge_series.to_numpy() - charge_series.to_numpy()
        capacity = float(getattr(battery, "capacity", 0.0) or 0.0)
        min_soc = float(getattr(battery, "min_soc", 0.0) or 0.0) * capacity
        max_soc = float(getattr(battery, "max_soc", 1.0) or 1.0) * capacity
        efficiency = max(float(getattr(battery, "efficiency", 1.0) or 1.0), 1e-9)
        current_soc = float(getattr(battery, "current_soc", min_soc) or min_soc)
        soc_values = []
        for charge_value, discharge_value in zip(charge_series, discharge_series):
            current_soc += float(charge_value) * efficiency
            current_soc -= float(discharge_value) / efficiency
            current_soc = min(max_soc, max(min_soc, current_soc))
            soc_values.append(current_soc)
        battery.create_asset_states(pd.DataFrame({"Timestamp": timestamp_values}))
        battery.update_asset_states(power)
        battery.operating_mode_states = pd.DataFrame(
            {
                "Timestamp": timestamp_values,
                "SOC": soc_values,
                "charge": -charge_series,
                "discharge": discharge_series,
            }
        )
        member.aggregate_assets_states()

    ec.all_states = pd.DataFrame()
    ec.aggregate_members_states()
    ec.compute_aggregated_community_states()


def compute_baseline(ec: EnergyCommunity, hourly_tariff_table: pd.DataFrame):
    all_states = ec.aggregate_members_states()
    ec_states = ec.compute_aggregated_community_states()
    no_intervals = 1
    if len(ec_states) > 1:
        dt_hours = ec_states["Timestamp"].sort_values().diff().dropna().dt.total_seconds().median() / 3600
        no_intervals = max(1, round(1 / dt_hours)) if dt_hours and dt_hours > 0 else 1

    tariff_vector = tariff_vector_from_hourly(all_states["Timestamp"].drop_duplicates().sort_values(), hourly_tariff_table)
    for member in ec.members:
        member_tariffs = tariff_vector[tariff_vector["Timestamp"].isin(member.states["Timestamp"])]
        member.calculate_hourly_costs(member_tariffs)
    all_costs = ec.aggregate_members_costs()
    costs_df = (
        all_costs.groupby("member_id", as_index=False)
        .agg(cost=("cost", "sum"), revenue=("revenue", "sum"), payment=("payment", "sum"))
        .rename(
            columns={
                "member_id": "Member ID",
                "cost": "Total Cost (EUR)",
                "revenue": "Total Revenue (EUR)",
                "payment": "Total Payment (EUR)",
            }
        )
    )
    return all_states, ec_states, all_costs, costs_df, no_intervals, tariff_vector


def remove_wind_assets_from_generated_member(member, member_attributes_dir):
    wind_assets = [
        asset for asset in member.assets
        if asset.__class__.__name__ == "WindAsset" or getattr(asset, "asset_type", "") == "WindAsset"
    ]
    if not wind_assets:
        return member

    member.assets = [
        asset for asset in member.assets
        if asset.__class__.__name__ != "WindAsset" and getattr(asset, "asset_type", "") != "WindAsset"
    ]

    for key in ["wind_turbines", "wind_turbine_capacity"]:
        if hasattr(member, key):
            delattr(member, key)
        if hasattr(member, "member_static_attributes"):
            member.member_static_attributes.pop(key, None)

    member.aggregate_assets_states()
    member.pre_battery_states = member.states.copy()
    member.pre_battery_all_assets_states = member.all_assets_states.copy()
    if member_attributes_dir:
        Path(member_attributes_dir).mkdir(parents=True, exist_ok=True)
        member.save_member_attributes(str(member_attributes_dir))
    return member


def existing_member_json_configs(member_attributes_dir):
    member_dir = Path(member_attributes_dir)
    if not member_dir.exists():
        return []

    configs = []
    for path in member_dir.glob("member_*.json"):
        try:
            with path.open("r", encoding="utf-8") as file:
                attrs = json.load(file)
        except Exception:
            continue

        fallback_id = path.stem.removeprefix("member_")
        member_id = attrs.get("member_id", fallback_id)
        member_type = str(attrs.get("member_type", "residential")).strip().lower()
        if member_type not in {"residential", "commercial", "utility"}:
            member_type = "residential"
        configs.append(
            {
                "member_id": member_id,
                "member_type": member_type,
                "path": path,
            }
        )

    def sort_key(config):
        text = str(config["member_id"])
        match = re.search(r"\d+", text)
        return (0, int(match.group())) if match else (1, text)

    return sorted(configs, key=sort_key)


def build_synthetic_community(
    *,
    latitude,
    longitude,
    tou,
    fit,
    member_attributes_dir,
    use_saved_members,
    save_generated_members,
    n_no_gen,
    n_with_gen,
    n_com_with_gen,
    n_pvs,
    pv_capacity,
    utility_battery_capacity,
    utility_battery_power,
):
    ec = EnergyCommunity(latitude, longitude, tou, fit)
    ec.core_data_source = "synthetic"
    ec.get_weather_from_api()
    ec.member_attributes_dir = Path(member_attributes_dir)

    if use_saved_members:
        configs = existing_member_json_configs(member_attributes_dir)
        if not configs:
            raise FileNotFoundError(f"No member_*.json files found in {member_attributes_dir}")

        for config in configs:
            generate_synthetic_member(
                ec,
                config["member_id"],
                config["member_type"],
                attributes_dir=member_attributes_dir,
                use_saved_attributes=True,
                save_attributes=False,
            )
        return ec

    for i in range(0, n_no_gen):
        member = generate_synthetic_member(
            ec,
            i,
            "residential",
            can_have_self_gen=False,
            attributes_dir=member_attributes_dir,
            use_saved_attributes=use_saved_members,
            save_attributes=save_generated_members,
        )
        if save_generated_members and not use_saved_members:
            remove_wind_assets_from_generated_member(member, member_attributes_dir)

    n_res = n_no_gen + n_with_gen
    for i in range(n_no_gen, n_res):
        member = generate_synthetic_member(
            ec,
            i,
            "residential",
            can_have_self_gen=True,
            force_solar_gen=True,
            override_params=None if use_saved_members else {
                "load_capacity": round(random.uniform(5, 10), 2),
                "solar_panels": True,
                "solar_panel_capacity": round(random.uniform(5, 10), 2),
                "battery_storage": True,
                "battery_capacity": round(random.uniform(3, 10), 2),
                "ev_ownership": True,
                "ev_type": "battery",
                "ev_charging_level": "level 2",
            },
            attributes_dir=member_attributes_dir,
            use_saved_attributes=use_saved_members,
            save_attributes=save_generated_members,
        )
        if save_generated_members and not use_saved_members:
            remove_wind_assets_from_generated_member(member, member_attributes_dir)

    n_tot = n_res + n_com_with_gen
    for i in range(n_res, n_tot):
        member = generate_synthetic_member(
            ec,
            i,
            "commercial",
            can_have_self_gen=True,
            force_solar_gen=True,
            override_params=None if use_saved_members else {
                "load_capacity": round(random.uniform(20, 80), 2),
                "solar_panels": True,
                "solar_panel_capacity": round(random.uniform(20, 80), 2),
                "battery_storage": True,
                "battery_capacity": round(random.uniform(10, 40), 2),
                "ev_ownership": True,
                "ev_type": "battery",
                "ev_charging_level": "level 2",
                "heating_system": "heat pump",
                "hvac_power": 12,
            },
            attributes_dir=member_attributes_dir,
            use_saved_attributes=use_saved_members,
            save_attributes=save_generated_members,
        )
        if save_generated_members and not use_saved_members:
            remove_wind_assets_from_generated_member(member, member_attributes_dir)

    for i in range(n_tot, n_tot + n_pvs):
        utility_params = {
            "load_capacity": 5,
            "solar_panels": True,
            "solar_panel_capacity": pv_capacity,
        }
        if utility_battery_capacity > 0:
            utility_params.update(
                {
                    "battery_storage": True,
                    "battery_capacity": utility_battery_capacity,
                    "battery_power": utility_battery_power,
                }
            )
        member = generate_synthetic_member(
            ec,
            i,
            "utility",
            override_params=None if use_saved_members else utility_params,
            attributes_dir=member_attributes_dir,
            use_saved_attributes=use_saved_members,
            save_attributes=save_generated_members,
        )
        if save_generated_members and not use_saved_members:
            remove_wind_assets_from_generated_member(member, member_attributes_dir)

    return ec


def render_data_results():
    context = get_context()
    ec = context["EC"]
    ec_states = context["EC_states"]
    costs_df = context["costs_df"]
    all_costs = context["all_costs"]
    target_date = context["target_date"]
    df_weather = context.get("df_weather", pd.DataFrame())

    st.subheader("Member Asset Configuration")
    st.dataframe(member_asset_summary(ec), use_container_width=True)

    if not df_weather.empty:
        st.subheader("Weather Data")
        df_weather_target = df_weather[df_weather["Timestamp"].dt.date >= target_date]
        fig_weather = go.Figure()
        fig_weather.add_trace(go.Scatter(x=df_weather_target["Timestamp"], y=df_weather_target["temperature"], mode="lines", name="Temperature (C)"))
        fig_weather.add_trace(go.Scatter(x=df_weather_target["Timestamp"], y=df_weather_target["cloudcover"], mode="lines", name="Cloud Cover (%)"))
        fig_weather.add_trace(go.Scatter(x=df_weather_target["Timestamp"], y=df_weather_target["windspeed"], mode="lines", name="Wind Speed (m/s)"))
        fig_weather.update_layout(autosize=True, xaxis_title="Timestamp", yaxis_title="Value", template="gridon")
        st.plotly_chart(fig_weather, use_container_width=True, key="step-weather-data")

    st.subheader("Community Consumption and Generation")
    fig = Plt.plot_cons_gen(ec_states, "community")
    st.plotly_chart(fig, use_container_width=True, key="step-community-consumption-generation")

    st.subheader("Costs and Payments")
    st.dataframe(costs_df, use_container_width=True)
    st.write(
        f"Community total cost: {all_costs.cost.sum():.2f} EUR, "
        f"total revenue: {all_costs.revenue.sum():.2f} EUR, "
        f"total payment: {all_costs.payment.sum():.2f} EUR"
    )

    st.subheader("Member Plots")
    member_ids = [member.member_id for member in ec.members]
    selected_member_id = st.selectbox("Member", member_ids, format_func=str, key="data_member_selector")
    selected_member = next(member for member in ec.members if member.member_id == selected_member_id)

    member_state_target = selected_member.states[selected_member.states["Timestamp"].dt.date >= target_date]
    fig = Plt.plot_cons_gen(member_state_target, "Member " + str(selected_member.member_id))
    st.plotly_chart(fig, use_container_width=True, key=f"data-member-state-{selected_member.member_id}")

    member_assets_target = selected_member.all_assets_states[selected_member.all_assets_states["Timestamp"].dt.date >= target_date]
    fig = Plt.plot_member_assets_stacked(member_assets_target, "Member " + str(selected_member.member_id))
    st.plotly_chart(fig, use_container_width=True, key=f"data-member-assets-{selected_member.member_id}")


tab_data, tab_optimization, tab_market = st.tabs(["1. Data Source", "2. Optimization", "3. Market Trading"])

with tab_data:
    st.header("1. Data Source")
    source = st.radio(
        "Community source",
        ["Generate new JSON community", "Use existing JSON community", "Upload CSV and create JSON community"],
        horizontal=True,
    )

    settings_left, settings_right = st.columns(2)
    with settings_left:
        latitude = st.number_input("Latitude", value=44.4268)
        longitude = st.number_input("Longitude", value=26.1025)
        target_date = st.date_input(
            "Target Date",
            pd.Timestamp("2025-01-01").date() if source == "Upload CSV and create JSON community" else pd.Timestamp.now().date(),
        )
        st.caption("Edit hourly tariffs used for costs, bids, TUW price arrays, and market bounds.")
        tariff_table = st.data_editor(
            default_tariff_table(),
            num_rows="fixed",
            use_container_width=True,
            key="hourly_tariff_editor",
            column_config={
                "hour": st.column_config.NumberColumn("Hour", min_value=0, max_value=23, step=1),
                "ToU": st.column_config.NumberColumn("ToU (EUR/kWh)", min_value=0.0, step=0.01, format="%.4f"),
                "FiT": st.column_config.NumberColumn("FiT (EUR/kWh)", min_value=0.0, step=0.01, format="%.4f"),
            },
        )
        tariff_table = clean_tariff_table(tariff_table)
        tou, fit = tariff_averages(tariff_table)

    with settings_right:
        if source == "Upload CSV and create JSON community":
            csv_dir = st.text_input("CSV Upload Directory", value="data/csv_upload")
            member_json_dir = st.text_input("Member JSON Directory", value="data/csv_upload/members")
            uploaded_dataset_days = st.number_input("CSV Upload Days", min_value=1, max_value=365, value=7)
            n_no_gen = n_with_gen = n_com_with_gen = n_pvs = 0
            pv_capacity = utility_battery_capacity = utility_battery_power = 0.0
        elif source == "Use existing JSON community":
            member_json_dir = st.text_input("Member JSON Directory", value="data/members")
            existing_configs = existing_member_json_configs(member_json_dir)
            if existing_configs:
                counts = pd.Series([config["member_type"] for config in existing_configs]).value_counts()
                st.caption(
                    "Loaded from JSON files: "
                    + ", ".join(f"{member_type}: {count}" for member_type, count in counts.items())
                )
                with st.expander("Existing JSON members"):
                    st.dataframe(pd.DataFrame(existing_configs), use_container_width=True)
            else:
                st.warning("No member_*.json files found in this directory.")
            n_no_gen = n_with_gen = n_com_with_gen = n_pvs = 0
            pv_capacity = utility_battery_capacity = utility_battery_power = 0.0
        else:
            member_json_dir = st.text_input("Member JSON Directory", value="data/members")
            n_no_gen = st.slider("Residential members without self-generation", 1, 100, 25)
            n_with_gen = st.slider("Residential members with self-generation", 1, 20, 5)
            n_com_with_gen = st.slider("Commercial members with self-generation", 1, 10, 2)
            n_pvs = st.slider("PV Power Plants", 1, 5, 1)
            pv_capacity = st.number_input("PV Capacity (kW)", value=100.0)
            utility_battery_capacity = st.number_input("Utility Battery Capacity (kWh)", min_value=0.0, value=0.0)
            utility_battery_power = st.number_input("Utility Battery Power (kW)", min_value=0.0, value=0.0)

    if st.button("Build Community", type="primary"):
        if source == "Upload CSV and create JSON community":
            upload_start = pd.Timestamp(target_date)
            upload_end = upload_start + pd.Timedelta(days=int(uploaded_dataset_days)) - pd.Timedelta(minutes=15)
            ec = build_core_ec_from_uploaded_dataset(
                UploadedDatasetConfig(
                    csv_dir=csv_dir,
                    member_json_dir=member_json_dir,
                    latitude=latitude,
                    longitude=longitude,
                    tou=tou,
                    fit=fit,
                    start=upload_start,
                    end=upload_end,
                )
            )
            df_weather = pd.DataFrame()
        else:
            ec = build_synthetic_community(
                latitude=latitude,
                longitude=longitude,
                tou=tou,
                fit=fit,
                member_attributes_dir=member_json_dir,
                use_saved_members=source == "Use existing JSON community",
                save_generated_members=source == "Generate new JSON community",
                n_no_gen=n_no_gen,
                n_with_gen=n_with_gen,
                n_com_with_gen=n_com_with_gen,
                n_pvs=n_pvs,
                pv_capacity=pv_capacity,
                utility_battery_capacity=utility_battery_capacity,
                utility_battery_power=utility_battery_power,
            )
            df_weather = ec.weather_data

        all_states, ec_states, all_costs, costs_df, no_intervals, tariff_vector = compute_baseline(ec, tariff_table)
        ec.hourly_tariffs = tariff_vector
        set_context(
            EC=ec,
            all_states=all_states,
            EC_states=ec_states,
            all_costs=all_costs,
            costs_df=costs_df,
            no_intervals=no_intervals,
            target_date=target_date,
            df_weather=df_weather,
            hourly_tariff_table=tariff_table,
            tariff_table=tariff_vector,
            bids=None,
            all_LEM=None,
        )
        st.success(f"Community built with {len(ec.members)} members. Member JSON directory: {getattr(ec, 'member_attributes_dir', member_json_dir)}")

    if require_context("EC", "all_states", "EC_states", "all_costs", "costs_df"):
        if st.button("Display Data Results"):
            st.session_state["show_data_results"] = True
        if st.session_state.get("show_data_results"):
            render_data_results()

with tab_optimization:
    st.header("2. Optimization")
    if require_context("EC", "all_states"):
        context = get_context()
        ec = context["EC"]
        bid_source = st.radio(
            "Bid preparation",
            ["No optimization", "TUW native settlement"],
            horizontal=True,
        )
        if bid_source == "TUW native settlement":
            st.caption("This prepares TUW optimizer planned LEM buy/sell quantities as bids for the market trading step.")

        if bid_source == "TUW native settlement":
            opt_cols = st.columns(4)
            with opt_cols[0]:
                tuw_optimization_mode = st.selectbox("TUW Optimization Mode", ["decentral", "central"])
            with opt_cols[1]:
                tuw_foresight_mode = st.selectbox("TUW Foresight Mode", ["historical", "perfect"])
            with opt_cols[2]:
                tuw_solver_name = st.text_input("TUW Solver", value="glpk")
            with opt_cols[3]:
                tuw_lookahead_days = st.number_input("TUW Lookahead Days", min_value=1, max_value=14, value=1)

        if st.button("Prepare Bids", type="primary"):
            if bid_source == "No optimization":
                apply_core_battery_dispatch(ec)
                all_states, ec_states, all_costs, costs_df, no_intervals, tariff_vector = compute_baseline(
                    ec,
                    context["hourly_tariff_table"],
                )
                optimization_results = optimization_results_from_core(ec)
                bids = core_bids_from_final_surplus_deficit(all_states, tariff_vector)
                set_context(
                    EC=ec,
                    all_states=all_states,
                    EC_states=ec_states,
                    all_costs=all_costs,
                    costs_df=costs_df,
                    no_intervals=no_intervals,
                    tariff_table=tariff_vector,
                    bids=bids,
                    bid_source=bid_source,
                    optimization_results=optimization_results,
                    tuw_model=None,
                    tuw_plot_cache=None,
                )
            else:
                reset_community_to_pre_battery(ec)
                tuw_config = CoreAdapterConfig(
                    optimization_mode=tuw_optimization_mode,
                    foresight_mode=tuw_foresight_mode,
                    lookahead_days=int(tuw_lookahead_days),
                    solver_name=tuw_solver_name,
                    battery_allow_grid_charge=True,
                    battery_allow_grid_export=True,
                    battery_allow_lem_trade=True,
                    community_objective="cost",
                    default_member_objective="cost",
                )
                tuw_model = build_tuw_model_from_core_ec(ec, tuw_config)
                prepare_tuw_plans(tuw_model)
                apply_tuw_battery_plan_to_core(ec, tuw_model)
                all_states, ec_states, all_costs, costs_df, no_intervals, tariff_vector = compute_baseline(
                    ec,
                    context["hourly_tariff_table"],
                )
                optimization_results = pd.DataFrame()
                bids = planned_bids_from_tuw_model(tuw_model, price_mode="lem")
                tuw_plot_cache = None
                try:
                    with st.spinner("Running TUW settlement once to generate selected important plots..."):
                        tuw_plot_model = build_tuw_model_from_core_ec(ec, tuw_config)
                        run_BM_optimizer_TUW_model(tuw_plot_model)
                        tuw_plot_cache = prepare_tuw_plot_suite(
                            tuw_plot_model,
                            context["target_date"],
                            tou - fit,
                            Path("streamlit_outputs") / "tuw_optimization",
                        )
                except Exception as exc:
                    st.warning(f"TUW important plots skipped: {exc}")
                set_context(
                    EC=ec,
                    all_states=all_states,
                    EC_states=ec_states,
                    all_costs=all_costs,
                    costs_df=costs_df,
                    no_intervals=no_intervals,
                    tariff_table=tariff_vector,
                    bids=bids,
                    bid_source=bid_source,
                    optimization_results=optimization_results,
                    tuw_model=tuw_model,
                    tuw_plot_cache=tuw_plot_cache,
                )
            st.success(f"Prepared {len(get_context()['bids'])} bid rows.")

        if get_context().get("bids") is not None:
            bids = get_context()["bids"]
            optimization_results = get_context().get("optimization_results", pd.DataFrame())
            if not optimization_results.empty:
                st.subheader("Optimization Output")
                target_date = context["target_date"]
                day_optimization_results = optimization_results[
                    optimization_results["Timestamp"].dt.date == target_date
                ].copy()
                st.dataframe(day_optimization_results.head(500), use_container_width=True)

            if get_context().get("bid_source") == "TUW native settlement":
                st.subheader("Optimized Bids Used Further for Market")
            else:
                st.subheader("Bids from Final Surplus and Deficit")
            target_date = context["target_date"]
            day_bids = bids[bids["Timestamp"].dt.date == target_date] if not bids.empty and hasattr(bids["Timestamp"], "dt") else bids
            st.dataframe(day_bids.head(500), use_container_width=True)

            if get_context().get("bid_source") == "TUW native settlement":
                render_tuw_plot_gallery(get_context().get("tuw_plot_cache"))

            st.subheader("Member Load, Generation, Deficit, Surplus and Bids")
            member_ids = [member.member_id for member in ec.members]
            selected_member_id = st.selectbox(
                "Optimization member",
                member_ids,
                format_func=str,
                key="optimization_member_selector",
            )
            member_states = context["all_states"]
            member_states = member_states[
                (member_states["member_id"] == selected_member_id)
                & (member_states["Timestamp"].dt.date == target_date)
            ].sort_values("Timestamp")
            member_bids = day_bids[day_bids["member_id"] == selected_member_id].copy()

            fig = go.Figure()
            fig.add_trace(go.Scatter(
                x=member_states["Timestamp"],
                y=member_states["consumption"],
                mode="lines",
                name="Load",
                line=dict(width=2, color="#455A64"),
            ))
            fig.add_trace(go.Scatter(
                x=member_states["Timestamp"],
                y=member_states["generation"],
                mode="lines",
                name="Generation",
                line=dict(width=2, color="#2E7D32"),
            ))
            fig.add_trace(go.Scatter(
                x=member_states["Timestamp"],
                y=member_states["deficit"],
                mode="lines",
                name="Deficit",
                line=dict(width=2, color="#C62828"),
            ))
            fig.add_trace(go.Scatter(
                x=member_states["Timestamp"],
                y=member_states["surplus"],
                mode="lines",
                name="Surplus",
                line=dict(width=2, color="#1565C0"),
            ))
            if not member_bids.empty:
                buy_bids = member_bids[member_bids["buying"]]
                sell_bids = member_bids[~member_bids["buying"]]
                fig.add_trace(go.Bar(
                    x=buy_bids["Timestamp"],
                    y=buy_bids["quantity"],
                    name="Buy Bid",
                    marker_color="#EF6C00",
                    opacity=0.45,
                ))
                fig.add_trace(go.Bar(
                    x=sell_bids["Timestamp"],
                    y=sell_bids["quantity"],
                    name="Sell Bid",
                    marker_color="#6A1B9A",
                    opacity=0.45,
                ))
            fig.update_layout(
                template="gridon",
                barmode="overlay",
                xaxis_title="Timestamp",
                yaxis_title="kWh",
                legend=dict(orientation="h", y=-0.25),
                height=520,
            )
            st.plotly_chart(fig, use_container_width=True, key=f"optimization-member-flow-{selected_member_id}")

            if get_context().get("bid_source") == "TUW native settlement" and get_context().get("tuw_model") is not None:
                tracking_df = tuw_member_tracking_table(
                    get_context()["tuw_model"],
                    selected_member_id,
                    context["all_states"],
                    bids,
                )
                if not tracking_df.empty:
                    tracking_df["Timestamp"] = pd.to_datetime(tracking_df["Timestamp"])
                    day_tracking_df = tracking_df[
                        tracking_df["Timestamp"].dt.date == target_date
                    ].copy()
                    st.subheader("TUW Member Optimization Trace")
                    st.dataframe(day_tracking_df, use_container_width=True)
                    with st.expander("Full TUW member optimization trace"):
                        st.dataframe(tracking_df, use_container_width=True)

                render_tuw_optimization_plots(
                    get_context()["tuw_model"],
                    selected_member_id,
                    target_date,
                )

            st.subheader("Member Battery Operation")
            selected_member = next(member for member in ec.members if member.member_id == selected_member_id)
            battery_assets = [
                asset for asset in selected_member.assets
                if asset.__class__.__name__ == "BatteryAsset" or getattr(asset, "asset_type", "") == "BatteryAsset"
            ]
            battery_df = pd.DataFrame()

            if battery_assets:
                frames = []
                for asset in battery_assets:
                    op = getattr(asset, "operating_mode_states", pd.DataFrame())
                    if not op.empty:
                        local = op.copy()
                        local["asset_name"] = getattr(asset, "asset_name", "Battery")
                        frames.append(local)
                if frames:
                    battery_df = pd.concat(frames, ignore_index=True)
                    battery_df = battery_df[battery_df["Timestamp"].dt.date == target_date].sort_values("Timestamp")
                    if not battery_df.empty:
                        for col in ["SOC", "charge", "discharge"]:
                            if col in battery_df.columns:
                                battery_df[col] = pd.to_numeric(battery_df[col], errors="coerce")
                        fig_battery = go.Figure()
                        fig_battery.add_trace(go.Scatter(
                            x=battery_df["Timestamp"],
                            y=battery_df["SOC"],
                            mode="lines+markers",
                            name="SOC",
                            line=dict(width=3, color="#2E7D32"),
                            yaxis="y2",
                        ))
                        if "charge" in battery_df.columns:
                            fig_battery.add_trace(go.Bar(
                                x=battery_df["Timestamp"],
                                y=-battery_df["charge"],
                                name="Charge",
                                marker_color="#1565C0",
                                opacity=0.55,
                            ))
                        if "discharge" in battery_df.columns:
                            fig_battery.add_trace(go.Bar(
                                x=battery_df["Timestamp"],
                                y=battery_df["discharge"],
                                name="Discharge",
                                marker_color="#C62828",
                                opacity=0.55,
                            ))
                        fig_battery.update_layout(
                            template="gridon",
                            barmode="relative",
                            xaxis_title="Timestamp",
                            yaxis=dict(title="Charge / discharge (kWh)"),
                            yaxis2=dict(title="SOC (kWh)", overlaying="y", side="right"),
                            legend=dict(orientation="h", y=-0.25),
                            height=500,
                        )
                        st.plotly_chart(fig_battery, use_container_width=True, key=f"optimization-member-battery-{selected_member_id}")

            if battery_df.empty:
                tuw_model = get_context().get("tuw_model")
                if tuw_model is not None and get_context().get("bid_source") == "TUW native settlement":
                    member_ids_map = list(getattr(tuw_model, "smartlem_member_ids", []))
                    if selected_member_id in member_ids_map:
                        idx = member_ids_map.index(selected_member_id)
                        agent = tuw_model.schedule.agents[idx]
                        timestamps = getattr(tuw_model, "smartlem_timestamps", pd.Series(range(tuw_model.T)))
                        rows = []
                        for step in range(tuw_model.T):
                            timestamp = timestamps.iloc[step] if hasattr(timestamps, "iloc") else step
                            if pd.to_datetime(timestamp).date() != target_date:
                                continue
                            rows.append(
                                {
                                    "Timestamp": timestamp,
                                    "planned_charge": (
                                        agent.plan_batt_ch_pv[step]
                                        + agent.plan_batt_ch_grid[step]
                                        + agent.plan_batt_ch_lem[step]
                                    ),
                                    "planned_discharge": (
                                        agent.plan_batt_dis_load[step]
                                        + agent.plan_batt_dis_grid[step]
                                        + agent.plan_batt_dis_lem[step]
                                    ),
                                }
                            )
                        planned_battery = pd.DataFrame(rows)
                        if not planned_battery.empty:
                            fig_battery = go.Figure()
                            fig_battery.add_trace(go.Bar(
                                x=planned_battery["Timestamp"],
                                y=-planned_battery["planned_charge"],
                                name="Planned Charge",
                                marker_color="#1565C0",
                                opacity=0.55,
                            ))
                            fig_battery.add_trace(go.Bar(
                                x=planned_battery["Timestamp"],
                                y=planned_battery["planned_discharge"],
                                name="Planned Discharge",
                                marker_color="#C62828",
                                opacity=0.55,
                            ))
                            fig_battery.update_layout(
                                template="gridon",
                                barmode="relative",
                                xaxis_title="Timestamp",
                                yaxis_title="Planned charge / discharge (kWh)",
                                legend=dict(orientation="h", y=-0.25),
                                height=500,
                            )
                            st.plotly_chart(fig_battery, use_container_width=True, key=f"optimization-member-tuw-battery-{selected_member_id}")
                        else:
                            st.info("No planned battery operation for the selected member/date.")
                    else:
                        st.info("No TUW battery plan found for the selected member.")
                elif not battery_assets:
                    st.info("Selected member has no battery asset.")
                else:
                    st.info("No battery operating-mode data available for the selected member/date.")

with tab_market:
    st.header("3. Market Trading")
    if require_context("EC", "all_states", "all_costs", "bids"):
        context = get_context()
        ec = context["EC"]
        pricing_mechanism = st.selectbox("LEM Pricing Mechanism", ["UP", "AUP"])

        if st.button("Run Market Trading", type="primary"):
            bids = context["bids"]
            tou_bound, fit_bound = tariff_bounds(context["tariff_table"])
            tou_avg, fit_avg = tariff_averages(context["tariff_table"])
            prepared_bids = bids if context.get("bid_source") == "TUW native settlement" else None
            all_lem, market_bids = run_lem_market(
                ec,
                pricing_mechanism,
                fit=fit_bound,
                tou=tou_bound,
                prepared_bids=prepared_bids,
                tariff_table=context["tariff_table"],
            )
            all_lem["step"] = all_lem.groupby("member_id").cumcount()
            all_lem = normalize_lem_results(context["all_states"], all_lem)
            all_states_after_lem = metrics.process_LEM_data(
                context["all_states"],
                all_lem,
                context["all_costs"],
                context["no_intervals"],
                context["tariff_table"],
                None,
            )
            all_states_after_lem = all_states_after_lem[
                all_states_after_lem["Timestamp"].dt.date == context["target_date"]
            ]
            ec_agg_after_lem = metrics.aggregate_EC_states_after_LEM(
                all_states_after_lem,
                context["no_intervals"],
                tou_avg,
                fit_avg,
            )
            ec_lem_metrics = metrics.EC_metrics(ec_agg_after_lem, context["no_intervals"], tou_avg, fit_avg)
            lem_prices = metrics.market_volatility(ec_agg_after_lem, 3, 6, context["no_intervals"])
            set_context(
                all_LEM=all_lem,
                market_bids=market_bids,
                all_states_after_LEM=all_states_after_lem,
                EC_agg_after_LEM=ec_agg_after_lem,
                EC_LEM_metrics=ec_lem_metrics,
                LEM_prices=lem_prices,
            )

        market_context = get_context()
        if market_context.get("EC_agg_after_LEM") is not None and market_context.get("all_LEM") is not None:
            context = get_context()
            ec = context["EC"]
            st.subheader("Traded Quantity")
            fig = Plt.plot_EC_market(context["EC_agg_after_LEM"])
            st.plotly_chart(fig, use_container_width=True, key="step-traded-quantity")

            st.subheader("LEM Pricing")
            tou_avg, fit_avg = tariff_averages(context["tariff_table"])
            fig = Plt.plot_LEM_prices(context["EC_agg_after_LEM"], tou_avg, fit_avg)
            st.plotly_chart(fig, use_container_width=True, key="step-lem-pricing")

            st.subheader("Market Trading Results")
            st.dataframe(context["EC_LEM_metrics"], use_container_width=True)

            st.subheader("Prices Volatility")
            st.dataframe(context["LEM_prices"], use_container_width=True)

            st.subheader("Member Bid and Trade Quantities")
            member_ids = [member.member_id for member in ec.members]
            selected_member_id = st.selectbox(
                "Market member",
                member_ids,
                format_func=str,
                key="market_member_selector",
            )
            member_market = context["all_LEM"][
                (context["all_LEM"]["member_id"] == selected_member_id)
                & (context["all_LEM"]["Timestamp"].dt.date == context["target_date"])
            ].sort_values("Timestamp")

            fig = go.Figure()
            fig.add_trace(go.Scatter(
                x=member_market["Timestamp"],
                y=member_market["bid_quantity"],
                mode="lines+markers",
                name="Bid Quantity",
                line=dict(width=3, color="#EF6C00"),
            ))
            fig.add_trace(go.Scatter(
                x=member_market["Timestamp"],
                y=member_market["traded_deficit"],
                mode="lines+markers",
                name="Traded Deficit",
                line=dict(width=2, color="#C62828"),
            ))
            fig.add_trace(go.Scatter(
                x=member_market["Timestamp"],
                y=member_market["traded_surplus"],
                mode="lines+markers",
                name="Traded Surplus",
                line=dict(width=2, color="#1565C0"),
            ))
            fig.add_trace(go.Scatter(
                x=member_market["Timestamp"],
                y=member_market["traded_quantity"],
                mode="lines+markers",
                name="Traded Total",
                line=dict(width=2, color="#2E7D32"),
            ))
            fig.update_layout(
                template="gridon",
                xaxis_title="Timestamp",
                yaxis_title="kWh",
                legend=dict(orientation="h", y=-0.25),
                height=500,
            )
            st.plotly_chart(fig, use_container_width=True, key=f"market-member-quantities-{selected_member_id}")
