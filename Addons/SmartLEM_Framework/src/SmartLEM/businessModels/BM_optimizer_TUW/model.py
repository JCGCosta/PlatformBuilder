from __future__ import annotations

from mesa import Model
from mesa.datacollection import DataCollector

from ..mesa_compat import RandomActivation
from .agents import HouseholdAgent, HouseholdType
from .optimizer import optimize_community_day_bid_ask
import numpy as np
import os
from datetime import datetime, timedelta
import pandas as pd


def build_price_profiles(da_prices: np.ndarray, C_grid: float, C_grid_reduced: float):
    """
    Prices in ct/kWh:
      - Grid supply: DA + C_grid
      - Grid feed-in: DA
      - LEM import:  DA + (C_grid + C_grid_reduced)/2
      - LEM export:  DA + (C_grid - C_grid_reduced)/2
    """
    price_gridsupply = da_prices + C_grid
    price_feedin     = da_prices.copy()
    price_lem_import = da_prices + ((C_grid + C_grid_reduced)) / 2
    price_lem_export = da_prices + ((C_grid - C_grid_reduced)) / 2
    return price_gridsupply, price_feedin, price_lem_import, price_lem_export


def _pick_flag(flag, i, default=True):
    if flag is None:
        return default
    # per-agent list / array
    if isinstance(flag, (list, tuple, np.ndarray)):
        return bool(flag[i])
    # global bool
    return bool(flag)


