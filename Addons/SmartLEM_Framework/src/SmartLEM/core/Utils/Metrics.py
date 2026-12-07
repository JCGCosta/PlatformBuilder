import seaborn as sns
import numpy as np
import pandas as pd
import warnings
warnings.filterwarnings('ignore')
from .Tariffs import attach_tariff_vector
# Define a custom function for 'Pt' to calculate the mean of values greater than 0
def mean_gt_zero(series):
    return series[series > 0].mean()

def process_LEM_data(all_states: pd.DataFrame, all_LEM: pd.DataFrame, all_costs: pd.DataFrame, no_intervals: int, TOU:float, FIT:float):
    # Process the LEM data to calculate costs, revenues, and payments after LEM
    # Merge all_states with all_LEM and all_costs
    all_states_after_LEM=all_states.merge(all_costs, on=['Timestamp', 'member_id'], how='left')
    all_states_after_LEM=all_states_after_LEM.merge(all_LEM, on=['Timestamp', 'member_id'], how='left')
    all_states_after_LEM = attach_tariff_vector(all_states_after_LEM, TOU, FIT)
    #Payment per kwh - prices/no_intervals
    all_states_after_LEM['cost_after_LEM']=((all_states_after_LEM['deficit']-all_states_after_LEM['traded_deficit'])*all_states_after_LEM['ToU']+all_states_after_LEM['traded_deficit']*all_states_after_LEM['traded_price'])/no_intervals
    all_states_after_LEM['revenue_after_LEM']=((all_states_after_LEM['surplus']-all_states_after_LEM['traded_surplus'])*all_states_after_LEM['FiT']+all_states_after_LEM['traded_surplus']*all_states_after_LEM['traded_price'])/no_intervals
    all_states_after_LEM['payment_after_LEM']=all_states_after_LEM['cost_after_LEM']-all_states_after_LEM['revenue_after_LEM']
    #G_used
    all_states_after_LEM['G_used']=all_states_after_LEM[['consumption', 'generation']].min(axis=1) #without LEM
    all_states_after_LEM['G_used_after_LEM']=all_states_after_LEM['generation']+all_states_after_LEM['traded_deficit'] #add the demand covered from LEM from others
    all_states_after_LEM['G_used_after_LEM']=all_states_after_LEM[['consumption', 'G_used_after_LEM']].min(axis=1)
    return all_states_after_LEM

