# Low-level market-clearing wrapper used by the LEM agent layer.
# It clears an already prepared bid table with UP/AUP and is intentionally
# independent of Core, TUW, and bid-generation strategy internals.
import pandas as pd

from .pricing_AUP import adjusted_uniform_price_mechanism
from .pricing_UP import uniform_price_mechanism


def clear_bids_with_smartlem_pricing(
    bids: pd.DataFrame,
    mechanism: str = "UP",
    *,
    fit: float = 0.1,
    tou: float = 0.25,
    aup_step: float = 0.1,
    aup_max_iterations: int = 10,
) -> pd.DataFrame:
    output_columns = [
        "Timestamp",
        "member_id",
        "bid_quantity",
        "bid_price",
        "buying",
        "traded_quantity",
        "traded_price",
        "traded_deficit",
        "traded_surplus",
        "clearing_quantity",
        "clearing_price",
    ]
    required = {"Timestamp", "member_id", "quantity", "price", "buying"}
    missing = required.difference(bids.columns)
    if missing:
        raise ValueError(f"Missing bid columns: {sorted(missing)}")

    mechanism = mechanism.upper()
    if mechanism not in {"UP", "AUP"}:
        raise ValueError("mechanism must be 'UP' or 'AUP'")

    rows = []
    for timestamp, ts_bids in bids.groupby("Timestamp", sort=True):
        local_bids = ts_bids.reset_index(drop=True).copy()
        local_bids.index.name = "bid_id"
        market_bids = local_bids[["quantity", "price", "buying"]].copy()

        if mechanism == "UP":
            transactions, extras = uniform_price_mechanism(market_bids)
        else:
            transactions, extras = adjusted_uniform_price_mechanism(
                market_bids,
                FIT=fit,
                TOU=tou,
                step=aup_step,
                max_iterations=aup_max_iterations,
            )

        trans_df = transactions.get_df()
        if trans_df.empty:
            for _, bid in local_bids.iterrows():
                rows.append(
                    {
                        "Timestamp": timestamp,
                        "member_id": bid["member_id"],
                        "bid_quantity": bid["quantity"],
                        "bid_price": bid["price"],
                        "buying": bool(bid["buying"]),
                        "traded_quantity": 0.0,
                        "traded_price": 0.0,
                        "traded_deficit": 0.0,
                        "traded_surplus": 0.0,
                        "clearing_quantity": extras.get("clearing quantity", 0.0),
                        "clearing_price": extras.get("clearing price", 0.0),
                    }
                )
            continue

        traded_by_bid = trans_df.groupby("bid").agg({"quantity": "sum", "price": "mean"}).reset_index()
        local_results = local_bids.merge(traded_by_bid, left_index=True, right_on="bid", how="left", suffixes=("_bid", "_trade"))
        local_results["quantity_trade"] = local_results["quantity_trade"].fillna(0.0)
        local_results["price_trade"] = local_results["price_trade"].fillna(0.0)

        for _, bid in local_results.iterrows():
            traded_quantity = float(bid["quantity_trade"])
            buying = bool(bid["buying"])
            rows.append(
                {
                    "Timestamp": timestamp,
                    "member_id": bid["member_id"],
                    "bid_quantity": bid["quantity_bid"],
                    "bid_price": bid["price_bid"],
                    "buying": buying,
                    "traded_quantity": traded_quantity,
                    "traded_price": float(bid["price_trade"]),
                    "traded_deficit": traded_quantity if buying else 0.0,
                    "traded_surplus": traded_quantity if not buying else 0.0,
                    "clearing_quantity": extras.get("clearing quantity", 0.0),
                    "clearing_price": extras.get("clearing price", 0.0),
                }
            )

    return pd.DataFrame(rows, columns=output_columns)
