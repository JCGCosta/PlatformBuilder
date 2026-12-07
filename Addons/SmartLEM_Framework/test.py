import pandas as pd
import datetime
import warnings
warnings.filterwarnings('ignore')
import random
import json
from Framework.businessModels.LEM_agents import LEMCommunity
import Framework.core.Utils.Metrics as metrics
from Framework.core.EnergyCommunity import EnergyCommunity
from Framework.core.Member import Member
# import Assets
from Framework.assets.BaselineLoadAsset import BaselineLoad
from Framework.assets.WindAsset import WindAsset
from Framework.assets.PVAsset import PVAsset
from Framework.assets.BatteryAsset import BatteryAsset
from Framework.assets.HeatPumpAsset import HeatPumpAsset
from Framework.assets.EVAsset import EVAsset

import Framework.core.Visualization.plots as Plt

#Agigea, Constanta
latitude=44.092
longitude=28.616

TOU=0.3
FIT=0.1
no_intervals=1 #hourly data



EC=EnergyCommunity(latitude, longitude, TOU, FIT)
# Get weather data from csv file for Agigea, Constanta
EC.get_weather_data('data/weather/weather_data_07.csv')
# or from the weather_data attribute
#EC.get_weather_data() 
df_weather=EC.weather_data


#EC.reset_community()

# Add residential members without self-generation to the community 
n_no_gen=10
for i in range(0,n_no_gen):
    member=Member(member_id=i, member_type='residential', assets=[])
    # randomized values
    member.set_member_attributes(randomize=True)
    # from json files in data/members/member_id.json
    #member.set_member_attributes(randomize=False)
    EC.add_member(member)


# Add residential members with self-generation to the community 
n_with_gen=3
n_res=n_no_gen+n_with_gen #total residential members
for i in range(n_no_gen,n_res):
    member=Member(member_id=i, member_type='residential', assets=[])
    custom_config = {
        "load_capacity":round(random.uniform(5, 10), 2),
        "solar_panels": True,
        "solar_panel_capacity": round(random.uniform(5, 10), 2),
        "battery_storage": True,
        "battery_capacity": round(random.uniform(3, 10), 2),
        "ev_ownership": True,
        "ev_type": "battery",
        "ev_charging_level": "level 2"
    }
    member.set_member_attributes(randomize=True, custom_attrs=custom_config)
    # or from json files in data/members/member_id.json
    #member.set_member_attributes(randomize=False, custom_attrs=custom_config)
    EC.add_member(member)

# Add assets to residential members
for member in EC.members:
    member.create_member_states(EC.weather_data)
    member.add_asset(BaselineLoad('BaselineLoad', member.load_capacity*0.3, member.daily_profile, member.building_size, member.occupants, member.appliances))
    if member.solar_panels:
        member.add_asset(PVAsset('PV', member.solar_panel_capacity, latitude= EC.latitude, longitude=EC.longitude))
    if member.wind_turbines:
        member.add_asset(WindAsset('WT', member.wind_turbine_capacity)) 
    if member.heating_system=='heat pump':
        member.add_asset(HeatPumpAsset('HP', member.hvac_power))
    if member.battery_storage:
        member.add_asset(BatteryAsset('BESS', member.battery_capacity, 0.1,0.98, member.battery_power, 0.98))
    if member.ev_ownership and member.ev_charging:
        daily_distance_km = random.randint(10, 100)  # Random daily distance for EV
        member.add_asset(EVAsset('EV', member.ev_charging_level, daily_distance_km, ev_efficiency_kWh_per_km=0.2, charging_efficiency=0.9))

    #print(member)

# Simulate operation and get load and generation for the time series data for the residentials
for member in EC.members:
    #print(member.member_id) 
    member.simulate_assets_operation(EC.weather_data)
    df_member_assets=member.aggregate_assets_states()
    # Add battery operation if exists in assets' list
    for asset in member.assets:
        if isinstance(asset, BatteryAsset): 
            asset.simulate_operation(EC.weather_data)
            #Recalculate consumption, generation and net_balance
            df_member_assets=member.aggregate_assets_states()
    