def member_metrics_after_LEM(all_states_after_LEM:pd.DataFrame, no_intervals:int, TOU:float):
        # Group by 'member_id' and aggregate 
    all_states_after_LEM = all_states_after_LEM.copy()
    if "ToU" in all_states_after_LEM.columns:
        all_states_after_LEM["Pay_no_RES_interval"] = all_states_after_LEM["consumption"] * all_states_after_LEM["ToU"] / no_intervals
    cols = ['member_id', 
            'cost', 'cost_after_LEM',
            'revenue', 'revenue_after_LEM',
            'payment','payment_after_LEM',
            'consumption', 'generation',  
            'deficit', 'traded_deficit', 'surplus','traded_surplus',
            'traded_price','traded_quantity', 'bid_price', 'bid_quantity',
            'G_used', 'G_used_after_LEM']
    if "Pay_no_RES_interval" in all_states_after_LEM.columns:
        cols.append("Pay_no_RES_interval")
    member_agg_states = all_states_after_LEM[cols].groupby(['member_id'], as_index=False).agg({
        'consumption': 'sum',
        'generation': 'sum',
        'deficit': 'sum',
        'surplus': 'sum',
        'bid_quantity': 'sum',
        'bid_price': mean_gt_zero,
        'traded_deficit': 'sum',
        'traded_surplus': 'sum',
        'traded_price': mean_gt_zero,
        'cost': 'sum',
        'revenue': 'sum',
        'payment': 'sum',  
        'cost_after_LEM': 'sum',     
        'revenue_after_LEM': 'sum',
        'payment_after_LEM': 'sum', 
        'G_used': 'sum',
        'G_used_after_LEM': 'sum',
        **({"Pay_no_RES_interval": "sum"} if "Pay_no_RES_interval" in all_states_after_LEM.columns else {})
    })
    #Transform power to Energy
    cols=['consumption', 'generation',  'deficit', 'traded_deficit', 'surplus','traded_surplus',
    'bid_quantity', 'G_used', 'G_used_after_LEM']
    for col in cols:
        member_agg_states[col]=member_agg_states[col]/no_intervals
        
    member_agg_states['traded_price'].fillna(0, inplace=True)
    #Generation used
    member_agg_states['G_used']=member_agg_states[['consumption', 'generation']].min(axis=1) #without LEM
    #1.SSI
    member_agg_states['SSI']=member_agg_states['G_used']/member_agg_states['consumption']
    member_agg_states['SSI_LEM']=member_agg_states['G_used_after_LEM']/member_agg_states['consumption']
    #2.SCI
    member_agg_states['SCI']=member_agg_states['G_used']/member_agg_states['generation']
    member_agg_states['SCI_LEM']=member_agg_states['G_used_after_LEM']/member_agg_states['generation']
    #3.LEM QI
    member_agg_states['LemQI']=0 
    member_agg_states.loc[member_agg_states['deficit']>0, 'LemQI']=member_agg_states['traded_deficit']/member_agg_states['deficit']
    member_agg_states.loc[member_agg_states['surplus']>0, 'LemQI']=member_agg_states['traded_surplus']/member_agg_states['surplus']
    #4.STR, DCR
    member_agg_states['STR']=member_agg_states['traded_surplus']/member_agg_states['surplus']
    member_agg_states['DTR']=member_agg_states['traded_deficit']/member_agg_states['deficit']
    #4. EEI - Energy Efficiency Index (EEI)
    member_agg_states['EEI']= (member_agg_states['generation']/member_agg_states['consumption'])*100
    #5. GDI - Grid dependence index
    member_agg_states['GDI']=(member_agg_states['deficit']-member_agg_states['traded_deficit'])/member_agg_states['consumption']*100
    #6. TEI - Trading efficiency index
    member_agg_states['TEI']=member_agg_states['payment_after_LEM']/member_agg_states['generation']
    #7. FST- Financial savings from trading
    member_agg_states['FST']=(member_agg_states['payment']-member_agg_states['payment_after_LEM'])/member_agg_states['payment']*100
    #8. CS - Cost Savings
    if "Pay_no_RES_interval" in member_agg_states.columns:
        member_agg_states['Pay_no_RES'] = member_agg_states.pop("Pay_no_RES_interval")
    else:
        member_agg_states['Pay_no_RES']=member_agg_states['consumption']*TOU
    member_agg_states['CS_with_RES']=(member_agg_states['Pay_no_RES']-member_agg_states['payment'])/member_agg_states['Pay_no_RES']*100
    member_agg_states['CS_with_LEM']=(member_agg_states['Pay_no_RES']-member_agg_states['payment_after_LEM'])/member_agg_states['Pay_no_RES']*100
    #9. ETR - Energy Trading Ratio
    member_agg_states['ETR']=member_agg_states['traded_surplus']/member_agg_states['traded_deficit']
    return member_agg_states