class EnergyCommunityModel(Model):
    def __init__(
        self,
        load_profiles,
        pv_profiles,
        agent_types,
        price_da,
        price_gridsupply,
        price_feedin,
        price_lem_import,
        price_lem_export,
        *,
        dt_hours=0.25,
        battery_capacities=None,
        battery_q_maxs=None,
        battery_etas=None,
        battery_soc_inits=None,
        use_optimization=True,
        day_length=None,
        foresight_mode="historical",
        lookahead_days=2,
        optimization_mode="decentral",
        solver_name="gurobi",
        household_names=None,
        # Battery interaction flags (can be bool or list/array per agent)
        battery_allow_grid_charge=True,
        battery_allow_grid_export=True,
        battery_allow_lem_trade=True,
        # costs (used by optimizer)
        C_grid: float = 0.0,
        C_grid_reduced: float = 0.0,
        member_objectives=None,
        community_objective="cost",
    ):
        super().__init__()

        self.battery_allow_grid_charge = battery_allow_grid_charge
        self.battery_allow_grid_export = battery_allow_grid_export
        self.battery_allow_lem_trade = battery_allow_lem_trade

        self.optimization_mode = str(optimization_mode).strip().lower()
        if self.optimization_mode not in ("central", "decentral"):
            raise ValueError("optimization_mode must be 'central' or 'decentral'")

        if self.optimization_mode == "central":
            if community_objective is None:
                raise ValueError("community_objective must be explicitly set for central mode")

            self.community_objective = str(community_objective).strip().lower()
            if self.community_objective not in ("cost", "autarky"):
                raise ValueError("community_objective must be 'cost' or 'autarky' for central mode")
        else:
            self.community_objective = None

        self.num_agents = len(load_profiles)  
        self.schedule = RandomActivation(self)

        # prices time series
        self.price_da = price_da
        self.price_gridsupply = price_gridsupply
        self.price_feedin = price_feedin
        self.price_lem_import = price_lem_import
        self.price_lem_export = price_lem_export

        self.T = len(price_gridsupply)
        self.dt_hours = dt_hours
        if day_length is None:
            self.day_length = int(round(24 / dt_hours))
        else:
            self.day_length = day_length
        self.t = 0
        self.use_optimization = use_optimization

        # optimizer parameters
        self.C_grid = float(C_grid)
        self.C_grid_reduced = float(C_grid_reduced)
        self.foresight_mode = str(foresight_mode).strip().lower()  
        self.lookahead_days = lookahead_days
        self.solver_name = solver_name

        if self.optimization_mode == "decentral":
            if member_objectives is None:
                raise ValueError("member_objectives must be explicitly provided for decentral mode")

            if len(member_objectives) != self.num_agents:
                raise ValueError(
                    f"member_objectives length mismatch: expected {self.num_agents}, got {len(member_objectives)}"
                )

            member_objectives = [None if obj is None else str(obj).strip().lower() for obj in member_objectives]
            invalid = [obj for obj in member_objectives if obj not in ("cost", "autarky")]
            if invalid:
                raise ValueError(f"Invalid member_objectives for decentral mode: {invalid}")
        else:
            member_objectives = [None] * self.num_agents

        # Default battery params
        battery_capacities = battery_capacities if battery_capacities is not None else [0.0] * self.num_agents
        battery_q_maxs = battery_q_maxs if battery_q_maxs is not None else [0.0] * self.num_agents
        battery_etas = battery_etas if battery_etas is not None else [1.0] * self.num_agents
        battery_soc_inits = battery_soc_inits if battery_soc_inits is not None else [0.0] * self.num_agents

        # Build agents
        for i, a_type in enumerate(agent_types):
            load = load_profiles[i]
            pv = pv_profiles[i] if a_type in [HouseholdType.LOAD_PV, HouseholdType.LOAD_PV_BATTERY] else None

            has_batt_type = a_type in [HouseholdType.LOAD_PV_BATTERY, HouseholdType.LOAD_BATTERY]
            cap = battery_capacities[i] if has_batt_type else 0.0
            p_max_kw = battery_q_maxs[i] if has_batt_type else 0.0

            # convert kW → kWh per timestep
            q_max = p_max_kw * self.dt_hours

            eta = battery_etas[i] if has_batt_type else 1.0
            soc0 = battery_soc_inits[i] if has_batt_type else 0.0

            agent = HouseholdAgent(
                i,
                self,
                a_type,
                load,
                pv_profile=pv,
                battery_capacity_kwh=cap,
                battery_q_max_kwh=q_max,
                battery_eta=eta,
                battery_soc_init=soc0,
                use_optimization=use_optimization,
                day_length=self.day_length,
                household_name=(
                    household_names[i]
                    if household_names is not None and i < len(household_names)
                    else None
                ),
                allow_battery_grid_charge=_pick_flag(self.battery_allow_grid_charge, i, True),
                allow_battery_grid_export=_pick_flag(self.battery_allow_grid_export, i, True),
                allow_battery_lem_trade=_pick_flag(self.battery_allow_lem_trade, i, True),
                member_objective=member_objectives[i],
            )
            self.schedule.add(agent)

        self.datacollector = DataCollector(
            model_reporters={
                "Total_LEM_Import": lambda m: sum(a.lem_import for a in m.schedule.agents),
                "Total_LEM_Export": lambda m: sum(a.lem_export for a in m.schedule.agents),
                "Total_Grid_Supply": lambda m: sum(
                        getattr(a, "grid_supply_load", 0.0) + getattr(a, "battery_charging_grid", 0.0)
                        for a in m.schedule.agents
                ),
                "Total_Grid_Feedin": lambda m: sum(
                    getattr(a, "grid_feedin_pv", 0.0)
                    + getattr(a, "battery_discharging_grid", 0.0)
                    for a in m.schedule.agents
                ),
                "Total_Self_Consumption": lambda m: sum(a.self_consumption for a in m.schedule.agents),
                "Total_Abs_Dev_LEM_Buy": lambda m: sum(getattr(a, "dev_lem_buy_abs", 0.0) for a in m.schedule.agents),
                "Total_Abs_Dev_LEM_Sell": lambda m: sum(getattr(a, "dev_lem_sell_abs", 0.0) for a in m.schedule.agents),
                "Total_Abs_Dev_Batt_Charge": lambda m: sum(getattr(a, "dev_batt_ch_abs", 0.0) for a in m.schedule.agents),
                "Total_Abs_Dev_Batt_Discharge": lambda m: sum(getattr(a, "dev_batt_dis_abs", 0.0) for a in m.schedule.agents),
                "Total_Abs_Dev_Self": lambda m: sum(getattr(a, "dev_self_abs", 0.0) for a in m.schedule.agents),
            },
            
            agent_reporters={
                "Household": lambda a: getattr(a, "household_name", f"Household_{int(a.unique_id)+1}"),
                "Household_Type": lambda a: int(a.agent_type),
                "Net_Grid_Exchange": lambda a: getattr(a, "net_grid_exchange", 0.0),
                "Net_LEM_Exchange": lambda a: getattr(a, "net_lem_exchange", 0.0),
                "LEM_Import": lambda a: a.lem_import,
                "LEM_Export": lambda a: a.lem_export,
                "Cost_Grid_Supply": lambda a: a.cost_grid_supply,
                "Revenue_Grid_Feedin": lambda a: a.revenue_grid_feedin,
                "Cost_LEM_Import": lambda a: a.cost_lem,
                "Revenue_LEM_Export": lambda a: a.revenue_lem,
                "DA_Price": lambda a: a.price_da,
                "Grid_Supply": lambda a: getattr(a, "grid_supply_load", 0.0) + getattr(a, "battery_charging_grid", 0.0),
                "Grid_Feedin": lambda a: (
                    getattr(a, "grid_feedin_pv", 0.0)
                    + getattr(a, "battery_discharging_grid", 0.0)
                ),
                "Grid_Supply_kW": lambda a: (
                    (getattr(a, "grid_supply_load", 0.0) + getattr(a, "battery_charging_grid", 0.0))
                    / max(a.model.dt_hours, 1e-12)
                ),
                "Grid_Feedin_kW": lambda a: (
                    (getattr(a, "grid_feedin_pv", 0.0) + getattr(a, "battery_discharging_grid", 0.0))
                    / max(a.model.dt_hours, 1e-12)
                ),
                "Grid_Supply_Load": lambda a: getattr(a, "grid_supply_load", 0.0),
                "Grid_Feedin_PV": lambda a: getattr(a, "grid_feedin_pv", 0.0),
                "PV_Export_LEM": lambda a: getattr(a, "pv_export_lem", 0.0),
                "Battery_SOC": lambda a: getattr(a, "battery_soc", 0.0),
                "Battery_Capacity_kWh": lambda a: getattr(a, "battery_capacity_kwh", 0.0),
                "Battery_Charging": lambda a: getattr(a, "battery_charging", 0.0),
                "Battery_Charging_PV": lambda a: getattr(a, "battery_charging_pv", 0.0),
                "Battery_Charging_Grid": lambda a: getattr(a, "battery_charging_grid", 0.0),
                "Battery_Charging_LEM": lambda a: getattr(a, "battery_charging_lem", 0.0),
                "LEM_Import_Load": lambda a: getattr(a, "lem_import_load", 0.0),
                "Battery_Discharging": lambda a: getattr(a, "battery_discharging", 0.0),
                "Battery_Discharging_Load": lambda a: getattr(a, "battery_discharging_load", 0.0),
                "Battery_Discharging_Grid": lambda a: getattr(a, "battery_discharging_grid", 0.0),
                "Battery_Discharging_LEM": lambda a: getattr(a, "battery_discharging_lem", 0.0),
                "Load": lambda a: a.load_t,
                "PV_Generation": lambda a: a.pv_t,
                "Residual_Load_kW": lambda a: (
                    max(0.0, a.load_t - a.pv_t) / a.model.dt_hours
                    if a.model.dt_hours > 0 else 0.0
                ),
                "Self_Consumption": lambda a: a.self_consumption,
                "Price_Grid_Supply": lambda a: a.price_grid_supply,
                "Price_Grid_Feedin": lambda a: a.price_grid_feedin,
                "Price_LEM_Import": lambda a: a.price_lem_import,
                "Price_LEM_Export": lambda a: a.price_lem_export,
                "Dev_LEM_Buy": lambda a: getattr(a, "dev_lem_buy", 0.0),
                "Dev_LEM_Sell": lambda a: getattr(a, "dev_lem_sell", 0.0),
                "Dev_Batt_Charge": lambda a: getattr(a, "dev_batt_ch", 0.0),
                "Dev_Batt_Discharge": lambda a: getattr(a, "dev_batt_dis", 0.0),
                "Dev_Self": lambda a: getattr(a, "dev_self", 0.0),
                "Dev_LEM_Buy_Abs": lambda a: getattr(a, "dev_lem_buy_abs", 0.0),
                "Dev_LEM_Sell_Abs": lambda a: getattr(a, "dev_lem_sell_abs", 0.0),
                "Dev_Batt_Charge_Abs": lambda a: getattr(a, "dev_batt_ch_abs", 0.0),
                "Dev_Batt_Discharge_Abs": lambda a: getattr(a, "dev_batt_dis_abs", 0.0),
                "Dev_Self_Abs": lambda a: getattr(a, "dev_self_abs", 0.0),
            },
        )

    def run_central_planning(self, day_start_t: int):
        agents = [a for a in self.schedule.agents if isinstance(a, HouseholdAgent) and a.use_optimization]

        out = optimize_community_day_bid_ask(
            agents=agents,
            C_DA=self.price_da,
            C_grid=self.C_grid,
            C_grid_reduced=getattr(self, "C_grid_reduced", 0.0),
            day_start_idx=day_start_t,
            n_intervals_day=self.day_length,
            lookahead_days=getattr(self, "lookahead_days", 2),
            foresight_mode=self.foresight_mode,
            solver_name=getattr(self, "solver_name", "gurobi"),
            community_objective=self.community_objective,
        )

        # out liefert pro agent_id arrays für den Tag/horizon – hier in die Plan-Arrays schreiben
        T_total = self.T
        for a in agents:
            aid = int(a.unique_id)
            day = out[aid]  # dict mit arrays

            for k in range(min(self.day_length, len(day["q_ch_pv"]))):
                t_global = day_start_t + k
                if t_global >= T_total:
                    break

                a.plan_batt_ch_pv[t_global]    = day["q_ch_pv"][k]
                a.plan_batt_ch_grid[t_global]  = day["q_ch_grid"][k]
                a.plan_batt_ch_lem[t_global]   = day["q_ch_lem"][k]
                a.plan_batt_dis_load[t_global] = day["q_dis_load"][k]
                a.plan_batt_dis_grid[t_global] = day["q_dis_grid"][k]
                a.plan_batt_dis_lem[t_global]  = day["q_dis_lem"][k]

                a.plan_lem_buy[t_global]  = day["q_lem_buy"][k]
                a.plan_lem_sell[t_global] = day["q_lem_sell"][k]
                a.plan_self[t_global]     = day["q_self"][k]
    
    def clear_LEM_follow_plan(self, use_caps=True):
        agents = [a for a in self.schedule.agents if isinstance(a, HouseholdAgent)]
        t = self.t

        plan_buy = np.array([
            max(0.0, a.plan_lem_buy[t]) if t < len(a.plan_lem_buy) else 0.0
            for a in agents
        ], dtype=float)

        plan_sell = np.array([
            max(0.0, a.plan_lem_sell[t]) if t < len(a.plan_lem_sell) else 0.0
            for a in agents
        ], dtype=float)

        if use_caps:
            buy_caps = np.array([max(0.0, a.lem_buy_cap) for a in agents], dtype=float)
            sell_caps = np.array([max(0.0, a.lem_sell_cap) for a in agents], dtype=float)

            target_buy = np.minimum(plan_buy, buy_caps)
            target_sell = np.minimum(plan_sell, sell_caps)
        else:
            # Perfect central: Plan direkt umsetzen
            target_buy = plan_buy.copy()
            target_sell = plan_sell.copy()

        sum_buy = float(target_buy.sum())
        sum_sell = float(target_sell.sum())

        # Marktbilanz erzwingen
        if min(sum_buy, sum_sell) <= 1e-12:
            alloc_buy = np.zeros_like(target_buy)
            alloc_sell = np.zeros_like(target_sell)

        elif sum_buy > sum_sell:
            alloc_buy = target_buy * (sum_sell / sum_buy)
            alloc_sell = target_sell

        elif sum_sell > sum_buy:
            alloc_sell = target_sell * (sum_buy / sum_sell)
            alloc_buy = target_buy

        else:
            alloc_buy = target_buy
            alloc_sell = target_sell

        for a, qb, qs in zip(agents, alloc_buy, alloc_sell):
            a.lem_import = float(qb)
            a.lem_export = float(qs)
    
    def step(self):
        if self.t >= self.T:
            return
        
        if self.use_optimization:
        # daily rolling re-optimization for both modes
            if self.t % self.day_length == 0:
                if self.optimization_mode == "central":
                    self.run_central_planning(self.t)
                else:
                    for a in self.schedule.agents:
                        if isinstance(a, HouseholdAgent) and a.use_optimization:
                            a.optimize_schedule_for_day(self.t)

        # 1) PRE-CLEARING agent steps (realize self-consumption, caps, weights)
        self.schedule.step()

        # 2) LEM clearing
        if self.optimization_mode == "central":

            if self.foresight_mode == "perfect":
                # direkter Planvollzug
                self.clear_LEM_follow_plan(use_caps=False)

            else:
                # Forecast-basierter Plan mit Realitätsabgleich
                self.clear_LEM_follow_plan(use_caps=True)

        else:
            # decentral: immer plan-nah + Caps
            self.clear_LEM_follow_plan(use_caps=True)

        # 3) POST-CLEARING settlement per agent: grid rest + costs
        t = self.t
        t_price = min(t, self.T - 1)

        p_gridsupply = self.price_gridsupply[t_price]
        p_feedin = self.price_feedin[t_price]
        p_da = self.price_da[t_price]
        p_lem_import = self.price_lem_import[t_price]
        p_lem_export = self.price_lem_export[t_price]

        for a in self.schedule.agents:
            a.settle_after_lem(a.lem_import, a.lem_export)

            # LEM cost / revenue
            a.cost_lem = (a.lem_import_load + a.battery_charging_lem) * p_lem_import
            a.revenue_lem = a.lem_export * p_lem_export if a.lem_export > 0 else 0.0

            # Grid cost / revenue
            grid_supply_t = getattr(a, "grid_supply_load", 0.0) + getattr(a, "battery_charging_grid", 0.0)
            grid_feedin_t = (
                getattr(a, "grid_feedin_pv", 0.0)
                + getattr(a, "battery_discharging_grid", 0.0)
            )
            
            a.cost_grid_supply = grid_supply_t * p_gridsupply if grid_supply_t > 0 else 0.0
            a.revenue_grid_feedin = grid_feedin_t * p_feedin if grid_feedin_t > 0 else 0.0

            # Prices in agent (for export/reporting)
            a.price_da = p_da
            a.price_grid_supply = p_gridsupply
            a.price_grid_feedin = p_feedin
            a.price_lem_import = p_lem_import
            a.price_lem_export = p_lem_export

        self.datacollector.collect(self)
        self.t += 1

    def export_real_agents_csv(self, output_dir_main, filename="real_agents.csv", start_date="01-01"):
        agents_df = self.datacollector.get_agent_vars_dataframe()
        # Guard: no data collected
        if agents_df is None or len(agents_df) == 0:
            raise ValueError(
                "No agent data collected. Most likely model.T == 0 (empty price/profile series) "
                "or model.step() never reached datacollector.collect(self)."
            )

        # If Step exists as column, coerce to numeric
        if "Step" in agents_df.columns:
            agents_df["Step"] = pd.to_numeric(agents_df["Step"], errors="coerce")
            agents_df = agents_df.dropna(subset=["Step"]).copy()
        agents_out = agents_df.reset_index().copy()  # Step, AgentID, ...

        day_length = self.day_length
        dt_minutes = int(round(self.dt_hours * 60))

        agents_out["Day"] = (agents_out["Step"] // day_length) + 1

        if len(start_date) == 5:  # "MM-DD"
            start_dt = datetime.strptime("2021-" + start_date, "%Y-%m-%d")
        else:  # "YYYY-MM-DD"
            start_dt = datetime.strptime(start_date, "%Y-%m-%d")

        agents_out["Key (no year)"] = agents_out["Step"].apply(
            lambda s: (start_dt + timedelta(minutes=(int(s)) * dt_minutes)).strftime("%m-%d %H:%M")
        )

        rename_map = {
            "Household_Type": "Household Type",
            "Load": "Load",
            "PV_Generation": "PV generation",
            "Grid_Supply_kW": "Grid Supply kW",
            "Grid_Feedin_kW": "Grid Feedin kW",
            "Residual_Load_kW": "Residual Load kW",
            "Self_Consumption": "Self Consumption",
            "Grid_Supply_Load": "Grid Supply Load",
            "Grid_Feedin_PV": "Grid Feedin PV",
            "LEM_Import": "LEM Import",
            "LEM_Export": "LEM Export",
            "PV_Export_LEM": "PV Export LEM",
            "Battery_Capacity_kWh": "Battery Capacity kWh",
            "Battery_SOC": "SOC",
            "Battery_Charging_PV": "Charging battery PV",
            "Battery_Charging_Grid": "Charging battery Grid",
            "Battery_Charging_LEM": "Charging battery LEM",
            "LEM_Import_Load": "LEM Import Load",
            "Battery_Discharging_Grid": "Discharging battery Grid",
            "Battery_Discharging_Load": "Discharging battery Load",
            "Battery_Discharging_LEM": "Discharging battery LEM",
            "DA_Price": "Day-Ahead price (ct/kWh)",
            "Price_LEM_Export": "LEM selling price (ct/kWh)",
            "Price_LEM_Import": "LEM buying price (ct/kWh)",
        }
        agents_out = agents_out.rename(columns=rename_map)

        type_map = {0: "LOAD_ONLY", 1: "LOAD_PV", 2: "LOAD_PV_BATTERY", 3: "LOAD_BATTERY"}
        agents_out["Household Type Name"] = agents_out["Household Type"].map(type_map)
      
        cols = [
            "Key (no year)", "Day", "Household", "Household Type", "Household Type Name",
            "Load", "PV generation",
            "Grid Supply kW", "Grid Feedin kW",
            "Residual Load kW",
            "Self Consumption",
            "Grid Supply Load", 
            "Grid Feedin PV", 
            "LEM Import", "LEM Export", "LEM Import Load", "PV Export LEM", "Battery Capacity kWh",
            "SOC",
            "Charging battery PV", "Charging battery Grid", "Charging battery LEM",
            "Discharging battery Grid", "Discharging battery Load", "Discharging battery LEM",
            "Day-Ahead price (ct/kWh)",
            "LEM selling price (ct/kWh)",
            "LEM buying price (ct/kWh)",
        ]
        agents_out = agents_out[cols]

        os.makedirs(output_dir_main, exist_ok=True)
        out_path = os.path.join(output_dir_main, filename)
        agents_out.to_csv(out_path, index=False)
        print("Saved:", out_path)