# Add commercial members with self-generation to the community
n_com_with_gen=2
n_tot=n_res+n_com_with_gen #total number of members in EC
for i in range(n_res,n_tot):
    member=Member(member_id=i, member_type='commercial', assets=[])
    custom_config = {
        "load_capacity":round(random.uniform(20, 80), 2),
        "solar_panels": True,
        "solar_panel_capacity": round(random.uniform(20, 80), 2),
        "battery_storage": True,
        "battery_capacity": round(random.uniform(10, 40), 2),
        "ev_ownership": True,
        "ev_type": "battery",
        "ev_charging_level": "level 2",
        "heating_system":'heat pump',
        'hvac_power':12
    }
    member.set_member_attributes(randomize=True, custom_attrs=custom_config)
    # or from json files in data/members/member_id.json
    #member.set_member_attributes(randomize=False, custom_attrs=custom_config)
    EC.add_member(member)

# Add assets to commercial members
for i in range(n_res,n_tot):
    member=EC.members[i]
    #print(member)
    member.create_member_states(EC.weather_data)
    member.add_asset(BaselineLoad('BaselineLoad', member.load_capacity*0.5, member.daily_profile, member.building_size, member.occupants, member.appliances))
    if member.solar_panels:
        member.add_asset(PVAsset('PV', member.solar_panel_capacity, latitude= EC.latitude, longitude=EC.longitude))
    if member.wind_turbines:
        member.add_asset(WindAsset('WT', member.wind_turbine_capacity)) 
    if member.battery_storage:
        member.add_asset(BatteryAsset('BESS', member.battery_capacity, 0.1,0.98, member.battery_power, 0.98))
    if member.heating_system=='heat pump':
        member.add_asset(HeatPumpAsset('HP', member.hvac_power))
    if member.ev_ownership and member.ev_charging:
        daily_distance_km = random.randint(200, 220)  # Random daily distance for EV
        member.add_asset(EVAsset('EV', member.ev_charging_level, daily_distance_km, ev_efficiency_kWh_per_km=0.2, charging_efficiency=0.9))
        

    # Simulate operation and get load and generation for the time series data
    member.simulate_assets_operation(EC.weather_data)
    df_member_assets=member.aggregate_assets_states()
    # Add battery operation if exists in assets' list
    for asset in member.assets:
        if isinstance(asset, BatteryAsset): 
            asset.simulate_operation(EC.weather_data)
            #Recalculate consumption, generation and net_balance
            df_member_assets=member.aggregate_assets_states()

    
    
    
# Add a pv power plant to the community 
n_pvs=1
n_tot=n_res+n_com_with_gen #total number of members in EC
for i in range(n_tot,n_tot+n_pvs):
    member=Member(member_id=i, member_type='utility', assets=[])
    custom_config = {
        "load_capacity":5, # for self-consumption only
        "solar_panels": True,
        "solar_panel_capacity": 350
    }
    member.set_member_attributes(randomize=True, custom_attrs=custom_config)
    EC.add_member(member)
    
    # Add assets to PV system
    member.create_member_states(EC.weather_data)
    member.add_asset(BaselineLoad('BaselineLoad', member.load_capacity*0.5, member.daily_profile, member.building_size, member.occupants, member.appliances))
    if member.solar_panels:
        member.add_asset(PVAsset('PV', member.solar_panel_capacity, latitude= EC.latitude, longitude=EC.longitude))
    if member.battery_storage:
        member.add_asset(BatteryAsset('BESS', member.battery_capacity, 0.1,0.98, member.battery_power, 0.98))
    # Simulate operation and get load and generation for the time series data
    member.simulate_assets_operation(EC.weather_data)
    df_member_assets=member.aggregate_assets_states()
    # Add battery operation if exists in assets' list
    for asset in member.assets:
        if isinstance(asset, BatteryAsset): 
            asset.simulate_operation(EC.weather_data)
            #Recalculate consumption, generation and net_balance
            df_member_assets=member.aggregate_assets_states()




# Aggregate all assets operation and members' states at the EC level
all_states =EC.aggregate_members_states()
EC_states=EC.compute_community_states()
# Plot community states
fig=Plt.plot_cons_gen(EC_states, 'community')
fig.show('browser')

# Calculate costs and payments for the entire period
for member in EC.members:
    mcosts=member.calculate_hourly_costs(EC.TOU, EC.FIT)
    print(f'Member {member.member_id} Total cost: {mcosts.cost.sum():.2f} EUR,Total revenue: {mcosts.revenue.sum():.2f} EUR, Total payment: {mcosts.payment.sum():.2f} EUR')