def aggregate_EC_states_after_LEM(all_states_after_LEM: pd.DataFrame,no_intervals:int, TOU:float, FIT:float):
    '''Aggregate all states after LEM and group by Timestamp''' 
    cols = ['Timestamp', 'step',
            'consumption', 'generation',  'deficit', 'traded_deficit', 'surplus','traded_surplus',
            'traded_price','traded_quantity', 'bid_price', 'bid_quantity', 
            'cost', 'revenue', 'payment',
            'cost_after_LEM', 'revenue_after_LEM', 'payment_after_LEM',
            'G_used', 'G_used_after_LEM']
    if "ToU" in all_states_after_LEM.columns:
        cols.append("ToU")
    if "FiT" in all_states_after_LEM.columns:
        cols.append("FiT")
    # Group by 'TIMESTAMP_R' and aggregate
    EC_agg_after_LEM = all_states_after_LEM[cols].groupby(['Timestamp'], as_index=False).agg({
        'step': 'mean',
        'consumption': 'sum',
        'generation': 'sum',
        'deficit': 'sum','traded_deficit':'sum',
        'surplus': 'sum','traded_surplus':'sum',
        'traded_quantity':sum, 'bid_quantity':sum,
        'traded_price': mean_gt_zero,'bid_price':mean_gt_zero, 
        'cost': 'sum',
        'revenue': 'sum',
        'payment': 'sum',
        'cost_after_LEM': 'sum',
        'revenue_after_LEM': 'sum',
        'payment_after_LEM': 'sum',
        'G_used': 'sum',
        'G_used_after_LEM': 'sum',
        **({"ToU": "mean"} if "ToU" in all_states_after_LEM.columns else {}),
        **({"FiT": "mean"} if "FiT" in all_states_after_LEM.columns else {})
    })
    EC_agg_after_LEM['traded_price'].fillna(0, inplace=True)
    EC_agg_after_LEM['traded_quantity']=EC_agg_after_LEM['traded_quantity']/2

    #Final Net Exchange with Grid
    EC_agg_after_LEM['NetEC']=EC_agg_after_LEM['surplus']-EC_agg_after_LEM['deficit']
    if "ToU" not in EC_agg_after_LEM.columns:
        EC_agg_after_LEM["ToU"] = TOU
    if "FiT" not in EC_agg_after_LEM.columns:
        EC_agg_after_LEM["FiT"] = FIT
    EC_agg_after_LEM['CostEC']=0
    EC_agg_after_LEM.loc[EC_agg_after_LEM['NetEC']<0,'CostEC']=abs(EC_agg_after_LEM.loc[EC_agg_after_LEM['NetEC']<0,'NetEC'])*EC_agg_after_LEM.loc[EC_agg_after_LEM['NetEC']<0,'ToU']/no_intervals
    EC_agg_after_LEM['RevEC']=0
    EC_agg_after_LEM.loc[EC_agg_after_LEM['NetEC']>=0,'RevEC']=EC_agg_after_LEM.loc[EC_agg_after_LEM['NetEC']>=0,'NetEC']*EC_agg_after_LEM.loc[EC_agg_after_LEM['NetEC']>=0,'FiT']/no_intervals
    EC_agg_after_LEM['PayEC']=EC_agg_after_LEM['CostEC']-EC_agg_after_LEM['RevEC']   
    return EC_agg_after_LEM

