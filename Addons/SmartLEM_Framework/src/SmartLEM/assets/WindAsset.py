from __future__ import annotations
import pandas as pd

import warnings
warnings.filterwarnings('ignore')

from ..core.Asset import Asset

# Constants
REFERENCE_HEIGHT = 10  # Reference height for wind speed measurements (e.g., 10m for pvgis ERA5)

class WindAsset(Asset):
    def __init__(self, asset_name: str, rated_power: float, ws_cut_in: float=3, ws_cut_out: float=25, ws_rated: float=12, hub_height: float=50, alpha: float=0.14):
        
        super().__init__(asset_name, 'WindAsset', False)
        self.rated_power = rated_power
        self.ws_cut_in = ws_cut_in
        self.ws_cut_out = ws_cut_out
        self.ws_rated = ws_rated
        self.hub_height = hub_height
        self.alpha = alpha
        self.ref_height = REFERENCE_HEIGHT  # reference height (e.g., 10m for pvgis ERA5)

    def simulate_operation(self, weather: pd.DataFrame):
        # Simulate Wind asset operation based on weather data
        required_columns = ['Timestamp', 'windspeed']
        missing = [col for col in required_columns if col not in weather.columns]
        if missing:
            raise KeyError(f"Weather DataFrame missing columns: {missing}")

        super().create_asset_states(weather)  # Initialize asset state with weather data
        # Wind asset generates power based on weather and rated capacity
        # Extract necessary weather data
        df = weather[['Timestamp','windspeed']].copy()
        # calculate wind speed at hub height using power law
        df['windspeed'] = df['windspeed'] * (self.hub_height / self.ref_height) ** self.alpha
        df['Generation WT (kWh)'] = 0.0  # Initialize generation column (float, the values assigned below are floats)
    
        # Compute power generation based on wind speed conditions
        df.loc[df['windspeed'] < self.ws_cut_in, 'Generation WT (kWh)'] = 0  # No power below cut-in speed
        df.loc[df['windspeed'] > self.ws_cut_out, 'Generation WT (kWh)'] = 0  # No power above cut-out speed
        # Between cut-in and rated speed (cubic power increase)
        mask = (df['windspeed'] >= self.ws_cut_in) & (df['windspeed'] < self.ws_rated)
        df.loc[mask, 'Generation WT (kWh)'] = self.rated_power * (
            (df.loc[mask, 'windspeed'] - self.ws_cut_in) / (self.ws_rated - self.ws_cut_in)
        ) ** 3
        # Between rated speed and cut-out speed (constant power output)
        mask = (df['windspeed'] >= self.ws_rated) & (df['windspeed'] <= self.ws_cut_out)
        df.loc[mask, 'Generation WT (kWh)'] = self.rated_power
        power= df['Generation WT (kWh)'].to_numpy()  # Convert to numpy array for further processing
        super().update_asset_states(power)
        return power

    def measurement_interface():
        """Placeholder for measurement interface, to be implemented if real-time data is available."""
        pass
       
    def update_from_measurement(self):
        if self.measurement_interface is None:
            raise ValueError("Measurement interface not set.")
        power = self.measurement_interface()  # Get real-time baseline load data
        # parse and use data to update self.asset_state
        return power