from __future__ import annotations
import numpy as np
import pandas as pd

import warnings
warnings.filterwarnings('ignore')

import plotly.graph_objects as go
from plotly.subplots import make_subplots
from ..core.Asset import Asset

class HeatPumpAsset(Asset):
    def __init__(self, asset_name: str, hvac_power: float, cop_heating: float=3.0, cop_cooling: float=2, cop_dhw: float=3.5):
    
        super().__init__(asset_name, 'HeatPump', True)
        self.hvac_power = hvac_power
        self.cop_heating = cop_heating
        self.cop_cooling = cop_cooling  
        self.cop_dhw = cop_dhw  
        self.operating_mode_states=pd.DataFrame() # Holds the consumption for Heating/cooling and water heating


    def simulate_operation(self, weather: pd.DataFrame):
        super().create_asset_states(weather)
        assigned_days = set()
        preferred_water_temp = 50
        # Extract member attributes
        insulation = getattr(self.owner, "building_insulation", "medium")
        occupants = getattr(self.owner, "occupants", 2)
        building_surface_area= getattr(self.owner, "building_surface_area", 1) 
        volume = building_surface_area * 2.5  # Assume 2.5 m2 height for the building

        # Set insulation response 
        # with HVAC effect
        decay_map_exp = {"low": 0.4, "medium": 0.3, "high": 0.1}
        alpha_exp = decay_map_exp.get(insulation, 0.02)
        # without HVAC effect
        decay_map = {"low": 0.03, "medium": 0.02, "high": 0.01}
        alpha = decay_map.get(insulation, 0.02)

        k_map = {"low": 0.9, "medium": 0.6, "high": 0.4}
        k = k_map.get(insulation, 0.6)/1000  # Thermal conductivity factor
   
        # Comfort temperature targets
        temp_indoor_winter = 22
        temp_indoor_summer = 27
        deadband = 1.0  # Deadband for HVAC operation

        # Initialize arrays
        n = len(weather)
        indoor_temp = np.zeros(n)
        temp_outdoor = weather["temperature"]
        indoor_temp[0] = 24 # Initial indoor temperature
        hvac_consumption = np.zeros(n)
        dhw_consumption = np.zeros(n)
        hvac_mode = np.zeros(n)
        temp_change_from_hvac = np.zeros(n)  # Initialize HVAC temperature change array
        delta_t = np.zeros(n)  # Initialize temperature change array
        heating_requirement = np.zeros(n)  # Initialize heating requirement array
        cooling_requirement = np.zeros(n)  # Initialize heating requirement array
        # Window size for thermal average (12 hours)
        temp_buffer = [indoor_temp[0]] * 12  # Buffer for past indoor temperatures, initialized with the first value
        window_size = 12

        for t in range(1, n):
            #temp_outdoor[t] = weather["temperature"].iloc[t]+5
            wind_speed = weather["windspeed"].iloc[t]
            # Compute thermal average from past 24 hours (or less if t < 24)
            window = temp_buffer[-window_size:] if len(temp_buffer) >= window_size else temp_buffer
            temp_avg = np.mean(window)
            
            # Calculate indoor temperature based on outdoor temperature and thermal average without HVAC effect
            indoor_temp[t]=indoor_temp[t-1]+(temp_outdoor[t] - indoor_temp[t-1]) * alpha  # Update with linear decay in winter
            delta_t[t] = indoor_temp[t] - indoor_temp[t-1] # keep track of temperature change
            delta_t[t] = np.clip(delta_t[t], -2, 2)  # Limit temperature change to avoid extreme fluctuations
    
            # Apply HVAC feedback effect on inside temperature
            if hvac_mode[t-1] == 1:  # Heating mode
                # indoor temp without HVAC effect but with inertial response
                indoor_temp[t] = temp_outdoor[t] + (temp_avg - temp_outdoor[t]) * np.exp(-alpha_exp) # Update with exponential decay for summer
                delta_t[t] = indoor_temp[t-1] - indoor_temp[t]
                delta_t[t] = np.clip(delta_t[t], -2, 2)
                # HVAC heating effect
                temp_change_from_hvac[t] = (hvac_consumption[t-1] * self.cop_heating) / (volume * k)  # Heating effect
                # Adjust based on previous indoor temperature
                indoor_temp[t]=temp_outdoor[t]+temp_change_from_hvac[t]-delta_t[t]


            elif hvac_mode[t-1] == -1:  # Cooling mode
                # indoor temp without HVAC effect but with inertial response
                indoor_temp[t] = temp_outdoor[t] + (temp_avg - temp_outdoor[t]) * np.exp(-alpha_exp) # Update with exponential decay for summer
                delta_t[t] = indoor_temp[t] - indoor_temp[t-1]
                delta_t[t] = np.clip(delta_t[t], -2, 2)
                # HVAC cooling effect
                temp_change_from_hvac[t] = (hvac_consumption[t-1] * self.cop_cooling) / (volume * k)  # Cooling effect
                # Adjust based on previous indoor temperature
                indoor_temp[t]=temp_outdoor[t]-temp_change_from_hvac[t]+delta_t[t]
                
            else:  # No HVAC mode, temperature remains unchanged
                temp_change_from_hvac[t] = 0

            indoor_temp[t] = np.clip(indoor_temp[t], indoor_temp[t-1]-3, indoor_temp[t-1]+3)  # Limit indoor temperature change to avoid extreme fluctuations
            # Update the temperature buffer with the current indoor temperature
            temp_buffer.append(indoor_temp[t])
            
            # Calculate HVAC mode and consumption based on indoor temperature
            if (indoor_temp[t] < temp_indoor_winter - deadband): #or (indoor_temp[t] >= temp_indoor_winter - deadband and indoor_temp[t] < temp_indoor_winter + deadband)  :
                hvac_mode[t] = 1  # Heating mode
                # Calculate heating requirement based on indoor and outdoor temperatures
                heating_requirement[t] = volume*(temp_indoor_winter+deadband-temp_outdoor[t])*k  # Heating requirement
                hvac_consumption[t] = heating_requirement[t] / self.cop_heating # Convert to energy consumption

            elif (indoor_temp[t] >= temp_indoor_summer+deadband): #or (indoor_temp[t] > temp_indoor_summer - deadband and indoor_temp[t] <= temp_indoor_summer + deadband):
                hvac_mode[t] = -1  # Cooling mode
                # Calculate cooling requirement based on indoor and outdoor temperatures
                cooling_requirement[t] = volume*(max(temp_outdoor[t], indoor_temp[t])-temp_indoor_summer-deadband)*k  # Cooling requirement
                #cooling_requirement[t] = volume*(indoor_temp[t]-temp_indoor_summer-deadband)*k  # Cooling requirement
                hvac_consumption[t] = cooling_requirement[t] / self.cop_cooling # Convert to energy consumption

            else:
                hvac_consumption[t] = 0

            # DHW energy (daily hot water consumption randomly assigned to an interval of 2 hours)
            day = t // 24
            if day in assigned_days:
                continue  # Skip if we've already assigned DHW for this day

            # Compute cold water temperature for the day
            temp_cold = np.clip(temp_outdoor[t], 5, 15)

            # Compute daily DHW energy (in kWh)
            # assume 30 liters/occupant per day for DHW
            dhw_energy = (min(occupants, 10) * 30 * 4.186 * (preferred_water_temp - temp_cold)) / (3600 * self.cop_dhw)
            # Random hour for this day
            random_hour = np.random.randint(0, 24)
            hour_for_WH = day * 24 + random_hour
            if hour_for_WH >= n-2:
                continue
            dhw_consumption[hour_for_WH] = dhw_energy/2
            dhw_consumption[hour_for_WH+1]=dhw_energy/2 # Spread over 2 hours for DHW consumption
            # Mark day as assigned
            assigned_days.add(day)

        # Retain the temperature and consumption for further analysis
        self.operating_mode_states = pd.DataFrame({
            'Timestamp': weather['Timestamp'],
            'outdoor_temp': temp_outdoor,
            'wind_speed': weather['windspeed'],
            'indoor_temp': indoor_temp,
            'hvac_consumption': hvac_consumption,
            'dhw_consumption': dhw_consumption,
            'total_consumption': hvac_consumption + dhw_consumption,
            'temp_indoor_winter': temp_indoor_winter,
            'temp_indoor_summer': temp_indoor_summer,
            'hvac_mode': hvac_mode,
            'temp_change_from_hvac': temp_change_from_hvac,
            'delta_t': delta_t
        })

        # Update asset states with total consumption
        total_power = -(hvac_consumption + dhw_consumption)
        super().update_asset_states(total_power)
        return total_power
            
    def measurement_interface():
        """Placeholder for measurement interface, to be implemented if real-time data is available."""
        pass

    def update_from_measurement(self):
        if self.measurement_interface is None:
            raise ValueError("Measurement interface not set.")
        power = - self.measurement_interface()  # Get real-time baseline load data
        # parse and use data to update self.asset_state
        return power
    
    def plot_operating_modes(self, start_time_frame: pd.Timestamp.date = None, end_time_frame: pd.Timestamp.date = None):
        """
        Plot the operating modes of the heat pump asset with two subplots:
        - Top: Indoor/Outdoor temperatures
        - Bottom: HVAC and DHW consumption
        """
        if self.operating_mode_states.empty:
            raise ValueError("No operating mode states available. Run simulate_operation first.")
        
        if start_time_frame is not None:
            if end_time_frame is None:
                end_time_frame = start_time_frame + pd.Timedelta(days=1)
            operating_mode_states_day = self.operating_mode_states[
                (self.operating_mode_states['Timestamp'].dt.date >= start_time_frame) &
                (self.operating_mode_states['Timestamp'].dt.date < end_time_frame)
            ]
        else:
            operating_mode_states_day = self.operating_mode_states

        # Create subplot figure
        fig = make_subplots(rows=2, cols=1, shared_xaxes=True,
                            subplot_titles=("Indoor vs Outdoor Temperature", "Heat Pump Energy Consumption"),horizontal_spacing=0.01,)

        # Top: Temperature
        fig.add_trace(go.Scatter(x=operating_mode_states_day['Timestamp'], y=operating_mode_states_day['outdoor_temp'], 
                                mode='lines+markers', name='Outdoor Temp (°C)', line=dict(color='red', dash='dash')),
                    row=1, col=1)
        fig.add_trace(go.Scatter(x=operating_mode_states_day['Timestamp'], y=operating_mode_states_day['indoor_temp'], 
                                mode='lines+markers', name='Indoor Temp (°C)', line=dict(color='violet')),
                    row=1, col=1)
        fig.add_trace(go.Scatter(x=operating_mode_states_day['Timestamp'], y=operating_mode_states_day['temp_indoor_winter'], 
                                mode='lines', name='Heating Setpoint', line=dict(color='lightblue', dash='dot')),
                    row=1, col=1)
        fig.add_trace(go.Scatter(x=operating_mode_states_day['Timestamp'], y=operating_mode_states_day['temp_indoor_summer'] , 
                                mode='lines', name='Heating Setpoint', line=dict(color='lightpink', dash='dot')),
                    row=1, col=1)

        # Bottom: Consumption
        fig.add_trace(go.Scatter(x=operating_mode_states_day['Timestamp'], y=operating_mode_states_day['hvac_consumption'], 
                                mode='lines+markers', name='HVAC Consumption (kWh)', line=dict(color='orange')),
                    row=2, col=1)
        fig.add_trace(go.Scatter(x=operating_mode_states_day['Timestamp'], y=operating_mode_states_day['dhw_consumption'], 
                                mode='lines+markers', name='Water Heating Consumption (kWh)', line=dict(color='blue')),
                    row=2, col=1)
        # fig.add_trace(go.Scatter(x=operating_mode_states_day['Timestamp'], y=operating_mode_states_day['temp_change_from_hvac'], 
        #                         mode='lines+markers', name='temp_change_from_hvac', line=dict(color='green')),row=2, col=1)

        fig.update_layout(title_text=f"Heat Pump Operating Modes from {start_time_frame} to {end_time_frame}",
            xaxis2_title='Timestamp',
            legend=dict(orientation = "h",   # show entries horizontally
                             xanchor = "center",  # use center of legend as anchor
                             x = 0.5, y=-0.3),
            template='gridon',
            #margin=dict(t=60, b=40),
            yaxis1=dict(title='Temperature (°C)', nticks=12),
            yaxis2=dict(title='Energy Consumption (kWh)', nticks=12)
            )
        return fig