import pandas as pd
import numpy as np

from .AssetState import AssetState

class Asset:

    def __init__(self, asset_name: str, asset_type: str, controllable: bool):
        self.asset_name = asset_name  # Name of the asset
        self.asset_type = asset_type  # e.g., 'solar', 'wind', 'battery'
        self.controllable = controllable  # Whether the asset is controllable
        self.states = pd.DataFrame()  # DataFrame to hold the asset's state over time
        self.use_real_measurements = False  # Whether to use real measurements or simulated data
        self.measurement_interface = None  # Measurement interface for real-time data if available
        self.owner = None  # Will be set when assigned to a member

    def create_asset_states(self, weather: pd.DataFrame):
        # Create a state for the asset based on the weather data
        states_list = []
        for time_step in weather['Timestamp']:
            asset_states = AssetState(time_step, 0, 0, 0)  # Initialize state with zeros
            states_list.append([asset_states.time_step, asset_states.consumption,
                                asset_states.generation, asset_states.power])
        self.states = pd.DataFrame(states_list, columns=['Timestamp', 'consumption', 'generation', 'power'])

    def update_asset_state(self, time_step: pd.Timestamp, power: float):
        # Update the asset's state at a specific time step
        if time_step in self.states['Timestamp'].values:
            current_idx = self.states.index[self.states['Timestamp'] == time_step]
            self.states.loc[current_idx, 'power'] = power  # Update the power output of the asset
            if power < 0:  # If power is negative, it's consumption
                self.states.loc[current_idx, 'consumption'] = -power
            else:  # If power is positive, it's generation
                self.states.loc[current_idx, 'generation'] = power
        else:
            raise ValueError("Time step not found in asset's state")

    def update_asset_states(self, power: np.ndarray):
        # Update the asset's states with the given power output
        if not self.states.empty:
            self.states['power'] = power  # Update the power output of the asset
            self.states['consumption'] = np.where(power < 0, -power, 0)  # Consumption is negative power
            self.states['generation'] = np.where(power > 0, power, 0)  # Generation is positive power
        else:
            raise ValueError("Asset states are empty. Please create asset states first.")

    def operate(self, weather: pd.DataFrame = None):
        """
        Main method to operate the asset, either in simulation or using real measurements.
        """
        if self.use_real_measurements:
            if not hasattr(self, 'update_from_measurement'):
                raise NotImplementedError("Real-time operation not supported for this asset.")
            return self.update_from_measurement()
        else:
            if not hasattr(self, 'simulate_operation'):
                raise NotImplementedError("Simulation not supported for this asset.")
            if weather is None:
                raise ValueError("Weather data must be provided for simulation mode.")
            return self.simulate_operation(weather)

    def set_mode(self, real_mode: bool):
        """Switch between simulation and real-time measurement mode."""
        self.use_real_measurements = real_mode

    def set_measurement_interface(self, interface):
        """Assign a real-time measurement interface (callable returning measurements)."""
        self.measurement_interface = interface