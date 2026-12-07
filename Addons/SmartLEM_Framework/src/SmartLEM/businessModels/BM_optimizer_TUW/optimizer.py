from pyomo.environ import (
    ConcreteModel, RangeSet, Var, NonNegativeReals, Constraint,
    Objective, minimize, SolverFactory, value
)
from pyomo.opt import SolverStatus, TerminationCondition
import numpy as np

def optimize_single_household_day_bid_ask(
    household,
    C_DA,
    C_grid,
    C_grid_reduced,
    day_start_idx,
    n_intervals_day,
    foresight_mode="historical",
    lookahead_days=2,
    q_lem_buy_clear=None,
    q_lem_sell_clear=None,
    solver_name="gurobi",
    return_full = False,
):

    T_total = len(household.load_profile)
    days_remaining_intervals = max(0, T_total - day_start_idx)
    max_days_remaining = int(np.ceil(days_remaining_intervals / n_intervals_day))
    foresight_mode = str(foresight_mode).strip().lower()
    if foresight_mode not in ("historical", "perfect"):
        raise ValueError(f"Invalid foresight_mode: {foresight_mode!r}")

    actual_lookahead = min(lookahead_days, max_days_remaining)

    t_curr_start = day_start_idx
    t_curr_end   = min(day_start_idx + n_intervals_day, T_total)

    t0 = day_start_idx
    t1 = min(day_start_idx + actual_lookahead * n_intervals_day, T_total)

    N_total = t1 - t0
    if N_total <= 0 or t_curr_end <= t_curr_start:
        has_batt = bool(getattr(household, "has_battery", False))
        soc0 = float(getattr(household, "battery_soc", 0.0)) if has_batt else 0.0
        if return_full:
            out = {
                "q_ch_pv": [0.0]*N_total,
                "q_ch_grid": [0.0]*N_total,
                "q_ch_lem": [0.0]*N_total,

                "q_dis_load": [0.0]*N_total,
                "q_dis_grid": [0.0]*N_total,
                "q_dis_lem": [0.0]*N_total,

                "q_self": [0.0]*N_total,
                "q_grid_sup": [0.0]*N_total,
                "q_grid_sup_load": [0.0]*N_total,

                "q_lem_buy": [0.0]*N_total,
                "q_lem_buy_load": [0.0]*N_total,
                "q_lem_buy_batt": [0.0]*N_total,

                "q_grid_feed": [0.0]*N_total,
                "q_grid_feed_pv": [0.0]*N_total,
                "q_lem_sell": [0.0]*N_total,
                "q_lem_sell_pv": [0.0]*N_total,

                "bid": [0.0]*N_total,
                "ask": [0.0]*N_total,
                "soc": [soc0]*N_total if has_batt else None,
            }
            return out
        return (
            [0.0]*n_intervals_day,  # q_ch_pv_day
            [0.0]*n_intervals_day,  # q_ch_grid_day
            [0.0]*n_intervals_day,  # q_ch_lem_day
            [0.0]*n_intervals_day,  # q_dis_load_day
            [0.0]*n_intervals_day,  # q_dis_grid_day
            [0.0]*n_intervals_day,  # q_dis_lem_day
            soc0,                   # soc_end
            [0.0]*n_intervals_day,  # bid_day
            [0.0]*n_intervals_day,  # ask_day
            [0.0]*n_intervals_day,  # q_self_day
        )

    idx_curr_start = 0
    idx_curr_end = t_curr_end - t0
    N_curr = idx_curr_end - idx_curr_start

    # --- Load/PV time series used in optimization ---
    load = [0.0] * N_total
    pv   = [0.0] * N_total

    if foresight_mode == "perfect":
        # Oracle: echte zukünftige Werte
        for k in range(N_total):
            idx = t0 + k
            load[k] = float(household.load_profile[idx])
            pv[k]   = float(household.pv_profile[idx]) if hasattr(household, "pv_profile") else 0.0
    else:
        # Historical forecast: pro Lookahead-Tag ein anderer Vortag
        for k in range(N_total):
            day_ahead = k // n_intervals_day
            k_in_day  = k % n_intervals_day

            hist_start = day_start_idx - (day_ahead + 1) * n_intervals_day
            if hist_start < 0:
                hist_start = 0

            li = hist_start + k_in_day
            if li >= T_total:
                li = T_total - 1

            load[k] = float(household.load_profile[li])
            pv[k]   = float(household.pv_profile[li]) if hasattr(household, "pv_profile") else 0.0

    residual_load = [max(0.0, load[k] - pv[k]) for k in range(N_total)]
    pv_surplus = [max(0.0, pv[k] - load[k]) for k in range(N_total)]

    C_DA_loc = [0.0] * N_total
    if len(C_DA) > 0:
        if foresight_mode == "perfect":
            for k in range(N_total):
                idx_price = min(t0 + k, len(C_DA) - 1)
                C_DA_loc[k] = float(C_DA[idx_price])
        else:
            base_start = min(day_start_idx, max(0, len(C_DA) - n_intervals_day))
            for k in range(N_total):
                k_in_day = k % n_intervals_day
                idx_price = min(base_start + k_in_day, len(C_DA) - 1)
                C_DA_loc[k] = float(C_DA[idx_price])

    C_LEMs_loc = [C_DA_loc[k] + ((C_grid - C_grid_reduced) / 2.0) for k in range(N_total)]
    C_LEMb_loc = [C_DA_loc[k] + ((C_grid + C_grid_reduced) / 2.0) for k in range(N_total)]

    # Battery-Parameter
    has_batt = bool(getattr(household, "has_battery", False))
    eta      = float(getattr(household, "battery_eta", 1.0)) if has_batt else 1.0
    cap      = float(getattr(household, "battery_capacity_kwh", 0.0)) if has_batt else 0.0
    q_max_ch = float(getattr(household, "battery_q_max_kwh", 0.0)) if has_batt else 0.0
    q_max_dis= float(getattr(household, "battery_q_max_kwh", 0.0)) if has_batt else 0.0
    soc0     = float(getattr(household, "battery_soc", 0.0)) if has_batt else 0.0

    # --- Pyomo-Modell ---
    m = ConcreteModel()
    m.T = RangeSet(0, N_total - 1)

    m.q_ch = Var(m.T, domain=NonNegativeReals)      # total charge (PV + Grid + LEC)
    m.q_dis = Var(m.T, domain=NonNegativeReals)    # total discharge (to Load + to Grid + to LEC)
    m.q_ch_pv   = Var(m.T, domain=NonNegativeReals)   # PV -> Battery
    m.q_ch_grid = Var(m.T, domain=NonNegativeReals)   # Grid -> Battery
    m.q_dis_load = Var(m.T, domain=NonNegativeReals)  # Battery -> Load
    m.q_dis_grid = Var(m.T, domain=NonNegativeReals)  # Battery -> Export
    m.q_ch_lem  = Var(m.T, domain=NonNegativeReals)   # LEM → Battery
    m.q_dis_lem = Var(m.T, domain=NonNegativeReals)  # Battery → LEM

    m.soc = Var(m.T, domain=NonNegativeReals)

    m.q_grid_sup  = Var(m.T, domain=NonNegativeReals)
    m.q_grid_sup_load = Var(m.T, domain=NonNegativeReals)
    m.q_grid_feed = Var(m.T, domain=NonNegativeReals)
    m.q_spill = Var(m.T, domain=NonNegativeReals)
    m.q_self = Var(m.T, domain=NonNegativeReals)
    m.q_lem_buy  = Var(m.T, domain=NonNegativeReals)   # Import from LEM
    m.q_lem_buy_load = Var(m.T, domain=NonNegativeReals)   # LEM -> Load
    m.q_lem_buy_batt = Var(m.T, domain=NonNegativeReals)   # LEM -> Battery
    m.q_lem_sell = Var(m.T, domain=NonNegativeReals)   # Export to LEM
    m.q_grid_feed_pv = Var(m.T, domain=NonNegativeReals)   # PV -> Grid
    m.q_lem_sell_pv  = Var(m.T, domain=NonNegativeReals)   # PV -> LEM  
    
    if not has_batt:
        for k in range(N_total):
            m.q_ch[k].fix(0.0)
            m.q_dis[k].fix(0.0)
            m.q_ch_pv[k].fix(0.0)
            m.q_ch_grid[k].fix(0.0)
            m.q_ch_lem[k].fix(0.0)
            m.q_dis_load[k].fix(0.0)
            m.q_dis_grid[k].fix(0.0)
            m.q_dis_lem[k].fix(0.0)
            m.q_lem_buy_batt[k].fix(0.0)
            m.soc[k].fix(0.0)

    if max(pv) <= 1e-12:
        for k in m.T:
            m.q_grid_feed[k].fix(0.0)
            m.q_grid_feed_pv[k].fix(0.0)
            m.q_self[k].fix(0.0)
            m.q_spill[k].fix(0.0)
            m.q_lem_sell_pv[k].fix(0.0)

    if q_lem_buy_clear is not None:
        for k in range(min(n_intervals_day, len(q_lem_buy_clear))):
            m.q_lem_buy[k].fix(float(q_lem_buy_clear[k]))

    if q_lem_sell_clear is not None:
        for k in range(min(n_intervals_day, len(q_lem_sell_clear))):
            m.q_lem_sell[k].fix(float(q_lem_sell_clear[k]))

    def soc_upper_rule(m, k): return m.soc[k] <= cap
    m.soc_upper = Constraint(m.T, rule=soc_upper_rule)

    def soc_dyn_rule(m, k):
        if not has_batt:
            return Constraint.Skip
        if k == 0:
            return m.soc[k] == soc0 + eta * m.q_ch[k] - (1.0 / max(1e-9, eta)) * m.q_dis[k]
        return m.soc[k] == m.soc[k - 1] + eta * m.q_ch[k] - (1.0 / max(1e-9, eta)) * m.q_dis[k]
    m.soc_dyn = Constraint(m.T, rule=soc_dyn_rule)

    def batt_charge_split_rule(m, k):
        return m.q_ch[k] == m.q_ch_pv[k] + m.q_ch_grid[k] + m.q_ch_lem[k]
    m.batt_charge_split = Constraint(m.T, rule=batt_charge_split_rule)

    m.discharge_to_load_cap = Constraint(
        m.T, rule=lambda m, k: m.q_dis_load[k] <= residual_load[k]
    )

    def link_discharge_rule(m, k):
        return m.q_dis[k] == m.q_dis_load[k] + m.q_dis_grid[k] + m.q_dis_lem[k]
    m.link_discharge = Constraint(m.T, rule=link_discharge_rule)

    def link_grid_feed_rule(m, k):
        return m.q_grid_feed[k] == m.q_grid_feed_pv[k] + m.q_dis_grid[k]
    m.link_grid_feed = Constraint(m.T, rule=link_grid_feed_rule)

    def link_grid_supply_rule(m, k):
        return m.q_grid_sup[k] == m.q_grid_sup_load[k] + m.q_ch_grid[k]
    m.link_grid_supply = Constraint(m.T, rule=link_grid_supply_rule)

    def link_lem_sell_rule(m, k):
        return m.q_lem_sell[k] == m.q_lem_sell_pv[k] + m.q_dis_lem[k]
    m.link_lem_sell = Constraint(m.T, rule=link_lem_sell_rule)

    def link_lem_buy_rule(m, k):
        return m.q_lem_buy[k] == m.q_lem_buy_load[k] + m.q_lem_buy_batt[k]
    m.link_lem_buy = Constraint(m.T, rule=link_lem_buy_rule)

    def link_lem_batt_rule(m, k):
        return m.q_ch_lem[k] == m.q_lem_buy_batt[k]
    m.link_lem_batt = Constraint(m.T, rule=link_lem_batt_rule)

    # Feature flags (can be overridden per-household)
    allow_grid_charge = bool(getattr(household, "allow_battery_grid_charge", True))
    allow_grid_export = bool(getattr(household, "allow_battery_grid_export", True))
    allow_lem_trade   = bool(getattr(household, "allow_battery_lem_trade", True))

    if not allow_grid_charge:
        for k in m.T:
            m.q_ch_grid[k].fix(0.0)

    if not allow_grid_export:
        for k in m.T:
            m.q_dis_grid[k].fix(0.0)

    if not allow_lem_trade:
        for k in m.T:
            m.q_ch_lem[k].fix(0.0)
            m.q_dis_lem[k].fix(0.0)
            m.q_lem_buy_batt[k].fix(0.0)
  
    def spill_only_from_surplus_rule(m, k): return m.q_spill[k] <= pv_surplus[k]
    m.spill_only_from_surplus = Constraint(m.T, rule=spill_only_from_surplus_rule)

    def self_le_load_rule(m, k): return m.q_self[k] <= load[k]
    m.self_le_load = Constraint(m.T, rule=self_le_load_rule)

    def self_le_pv_rule(m, k):   return m.q_self[k] <= pv[k]
    m.self_le_pv   = Constraint(m.T, rule=self_le_pv_rule)

    m.q_ch_cap = Constraint(m.T, rule=lambda m, k: m.q_ch[k] <= q_max_ch)
    m.q_dis_cap = Constraint(m.T, rule=lambda m, k: m.q_dis[k] <= q_max_dis)

    def lem_buy_load_cap_rule(m, k):
        return m.q_lem_buy_load[k] <= residual_load[k]
    m.lem_buy_load_cap = Constraint(m.T, rule=lem_buy_load_cap_rule)

    def lem_buy_batt_cap_rule(m, k):
        if not allow_lem_trade:
            return m.q_lem_buy_batt[k] == 0.0
        return m.q_lem_buy_batt[k] <= q_max_ch
    m.lem_buy_batt_cap = Constraint(m.T, rule=lem_buy_batt_cap_rule)

    if not allow_lem_trade:
        m.lem_import_cap = Constraint(
            m.T, rule=lambda m,k: m.q_lem_buy[k] <= residual_load[k]
        )
        m.lem_export_cap = Constraint(
            m.T, rule=lambda m,k: m.q_lem_sell[k] <= pv_surplus[k]
        )
    else:
        m.lem_import_cap = Constraint(
            m.T, rule=lambda m,k: m.q_lem_buy[k] <= residual_load[k] + q_max_ch
        )
        m.lem_export_cap = Constraint(
            m.T, rule=lambda m,k: m.q_lem_sell[k] <= pv_surplus[k] + q_max_dis
        )

    def load_balance_rule(m, k):
        return (
            load[k] ==
            m.q_grid_sup_load[k]
            + m.q_self[k]
            + m.q_dis_load[k]
            + m.q_lem_buy_load[k]
        )
    m.load_balance = Constraint(m.T, rule=load_balance_rule)

    def pv_balance_rule(m, k):
        return (
            pv[k]
            == m.q_self[k]
            + m.q_grid_feed_pv[k]
            + m.q_ch_pv[k]
            + m.q_spill[k]
            + m.q_lem_sell_pv[k]
        )
    m.pv_balance = Constraint(m.T, rule=pv_balance_rule)

    m.grid_feed_pv_cap = Constraint(
        m.T, rule=lambda m, k: m.q_grid_feed_pv[k] <= pv[k]
    )

    if has_batt and allow_grid_export:
        m.grid_feed_total_link_cap = Constraint(
            m.T, rule=lambda m, k: m.q_grid_feed[k] <= pv[k] + q_max_dis
        )
    else:
        m.grid_feed_total_link_cap = Constraint(
            m.T, rule=lambda m, k: m.q_grid_feed[k] <= pv[k]
        )

    member_objective = getattr(household, "member_objective", getattr(household, "objective_type", "cost"))
    member_objective = str(member_objective).strip().lower()

    if member_objective == "autarky":
        eps_offer = 1e-3
        eps_charge = 1e-4

        def objective_rule(m):
            return (
                sum(m.q_grid_sup[k] for k in range(N_total))
                - eps_offer * sum(m.q_lem_sell[k] for k in range(N_total))
                - eps_charge * sum(m.q_ch_lem[k] for k in range(N_total))
                - eps_charge * sum(m.q_ch_pv[k] for k in range(N_total))
            )

    else:  # cost
        def objective_rule(m):
            return sum(
                (C_DA_loc[k] + C_grid) * m.q_grid_sup[k]
                + (C_LEMb_loc[k]) * m.q_lem_buy[k]
                - (C_DA_loc[k]) * m.q_grid_feed[k]
                - (C_LEMs_loc[k]) * m.q_lem_sell[k]
                for k in range(N_total)
            )
    m.objective = Objective(rule=objective_rule, sense=minimize)
    
    solver = SolverFactory(solver_name)
    res = solver.solve(m, tee=False)

    ok = (
        res.solver.status == SolverStatus.ok and
        res.solver.termination_condition in (TerminationCondition.optimal, TerminationCondition.feasible)
    )
    if not ok:
        hid = getattr(household, "unique_id", getattr(household, "name", "household"))
        print(f"WARNING: Solver not feasible for {hid}. status={res.solver.status}, term={res.solver.termination_condition}")

        if return_full:
            out = {
                "q_ch_pv": [0.0]*N_total,
                "q_ch_grid": [0.0]*N_total,
                "q_ch_lem": [0.0]*N_total,
                "q_dis_load": [0.0]*N_total,
                "q_dis_grid": [0.0]*N_total,
                "q_dis_lem": [0.0]*N_total,
                "q_self": [0.0]*N_total,
                "q_grid_sup": [0.0]*N_total,
                "q_grid_sup_load": [0.0]*N_total,
                "q_lem_buy": [0.0]*N_total,
                "q_lem_buy_load": [0.0]*N_total,
                "q_lem_buy_batt": [0.0]*N_total,
                "q_grid_feed": [0.0]*N_total,
                "q_grid_feed_pv": [0.0]*N_total,
                "q_lem_sell": [0.0]*N_total,
                "q_lem_sell_pv": [0.0]*N_total,
                "bid": [0.0]*N_total,
                "ask": [0.0]*N_total,
                "soc": [soc0]*N_total if has_batt else None,
            }
            return out

        return (
            [0.0]*n_intervals_day,
            [0.0]*n_intervals_day,
            [0.0]*n_intervals_day,
            [0.0]*n_intervals_day,
            [0.0]*n_intervals_day,
            [0.0]*n_intervals_day,
            soc0,
            [0.0]*n_intervals_day,
            [0.0]*n_intervals_day,
            [0.0]*n_intervals_day,
        )

    q_ch_pv_day   = [0.0] * n_intervals_day
    q_ch_grid_day = [0.0] * n_intervals_day
    q_ch_lem_day  = [0.0] * n_intervals_day
    q_dis_load_day = [0.0] * n_intervals_day
    q_dis_grid_day = [0.0] * n_intervals_day
    q_dis_lem_day  = [0.0] * n_intervals_day
    bid_day    = [0.0] * n_intervals_day
    ask_day    = [0.0] * n_intervals_day
    q_self_day = [0.0] * n_intervals_day

    for k in range(min(N_curr, n_intervals_day)):
        q_ch_pv_day[k]    = float(value(m.q_ch_pv[k]))
        q_ch_grid_day[k]  = float(value(m.q_ch_grid[k]))
        q_ch_lem_day[k]   = float(value(m.q_ch_lem[k]))
        q_dis_load_day[k] = float(value(m.q_dis_load[k]))
        q_dis_grid_day[k] = float(value(m.q_dis_grid[k]))
        q_dis_lem_day[k]  = float(value(m.q_dis_lem[k]))
        q_self_day[k]     = float(value(m.q_self[k]))
        bid_day[k]        = float(value(m.q_lem_buy[k]))
        ask_day[k]        = float(value(m.q_lem_sell[k]))

    soc_end = soc0
    if has_batt and N_curr > 0:
        soc_end = float(value(m.soc[idx_curr_end - 1]))

    # --- FULL-HORIZON RETURN (for perfect foresight, option B) ---
    if return_full:
        out = {
            "q_ch_pv":        [float(value(m.q_ch_pv[k])) for k in range(N_total)],
            "q_ch_grid":      [float(value(m.q_ch_grid[k])) for k in range(N_total)],
            "q_ch_lem":       [float(value(m.q_ch_lem[k])) for k in range(N_total)],

            "q_dis_load":     [float(value(m.q_dis_load[k])) for k in range(N_total)],
            "q_dis_grid":     [float(value(m.q_dis_grid[k])) for k in range(N_total)],
            "q_dis_lem":      [float(value(m.q_dis_lem[k])) for k in range(N_total)],

            "q_self":         [float(value(m.q_self[k])) for k in range(N_total)],
            "q_grid_sup":     [float(value(m.q_grid_sup[k])) for k in range(N_total)],
            "q_grid_sup_load": [float(value(m.q_grid_sup_load[k])) for k in range(N_total)],

            "q_lem_buy":      [float(value(m.q_lem_buy[k])) for k in range(N_total)],
            "q_lem_buy_load": [float(value(m.q_lem_buy_load[k])) for k in range(N_total)],
            "q_lem_buy_batt": [float(value(m.q_lem_buy_batt[k])) for k in range(N_total)],

            "q_grid_feed":    [float(value(m.q_grid_feed[k])) for k in range(N_total)],
            "q_grid_feed_pv": [float(value(m.q_grid_feed_pv[k])) for k in range(N_total)],
            "q_lem_sell":     [float(value(m.q_lem_sell[k])) for k in range(N_total)],
            "q_lem_sell_pv":  [float(value(m.q_lem_sell_pv[k])) for k in range(N_total)],

            "bid":            [float(value(m.q_lem_buy[k])) for k in range(N_total)],
            "ask":            [float(value(m.q_lem_sell[k])) for k in range(N_total)],
            "soc":            [float(value(m.soc[k])) for k in range(N_total)] if has_batt else None,
        }
        return out

    return q_ch_pv_day, q_ch_grid_day, q_ch_lem_day, q_dis_load_day, q_dis_grid_day, q_dis_lem_day, soc_end, bid_day, ask_day, q_self_day

