from __future__ import annotations
import pandas as pd

import warnings
warnings.filterwarnings('ignore')

from ..core.Asset import Asset

class BaselineLoad(Asset):
    def __init__(self, asset_name: str, installed_power: float, daily_profile: pd.DataFrame, building_size: int = 1,
                 occupants: int = 1,  appliances: int = 5):
    
        super().__init__(asset_name, 'BaselineLoad', False)
        self.installed_power = installed_power
        self.load_profile = daily_profile
        self.building_size = building_size  # Size of the house (e.g., number of rooms)
        self.occupants = occupants  # Number of occupants in the house
        self.appliances = appliances  # Number of appliances in the house

    def simulate_operation(self, weather: pd.DataFrame):
        # Simulate baseline load operation based on weather and household factors
        super().create_asset_states(weather)  # Initialize asset state with weather data
        # Weather-based baseline load factor (existing)
        baseline_factor = (
             0.02 * abs(weather['temperature'] - 23)
            - 0.001 * weather['cloudcover']
            - 0.001 * weather['windspeed']
        )
        #baseline_factor = np.clip(baseline_factor, 0, 0.03)
        
        # Household factors
        building_size_factor = 1 + 0.2 * (self.building_size - 1)   
        occupants_factor = 0.8 + 0.2 * self.occupants         
        appliances_factor = 1 + 0.05 * self.appliances        

        household_factor = building_size_factor * occupants_factor * appliances_factor

        # Apply all factors
        # Step 1: Compute unscaled baseline load (normalized)
        baseline_load = (1+baseline_factor) * self.load_profile['load_multiplier'] * household_factor
        
        # Step 2: Determine the max allowed power
        max_power = getattr(self.owner, "load_capacity", self.installed_power)

        # Step 3: Scale the entire profile proportionally
        baseline_peak = baseline_load.max()
        if baseline_peak > 0:
            scale_factor = min(self.installed_power, max_power) / baseline_peak
            baseline_load *= scale_factor
        else:
            baseline_load *= 0  # avoid division by zero

        # Step 4: Update the asset state with the baseline load
        super().update_asset_states(-baseline_load)  # Update asset state with baseline load
        return -baseline_load  # Negative value indicates consumption
            
    def measurement_interface():
        """Placeholder for measurement interface, to be implemented if real-time data is available."""
        pass

    def update_from_measurement(self):
        if self.measurement_interface is None:
            raise ValueError("Measurement interface not set.")
        baseline_load = self.measurement_interface()  # Get real-time baseline load data
        # parse and use data to update self.asset_state
        return -baseline_load