#EC metrics per period for the entire period
def EC_metrics(EC_agg_after_LEM: pd.DataFrame,no_intervals:int, TOU:float, FIT:float):
    #Aggregate daily EC values
    price_summary = {}
    if "ToU" in EC_agg_after_LEM.columns:
        price_summary["ToU_avg"] = EC_agg_after_LEM["ToU"].mean()
    if "FiT" in EC_agg_after_LEM.columns:
        price_summary["FiT_avg"] = EC_agg_after_LEM["FiT"].mean()
    EC_LEM_metrics=EC_agg_after_LEM.drop(columns=['Timestamp', 'step', 'ToU', 'FiT'], errors='ignore').sum().to_frame().T
    for key, value in price_summary.items():
        EC_LEM_metrics[key] = value
    # Compute average prices
    EC_LEM_metrics['bid_price']=EC_LEM_metrics['bid_price']/len(EC_LEM_metrics)
    EC_LEM_metrics['traded_price']=EC_LEM_metrics['traded_price']/len(EC_LEM_metrics)
    #Transform power to Energy
    cols=['consumption', 'generation',  'deficit', 'traded_deficit', 'surplus','traded_surplus',
    'bid_quantity', 'G_used', 'G_used_after_LEM']
    for col in cols:
        EC_LEM_metrics[col]=EC_LEM_metrics[col]/no_intervals
    #EC KPI
    # SSI and SCI EC without LEM
    EC_LEM_metrics['SSI_EC']=round(EC_LEM_metrics['G_used']/EC_LEM_metrics['consumption'],2)*100
    EC_LEM_metrics['SCI_EC']=round(EC_LEM_metrics['G_used']/EC_LEM_metrics['generation'],2)*100
    # print(f"Self-Sustainability Index (SSI) without LEM: {EC_LEM_metrics['SSI_EC'].values}")
    # print(f"Self-Consumption Index (SCI) without LEM: {EC_LEM_metrics['SCI_EC'].values}")
    # SSI and SCI EC with LEM
    EC_LEM_metrics['SSI_EC_LEM']=round(EC_LEM_metrics['G_used_after_LEM']/EC_LEM_metrics['consumption'],2)*100
    EC_LEM_metrics['SCI_EC_LEM']=round(EC_LEM_metrics['G_used_after_LEM']/EC_LEM_metrics['generation'],2)*100
    # print(f"Self-Sustainability Index (SSI) after LEM: {EC_LEM_metrics['SSI_EC_LEM'].values}")
    # print(f"Self-Consumption Index (SCI) after LEM: {EC_LEM_metrics['SCI_EC_LEM'].values}")
    #GDI EC
    EC_LEM_metrics['GDI_EC']=round((EC_LEM_metrics['deficit']-EC_LEM_metrics['traded_deficit'])/EC_LEM_metrics['consumption']*100,2)
    # print(f"Grid dependence index {EC_LEM_metrics['GDI_EC'].values}")
    #STR, DCR
    EC_LEM_metrics['STR']=round(EC_LEM_metrics['traded_surplus']/(EC_LEM_metrics['generation']-EC_LEM_metrics['consumption']),2)
    EC_LEM_metrics['DTR']=round(EC_LEM_metrics['traded_deficit']/(EC_LEM_metrics['consumption']-EC_LEM_metrics['generation']),2)
    # print(f"Surplus Trading Ratio (STR): {EC_LEM_metrics['STR'].values}")
    # print(f"Deficit Trading Ratio (DTR): {EC_LEM_metrics['DTR'].values}")
    #Payment
    if "ToU" in EC_agg_after_LEM.columns:
        EC_LEM_metrics['Pay_no_RES']=round((EC_agg_after_LEM["consumption"] * EC_agg_after_LEM["ToU"] / no_intervals).sum(), 2)
    else:
        EC_LEM_metrics['Pay_no_RES']=round(EC_LEM_metrics['consumption']*TOU,2)
    # print(f"Payment without RES (payment) {EC_LEM_metrics['Pay_no_RES'].values}")
    # print(f"Payment of the members {round(EC_LEM_metrics['payment'],2).values}")
    # print( f"Payment of members after LEM {round(EC_LEM_metrics['payment_after_LEM'],2).values}")
    # print(f"Total payment of the EC {round(EC_LEM_metrics['PayEC'],2).values}")
    #VS
    EC_LEM_metrics['VS_without_LEM']=round(EC_LEM_metrics['payment']-EC_LEM_metrics['PayEC'],2)
    EC_LEM_metrics['VS_LEM']=round(EC_LEM_metrics['payment_after_LEM']-EC_LEM_metrics['PayEC'],2)
    # print(f"Value share before LEM {EC_LEM_metrics['VS_without_LEM'].values}")
    # print(f"Value share after LEM {EC_LEM_metrics['VS_LEM'].values}")
    #CS-Cost savings
    EC_LEM_metrics['CS_with_RES']=round((EC_LEM_metrics['Pay_no_RES']-EC_LEM_metrics['payment'])/EC_LEM_metrics['Pay_no_RES'],2)*100
    # print (f"Cost savings with RES: {EC_LEM_metrics['CS_with_RES'].values}")
    EC_LEM_metrics['CS_with_EC']=round(EC_LEM_metrics['VS_without_LEM']/EC_LEM_metrics['payment'],2)*100
    # print (f"Cost savings with EC: {EC_LEM_metrics['CS_with_EC'].values}")
    EC_LEM_metrics['CS_with_RES_EC']=round((EC_LEM_metrics['Pay_no_RES']-EC_LEM_metrics['PayEC'])/EC_LEM_metrics['Pay_no_RES'],2)*100
    # print (f"Cost savings with RES and EC: {EC_LEM_metrics['CS_with_RES_EC'].values}")
    EC_LEM_metrics.fillna(0, inplace=True)
    return EC_LEM_metrics