all_costs=EC.aggregate_members_costs()
print(f'Community Total cost: {all_costs.cost.sum():.2f} EUR, Total revenue: {all_costs.revenue.sum():.2f} EUR, Total payment: {all_costs.payment.sum():.2f} EUR')






''' Filter for a day'''
target_date= pd.Timestamp.now().date()
target_date = pd.Timestamp("2025-02-07").date()
# Plot weather data for the target_date
import plotly.graph_objects as go

df_weather_target = df_weather[df_weather['Timestamp'].dt.date >= target_date]
# plot weather data
fig = go.Figure()
fig.add_trace(go.Scatter(x=df_weather_target['Timestamp'], y=df_weather_target['temperature'],
                         mode='lines', name='Temperature (°C)'))
fig.add_trace(go.Scatter(x=df_weather_target['Timestamp'], y=df_weather_target['cloudcover'],
                         mode='lines', name='Cloud Cover (%)'))
fig.add_trace(go.Scatter(x=df_weather_target['Timestamp'], y=df_weather_target['windspeed'],
                         mode='lines', name='Wind Speed (m/s)'))

fig.update_layout(
    autosize=True,
    title_text='',
    xaxis_title='Timestamp',
    yaxis_title='Value',
    legend=dict(orientation = "h",   # show entries horizontally
            xanchor = "center",  # use center of legend as anchor
            x = 0.5, y=1, 
            bgcolor="whitesmoke",
            bordercolor="Green",
            borderwidth=2,
            font=dict(size=18)),
    title={ 'x':0.5, 'xanchor': 'center','yanchor': 'top'},
    template='gridon',
    title_font=dict(size=22),
    xaxis=dict(title_font=dict(size=22), tickfont=dict(size=18)),
    yaxis=dict(title_font=dict(size=22), tickfont=dict(size=18)),
)
fig.show('browser')


# Plot EC states and members states for the target_date
EC_states_target=EC_states.loc[EC_states['Timestamp'].dt.date>=target_date,:]
fig=Plt.plot_cons_gen(EC_states_target, 'community')
fig.update_layout(
    autosize=True,
    template='gridon',
    title_font=dict(size=22),
    xaxis=dict(title_font=dict(size=22), tickfont=dict(size=18)),
    yaxis=dict(title_font=dict(size=22), tickfont=dict(size=18)),
    legend=dict(font=dict(size=18))
)
fig.show('browser')


# =============================================================================
# # Plot all residential members with res 
# for i in range(n_no_gen,n_res):
#     member=EC.members[i]
#     member_state_target=member.states
#     member_state_target=member_state_target.loc[member_state_target['Timestamp'].dt.date==target_date,:]
#     fig=Plt.plot_cons_gen(member_state_target, 'M'+str(member.member_id))
#     fig.show('browser')
#     member_all_states=member.all_assets_states
#     member_all_states_target=member_all_states.loc[member_all_states['Timestamp'].dt.date==target_date,:]
#     fig=Plt.plot_member_assets_stacked(member_all_states_target, 'M'+str(member.member_id))
#     fig.show('browser')
# 
# =============================================================================

# Plot all commercial members with res 
for i in range(n_res,n_tot):
    member=EC.members[i]
    member_state_target=member.states
    member_state_target=member_state_target.loc[member_state_target['Timestamp'].dt.date>=target_date,:]
    fig=Plt.plot_cons_gen(member_state_target, 'M commercial'+str(member.member_id))
    fig.show('browser')
    member_all_states=member.all_assets_states
    member_all_states_target=member_all_states.loc[member_all_states['Timestamp'].dt.date>=target_date,:]
    fig=Plt.plot_member_assets_stacked(member_all_states_target, 'M commercial'+str(member.member_id))
    fig.update_layout(
        title=' ',
        title_font=dict(size=22),
        legend=dict(font=dict(size=18))
    )
    fig.show('browser')
    # Plot operating modes of Heat Pump (if present)
    for asset in member.assets:
        if isinstance(asset, HeatPumpAsset):
            fig_hp = asset.plot_operating_modes()
            fig_hp.update_layout(autosize=True,title='',
                title_font=dict(size=10),
                xaxis=dict(title_font=dict(size=16), tickfont=dict(size=16)),
                yaxis1=dict(title_font=dict(size=16), tickfont=dict(size=16), nticks=8),
                yaxis2=dict(title_font=dict(size=16), tickfont=dict(size=16), nticks=8),
                font=dict(size=18))
            #fig_hp.show('browser')
            HPstates=asset.operating_mode_states
        if isinstance(asset, EVAsset):
            fig_ev = asset.plot_operating_modes()
            fig_ev.update_layout(autosize=True,title='',
                title_font=dict(size=10),
                xaxis=dict(title_font=dict(size=16), tickfont=dict(size=16)),
                yaxis1=dict(title_font=dict(size=16), tickfont=dict(size=16), nticks=8),
                yaxis2=dict(title_font=dict(size=16), tickfont=dict(size=16), nticks=8),
                font=dict(size=18))
            fig_ev.show('browser')
            EVstates=asset.operating_mode_states
        if isinstance(asset, BatteryAsset):
            fig_bat = asset.plot_operating_modes()
            fig_bat.update_layout(autosize=True,title='',
                title_font=dict(size=10),
                xaxis=dict(title_font=dict(size=16), tickfont=dict(size=16)),
                yaxis1=dict(title_font=dict(size=16), tickfont=dict(size=16), nticks=8),
                yaxis2=dict(title_font=dict(size=16), tickfont=dict(size=16), nticks=8),
                font=dict(size=18))
            fig_bat.show('browser')
            BESSstates=asset.operating_mode_states



