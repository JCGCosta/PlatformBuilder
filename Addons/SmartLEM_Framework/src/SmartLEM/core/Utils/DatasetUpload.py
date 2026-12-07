from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional
import json
import re

import numpy as np
import pandas as pd

from src.SmartLEM.assets.BatteryAsset import BatteryAsset
from src.SmartLEM.core.Asset import Asset
from src.SmartLEM.core.EnergyCommunity import EnergyCommunity
from src.SmartLEM.core.Member import Member


PROJECT_ROOT = Path(__file__).resolve().parents[4]
DEFAULT_CSV_UPLOAD_DIR = PROJECT_ROOT / "data" / "csv_upload"
HOUSEHOLD_TYPE_TO_MEMBER_TYPE = {
    0: "consumer",
    1: "prosumer",
    2: "prosumer_battery",
    3: "consumer_battery",
}


@dataclass
class UploadedDatasetConfig:
    csv_dir: Path | str = DEFAULT_CSV_UPLOAD_DIR
    config_filename: str = "config.xlsx"
    latitude: float = 44.4268
    longitude: float = 26.1025
    tou: float = 0.30
    fit: float = 0.10
    timezone: Optional[str] = None
    start: Optional[pd.Timestamp | str] = None
    end: Optional[pd.Timestamp | str] = None
    max_steps: Optional[int] = None
    member_type: str = "residential"
    save_member_json: bool = True
    member_json_dir: Optional[Path | str] = None


@dataclass
class UploadedHouseholdConfig:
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
    member_objective: Optional[str]


def _norm_key(value: Any) -> str:
    text = str(value).strip().lower()
    text = "".join(ch if ch.isalnum() else "_" for ch in text)
    return "_".join(part for part in text.split("_") if part)


def _to_float(value: Any, default: float = 0.0) -> float:
    if value is None:
        return default
    if isinstance(value, float) and np.isnan(value):
        return default
    text = str(value).strip()
    if text == "" or text.lower() in {"nan", "none", "null"}:
        return default
    return float(text.replace(",", "."))


def _to_int(value: Any, default: int = 0) -> int:
    return int(round(_to_float(value, float(default))))


def _clean_optional_string(value: Any) -> Optional[str]:
    if value is None:
        return None
    if isinstance(value, float) and np.isnan(value):
        return None
    text = str(value).strip()
    if text == "" or text.lower() in {"nan", "none", "null"}:
        return None
    return text


def _safe_filename_part(value: Any) -> str:
    text = str(value).strip()
    text = re.sub(r"[^A-Za-z0-9_.-]+", "_", text)
    return text.strip("_") or "member"


def read_uploaded_household_config(config_path: Path | str) -> list[UploadedHouseholdConfig]:
    config_path = Path(config_path)
    if not config_path.exists():
        raise FileNotFoundError(f"Upload config not found: {config_path}")

    household_df = pd.ExcelFile(config_path).parse("household_parameters")
    if household_df.empty:
        raise ValueError(f"household_parameters sheet is empty: {config_path}")

    key_col = "Parameter" if "Parameter" in household_df.columns else household_df.columns[0]
    table = household_df.copy()
    table[key_col] = table[key_col].astype(str).str.strip()
    table["_key"] = table[key_col].map(_norm_key)
    table = table.drop(columns=[key_col]).set_index("_key")

    households: list[UploadedHouseholdConfig] = []
    for column in table.columns:
        raw = table[column].to_dict()
        household_name = _clean_optional_string(raw.get("household_name")) or str(column)
        pv_file = _clean_optional_string(raw.get("pv_profile_file"))
        load_file = _clean_optional_string(raw.get("load_profile_file"))
        if not load_file:
            raise ValueError(f"Missing load_profile_file for uploaded household {household_name}")

        households.append(
            UploadedHouseholdConfig(
                household_id=str(column),
                household_name=household_name,
                household_type=_to_int(raw.get("household_type"), 0),
                load_profile_file=load_file,
                pv_profile_file=pv_file,
                pv_capacity_kwp=_to_float(raw.get("pv_capacity_kwp"), 0.0),
                battery_capacity_kwh=_to_float(raw.get("battery_capacity_kwh"), 0.0),
                battery_p_max_kw=_to_float(raw.get("battery_p_max_kw"), 0.0),
                battery_eta=_to_float(raw.get("battery_eta"), 1.0),
                battery_soc_init=_to_float(raw.get("battery_soc_init"), 0.0),
                member_objective=_clean_optional_string(raw.get("member_objective")),
            )
        )
    return households