# calulate LEM volatility KPIs
def market_volatility(EC_agg_after_LEM:pd.DataFrame,short_period:int,medium_period:int, no_intervals:int):
    # For demonstration, creating a sample DataFrame
    # date_rng = pd.date_range(start='2023-01-01', periods=96, freq='15T')
    # LEM_prices = pd.DataFrame(date_rng, columns=['date'])
    # LEM_prices['traded_price'] = np.random.uniform(low=20, high=80, size=(96,))

    # Or extract traded_prices from EC_agg_after_LEM
    LEM_prices=EC_agg_after_LEM[['Timestamp', 'traded_price', 'traded_quantity']].copy()
    
    # Calculate Moving Averages (MA)
    LEM_prices['MA_Short'] = LEM_prices['traded_price'].rolling(window=short_period).mean()
    LEM_prices['MA_Medium'] = LEM_prices['traded_price'].rolling(window=medium_period).mean()
    
    # Calculate Exponential Moving Averages (EMA)
    LEM_prices['EMA_Short'] = LEM_prices['traded_price'].ewm(span=short_period, adjust=False).mean()
    LEM_prices['EMA_Medium'] = LEM_prices['traded_price'].ewm(span=medium_period, adjust=False).mean()
    
    # Calculate Momentum
    momentum_period = no_intervals  # This can be adjusted (e.g., 4 intervals = 1 hour)
    LEM_prices['Momentum'] = LEM_prices['traded_price'] - LEM_prices['traded_price'].shift(momentum_period)
    
    # Calculate Moving Average Convergence Divergence (MACD)
    LEM_prices['MACD'] = LEM_prices['EMA_Short'] - LEM_prices['EMA_Medium']
    LEM_prices['MACD_Signal'] = LEM_prices['MACD'].ewm(span=short_period, adjust=False).mean()
    
    # Calculate Bollinger Bands (BB)
    LEM_prices['BB_Middle'] = LEM_prices['traded_price'].rolling(window=short_period).mean()
    LEM_prices['BB_StdDev'] = LEM_prices['traded_price'].rolling(window=short_period).std()
    LEM_prices['BB_Upper'] = LEM_prices['BB_Middle'] + (LEM_prices['BB_StdDev'] * 2)
    LEM_prices['BB_Lower'] = LEM_prices['BB_Middle'] - (LEM_prices['BB_StdDev'] * 2)
    
    # Calculate Commodity Channel Index (CCI)
    tp = (LEM_prices['traded_price'] + LEM_prices['traded_price'] + LEM_prices['traded_price']) / 3
    ma = tp.rolling(window=short_period).mean()
    md = tp.rolling(window=short_period).apply(lambda x: np.fabs(x - x.mean()).mean())
    LEM_prices['CCI'] = (tp - ma) / (0.015 * md)
    
    # Calculate Accumulation/Distribution Line (A/D)
    LEM_prices['Price_Change'] = LEM_prices['traded_price'].diff()
    LEM_prices['Volume'] = LEM_prices['traded_quantity']
    LEM_prices['MF_Multiplier'] = (LEM_prices['traded_price'] - LEM_prices['traded_price'].min()) - (LEM_prices['traded_price'].max() - LEM_prices['traded_price'])
    LEM_prices['MF_Multiplier'] /= (LEM_prices['traded_price'].max() - LEM_prices['traded_price'].min())
    LEM_prices['MF_Volume'] = LEM_prices['MF_Multiplier'] * LEM_prices['Volume']
    LEM_prices['A/D'] = LEM_prices['MF_Volume'].cumsum()
    
    # Calculate Chaikin Money Flow (CMF)
    LEM_prices['CMF'] = LEM_prices['MF_Volume'].rolling(window=short_period).sum() / LEM_prices['Volume'].rolling(window=short_period).sum()
    LEM_prices.fillna(0, inplace=True)
    return LEM_prices
