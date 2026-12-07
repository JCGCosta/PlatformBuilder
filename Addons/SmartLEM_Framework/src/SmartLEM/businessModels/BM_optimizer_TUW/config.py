from __future__ import annotations
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional
import numpy as np
import pandas as pd


def _to_bool(x: Any) -> Optional[bool]:
    """Convert Excel-ish values to bool/None.

    Accepts: True/False, 1/0, "true/false", "yes/no", "y/n", "1/0", empty -> None.
    """
    if x is None:
        return None
    if isinstance(x, float) and np.isnan(x):
        return None
    if isinstance(x, (bool, np.bool_)):
        return bool(x)
    if isinstance(x, (int, np.integer)):
        return bool(int(x))
    s = str(x).strip().lower()
    if s in ("", "nan", "none", "null"):
        return None
    if s in ("true", "t", "yes", "y", "ja", "1"):
        return True
    if s in ("false", "f", "no", "n", "nein", "0"):
        return False
    raise ValueError(f"Cannot parse boolean from value: {x!r}")


def _to_float(x: Any) -> Optional[float]:
    if x is None:
        return None
    if isinstance(x, float) and np.isnan(x):
        return None
    if isinstance(x, (int, float, np.integer, np.floating)):
        return float(x)
    s = str(x).strip()
    if s == "" or s.lower() in ("nan", "none", "null"):
        return None
    # allow decimal comma
    s = s.replace(",", ".")
    return float(s)


def _to_int(x: Any) -> Optional[int]:
    f = _to_float(x)
    return None if f is None else int(round(f))


def read_price_parameters(df: pd.DataFrame) -> Dict[str, Any]:
    # expected columns: Parameter, Value
    out: Dict[str, Any] = {}
    for _, row in df.iterrows():
        key = str(row.get("Parameter", "")).strip()
        if not key or key.lower() in ("nan", "none"):
            continue
        out[key] = row.get("Value", None)
    return out

def _norm_key(s: str) -> str:
    s = str(s).strip().lower()
    s = "".join(ch if ch.isalnum() else "_" for ch in s)
    s = "_".join([p for p in s.split("_") if p])
    return s

def read_wide_parameters(df: pd.DataFrame) -> dict:

    if df is None or df.empty:
        return {}

    key_col = "Parameter" if "Parameter" in df.columns else df.columns[0]

    tmp = df.copy()
    tmp[key_col] = tmp[key_col].astype(str).str.strip()
    tmp["_key"] = tmp[key_col].map(_norm_key)

    tmp = tmp.drop(columns=[key_col]).set_index("_key")

    out = {}
    for col in tmp.columns:
        col_id = str(col).strip()
        series = tmp[col]
        params = {}
        for k, v in series.items():
            if isinstance(v, float) and np.isnan(v):
                v = None
            params[k] = v
        out[col_id] = params

    return out


@dataclass
class HouseholdConfig:
    household_id: str
    household_name: str
    household_type: int
    load_profile_file: str
    pv_profile_file: Optional[str]
    pv_capacity_kwp: float
    battery_capacity_kwh: float
    battery_p_max_kw: float
    battery_eta: float
    battery_soc_init: float
    allow_battery_grid_charge: Optional[bool]
    allow_battery_grid_export: Optional[bool]
    allow_battery_lem_trade: Optional[bool]
    member_objective: str


@dataclass
class ScenarioConfig:
    scenario_id: str
    scenario_name: str
    battery_allow_grid_charge: bool | None
    battery_allow_grid_export: bool | None
    battery_allow_lem_trade: bool | None
    foresight_mode: str | None
    lookahead_days: int | None
    optimization_mode: str | None
    community_objective: str | None


@dataclass
class ExcelConfig:
    price: Dict[str, Any]
    households: List[HouseholdConfig]
    scenarios: List[ScenarioConfig]


