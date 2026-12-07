from __future__ import annotations

import json
from pathlib import Path

import pandas as pd


def clean_hourly_tariffs(hourly_tariffs: pd.DataFrame) -> pd.DataFrame:
    tariffs = hourly_tariffs.copy()
    tariffs["hour"] = pd.to_numeric(tariffs["hour"], errors="coerce").fillna(0).astype(int).clip(0, 23)
    tariffs["ToU"] = pd.to_numeric(tariffs["ToU"], errors="coerce").ffill().bfill().fillna(0.3).astype(float)
    tariffs["FiT"] = pd.to_numeric(tariffs["FiT"], errors="coerce").ffill().bfill().fillna(0.1).astype(float)
    tariffs = tariffs.drop_duplicates("hour", keep="last").sort_values("hour")

    missing_hours = sorted(set(range(24)).difference(set(tariffs["hour"])))
    if missing_hours:
        defaults = pd.DataFrame(
            {
                "hour": missing_hours,
                "ToU": [float(tariffs["ToU"].mean())] * len(missing_hours),
                "FiT": [float(tariffs["FiT"].mean())] * len(missing_hours),
            }
        )
        tariffs = pd.concat([tariffs, defaults], ignore_index=True)

    return tariffs.sort_values("hour").reset_index(drop=True)


def tariff_vector_from_hourly(timestamps, hourly_tariffs: pd.DataFrame) -> pd.DataFrame:
    timestamps = pd.Series(pd.to_datetime(timestamps)).reset_index(drop=True)
    hourly = clean_hourly_tariffs(hourly_tariffs).set_index("hour")
    out = pd.DataFrame({"Timestamp": timestamps})
    out["_hour"] = out["Timestamp"].dt.hour
    out["ToU"] = out["_hour"].map(hourly["ToU"]).astype(float)
    out["FiT"] = out["_hour"].map(hourly["FiT"]).astype(float)
    return out.drop(columns=["_hour"])


def normalize_tariff_vector(timestamps, tariffs, fit=None) -> pd.DataFrame:
    timestamps = pd.Series(pd.to_datetime(timestamps)).reset_index(drop=True)

    if isinstance(tariffs, pd.DataFrame):
        tariff_df = tariffs.copy()
        if {"hour", "ToU", "FiT"}.issubset(tariff_df.columns):
            return tariff_vector_from_hourly(timestamps, tariff_df)
        if {"Timestamp", "ToU", "FiT"}.issubset(tariff_df.columns):
            tariff_df["Timestamp"] = pd.to_datetime(tariff_df["Timestamp"])
            merged = pd.DataFrame({"Timestamp": timestamps}).merge(
                tariff_df[["Timestamp", "ToU", "FiT"]],
                on="Timestamp",
                how="left",
            )
            merged["ToU"] = pd.to_numeric(merged["ToU"], errors="coerce").ffill().bfill()
            merged["FiT"] = pd.to_numeric(merged["FiT"], errors="coerce").ffill().bfill()
            return merged
        if {"ToU", "FiT"}.issubset(tariff_df.columns) and len(tariff_df) == len(timestamps):
            return pd.DataFrame(
                {
                    "Timestamp": timestamps,
                    "ToU": pd.to_numeric(tariff_df["ToU"], errors="coerce").ffill().bfill().to_numpy(dtype=float),
                    "FiT": pd.to_numeric(tariff_df["FiT"], errors="coerce").ffill().bfill().to_numpy(dtype=float),
                }
            )

    if isinstance(tariffs, pd.Series) and isinstance(fit, pd.Series):
        if len(tariffs) != len(timestamps) or len(fit) != len(timestamps):
            raise ValueError("Tariff vectors must match the timestamp vector length.")
        return pd.DataFrame(
            {
                "Timestamp": timestamps,
                "ToU": tariffs.to_numpy(dtype=float),
                "FiT": fit.to_numpy(dtype=float),
            }
        )

    if fit is not None:
        return pd.DataFrame(
            {
                "Timestamp": timestamps,
                "ToU": [float(tariffs)] * len(timestamps),
                "FiT": [float(fit)] * len(timestamps),
            }
        )

    raise ValueError(
        "Tariffs must be a DataFrame with either hourly columns "
        "['hour', 'ToU', 'FiT'] or timestamp-vector columns ['Timestamp', 'ToU', 'FiT']."
    )


def attach_tariff_vector(df: pd.DataFrame, tariffs, fit=None) -> pd.DataFrame:
    out = df.copy()
    vector = normalize_tariff_vector(out["Timestamp"], tariffs, fit)
    out["ToU"] = vector["ToU"].to_numpy(dtype=float)
    out["FiT"] = vector["FiT"].to_numpy(dtype=float)
    return out


def tariff_bounds(tariffs: pd.DataFrame) -> tuple[float, float]:
    vector = normalize_tariff_vector(
        tariffs["Timestamp"] if "Timestamp" in tariffs.columns else pd.date_range("2000-01-01", periods=24, freq="h"),
        tariffs,
    )
    return float(vector["ToU"].max()), float(vector["FiT"].min())


def tariff_averages(tariffs: pd.DataFrame) -> tuple[float, float]:
    vector = normalize_tariff_vector(
        tariffs["Timestamp"] if "Timestamp" in tariffs.columns else pd.date_range("2000-01-01", periods=24, freq="h"),
        tariffs,
    )
    return float(vector["ToU"].mean()), float(vector["FiT"].mean())


def save_tariffs_json(hourly_tariffs: pd.DataFrame, path: str | Path = "data/tariffs.json") -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tariffs = clean_hourly_tariffs(hourly_tariffs)
    payload = {
        "schema": "smartlem_hourly_tariffs_v1",
        "tariffs": tariffs.to_dict(orient="records"),
    }
    with path.open("w", encoding="utf-8") as file:
        json.dump(payload, file, indent=4)
    return path
