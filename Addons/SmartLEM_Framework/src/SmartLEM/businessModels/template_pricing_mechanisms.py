import numpy as np
import pandas as pd
import pymarket as pm

def my_custom_pricing_mechanism(bids: pd.DataFrame, *args, **kwargs) -> (pm.TransactionManager, dict):
    """
    Generic pricing mechanism compatible with pymarket's Mechanism class.

    Parameters
    ----------
    bids : pd.DataFrame
        The bid table with columns: ['price', 'quantity', 'buying']
    args, kwargs :
        Additional arguments like TOU, FIT, penalties, etc.

    Returns
    -------
    trans : pm.TransactionManager
        All cleared transactions.
    extra : dict
        {
            'clearing quantity': float,
            'clearing price': float,
            'marginal buyer index': int (optional),
            'marginal seller index': int (optional),
            'iterations': int (optional),
            'unmatched demand/supply': float (optional)
        }
    """
    trans = pm.TransactionManager()
    
    # 1. Compute demand and supply curves
    buy, _ = pm.bids.demand_curve_from_bids(bids)
    sell, _ = pm.bids.supply_curve_from_bids(bids)
    
    # 2. Get intersection
    q_, b_, s_, price = pm.bids.intersect_stepwise(buy, sell)

    if b_ is None or s_ is None:
        return trans, {
            'clearing quantity': 0,
            'clearing price': None,
            'marginal buyer index': None,
            'marginal seller index': None
        }

    # 3. Trade logic...
    # (add your short/long side allocation here)

    # 4. Build and return the result
    extra = {
        'clearing quantity': q_,
        'clearing price': price,
        'marginal buyer index': b_,
        'marginal seller index': s_,
        # Optionally
        'iterations': kwargs.get('iteration_count', 1),
        'unmatched demand': bids.loc[bids['buying'], 'quantity'].sum(),
        'unmatched supply': bids.loc[~bids['buying'], 'quantity'].sum()
    }
    return trans, extra

class MyCustomMechanism(pm.Mechanism):
    def __init__(self, bids, *args, **kwargs):
        super().__init__(my_custom_pricing_mechanism, bids, *args, **kwargs)


