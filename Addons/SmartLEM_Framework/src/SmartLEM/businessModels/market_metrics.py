import seaborn as sns
import numpy as np
import pandas as pd

import warnings
warnings.filterwarnings('ignore')
import random

import plotly.express as px
import plotly.graph_objects as go
from plotly.subplots import make_subplots

#Plot market: EC demand, surplus, bids and prices
def plot_EC_market(EC_LEM, TOU, FDI):
    #Plot deficit and surplus
     fig = go.Figure(data=[
         go.Scatter(name='Demand', x=EC_LEM['TIMESTAMP_R'], y=EC_LEM['deficit'],mode='lines', line=dict(width=0.5, color='blue'),
                     stackgroup='one'),
         go.Scatter(name='Surplus', x=EC_LEM['TIMESTAMP_R'],y=EC_LEM['surplus'],mode='lines', line=dict(width=0.5, color='green'),
                     stackgroup='two'),
         go.Scatter(name='Traded', x=EC_LEM['TIMESTAMP_R'],y=EC_LEM['traded_quantity'],mode='lines', line=dict(width=2, color='orange'),
                     stackgroup='three'),
         ])
     fig.update_layout(title_text='Bidding (demand and surplus) vs. traded quantity', template="plotly_white",
                       autosize=True, height=500, 
             xaxis=dict(showticklabels=True, title='Hour'),
             yaxis_title='kWh',
             legend=dict(orientation = "h",   # show entries horizontally
                 xanchor = "center",  # use center of legend as anchor
                 x = 0.5, y=1.1, bgcolor="whitesmoke", bordercolor="Green", borderwidth=2))
     fig.update_xaxes(tickmode='auto')
     fig.update_annotations(font_size=11)

    
     #Plot bidding prices
     #extract only the trading interval
     EC_LEMPrice=EC_LEM.loc[EC_LEM['traded_price']>0, :]
     EC_LEMPrice['ToU']=TOU
     EC_LEMPrice['FIT']=FDI
     fig = go.Figure(data=[
         go.Scatter(name='Bidding Price', x=EC_LEMPrice['TIMESTAMP_R'], y=EC_LEMPrice['bid_price'],mode='lines+markers', line=dict(width=1, color='red')),        
         go.Scatter(name='Trading Price', x=EC_LEMPrice['TIMESTAMP_R'],y=EC_LEMPrice['traded_price'],mode='lines+markers', line=dict(width=1, color='blue')),
         go.Scatter(name='ToU Tariff', x=EC_LEMPrice['TIMESTAMP_R'],y=EC_LEMPrice['ToU'],mode='lines', line=dict(width=2, color='orange')),
         go.Scatter(name='FIT Tariff', x=EC_LEMPrice['TIMESTAMP_R'],y=EC_LEMPrice['FIT'],mode='lines', line=dict(width=2, color='grey'))
         ])
     fig.update_layout(title_text='LEM bidding and trading prices',title_font_size=22,template="plotly_white",
             xaxis=dict(showticklabels=True, title='Hour'),
             yaxis_title='EURO',
             legend=dict(orientation="h", yanchor="bottom",y=-0.3, xanchor="left",  title=' '),
             title={ 'x':0.5, 'xanchor': 'center','yanchor': 'top'},font=dict(family="Balto",size=20))
     fig.update_xaxes(nticks=23)