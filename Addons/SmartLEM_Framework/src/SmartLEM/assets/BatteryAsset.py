from __future__ import annotations
import numpy as np
import pandas as pd

import warnings
warnings.filterwarnings('ignore')

import plotly.graph_objects as go
from plotly.subplots import make_subplots
from ..core.Asset import Asset

class BatteryAsset(Asset):
    def __init__(self, asset_name: str, capacity: float, min_soc: float, max_soc: float, rated_power: float, efficiency: float):
        super().__init__(asset_name, 'BatteryAsset', True)
        self.capacity = capacity
        self.min_soc = min_soc
        self.max_soc = max_soc
        self.rated_power = rated_power
        self.efficiency = efficiency # Charging/discharging efficiency (0 < η ≤ 1)
        self.operating_mode_states = pd.DataFrame()  # DataFrame to hold auxiliary states like SoC, charge, discharge

    def simulate_operation(self, weather: pd.DataFrame):
        super().create_asset_states(weather)

        battery_current_soc = 0.1 * self.capacity  # Initial SoC (10%)
        self.charge = np.zeros(len(weather))
        self.discharge = np.zeros(len(weather))
        self.power = np.zeros(len(weather))
        self.SOC = np.zeros(len(weather)) + battery_current_soc

        for t, row in weather.iterrows():
            time_step = row['Timestamp']
            try:
                member_state = self.owner.get_state(time_step)
                net_balance = member_state['net_balance'].values[0]
            except Exception as e:
                print(f"[Warning] Could not retrieve member state for {time_step}: {e}")
                continue

            # Charging: use efficiency when storing energy
            if net_balance > 0:
                charge_potential = min(net_balance, (self.max_soc * self.capacity - battery_current_soc) / self.efficiency)
                charge_potential = min(charge_potential, self.rated_power)
                battery_current_soc += charge_potential * self.efficiency

                self.charge[t] = round(charge_potential, 8)
                self.power[t] = -round(charge_potential, 8)

            # Discharging: apply efficiency loss when extracting energy
            elif net_balance < 0 and battery_current_soc > self.min_soc * self.capacity:
                discharge_potential = min(abs(net_balance), (battery_current_soc - self.min_soc * self.capacity) * self.efficiency)
                discharge_potential = min(discharge_potential, self.rated_power)
                battery_current_soc -= discharge_potential / self.efficiency

                self.discharge[t] = round(discharge_potential, 8)
                self.power[t] = round(discharge_potential, 8)

            # Save SoC
            self.SOC[t] = battery_current_soc

        # Update asset states in one shot
        super().update_asset_states(self.power)
        self.operating_mode_states = pd.DataFrame({
            'Timestamp': weather['Timestamp'],
            'SOC': self.SOC,
            'charge': -self.charge,
            'discharge': self.discharge
        })
        return self.power
    
    def measurement_interface():
        """Placeholder for measurement interface, to be implemented if real-time data is available."""
        pass
       
    def update_from_measurement(self):
        if self.measurement_interface is None:
            raise ValueError("Measurement interface not set.")
        power = self.measurement_interface()  # Get real-time baseline load data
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
        
        # Create subplot figure for BatteryAsset
        fig = make_subplots(rows=2, cols=1, shared_xaxes=True,
                    subplot_titles=("State of Charge (SOC)", "Charge/Discharge Power"), horizontal_spacing=0.01)

        # Top: SOC
        fig.add_trace(go.Scatter(
            x=operating_mode_states_day['Timestamp'],
            y=operating_mode_states_day['SOC'],
            mode='lines+markers',
            name='SOC (kWh)',
            line=dict(color='green')
        ), row=1, col=1)

        # Bottom: Charge/Discharge
        fig.add_trace(go.Scatter(
            x=operating_mode_states_day['Timestamp'],
            y=operating_mode_states_day['charge'],
            mode='lines+markers',
            name='Charge (kWh)',
            line=dict(color='blue')
        ), row=2, col=1)
        fig.add_trace(go.Scatter(
            x=operating_mode_states_day['Timestamp'],
            y=operating_mode_states_day['discharge'],
            mode='lines+markers',
            name='Discharge (kWh)',
            line=dict(color='red')
        ), row=2, col=1)

        fig.update_layout(
            title_text=f"Battery Operating Modes from {start_time_frame} to {end_time_frame}",
            xaxis2_title='Timestamp',
            legend=dict(orientation="h", xanchor="center", x=0.5, y=-0.3),
            template='gridon',
            yaxis1=dict(title='SOC (kWh)', nticks=12),
            yaxis2=dict(title='Charge/Discharge (kWh)', nticks=12)
        )
        return fig