def read_uploaded_timeseries(csv_path: Path | str, value_column_candidates: tuple[str, ...] = ("kWh", "value", "Value")) -> pd.DataFrame:
    csv_path = Path(csv_path)
    if not csv_path.exists():
        raise FileNotFoundError(f"Uploaded CSV not found: {csv_path}")

    last_error = None
    for sep in (";", ",", "\t"):
        try:
            df = pd.read_csv(csv_path, sep=sep)
            if df.shape[1] < 2:
                raise ValueError("Expected timestamp and value columns")

            timestamp_col = next(
                (col for col in ("Time", "time", "Timestamp", "timestamp", "Date", "date") if col in df.columns),
                df.columns[0],
            )
            value_col = next((col for col in value_column_candidates if col in df.columns), df.columns[1])

            out = pd.DataFrame(
                {
                    "Timestamp": pd.to_datetime(df[timestamp_col], dayfirst=True, errors="coerce"),
                    "value": pd.to_numeric(df[value_col], errors="coerce"),
                }
            ).dropna(subset=["Timestamp"])
            out["value"] = out["value"].ffill().fillna(0.0)
            if out.empty:
                raise ValueError("No parseable rows")
            return out
        except Exception as exc:
            last_error = exc
    raise ValueError(f"Could not parse uploaded CSV {csv_path}: {last_error}")


def _normalize_timestamps(timestamps: pd.Series, timezone: Optional[str]) -> pd.Series:
    ts = pd.Series(pd.to_datetime(timestamps))
    if timezone:
        if ts.dt.tz is None:
            ts = ts.dt.tz_localize(timezone)
        else:
            ts = ts.dt.tz_convert(timezone)
    return ts


def _slice_timeseries(
    df: pd.DataFrame,
    *,
    start: Optional[pd.Timestamp | str],
    end: Optional[pd.Timestamp | str],
    max_steps: Optional[int],
    timezone: Optional[str],
) -> pd.DataFrame:
    out = df.copy()
    out["Timestamp"] = _normalize_timestamps(out["Timestamp"], timezone)
    if start is not None:
        out = out[out["Timestamp"] >= pd.to_datetime(start)]
    if end is not None:
        out = out[out["Timestamp"] <= pd.to_datetime(end)]
    if max_steps is not None:
        out = out.head(int(max_steps))
    return out.reset_index(drop=True)


def _time_key(timestamps: pd.Series) -> pd.Series:
    ts = pd.to_datetime(timestamps)
    return ts.dt.strftime("%m-%d %H:%M")


def _align_profile_to_timestamps(profile_df: pd.DataFrame, target_timestamps: pd.Series) -> np.ndarray:
    profile = profile_df.copy()
    profile["_time_key"] = _time_key(profile["Timestamp"])
    values_by_key = profile.drop_duplicates("_time_key").set_index("_time_key")["value"]
    aligned = _time_key(target_timestamps).map(values_by_key).fillna(0.0)
    return aligned.to_numpy(dtype=float)


def _profile_asset(asset_name: str, asset_type: str, timestamps: pd.Series, power: np.ndarray) -> Asset:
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


