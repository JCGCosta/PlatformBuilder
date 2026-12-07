from __future__ import annotations

from pathlib import Path
from typing import List, Optional, Tuple

import numpy as np
import pandas as pd

def _read_1col_profile(csv_path: Path, column_candidates=("kWh", "value", "Value")) -> np.ndarray:
    """
    Reads a CSV time series into a 1D numpy array.

    - Tries common separators (',' and ';')
    - Tries to find a numeric column (prefer known names)
    """
    csv_path = Path(csv_path)
    if not csv_path.exists():
        raise FileNotFoundError(f"Profile file not found: {csv_path}")

    # Try common separators
    last_err = None
    for sep in (",", ";", "\t"):
        try:
            df = pd.read_csv(csv_path, sep=sep)
            if df.shape[1] == 1:
                col = df.columns[0]
                s = pd.to_numeric(df[col], errors="coerce")
                if s.notna().any():
                    return s.ffill().fillna(0.0).to_numpy(dtype=float)
            # Try preferred columns
            for cand in column_candidates:
                if cand in df.columns:
                    s = pd.to_numeric(df[cand], errors="coerce")
                    return s.ffill().fillna(0.0).to_numpy(dtype=float)
            # Otherwise choose first numeric-ish col
            for col in df.columns:
                s = pd.to_numeric(df[col], errors="coerce")
                if s.notna().any():
                    return s.ffill().fillna(0.0).to_numpy(dtype=float)
            last_err = ValueError(f"No numeric column found in {csv_path}")
        except Exception as e:
            last_err = e
            continue
    raise last_err  # type: ignore[misc]


def load_household_profiles(
    data_dir: Path,
    load_profile_files: List[str],
    pv_profile_files: List[Optional[str]],
    pv_capacity_kwp_list: List[float] = None,
) -> Tuple[List[np.ndarray], List[np.ndarray]]:

    data_dir = Path(data_dir)
    load_profiles: List[np.ndarray] = []
    pv_profiles: List[np.ndarray] = []

    if pv_capacity_kwp_list is None:
        pv_capacity_kwp_list = [0.0] * len(load_profile_files)

    for lf, pf, kwp in zip(load_profile_files, pv_profile_files, pv_capacity_kwp_list):
        load = _read_1col_profile(data_dir / lf)
        load_profiles.append(load)

        if pf is None or str(pf).strip() == "" or float(kwp) <= 0.0:
            pv = np.zeros_like(load, dtype=float)
        else:
            pv_1kwp = _read_1col_profile(data_dir / pf)

            # length align
            if len(pv_1kwp) != len(load):
                n = min(len(pv_1kwp), len(load))
                pv_1kwp = pv_1kwp[:n]
                load_profiles[-1] = load[:n]

            pv = pv_1kwp * float(kwp)
        pv_profiles.append(pv)

    return load_profiles, pv_profiles


def load_da_prices(data_dir: Path, da_price_profile_file: str) -> np.ndarray:
    return _read_1col_profile(Path(data_dir) / da_price_profile_file, column_candidates=("ct/kWh", "price", "Price", "value"))


def infer_dt_hours_from_csv(csv_path: Path) -> float:
    csv_path = Path(csv_path)

    last_err = None
    for sep in (",", ";", "\t"):
        try:
            df = pd.read_csv(csv_path, sep=sep)
            if df.shape[0] < 3:
                raise ValueError(f"Too few rows to infer dt_hours from {csv_path}")

            # common timestamp column names (extend as needed)
            candidates = ("timestamp", "Time", "time", "datetime", "date", "Date", "Zeit", "Datum")
            ts_col = None
            for c in candidates:
                if c in df.columns:
                    ts_col = c
                    break

            # fallback: assume first column is timestamp if it parses well
            if ts_col is None:
                first = df.columns[0]
                parsed = pd.to_datetime(df[first], errors="coerce", utc=False)
                if parsed.notna().sum() >= max(5, int(0.8 * len(df))):
                    ts_col = first

            if ts_col is None:
                raise ValueError(f"No timestamp column found in {csv_path}")

            ts = pd.to_datetime(df[ts_col], errors="coerce", dayfirst=True, utc=False).dropna().sort_values()
            if len(ts) < 3:
                raise ValueError(f"Timestamp column '{ts_col}' could not be parsed in {csv_path}")

            diffs = ts.diff().dropna()
            if len(diffs) == 0:
                raise ValueError(f"Could not compute diffs from timestamps in {csv_path}")

            median_seconds = float(diffs.dt.total_seconds().median())
            if median_seconds <= 0:
                raise ValueError(f"Non-positive timestep inferred in {csv_path}")

            dt_hours_raw = median_seconds / 3600.0

            # snap to common grid to avoid float noise (optional but nice)
            common = [1.0, 0.5, 0.25, 1/6, 1/12]  # 60,30,15,10,5 min
            dt_hours = min(common, key=lambda x: abs(x - dt_hours_raw))
            if abs(dt_hours - dt_hours_raw) > 1e-3:
                dt_hours = dt_hours_raw

            return float(dt_hours)

        except Exception as e:
            last_err = e
            continue

    raise ValueError(f"Failed to infer dt_hours from {csv_path}. Last error: {last_err}")