def load_excel_config(xlsx_path: Path) -> ExcelConfig:
    xlsx_path = Path(xlsx_path)
    xl = pd.ExcelFile(xlsx_path)

    price_df = xl.parse("price_parameters")
    hh_df = xl.parse("household_parameters")
    sc_df = xl.parse("scenarios")

    price = read_price_parameters(price_df)
    households_wide = read_wide_parameters(hh_df)
    scenarios_wide = read_wide_parameters(sc_df)

    households: List[HouseholdConfig] = []
    for hid, p in households_wide.items():
        # Required
        name = str(p.get("household_name", f"Household_{hid}")).strip()
        htype = _to_int(p.get("household_type", 0)) or 0
        load_file = str(p.get("load_profile_file", "")).strip()
        pv_file_raw = p.get("pv_profile_file", None)
        pv_file = None
        if pv_file_raw is not None and not (isinstance(pv_file_raw, float) and np.isnan(pv_file_raw)):
            pv_file = str(pv_file_raw).strip()
            if pv_file == "" or pv_file.lower() in ("nan", "none", "null"):
                pv_file = None

        obj_raw = p.get("member_objective", p.get("objective_type", None))
        obj = None
        if obj_raw is not None and not (isinstance(obj_raw, float) and np.isnan(obj_raw)):
            obj = str(obj_raw).strip().lower()
            if obj in ("", "nan", "none", "null"):
                obj = None

        if obj is not None and obj not in ("cost", "autarky"):
            raise ValueError(f"Invalid member_objective for household {hid}: {obj!r}")
            
        households.append(
            HouseholdConfig(
                household_id=hid,
                household_name=name,
                household_type=int(htype),
                load_profile_file=load_file,
                pv_profile_file=pv_file,
                pv_capacity_kwp=_to_float(p.get("pv_capacity_kwp", 0.0)) or 0.0,
                battery_capacity_kwh=_to_float(p.get("battery_capacity_kwh", 0.0)) or 0.0,
                battery_p_max_kw=_to_float(p.get("battery_p_max_kw", 0.0)) or 0.0,
                battery_eta=_to_float(p.get("battery_eta", 1.0)) or 1.0,
                battery_soc_init=_to_float(p.get("battery_soc_init", 0.0)) or 0.0,
                allow_battery_grid_charge=_to_bool(p.get("allow_battery_grid_charge", None)),
                allow_battery_grid_export=_to_bool(p.get("allow_battery_grid_export", None)),
                allow_battery_lem_trade=_to_bool(p.get("allow_battery_lem_trade", None)),
                member_objective=obj,
            )
        )

    scenarios: List[ScenarioConfig] = []
    for sid, p in scenarios_wide.items():
        sname_raw = p.get("scenario_name", f"Scenario_{sid}")
        sname = str(sname_raw).strip() if sname_raw is not None else f"Scenario_{sid}"
        fmode_raw = p.get("foresight_mode", None)
        fmode = None
        if fmode_raw is not None and not (isinstance(fmode_raw, float) and np.isnan(fmode_raw)):
            fmode = str(fmode_raw).strip().lower()
            if fmode in ("", "nan", "none", "null"):
                fmode = None
            elif fmode not in ("historical", "perfect"):
                raise ValueError(f"Invalid foresight_mode for scenario {sid}: {fmode!r} (use historical/perfect)")
        
        opt_mode_raw = p.get("optimization_mode", None)
        opt_mode = None
        if opt_mode_raw is not None and not (isinstance(opt_mode_raw, float) and np.isnan(opt_mode_raw)):
            opt_mode = str(opt_mode_raw).strip().lower()
            if opt_mode in ("", "nan", "none", "null"):
                opt_mode = None
            elif opt_mode not in ("central", "decentral"):
                raise ValueError(f"Invalid optimization_mode for scenario {sid}: {opt_mode!r} (use central/decentral)")
        
        co = p.get("community_objective", None)
        community_objective = None
        if co is not None and not (isinstance(co, float) and np.isnan(co)):
            community_objective = str(co).strip().lower()
            if community_objective not in ("cost", "autarky"):
                raise ValueError(f"Invalid community_objective for scenario {sid}: {community_objective!r}")
        
        scenarios.append(
            ScenarioConfig(
                scenario_id=sid,
                scenario_name=sname,
                battery_allow_grid_charge=_to_bool(p.get("battery_allow_grid_charge", None)),
                battery_allow_grid_export=_to_bool(p.get("battery_allow_grid_export", None)),
                battery_allow_lem_trade=_to_bool(p.get("battery_allow_lem_trade", None)),
                foresight_mode=fmode,     
                lookahead_days=_to_int(p.get("lookahead_days", None)),
                optimization_mode=opt_mode,
                community_objective=community_objective,
            )
        )

    # Deterministic order
    households.sort(key=lambda x: x.household_id)
    scenarios.sort(key=lambda x: x.scenario_id)

    return ExcelConfig(price=price, households=households, scenarios=scenarios)