def build_core_ec_from_uploaded_dataset(config: UploadedDatasetConfig | None = None) -> EnergyCommunity:
    config = config or UploadedDatasetConfig()
    csv_dir = Path(config.csv_dir)
    member_json_dir = Path(config.member_json_dir) if config.member_json_dir is not None else csv_dir / "members"
    household_configs = read_uploaded_household_config(csv_dir / config.config_filename)

    ec = EnergyCommunity(config.latitude, config.longitude, config.tou, config.fit)
    ec.core_data_source = "csv_upload"
    ec.uploaded_dataset_dir = csv_dir
    ec.member_attributes_dir = member_json_dir
    ec.uploaded_member_json_dir = member_json_dir
    ec.uploaded_household_configs = household_configs

    for household in household_configs:
        load_df = read_uploaded_timeseries(csv_dir / household.load_profile_file)
        load_df = _slice_timeseries(
            load_df,
            start=config.start,
            end=config.end,
            max_steps=config.max_steps,
            timezone=config.timezone,
        )
        if load_df.empty:
            raise ValueError(f"No uploaded load rows selected for household {household.household_name}")

        timestamps = load_df["Timestamp"].reset_index(drop=True)
        load = load_df["value"].to_numpy(dtype=float)

        if household.pv_profile_file and household.pv_capacity_kwp > 0:
            pv_df = read_uploaded_timeseries(csv_dir / household.pv_profile_file)
            pv_df["Timestamp"] = _normalize_timestamps(pv_df["Timestamp"], config.timezone)
            pv = _align_profile_to_timestamps(pv_df, timestamps) * household.pv_capacity_kwp
        else:
            pv = np.zeros(len(load), dtype=float)

        member_type = HOUSEHOLD_TYPE_TO_MEMBER_TYPE.get(household.household_type, config.member_type)
        member = Member(household.household_name, member_type, [])
        member_attributes = {
                "member_id": household.household_name,
                "member_type": member_type,
                "source": "csv_upload",
                "source_household_id": household.household_id,
                "household_type": household.household_type,
                "household_type_name": member_type,
                "load_profile_file": household.load_profile_file,
                "pv_profile_file": household.pv_profile_file,
                "member_objective": household.member_objective,
                "pv_capacity_kwp": household.pv_capacity_kwp,
                "solar_panel_capacity": household.pv_capacity_kwp,
                "battery_capacity_kwh": household.battery_capacity_kwh,
                "battery_capacity": household.battery_capacity_kwh,
                "battery_p_max_kw": household.battery_p_max_kw,
                "battery_power": household.battery_p_max_kw,
                "battery_eta": household.battery_eta,
                "battery_efficiency": household.battery_eta,
                "battery_soc_init": household.battery_soc_init,
            }
        member.set_member_attributes(member_attributes)
        # Uploaded profiles are already member-level forecasts. Do not simulate
        # non-battery assets for CSV uploads; these profile assets are fixed
        # traces used for aggregation and plotting.
        member.add_asset(_profile_asset("uploaded_load", "UploadedLoad", timestamps, -load))
        if np.nanmax(pv) > 0:
            member.add_asset(_profile_asset("uploaded_pv", "UploadedPV", timestamps, pv))
        if household.battery_capacity_kwh > 0:
            battery = BatteryAsset(
                asset_name="uploaded_battery",
                capacity=household.battery_capacity_kwh,
                min_soc=0.0,
                max_soc=1.0,
                rated_power=household.battery_p_max_kw,
                efficiency=household.battery_eta,
            )
            battery.current_soc = household.battery_soc_init
            member.add_asset(battery)

        member.all_assets_states = pd.concat(
            [
                asset.states.assign(asset_name=asset.asset_name, asset_type=asset.asset_type)
                for asset in member.assets
                if not asset.states.empty
            ],
            ignore_index=True,
        )
        member.states = pd.DataFrame({"Timestamp": timestamps, "consumption": load, "generation": pv})
        member.states["net_balance"] = member.states["generation"] - member.states["consumption"]
        member.update_electricity_surplus_and_deficit()
        member.forecast_driven = True
        member.pre_battery_states = member.states.copy()
        member.pre_battery_all_assets_states = member.all_assets_states.copy()
        ec.add_member(member)

        if config.save_member_json:
            member_json_dir.mkdir(parents=True, exist_ok=True)
            safe_id = _safe_filename_part(member.member_id)
            safe_path = member_json_dir / f"member_{safe_id}.json"
            with safe_path.open("w", encoding="utf-8") as file:
                json.dump(
                    {
                        "member_id": member.member_id,
                        "member_type": member.member_type,
                        **member.member_static_attributes,
                    },
                    file,
                    indent=4,
                )

    ec.aggregate_members_states()
    ec.compute_aggregated_community_states()
    return ec


def uploaded_dataset_member_summary(ec: EnergyCommunity) -> pd.DataFrame:
    rows = []
    for member in ec.members:
        rows.append(
            {
                "member_id": member.member_id,
                "member_type": member.member_type,
                "household_type": getattr(member, "household_type", None),
                "load_profile_file": getattr(member, "load_profile_file", None),
                "pv_profile_file": getattr(member, "pv_profile_file", None),
                "pv_capacity_kwp": getattr(member, "pv_capacity_kwp", 0.0),
                "battery_capacity_kwh": getattr(member, "battery_capacity_kwh", 0.0),
                "battery_p_max_kw": getattr(member, "battery_p_max_kw", 0.0),
                "battery_eta": getattr(member, "battery_eta", 0.0),
                "rows": len(member.states),
                "total_consumption_kwh": member.states["consumption"].sum() if not member.states.empty else 0.0,
                "total_generation_kwh": member.states["generation"].sum() if not member.states.empty else 0.0,
            }
        )
    return pd.DataFrame(rows)
