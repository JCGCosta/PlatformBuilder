import seaborn as sns
import numpy as np
import pandas as pd

import warnings
warnings.filterwarnings('ignore')
import random

import plotly.express as px
import plotly.graph_objects as go
from plotly.subplots import make_subplots


#Plot consumption, generation for EC. Consumption is divided by types: shared, individual, HVAC and EV
def plot_cons_gen(df_states: pd.DataFrame, member_name: str):
    fig = go.Figure(data=[
        go.Scatter(name='Consumption', x=df_states['Timestamp'], y=-df_states['consumption'],mode='lines', line=dict(width=0.5, color='rgb(131, 90, 241)'),
                   stackgroup='one'),
        go.Scatter(name='Generation', x=df_states['Timestamp'],y=df_states['generation'],mode='lines', line=dict(width=0.5, color='rgb(162, 247, 15)'),
                   stackgroup='two'),
        go.Scatter(name='Net Balance', x=df_states['Timestamp'],y=df_states['net_balance'],mode="lines+markers", line=dict(width=1, color='red')),

        ])
    fig.update_layout(autosize=True, height=500, template='gridon',
                      title_text=f'Total consumption and generation for {member_name}',
            xaxis=dict(showticklabels=True, title='Timestamp'),
            yaxis_title='kWh',
            legend=dict(orientation = "h",   # show entries horizontally
                xanchor = "center",  # use center of legend as anchor
                x = 0.5, y=1.1, 
                bgcolor="whitesmoke",
                bordercolor="Green",
                borderwidth=2),
            title={ 'x':0.5, 'xanchor': 'center','yanchor': 'top'})
    fig.update_xaxes(tickmode='auto')
    return fig
  

def plot_member_assets_stacked(df_member_assets: pd.DataFrame, member_name: str):
    """
    Plot time series data for all assets in two interactive subplots using Plotly:
    - Subplot 1: Consumption
    - Subplot 2: Generation
    - Subplot 3: Battery charge/discharge (if applicable)

    Args:
        df_member_assets (pd.DataFrame): DataFrame with columns 
        ['Timestamp', 'consumption', 'generation', 'power', 'asset_name', 'asset_type'].
        It should contain time series data for each asset.
        member_name (str): Name of the member for whom the assets are being plotted.
    """
    df_sorted = df_member_assets.sort_values('Timestamp')
    asset_groups = df_sorted.groupby(['asset_name', 'asset_type'])

    # Create subplots with shared x-axis
    fig = make_subplots(
        rows=3, cols=1,
        shared_xaxes=True,
        vertical_spacing=0.1,
        subplot_titles=("Consumption by Asset", "Generation by Asset", "Battery Power")
    )
    
    # Subplot 1: Consumption
    for asset_name, group in asset_groups:
        consumption_series = group[(group['consumption'] > 0) & (group['asset_type'] != 'BatteryAsset')]
        if not consumption_series.empty:
            fig.add_trace(
                go.Scatter(
                    x=consumption_series['Timestamp'],
                    y=consumption_series['consumption'],
                    mode='lines',
                    name=f"{asset_name} (Consumption)"
                ),
                row=1, col=1
            )
    
    # Subplot 2: Generation
    for asset_name, group in asset_groups:
        generation_series = group[(group['generation'] > 0) & (group['asset_type'] != 'BatteryAsset')]
        if not generation_series.empty:
            fig.add_trace(
                go.Scatter(
                    x=generation_series['Timestamp'],
                    y=generation_series['generation'],
                    mode='lines',
                    name=f"{asset_name} (Generation)"
                ),
                row=2, col=1
            )
    # Subplot 3: Battery charge/discharge (if applicable)
    battery_series = df_sorted[df_sorted['asset_type'] == 'BatteryAsset']
    if not battery_series.empty:
        fig.add_trace(
                go.Scatter(
                    x=battery_series['Timestamp'],
                    y=battery_series['power'],
                    mode='lines',
                    name="Battery Power",
                ),
                row=3, col=1
            )

    # Update layout
    fig.update_layout(
    autosize=True,
        title_text=f"Energy Asset States for {member_name}",
                    legend=dict(orientation = "h",   # show entries horizontally
                xanchor = "center",  # use center of legend as anchor
                x = 0.5, y=1.1, 
                bgcolor="whitesmoke",
                bordercolor="Green",
                borderwidth=2),
            title={ 'x':0.5, 'xanchor': 'center','yanchor': 'top'},
        hovermode='x unified',
        template='gridon'
    )
    fig.update_yaxes(dict(title_font=dict(size=18), tickfont=dict(size=18),title_text="Consumption (kWh)"), row=1, col=1)
    fig.update_yaxes(dict(title_font=dict(size=18), tickfont=dict(size=18),title_text="Generation (kWh)"), row=2, col=1)
    fig.update_yaxes(dict(title_font=dict(size=18), tickfont=dict(size=18)),title_text="Battery Power (kW)", row=3, col=1)
    fig.update_xaxes(dict(title_font=dict(size=18), tickfont=dict(size=18),title_text="Timestamp"), row=3, col=1)
    return fig