'''-----Market Simulation for the selected day---'''
# All Timestamps from EC states
# EC_market = LEMCommunity(EC)
# Filter between start_time AM and end_time PM
start_time = datetime.time(0, 0)
end_time = datetime.time(23, 0)
EC_market = LEMCommunity(EC, time_window=(start_time, end_time), target_date=target_date)

pricing_mechanism = 'AUP'  # 'uniform' or 'AUP' or other pricing mechanism defined in pricing_mechanisms.py
EC_market.set_pricing_mechanism(pricing_mechanism)

while EC_market.time_index < len(EC_market.time_steps):
    # try:
    #     EC_market.step()
    # except Exception as e:
    #     print('Market issues:', e)
    EC_market.step()
    df_logs = pd.DataFrame([
    {
        "step": log["step"],
        "time": log["time"],
        "events": "\n".join(log["events"]),
        "extras": json.dumps(log.get("extras"), default=str)
    } for log in EC_market.step_logs ])
all_LEM=EC_market.aggregate_market_states()

# Process market data after LEM: merge all_states, all_LEM and all_costs
all_states_after_LEM= metrics.process_LEM_data(all_states, all_LEM, all_costs, no_intervals, TOU, FIT)
all_states_after_LEM=all_states_after_LEM.loc[all_states_after_LEM['Timestamp'].dt.date==target_date,:]

# Members' states after LEM
member_agg_states= metrics.member_metrics_after_LEM(all_states_after_LEM, no_intervals, TOU)

# EC states at Timestamp level
EC_agg_after_LEM= metrics.aggregate_EC_states_after_LEM (all_states_after_LEM, no_intervals, TOU, FIT)
# EC metrics for the entire period
EC_LEM_metrics= metrics.EC_metrics(EC_agg_after_LEM, no_intervals, TOU, FIT)

# Plot traded quantity
fig=Plt.plot_EC_market(EC_agg_after_LEM)
fig.update_layout(
    title_font=dict(size=22),
    xaxis=dict(title_font=dict(size=22), tickfont=dict(size=18)),
    yaxis=dict(title_font=dict(size=22), tickfont=dict(size=18)),
    legend=dict(font=dict(size=18))
)
fig.show('browser')

# Plot trading prices
fig=Plt.plot_LEM_prices(EC_agg_after_LEM, TOU, FIT)
fig.update_layout(
    title='',
    xaxis=dict(title_font=dict(size=22), tickfont=dict(size=18)),
    yaxis=dict(title_font=dict(size=22), tickfont=dict(size=18)),
    legend=dict(font=dict(size=18))
)
fig.show('browser')

# Plot intersection prices for an interval
cols=['Timestamp', 'bid_quantity', 'bid_price', 'buying', 'traded_quantity', 'traded_price']
df = all_LEM[cols]
hour=13
df_hour = df[df['Timestamp'].dt.hour == hour]
fig=Plt.plot_supply_demand_step(df_hour, str(hour))
fig.show('browser')


EC_LEM_metrics.to_csv('EC metrics with AUP.csv', index=False)

# Prices volatility
LEM_prices= metrics.market_volatility(EC_agg_after_LEM, 3, 6, no_intervals)