def optimize_community_day_bid_ask(
    agents,
    C_DA,
    C_grid,
    C_grid_reduced,
    day_start_idx,
    n_intervals_day,
    foresight_mode="historical",
    lookahead_days=2,
    community_objective="cost",
    solver_name="gurobi",
):
    if agents is None or len(agents) == 0:
        return {}

    T_total = len(agents[0].load_profile)
    days_remaining_intervals = max(0, T_total - day_start_idx)
    max_days_remaining = int(np.ceil(days_remaining_intervals / n_intervals_day))

    foresight_mode = str(foresight_mode).strip().lower()
    if foresight_mode not in ("historical", "perfect"):
        raise ValueError(f"Invalid foresight_mode: {foresight_mode!r}")

    actual_lookahead = min(lookahead_days, max_days_remaining)

    t0 = day_start_idx
    t1 = min(day_start_idx + actual_lookahead * n_intervals_day, T_total)

    N_total = t1 - t0
    if N_total <= 0:
        return {}

    H = len(agents)

    # --- Load/PV time series used in optimization ---
    load = [[0.0] * N_total for _ in range(H)]
    pv   = [[0.0] * N_total for _ in range(H)]

    if foresight_mode == "perfect":
        # echte zukünftige Werte
        for h in range(H):
            for k in range(N_total):
                idx = t0 + k
                load[h][k] = float(agents[h].load_profile[idx])
                pv[h][k]   = float(agents[h].pv_profile[idx]) if hasattr(agents[h], "pv_profile") else 0.0
    else:
        # Historical forecast: pro Lookahead-Tag ein anderer Vortag
        for h in range(H):
            for k in range(N_total):
                day_ahead = k // n_intervals_day
                k_in_day  = k % n_intervals_day

                hist_start = day_start_idx - (day_ahead + 1) * n_intervals_day
                if hist_start < 0:
                    hist_start = 0

                li = hist_start + k_in_day
                if li >= T_total:
                    li = T_total - 1

                load[h][k] = float(agents[h].load_profile[li])
                pv[h][k]   = float(agents[h].pv_profile[li]) if hasattr(agents[h], "pv_profile") else 0.0

    # --- Price series used in optimization ---
    C_DA_loc = [0.0] * N_total
    if len(C_DA) > 0:
        if foresight_mode == "perfect":
            for k in range(N_total):
                idx_price = min(t0 + k, len(C_DA) - 1)
                C_DA_loc[k] = float(C_DA[idx_price])
        else:
            # genauso wie im Dezentral-Fall:
            # Preisprofil des tatsächlichen Tages für alle Lookahead-Tage
            base_start = min(day_start_idx, max(0, len(C_DA) - n_intervals_day))
            for k in range(N_total):
                k_in_day = k % n_intervals_day
                idx_price = min(base_start + k_in_day, len(C_DA) - 1)
                C_DA_loc[k] = float(C_DA[idx_price])

    C_LEMs_loc = [C_DA_loc[k] + ((float(C_grid) - float(C_grid_reduced)) / 2.0) for k in range(N_total)]
    C_LEMb_loc = [C_DA_loc[k] + ((float(C_grid) + float(C_grid_reduced)) / 2.0) for k in range(N_total)]
    has_batt = [bool(getattr(agents[h], "has_battery", False)) for h in range(H)]
    eta = [float(getattr(agents[h], "battery_eta", 1.0)) for h in range(H)]
    soc0 = [float(getattr(agents[h], "battery_soc", 0.0)) for h in range(H)]
    Q_storage_max = [float(getattr(agents[h], "battery_capacity_kwh", 0.0)) for h in range(H)]
    q_ch_max = [float(getattr(agents[h], "battery_q_max_kwh", 0.0)) for h in range(H)]
    q_dis_max = [float(getattr(agents[h], "battery_q_max_kwh", 0.0)) for h in range(H)]

    allow_grid_charge = [bool(getattr(agents[h], "allow_battery_grid_charge", True)) for h in range(H)]
    allow_grid_export = [bool(getattr(agents[h], "allow_battery_grid_export", True)) for h in range(H)]
    allow_lem_trade   = [bool(getattr(agents[h], "allow_battery_lem_trade", True)) for h in range(H)]

    # residuals for caps
    residual_load = [[max(0.0, load[h][k] - pv[h][k]) for k in range(N_total)] for h in range(H)]
    pv_surplus    = [[max(0.0, pv[h][k] - load[h][k]) for k in range(N_total)] for h in range(H)]

    m = ConcreteModel()
    m.H = RangeSet(0, H - 1)
    m.T = RangeSet(0, N_total - 1)

    # variables per household & time
    m.q_grid_sup  = Var(m.H, m.T, domain=NonNegativeReals)
    m.q_grid_sup_load = Var(m.H, m.T, domain=NonNegativeReals)
    m.q_grid_feed = Var(m.H, m.T, domain=NonNegativeReals)
    m.q_spill     = Var(m.H, m.T, domain=NonNegativeReals)
    m.q_self      = Var(m.H, m.T, domain=NonNegativeReals)

    m.q_lem_buy   = Var(m.H, m.T, domain=NonNegativeReals)
    m.q_lem_buy_load = Var(m.H, m.T, domain=NonNegativeReals)
    m.q_lem_buy_batt = Var(m.H, m.T, domain=NonNegativeReals) 
    m.q_lem_sell  = Var(m.H, m.T, domain=NonNegativeReals)
    m.q_grid_feed_pv = Var(m.H, m.T, domain=NonNegativeReals)   # PV -> Grid
    m.q_lem_sell_pv  = Var(m.H, m.T, domain=NonNegativeReals)   # PV -> LEM
    
    # battery totals + splits
    m.q_ch        = Var(m.H, m.T, domain=NonNegativeReals)
    m.q_dis       = Var(m.H, m.T, domain=NonNegativeReals)
    m.q_ch_pv     = Var(m.H, m.T, domain=NonNegativeReals)
    m.q_ch_grid   = Var(m.H, m.T, domain=NonNegativeReals)
    m.q_ch_lem    = Var(m.H, m.T, domain=NonNegativeReals)
    m.q_dis_load  = Var(m.H, m.T, domain=NonNegativeReals)
    m.q_dis_grid  = Var(m.H, m.T, domain=NonNegativeReals)
    m.q_dis_lem   = Var(m.H, m.T, domain=NonNegativeReals)

    m.soc         = Var(m.H, m.T, domain=NonNegativeReals)

    for h in range(H):
        for k in range(N_total):
            m.q_ch[h, k].setlb(0.0); m.q_ch[h, k].setub(q_ch_max[h])
            m.q_dis[h, k].setlb(0.0); m.q_dis[h, k].setub(q_dis_max[h])
            m.soc[h, k].setlb(0.0); m.soc[h, k].setub(Q_storage_max[h])

    def soc_dyn_rule(m, h, k):
        if not has_batt[h]:
            return Constraint.Skip
        if k == 0:
            return m.soc[h, k] == soc0[h] + eta[h] * m.q_ch[h, k] - (1.0 / max(1e-9, eta[h])) * m.q_dis[h, k]
        return m.soc[h, k] == m.soc[h, k - 1] + eta[h] * m.q_ch[h, k] - (1.0 / max(1e-9, eta[h])) * m.q_dis[h, k]
    m.soc_dyn = Constraint(m.H, m.T, rule=soc_dyn_rule)

    def batt_charge_split_rule(m, h, k):
        return m.q_ch[h, k] == m.q_ch_pv[h, k] + m.q_ch_grid[h, k] + m.q_ch_lem[h, k]
    m.batt_charge_split = Constraint(m.H, m.T, rule=batt_charge_split_rule)

    def link_discharge_rule(m, h, k):
        return m.q_dis[h, k] == m.q_dis_load[h, k] + m.q_dis_grid[h, k] + m.q_dis_lem[h, k]
    m.link_discharge = Constraint(m.H, m.T, rule=link_discharge_rule)

    def link_grid_supply_rule(m, h, k):
        return m.q_grid_sup[h, k] == m.q_grid_sup_load[h, k] + m.q_ch_grid[h, k]
    m.link_grid_supply = Constraint(m.H, m.T, rule=link_grid_supply_rule)

    def link_grid_feed_rule(m, h, k):
        return m.q_grid_feed[h, k] == m.q_grid_feed_pv[h, k] + m.q_dis_grid[h, k]
    m.link_grid_feed = Constraint(m.H, m.T, rule=link_grid_feed_rule)

    def link_lem_sell_rule(m, h, k):
        return m.q_lem_sell[h, k] == m.q_lem_sell_pv[h, k] + m.q_dis_lem[h, k]
    m.link_lem_sell = Constraint(m.H, m.T, rule=link_lem_sell_rule)

    def link_lem_buy_rule(m, h, k):
        return m.q_lem_buy[h, k] == m.q_lem_buy_load[h, k] + m.q_lem_buy_batt[h, k]
    m.link_lem_buy = Constraint(m.H, m.T, rule=link_lem_buy_rule)

    def link_lem_batt_rule(m, h, k):
        return m.q_ch_lem[h, k] == m.q_lem_buy_batt[h, k]
    m.link_lem_batt = Constraint(m.H, m.T, rule=link_lem_batt_rule)

    # basic physical bounds
    def spill_only_from_surplus_rule(m, h, k):
        return m.q_spill[h, k] <= pv_surplus[h][k]
    m.spill_only_from_surplus = Constraint(m.H, m.T, rule=spill_only_from_surplus_rule)

    def self_le_load_rule(m, h, k):
        return m.q_self[h, k] <= load[h][k]
    m.self_le_load = Constraint(m.H, m.T, rule=self_le_load_rule)

    def self_le_pv_rule(m, h, k):
        return m.q_self[h, k] <= pv[h][k]
    m.self_le_pv = Constraint(m.H, m.T, rule=self_le_pv_rule)

    m.discharge_to_load_cap = Constraint(
        m.H, m.T, rule=lambda m, h, k: m.q_dis_load[h, k] <= residual_load[h][k]
    )

    def lem_buy_load_cap_rule(m, h, k):
        return m.q_lem_buy_load[h, k] <= residual_load[h][k]
    m.lem_buy_load_cap = Constraint(m.H, m.T, rule=lem_buy_load_cap_rule)

    def lem_buy_batt_cap_rule(m, h, k):
        if not allow_lem_trade[h]:
            return m.q_lem_buy_batt[h, k] == 0.0
        return m.q_lem_buy_batt[h, k] <= q_ch_max[h]
    m.lem_buy_batt_cap = Constraint(m.H, m.T, rule=lem_buy_batt_cap_rule)

    def lem_export_cap_rule(m, h, k):
        if not allow_lem_trade[h]:
            return m.q_lem_sell[h, k] <= pv_surplus[h][k]
        return m.q_lem_sell[h, k] <= pv_surplus[h][k] + q_dis_max[h]
    m.lem_export_cap = Constraint(m.H, m.T, rule=lem_export_cap_rule)

    def load_balance_rule(m, h, k):
        return (
            load[h][k]
            == m.q_grid_sup_load[h, k]
            + m.q_self[h, k]
            + m.q_dis_load[h, k]
            + m.q_lem_buy_load[h, k]
        )
    m.load_balance = Constraint(m.H, m.T, rule=load_balance_rule)

    def pv_balance_rule(m, h, k):
        return (
            pv[h][k]
            == m.q_self[h, k]
            + m.q_grid_feed_pv[h, k]
            + m.q_ch_pv[h, k]
            + m.q_spill[h, k]
            + m.q_lem_sell_pv[h, k]
        )
    m.pv_balance = Constraint(m.H, m.T, rule=pv_balance_rule)

    def grid_feed_pv_cap_rule(m, h, k):
        return m.q_grid_feed_pv[h, k] <= pv[h][k]
    m.grid_feed_pv_cap = Constraint(m.H, m.T, rule=grid_feed_pv_cap_rule)

    def feedin_cap_rule(m, h, k):
        if has_batt[h] and allow_grid_export[h]:
            return m.q_grid_feed[h, k] <= pv[h][k] + q_dis_max[h]
        return m.q_grid_feed[h, k] <= pv[h][k]
    m.feedin_cap = Constraint(m.H, m.T, rule=feedin_cap_rule)

    def lem_clearing_rule(m, k):
        return sum(m.q_lem_buy[h, k] for h in m.H) == sum(m.q_lem_sell[h, k] for h in m.H)
    m.lem_clearing = Constraint(m.T, rule=lem_clearing_rule)

    # feature flags via fixing split vars
    for h in range(H):
        if not has_batt[h]:
            for k in range(N_total):
                m.q_ch[h, k].fix(0.0)
                m.q_dis[h, k].fix(0.0)
                m.q_ch_pv[h, k].fix(0.0)
                m.q_ch_grid[h, k].fix(0.0)
                m.q_ch_lem[h, k].fix(0.0)
                m.q_dis_load[h, k].fix(0.0)
                m.q_dis_grid[h, k].fix(0.0)
                m.q_dis_lem[h, k].fix(0.0)
                m.q_lem_buy_batt[h, k].fix(0.0)
                m.soc[h, k].fix(0.0)

        if not allow_grid_charge[h]:
            for k in range(N_total):
                m.q_ch_grid[h, k].fix(0.0)

        if not allow_grid_export[h]:
            for k in range(N_total):
                m.q_dis_grid[h, k].fix(0.0)

        if not allow_lem_trade[h]:
            for k in range(N_total):
                m.q_ch_lem[h, k].fix(0.0)
                m.q_dis_lem[h, k].fix(0.0) 
                m.q_lem_buy_batt[h, k].fix(0.0)

        if max(pv[h]) <= 1e-12:
            for k in range(N_total):
                m.q_grid_feed[h, k].fix(0.0)
                m.q_grid_feed_pv[h, k].fix(0.0)
                m.q_self[h, k].fix(0.0)
                m.q_spill[h, k].fix(0.0)
                m.q_lem_sell_pv[h, k].fix(0.0)

    if community_objective is None:
        raise ValueError("community_objective must be explicitly set for central optimization")

    community_objective = str(community_objective).strip().lower()

    if community_objective not in ("cost", "autarky"):
        raise ValueError(f"Invalid community_objective: {community_objective!r}")

    if community_objective == "autarky":
        def objective_rule(m):
            return sum(
                m.q_grid_sup[h, k]
                for h in range(H)
                for k in range(N_total)
            )
    else:
        def objective_rule(m):
            return sum(
                (C_DA_loc[k] + C_grid) * m.q_grid_sup[h, k]
                + (C_LEMb_loc[k]) * m.q_lem_buy[h, k]
                - (C_DA_loc[k]) * m.q_grid_feed[h, k]
                - (C_LEMs_loc[k]) * m.q_lem_sell[h, k]
                for h in range(H)
                for k in range(N_total)
            )
    m.objective = Objective(rule=objective_rule, sense=minimize)     

    solver = SolverFactory(solver_name)
    res = solver.solve(m, tee=False)

    ok = (
        res.solver.status == SolverStatus.ok and
        res.solver.termination_condition in (TerminationCondition.optimal, TerminationCondition.feasible)
    )

    if not ok:
        print(f"WARNING: Community solver not feasible. status={res.solver.status}, term={res.solver.termination_condition}")
        # return zeros
        out = {}
        for h in range(H):
            aid = int(getattr(agents[h], "unique_id", h))
            out[aid] = {
                "q_ch_pv": [0.0]*N_total,
                "q_ch_grid": [0.0]*N_total,
                "q_ch_lem": [0.0]*N_total,
                "q_dis_load": [0.0]*N_total,
                "q_dis_grid": [0.0]*N_total,
                "q_dis_lem": [0.0]*N_total,
                "q_self": [0.0]*N_total,
                "q_grid_sup": [0.0]*N_total,
                "q_grid_sup_load": [0.0]*N_total,
                "q_lem_buy": [0.0]*N_total,
                "q_lem_buy_load": [0.0]*N_total,
                "q_lem_buy_batt": [0.0]*N_total,
                "q_grid_feed": [0.0]*N_total,
                "q_grid_feed_pv": [0.0]*N_total,
                "q_lem_sell": [0.0]*N_total,
                "q_lem_sell_pv": [0.0]*N_total,
                "soc": [soc0[h]]*N_total if has_batt[h] else None,
            }
        return out

    out = {}
    for h in range(H):
        aid = int(getattr(agents[h], "unique_id", h))
        out[aid] = {
            "q_ch_pv":        [float(value(m.q_ch_pv[h, k])) for k in range(N_total)],
            "q_ch_grid":      [float(value(m.q_ch_grid[h, k])) for k in range(N_total)],
            "q_ch_lem":       [float(value(m.q_ch_lem[h, k])) for k in range(N_total)],

            "q_dis_load":     [float(value(m.q_dis_load[h, k])) for k in range(N_total)],
            "q_dis_grid":     [float(value(m.q_dis_grid[h, k])) for k in range(N_total)],
            "q_dis_lem":      [float(value(m.q_dis_lem[h, k])) for k in range(N_total)],

            "q_self":         [float(value(m.q_self[h, k])) for k in range(N_total)],
            "q_grid_sup":     [float(value(m.q_grid_sup[h, k])) for k in range(N_total)],
            "q_grid_sup_load":     [float(value(m.q_grid_sup_load[h, k])) for k in range(N_total)],

            "q_lem_buy":      [float(value(m.q_lem_buy[h, k])) for k in range(N_total)],
            "q_lem_buy_load": [float(value(m.q_lem_buy_load[h, k])) for k in range(N_total)],
            "q_lem_buy_batt": [float(value(m.q_lem_buy_batt[h, k])) for k in range(N_total)],

            "q_grid_feed":    [float(value(m.q_grid_feed[h, k])) for k in range(N_total)],
            "q_grid_feed_pv": [float(value(m.q_grid_feed_pv[h, k])) for k in range(N_total)],
            "q_lem_sell":     [float(value(m.q_lem_sell[h, k])) for k in range(N_total)],
            "q_lem_sell_pv":  [float(value(m.q_lem_sell_pv[h, k])) for k in range(N_total)],

            "soc":            [float(value(m.soc[h, k])) for k in range(N_total)] if has_batt[h] else None,
        }

    return out