#Plot market trading quantities, EC demand and surplus
def plot_EC_market(EC_states_after_LEM: pd.DataFrame):
    
    #Plot deficit and surplus
     fig = go.Figure(data=[
         go.Scatter(name='Demand', x=EC_states_after_LEM['Timestamp'], y=EC_states_after_LEM['deficit'],mode='lines', line=dict(width=0.5, color='mediumpurple'),
                     stackgroup='one'),
         go.Scatter(name='Surplus', x=EC_states_after_LEM['Timestamp'],y=EC_states_after_LEM['surplus'],mode='lines', line=dict(width=0.5, color='rgb(162, 247, 15)'),
                     stackgroup='two'),
         go.Scatter(name='Traded', x=EC_states_after_LEM['Timestamp'],y=EC_states_after_LEM['traded_quantity'],mode='lines', line=dict(width=2, color='orange'),
                     stackgroup='three'),
         ])
     fig.update_layout(title_text='Bidding quantity (demand and surplus) vs. traded quantity', template="gridon",
                       autosize=True, height=500, 
             xaxis=dict(showticklabels=True, title='Hour'),
             yaxis_title='kWh',
             legend=dict(orientation = "h",   # show entries horizontally
                 xanchor = "center",  # use center of legend as anchor
                 x = 0.5, y=1.1, bgcolor="whitesmoke", bordercolor="Green", borderwidth=2))
     fig.update_xaxes(tickmode='auto')
     fig.update_annotations(font_size=11)
     #fig.update_xaxes(nticks=23)
     return fig

#Plot bid vs traded prices
def plot_LEM_prices(EC_agg_after_LEM:pd.DataFrame, TOU: float, FIT: float):
    EC_LEMPrice=EC_agg_after_LEM.copy()
    if 'ToU' not in EC_LEMPrice.columns:
        EC_LEMPrice['ToU']=TOU
    if 'FiT' in EC_LEMPrice.columns:
        EC_LEMPrice['FIT']=EC_LEMPrice['FiT']
    elif 'FIT' not in EC_LEMPrice.columns:
        EC_LEMPrice['FIT']=FIT
    traded = EC_LEMPrice.loc[EC_LEMPrice['traded_price']>0, :]
    fig = go.Figure(data=[
         go.Scatter(name='Bid Price', x=traded['Timestamp'], y=traded['bid_price'],mode='lines+markers', line=dict(width=3, color='red')),        
         go.Scatter(name='Trading Price', x=traded['Timestamp'],y=traded['traded_price'],mode='lines+markers', line=dict(width=3, color='blue')),
         go.Scatter(name='ToU Tariff', x=EC_LEMPrice['Timestamp'],y=EC_LEMPrice['ToU'],mode='lines', line=dict(width=2, color='orange')),
         go.Scatter(name='FIT Tariff', x=EC_LEMPrice['Timestamp'],y=EC_LEMPrice['FIT'],mode='lines', line=dict(width=2, color='grey'))
         ])
    fig.update_layout(title_text='LEM bidding and trading prices',title_font_size=22,template="gridon",
             xaxis=dict(showticklabels=True, title='Hour'),
             yaxis_title='EURO',
             legend=dict(orientation="h", yanchor="bottom",y=-0.3, xanchor="left",  title=' '),
             title={ 'x':0.5, 'xanchor': 'center','yanchor': 'top'},font=dict(family="Balto",size=20)
             )
    fig.update_xaxes(nticks=23)
    return fig

