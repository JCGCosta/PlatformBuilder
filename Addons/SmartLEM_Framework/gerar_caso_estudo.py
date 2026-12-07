import streamlit as st
import pandas as pd
import datetime, warnings, random
import plotly.graph_objects as go

from src.SmartLEM.core.Utils.SyntheticData import generate_synthetic_member
from src.SmartLEM.core.EnergyCommunity import EnergyCommunity
from src.SmartLEM.core.Visualization import plots as Plt

warnings.filterwarnings('ignore')

st.set_page_config(layout="wide")
st.title("SMART-LEM Energy Community Simulator")
no_intervals=1 #hourly data in case of weather-based simulation

# Sidebar inputs
latitude = st.sidebar.number_input("Latitude", value=44.4268)
longitude = st.sidebar.number_input("Longitude", value=26.1025)
TOU = st.sidebar.number_input("TOU (EUR/kWh)", value=0.3)
FIT = st.sidebar.number_input("FIT (EUR/kWh)", value=0.1)
n_no_gen = st.sidebar.slider("Residential members without self-generation", 1, 100, 25)
n_with_gen = st.sidebar.slider("Residential members with self-generation", 1, 20, 5)
n_com_with_gen = st.sidebar.slider("Commercial members with self-generation", 0, 10, 2)
n_pvs = st.sidebar.slider("PV Power Plants", 0, 5, 1)
pv_capacity = st.sidebar.number_input("PV Capacity (kW)", value=100.0)
num_members = n_no_gen + n_with_gen + n_com_with_gen + n_pvs
pricing_mechanism = st.sidebar.selectbox("LEM Pricing Mechanism", ['UP', 'AUP'])

# Date and time selection
target_date = st.sidebar.date_input("Target Date", pd.Timestamp.now().date())
start_time = st.sidebar.time_input("Start Time", datetime.time(0, 0))
end_time = st.sidebar.time_input("End Time", datetime.time(23, 0))

if st.button("Run Simulation"):
    EC=EnergyCommunity(latitude, longitude, TOU, FIT)
    EC.get_weather_from_api()
    df_weather=EC.weather_data

    # Add residential members without self-generation
    for i in range(0,n_no_gen):
        member = generate_synthetic_member(
            energy_community=EC,
            member_id=i,
            member_type="residential",
            can_have_self_gen=False
        )

    # Add residential members with self-generation
    n_res=n_no_gen+n_with_gen
    for i in range(n_no_gen,n_res):
        member = generate_synthetic_member(
            energy_community=EC,
            member_id=i,
            member_type="residential",
            can_have_self_gen=True,
            force_solar_gen=True
        )

    # Add commercial members with self-generation
    n_tot = n_res + n_com_with_gen
    for i in range(n_res, n_tot):
        member = generate_synthetic_member(
            energy_community=EC,
            member_id=i,
            member_type="commercial",
            can_have_self_gen=True,
            force_solar_gen=True
        )

    # Add a pv power plant to the community
    for i in range(n_tot, n_tot + n_pvs):
        member = generate_synthetic_member(
            energy_community=EC,
            member_id=i,
            member_type="utility",
            override_params={
                "load_capacity": 5,
                "solar_panels": True,
                "solar_panel_capacity": pv_capacity
            }
        )

    for member in EC.members:
        print(member.states)
        member.states.to_csv(f"data/caso_estudo/member_results_{str(member.member_id)}.csv", index=False)

    all_states = EC.aggregate_members_states()
    EC_states = EC.compute_aggregated_community_states()

    st.subheader("Community Consumption and Generation")
    fig = Plt.plot_cons_gen(EC_states, 'community')
    st.plotly_chart(fig, use_container_width=True)
