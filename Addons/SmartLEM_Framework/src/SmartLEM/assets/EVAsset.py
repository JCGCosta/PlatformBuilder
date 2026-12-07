from __future__ import annotations
import numpy as np
import pandas as pd

import warnings
warnings.filterwarnings('ignore')
import random

import plotly.graph_objects as go
from ..core.Asset import Asset


class EVAsset(Asset):
    def __init__(self, asset_name: str, ev_charging_level: str, daily_distance_km: float = 30, **kwargs):
        """ Initializes the EVAsset with the given parameters."""
    
        super().__init__(asset_name, 'EV', True)
        self.asset_name = asset_name
        self.ev_charging_level = ev_charging_level  # Charging level (e.g., level 1, level 2, level 3)
        # Map charging level to available charging station power(s)
        charging_level_map = {
            'level 1': 2.3,
            'level 2': float(random.choice([7.5, 11])),  # Ensure float
            'level 3': 22.0,
        }
        self.charging_station_power = charging_level_map.get(
            ev_charging_level.lower(), 7.5
        )

        self.daily_distance_km = daily_distance_km  # Daily distance driven by the EV
        self.ev_efficiency_kWh_per_km = kwargs.get('ev_efficiency_kWh_per_km', 0.2)  # Energy consumption of the EV in kWh/km
        self.charging_efficiency = kwargs.get('charging_efficiency', 0.9)  # Charging efficiency of the EV
        self.operating_mode_states = pd.DataFrame()  # Holds the consumption for Heating/cooling and water heating

    # Function to generate random EV charging profiles
    def generate_ev_charging_profile(self):
        """
        Generates a random hourly EV charging profile ensuring that the total daily charge matches daily_ev_charge_needed.

        Parameters:
        - daily_ev_charge_needed (float): Required daily EV charging energy (kWh).
        - charging_station_power (list): Available charging power levels (kW).

        Returns:
        - np.array: Hourly charging profile (24 values, either 0, 7.5, 11, or 22).
        """

        np.random.seed()  # Ensure randomness on each run
        charging_profile = np.zeros(24)  # 24-hour profile initialized with zeros

        remaining_energy = self.daily_ev_charge_needed  # Track remaining energy to charge

        # Define time preference for charging (e.g., more probability in the evening)
        preferred_hours = list(range(18, 24)) + list(range(0, 6))  # Higher chance at night
        non_preferred_hours = list(range(6, 18))  # Less probability in the day

        while remaining_energy > 0:
            # Randomly pick an hour (favor evening/night)
            if np.random.rand() < 0.7 and preferred_hours:  # 70% probability for night charging
                hour = np.random.choice(preferred_hours)
            else:
                hour = np.random.choice(non_preferred_hours)

            if remaining_energy < self.charging_station_power:
                # If remaining energy is less than the charging station power, charge only what is left
                charging_profile[hour] = remaining_energy
                remaining_energy = 0  # Set remaining energy to zero after this charge
            else:
                charging_profile[hour] = self.charging_station_power  # Assign to the selected hour
                remaining_energy -= self.charging_station_power  # Reduce remaining energy

        return charging_profile
    def simulate_operation(self, weather: pd.DataFrame):
        super().create_asset_states(weather)
         # Compute daily EV energy consumption
        self.daily_ev_consumption = self.daily_distance_km * self.ev_efficiency_kWh_per_km  # kWh/day
        # Adjust for charging losses
        self.daily_ev_charge_needed = self.daily_ev_consumption / self.charging_efficiency
        self.operating_mode_states = weather[['Timestamp']].copy()  # Initialize DataFrame with timestamps from weather data
        self.operating_mode_states['EV Charging (kW)'] = 0.0  # Initialize EV charging profile column
        self.operating_mode_states['Daily Distance (km)'] = self.daily_distance_km  # Add daily distance column
        self.operating_mode_states['EV Consumption (kWh/km)'] = self.daily_ev_consumption  # Add EV efficiency column
        for date in self.operating_mode_states['Timestamp'].dt.date.unique():
            daily_profile = self.generate_ev_charging_profile()

            # Mask for current day
            day_mask = self.operating_mode_states['Timestamp'].dt.date == date
            day_indices = self.operating_mode_states.loc[day_mask].index
            n_hours = len(day_indices)

            # Ensure the profile matches the available time steps
            if len(daily_profile) == n_hours:
                self.operating_mode_states.loc[day_indices, 'EV Charging (kW)'] = daily_profile
            elif len(daily_profile) > n_hours:
                self.operating_mode_states.loc[day_indices, 'EV Charging (kW)'] = daily_profile[:n_hours]
            else:
                self.operating_mode_states.loc[day_indices, 'EV Charging (kW)'] = np.pad(daily_profile, (0, n_hours - len(daily_profile)), mode='constant')

        # Update asset states with total consumption
        total_power = -(self.operating_mode_states['EV Charging (kW)']).to_numpy()  # Convert to numpy array and negate for consumption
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
        
        fig = go.Figure()
        width_ms = 3600000  # 1 hour in ms

        fig.add_trace(go.Bar(
            x=operating_mode_states_day['Timestamp'],
            y=operating_mode_states_day['EV Charging (kW)'],
            name='EV Charging (kW)',
            marker=dict(color='lightgreen'),
            width=[width_ms] * len(operating_mode_states_day)  # width per bar
        ))
        # Add daily distance as annotation/note
        avg_daily_distance = operating_mode_states_day['Daily Distance (km)'].mean()
        fig.update_layout(
                title='EV Charging Profile',
                xaxis_title='Timestamp',
                yaxis_title='Charging Power (kW)',
                template='gridon',
                annotations=[
                    dict(
                        xref='paper', yref='paper',
                        x=1, y=1.08,
                        showarrow=False,
                        text=f"Avg Daily Distance: {avg_daily_distance:.1f} km"
                    )
                ]
            )
        return fig
