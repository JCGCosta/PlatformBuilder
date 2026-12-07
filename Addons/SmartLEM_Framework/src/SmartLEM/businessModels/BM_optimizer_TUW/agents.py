from mesa import Agent
from .optimizer import optimize_single_household_day_bid_ask

class HouseholdType:
    LOAD_ONLY = 0
    LOAD_PV = 1
    LOAD_PV_BATTERY = 2
    LOAD_BATTERY = 3


class HouseholdAgent(Agent):
    def __init__(self,
                 unique_id,
                 model,
                 agent_type,
                 load_profile,
                 pv_profile=None,
                 battery_capacity_kwh=0.0,
                 battery_q_max_kwh=0.0,
                 battery_eta=1.0,
                 battery_soc_init=0.0,
                 use_optimization=False,
                 day_length=96,
                 household_name=None,
                 allow_battery_grid_charge=None,
                 allow_battery_grid_export=None,
                 allow_battery_lem_trade=None,
                member_objective=None,
                ):

        try:
            super().__init__(unique_id, model)
        except TypeError:
            super().__init__(model)
        self.unique_id = unique_id
        self.household_name = household_name or f"Household_{int(unique_id)+1}"
        self.agent_type = agent_type
        self.load_profile = load_profile
        self.pv_profile = pv_profile if pv_profile is not None else [0.0] * len(load_profile)

        if member_objective is None:
            self.member_objective = None
        else:
            self.member_objective = str(member_objective).strip().lower()
            if self.member_objective not in ("cost", "autarky"):
                raise ValueError(f"Invalid member_objective: {self.member_objective!r}")
        
        self.allow_battery_grid_charge = allow_battery_grid_charge
        self.allow_battery_grid_export = allow_battery_grid_export
        self.allow_battery_lem_trade  = allow_battery_lem_trade

        # Battery parameters 
        self.battery_capacity_kwh = battery_capacity_kwh
        self.battery_q_max_kwh = battery_q_max_kwh
        self.battery_eta = battery_eta
        self.battery_soc = battery_soc_init  # kWh
        self.has_battery = (agent_type in [HouseholdType.LOAD_PV_BATTERY, HouseholdType.LOAD_BATTERY]
                    and battery_capacity_kwh > 0)

        self.battery_charging = 0.0         # kWh
        self.battery_discharging = 0.0      # kWh
        self.battery_charging_lem = 0.0
        self.battery_discharging_lem = 0.0
        self.battery_charging_pv = 0.0
        self.battery_charging_grid = 0.0
        self.battery_discharging_load = 0.0
        self.battery_discharging_grid = 0.0
        self._batt_direct_grid_pre_lem = 0.0
        self._batt_overflow_pre_lem = 0.0
        self.deficit_for_lem = 0.0
        self.pv_surplus_for_trade = 0.0
        self.battery_surplus_for_trade = 0.0

        self.pv_export_lem = 0.0
        self.grid_supply_load = 0.0
        self.grid_feedin_pv = 0.0

        # States per time step (REALIZED)
        self.load_t = 0.0
        self.pv_t = 0.0
        self.self_consumption = 0.0

        # LEM planned-vs-reality inputs
        self.lem_buy_cap = 0.0          # max feasible buy (REALIZED) for this step
        self.lem_sell_cap = 0.0         # max feasible sell (REALIZED) for this step

        # LEM and grid trading (REALIZED)
        self.lem_import = 0.0
        self.lem_import_load = 0.0
        self.lem_export = 0.0
        self.lem_charge_request = 0.0
        self._planned_batt_charge_grid = 0.0

        # net demand is defined AFTER settlement (grid+lem balance)
        self.net_grid_exchange = 0.0
        self.net_lem_exchange = 0.0

        # Planabweichungen (realisiert - geplant)
        self.dev_lem_buy = 0.0
        self.dev_lem_sell = 0.0
        self.dev_batt_ch = 0.0
        self.dev_batt_dis = 0.0
        self.dev_self = 0.0

        # Absolute Planabweichungen
        self.dev_lem_buy_abs = 0.0
        self.dev_lem_sell_abs = 0.0
        self.dev_batt_ch_abs = 0.0
        self.dev_batt_dis_abs = 0.0
        self.dev_self_abs = 0.0

        # costs
        self.price_da = 0.0
        self.price_grid_supply = 0.0
        self.price_grid_feedin = 0.0
        self.price_lem_import = 0.0
        self.price_lem_export = 0.0
        self.cost_lem = 0.0
        self.cost_grid_supply = 0.0
        self.revenue_lem = 0.0
        self.revenue_grid_feedin = 0.0

        self.use_optimization = use_optimization
        self.day_length = day_length

        # Planning arrays (day-ahead plan)
        T = len(load_profile)
        self.plan_batt_ch_pv   = [0.0] * T
        self.plan_batt_ch_grid = [0.0] * T
        self.plan_batt_ch_lem  = [0.0] * T
        self.plan_batt_dis_load = [0.0] * T
        self.plan_batt_dis_grid = [0.0] * T
        self.plan_batt_dis_lem  = [0.0] * T
        self.plan_lem_buy   = [0.0] * T
        self.plan_lem_sell  = [0.0] * T
        self.plan_self = [0.0] * T


    def optimize_schedule_for_day(self, day_start_t):

        foresight_mode = getattr(self.model, "foresight_mode", "historical")

        (
            q_ch_pv_day,
            q_ch_grid_day,
            q_ch_lem_day,
            q_dis_load_day,
            q_dis_grid_day,
            q_dis_lem_day,
            soc_end,
            q_lem_buy_day,
            q_lem_sell_day,
            q_self_day,
        ) = optimize_single_household_day_bid_ask(
            household=self,
            C_DA=self.model.price_da,
            C_grid=self.model.C_grid,
            C_grid_reduced=getattr(self.model, "C_grid_reduced", 0.0),
            day_start_idx=day_start_t,
            n_intervals_day=self.model.day_length,
            lookahead_days=getattr(self.model, "lookahead_days", 2),
            foresight_mode=foresight_mode,   # <- wichtig
            solver_name=getattr(self.model, "solver_name", "gurobi"),
        )

        T_total = len(self.load_profile)
        for k in range(len(q_ch_pv_day)):
            t_global = day_start_t + k
            if t_global < T_total:
                self.plan_batt_ch_pv[t_global]    = q_ch_pv_day[k]
                self.plan_batt_ch_grid[t_global]  = q_ch_grid_day[k]
                self.plan_batt_ch_lem[t_global]   = q_ch_lem_day[k]
                self.plan_batt_dis_load[t_global] = q_dis_load_day[k]
                self.plan_batt_dis_grid[t_global] = q_dis_grid_day[k]
                self.plan_batt_dis_lem[t_global]  = q_dis_lem_day[k]

                # totals (legacy)
                self.plan_lem_buy[t_global]   = q_lem_buy_day[k]
                self.plan_lem_sell[t_global]  = q_lem_sell_day[k]
                self.plan_self[t_global]      = q_self_day[k]


    def step(self):

        t = self.model.t

        allow_grid_export_final = (
            self.allow_battery_grid_export
            if self.allow_battery_grid_export is not None
            else bool(getattr(self.model, "battery_allow_grid_export", True))
        )
        
        allow_grid_charge_final = (
            self.allow_battery_grid_charge
            if self.allow_battery_grid_charge is not None
            else bool(getattr(self.model, "battery_allow_grid_charge", True))
        )

        allow_lem_trade_final = (
            self.allow_battery_lem_trade
            if self.allow_battery_lem_trade is not None
            else bool(getattr(self.model, "battery_allow_lem_trade", True))
        )

        # Reset per-step realized quantities
        self._batt_direct_grid_pre_lem = 0.0
        self._batt_overflow_pre_lem = 0.0

        self.lem_import = 0.0
        self.lem_import_load = 0.0
        self.lem_export = 0.0

        self.grid_supply_load = 0.0
        self.grid_feedin_pv = 0.0
        self.pv_export_lem = 0.0

        self.battery_charging = 0.0
        self.battery_discharging = 0.0
        self.battery_charging_pv = 0.0
        self.battery_charging_grid = 0.0
        self.battery_charging_lem = 0.0
        self.battery_discharging_load = 0.0
        self.battery_discharging_grid = 0.0
        self.battery_discharging_lem = 0.0

        self.lem_charge_request = 0.0
        self._planned_batt_charge_grid = 0.0

        self.cost_lem = 0.0
        self.revenue_lem = 0.0
        self.cost_grid_supply = 0.0
        self.revenue_grid_feedin = 0.0

        self.deficit_for_lem = 0.0
        self.pv_surplus_for_trade = 0.0
        self.battery_surplus_for_trade = 0.0

        # REAL profiles
        load_t = self.load_profile[t]
        pv_t   = self.pv_profile[t] if self.agent_type in [
            HouseholdType.LOAD_PV, HouseholdType.LOAD_PV_BATTERY
        ] else 0.0

        self.load_t = float(load_t)
        self.pv_t   = float(pv_t)

        # Priority 1: self-consumption (REAL)
        self.self_consumption = min(self.load_t, self.pv_t)

        # Residual after self-consumption (load deficit and PV surplus)
        deficit_load = max(0.0, self.load_t - self.pv_t)
        pv_surplus = max(0.0, self.pv_t - self.load_t)

        # We'll keep PV remainder for trading separate (PV-only), and battery export potential separate.
        pv_rem = pv_surplus

        q_dis_total = 0.0

        # Priority 2: battery (REALIZATION)
        ch_lem = 0.0
        real_dis_grid = 0.0
        real_dis_lem_offer = 0.0
        real_dis_load = 0.0

        if self.has_battery:
            eta = self.battery_eta if self.battery_eta and self.battery_eta > 0 else 1.0
            pmax = self.battery_q_max_kwh if self.battery_q_max_kwh and self.battery_q_max_kwh > 0 else float("inf")

            if not self.use_optimization:
                raise ValueError("Set use_optimization=True.")
            
            # Split setpoints from optimizer
            ch_pv_sp   = max(0.0, self.plan_batt_ch_pv[t])   if t < len(self.plan_batt_ch_pv)   else 0.0
            ch_grid_sp = max(0.0, self.plan_batt_ch_grid[t]) if t < len(self.plan_batt_ch_grid) else 0.0
            ch_lem_sp  = max(0.0, self.plan_batt_ch_lem[t])  if t < len(self.plan_batt_ch_lem)  else 0.0
            dis_load_sp = max(0.0, self.plan_batt_dis_load[t]) if t < len(self.plan_batt_dis_load) else 0.0
            dis_grid_sp = max(0.0, self.plan_batt_dis_grid[t]) if t < len(self.plan_batt_dis_grid) else 0.0
            dis_lem_sp = max(0.0, self.plan_batt_dis_lem[t]) if t < len(self.plan_batt_dis_lem) else 0.0

            planned_charge_total = ch_pv_sp + ch_grid_sp + ch_lem_sp
            planned_dis_total = dis_load_sp + dis_grid_sp + dis_lem_sp

            if planned_charge_total > 1e-12 and planned_dis_total > 1e-12:
                if planned_dis_total >= planned_charge_total:
                    ch_pv_sp = 0.0
                    ch_grid_sp = 0.0
                    ch_lem_sp = 0.0
                else:
                    dis_load_sp = 0.0
                    dis_grid_sp = 0.0
                    dis_lem_sp = 0.0

            dis_grid = 0.0
            dis_lem = 0.0
            overflow = 0.0
            q_dis_total = 0.0

            if not allow_grid_charge_final:
                ch_grid_sp = 0.0
            if not allow_grid_export_final:
                dis_grid_sp = 0.0
            if not allow_lem_trade_final:
                ch_lem_sp = 0.0
                dis_lem_sp = 0.0

            # --- Discharge (split) ---
            # Only load/grid discharge is physically realized before LEM clearing.
            desired_dis_physical = dis_load_sp + dis_grid_sp

            dis_load = 0.0
            dis_grid = 0.0
            cover = 0.0
            overflow = 0.0

            if desired_dis_physical > 1e-12:
                max_from_soc = self.battery_soc * eta
                dis_total_physical = min(desired_dis_physical, max_from_soc, pmax)
                scale_phys = dis_total_physical / desired_dis_physical if desired_dis_physical > 0 else 0.0

                dis_load = dis_load_sp * scale_phys
                dis_grid = dis_grid_sp * scale_phys

                # SOC only reduced for physically realized pre-clearing discharge
                self.battery_soc = max(0.0, self.battery_soc - (dis_total_physical / eta))

                # Discharge-to-load covers remaining load deficit first; overflow becomes export potential
                cover = min(deficit_load, dis_load)
                deficit_load -= cover
                overflow = max(0.0, dis_load - cover)

                if (not allow_grid_export_final) and overflow > 0:
                    overflow = 0.0
                    dis_load = cover

            real_dis_load = cover
            real_dis_grid = dis_grid + (overflow if allow_grid_export_final else 0.0)
            self._batt_direct_grid_pre_lem = dis_grid if allow_grid_export_final else 0.0
            self._batt_overflow_pre_lem = overflow if allow_grid_export_final else 0.0

            # LEM discharge is only offered, not yet physically realized
            remaining_dis_power = max(0.0, pmax - (dis_load + dis_grid))
            remaining_from_soc = max(0.0, self.battery_soc * eta)
            real_dis_lem_offer = min(dis_lem_sp, remaining_dis_power, remaining_from_soc)

            q_dis_total = real_dis_load + real_dis_grid

            max_to_soc = (self.battery_capacity_kwh - self.battery_soc) / eta
            ch_cap = min(max_to_soc, pmax)

            ch_pv = 0.0
            ch_grid = 0.0
            ch_lem = 0.0

            # 1) PV -> Battery zuerst realisieren
            if ch_cap > 1e-12:
                ch_pv = min(ch_pv_sp, ch_cap, max(0.0, pv_rem))

            if ch_pv > 0:
                self.battery_soc = min(
                    self.battery_capacity_kwh,
                    self.battery_soc + eta * ch_pv
                )
                pv_rem -= ch_pv
                ch_cap -= ch_pv

            # 2) LEM -> Battery nur als Request vormerken (noch nicht realisieren)
            if ch_cap > 1e-12:
                ch_lem = min(ch_lem_sp, ch_cap)
            else:
                ch_lem = 0.0

            self.lem_charge_request = ch_lem
            ch_cap -= ch_lem

            # 3) Grid -> Battery ebenfalls nur vormerken; Realisierung erst nach LEM-Clearing
            if allow_grid_charge_final and ch_cap > 1e-12:
                ch_grid = min(ch_grid_sp, ch_cap)
            else:
                ch_grid = 0.0

            self._planned_batt_charge_grid = ch_grid

            self.battery_charging_pv = ch_pv
            self.battery_charging_grid = 0.0
            self.battery_charging_lem = 0.0

            self.battery_discharging_load = max(0.0, real_dis_load)
            self.battery_discharging_grid = max(0.0, real_dis_grid)
            self.battery_discharging_lem  = 0.0

            self.battery_discharging = (
                self.battery_discharging_load
                + self.battery_discharging_grid
                + self.battery_discharging_lem
            )

            q_dis_total = self.battery_discharging

        # Totals (pre-LEM: nur PV-Ladung ist bereits realisiert;
        # LEM- und Grid-Ladung werden erst nach dem LEM-Clearing finalisiert)
        self.battery_charging = self.battery_charging_pv
        self.battery_discharging = q_dis_total

        self.deficit_for_lem = max(0.0, deficit_load)
        self.pv_surplus_for_trade = max(0.0, pv_rem)

        # echtes Batterie-Angebot für LEM = geplanter/physisch machbarer dis_lem-Pfad
        self.battery_surplus_for_trade = max(0.0, real_dis_lem_offer)

        # Priority 3: LEM caps
        self.lem_buy_cap = self.deficit_for_lem + self.lem_charge_request
        self.lem_sell_cap = self.pv_surplus_for_trade + self.battery_surplus_for_trade

        self.grid_supply_load = max(0.0, deficit_load)


    def settle_after_lem(self, lem_import, lem_export):

        self.lem_import = float(max(0.0, lem_import))
        self.lem_export = float(max(0.0, lem_export))

        # --- Split LEM import into load and battery ---
        lem_to_load = min(self.deficit_for_lem, self.lem_import)
        lem_to_battery_raw = max(0.0, self.lem_import - lem_to_load)

        eta = self.battery_eta if self.battery_eta and self.battery_eta > 0 else 1.0
        pmax = self.battery_q_max_kwh if self.battery_q_max_kwh and self.battery_q_max_kwh > 0 else float("inf")

        if self.has_battery:
            max_to_soc = max(0.0, (self.battery_capacity_kwh - self.battery_soc) / eta)
        else:
            max_to_soc = 0.0

        lem_to_battery = min(lem_to_battery_raw, max_to_soc, pmax)

        self.lem_import_load = lem_to_load
        self.battery_charging_lem = lem_to_battery
        self.lem_import = self.lem_import_load + self.battery_charging_lem

        # 1) Erst LEM -> Battery realisieren
        if self.has_battery and lem_to_battery > 0.0:
            self.battery_soc = min(
                self.battery_capacity_kwh,
                self.battery_soc + eta * lem_to_battery
            )

        # 2) Danach Grid -> Battery mit verbleibender Restkapazität realisieren
        planned_grid_charge = float(getattr(self, "_planned_batt_charge_grid", 0.0))

        remaining_charge_power = max(0.0, pmax - self.battery_charging_lem)

        if self.has_battery and planned_grid_charge > 0.0:
            max_to_soc_after_lem = max(
                0.0,
                (self.battery_capacity_kwh - self.battery_soc) / eta
            )
            real_grid_charge = min(
                planned_grid_charge,
                max_to_soc_after_lem,
                remaining_charge_power
            )
        else:
            real_grid_charge = 0.0

        self.battery_charging_grid = real_grid_charge

        if self.has_battery and real_grid_charge > 0.0:
            self.battery_soc = min(
                self.battery_capacity_kwh,
                self.battery_soc + eta * real_grid_charge
            )


        remaining_deficit_load = max(0.0, self.deficit_for_lem - lem_to_load)

        # --- Split LEM export PV-first, then battery ---
        pv_to_lem = min(self.pv_surplus_for_trade, self.lem_export)
        batt_to_lem = min(self.battery_surplus_for_trade, max(0.0, self.lem_export - pv_to_lem))
       
        self.pv_export_lem = pv_to_lem
        self.battery_discharging_lem = batt_to_lem

        if self.has_battery and batt_to_lem > 1e-12:
            self.battery_soc = max(
                0.0,
                self.battery_soc - (batt_to_lem / eta)
            )

        self.battery_discharging_grid = (
            max(0.0, getattr(self, "_batt_direct_grid_pre_lem", 0.0))
            + max(0.0, getattr(self, "_batt_overflow_pre_lem", 0.0))
        )
      
        pv_rem_after_lem = max(0.0, self.pv_surplus_for_trade - pv_to_lem)

        # --- Grid settlement (split) ---
        self.grid_supply_load = remaining_deficit_load
        self.grid_feedin_pv = pv_rem_after_lem

        # Aggregate for backward compatibility
        grid_supply_t = self.grid_supply_load + self.battery_charging_grid
        grid_feedin_t = self.grid_feedin_pv + self.battery_discharging_grid
        self.net_grid_exchange = grid_supply_t - grid_feedin_t
        self.net_lem_exchange = self.lem_import - self.lem_export

        self.battery_charging = (
            self.battery_charging_pv
            + self.battery_charging_grid
            + self.battery_charging_lem
        )

        self.battery_discharging = (
            self.battery_discharging_load
            + self.battery_discharging_grid
            + self.battery_discharging_lem
        )
        
        t = self.model.t

        plan_lem_buy_t = self.plan_lem_buy[t] if t < len(self.plan_lem_buy) else 0.0
        plan_lem_sell_t = self.plan_lem_sell[t] if t < len(self.plan_lem_sell) else 0.0
        plan_self_t = self.plan_self[t] if t < len(self.plan_self) else 0.0

        plan_batt_ch_t = (
            (self.plan_batt_ch_pv[t] if t < len(self.plan_batt_ch_pv) else 0.0)
            + (self.plan_batt_ch_grid[t] if t < len(self.plan_batt_ch_grid) else 0.0)
            + (self.plan_batt_ch_lem[t] if t < len(self.plan_batt_ch_lem) else 0.0)
        )

        plan_batt_dis_t = (
            (self.plan_batt_dis_load[t] if t < len(self.plan_batt_dis_load) else 0.0)
            + (self.plan_batt_dis_grid[t] if t < len(self.plan_batt_dis_grid) else 0.0)
            + (self.plan_batt_dis_lem[t] if t < len(self.plan_batt_dis_lem) else 0.0)
        )

        self.dev_lem_buy = self.lem_import - plan_lem_buy_t
        self.dev_lem_sell = self.lem_export - plan_lem_sell_t
        self.dev_batt_ch = self.battery_charging - plan_batt_ch_t
        self.dev_batt_dis = self.battery_discharging - plan_batt_dis_t
        self.dev_self = self.self_consumption - plan_self_t

        self.dev_lem_buy_abs = abs(self.dev_lem_buy)
        self.dev_lem_sell_abs = abs(self.dev_lem_sell)
        self.dev_batt_ch_abs = abs(self.dev_batt_ch)
        self.dev_batt_dis_abs = abs(self.dev_batt_dis)
        self.dev_self_abs = abs(self.dev_self)