def plot_supply_demand_step(df: pd.DataFrame, hour: str):
    '''Plot the supply and demand step curves.
    df should have the following columns 
    cols=['Timestamp', 'bid_quantity', 'bid_price', 'buying', 'traded_quantity', 'traded_price']'''
    # Clearing price
    clearing_price = round(df.loc[df['traded_price'] > 0, 'traded_price'].min(), 4)
    clearing_quantity = round(df.loc[df['traded_quantity'] > 0, 'traded_quantity'].sum()/2, 2)

    
    # Separate buyers and sellers
    buyers = df[df['buying'] == True].copy()
    sellers = df[df['buying'] == False].copy()

    # Sort for step curve: buyers by descending price, sellers by ascending price
    buyers.sort_values('bid_price', ascending=False, inplace=True)
    sellers.sort_values('bid_price', ascending=True, inplace=True)

    # Compute cumulative quantities for step curve
    buyers['cum_qty'] = buyers['bid_quantity'].cumsum()
    sellers['cum_qty'] = sellers['bid_quantity'].cumsum()

    # Create step points
    def step_points(q, p):
        q_step = [0]
        p_step = [p.iloc[0]]
        for i in range(len(q)):
            q_step.append(q.iloc[i])
            p_step.append(p.iloc[i])
            if i < len(q) - 1:
                q_step.append(q.iloc[i])
                p_step.append(p.iloc[i + 1])
        return q_step, p_step

    buyer_q, buyer_p = step_points(buyers['cum_qty'], buyers['bid_price'])
    seller_q, seller_p = step_points(sellers['cum_qty'], sellers['bid_price'])

    # Plot
    fig = go.Figure()

    fig.add_trace(go.Scatter(
        x=buyer_q, y=buyer_p,
        mode='lines',
        name='Demand (Buyers)',
        line=dict(color='blue')
    ))

    fig.add_trace(go.Scatter(
        x=seller_q, y=seller_p,
        mode='lines',
        name='Supply (Sellers)',
        line=dict(color='red')
    ))

    # Add clearing point
    fig.add_trace(go.Scatter(
        x=[clearing_quantity],
        y=[clearing_price],
        mode='markers+text',
        name='Clearing Point',
        marker=dict(size=10, color='green'),
        text=[f'Clearing Price: {clearing_price}<br>Quantity: {clearing_quantity}'],
        textposition='top center'
    ))

    # Add dotted lines
    fig.add_shape(type="line",
                  x0=0, x1=clearing_quantity,
                  y0=clearing_price, y1=clearing_price,
                  line=dict(dash='dot', color='green'))

    fig.add_shape(type="line",
                  x0=clearing_quantity, x1=clearing_quantity,
                  y0=0.1, y1=clearing_price,
                  line=dict(dash='dot', color='green'))

    fig.update_layout(
        title=f'LEM Supply and Demand Curves at {hour}',
        xaxis_title='Cumulative Quantity (kWh)',
        yaxis_title='Price (€/kWh)',
        legend_title='Market Side',
        template='plotly_white',
        hovermode='x unified'
    )
    return fig
