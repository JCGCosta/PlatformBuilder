import random, json
import pandas as pd

from .Asset import Asset
from .MemberState import MemberState
from .Utils.Utils import *
from .Utils.Tariffs import normalize_tariff_vector

class Member:

    def __init__(self, member_id, member_type: str, assets: list[Asset]):
        self.member_id = member_id
        self.member_type = member_type  # Type of agent (e.g., residential, commercial, utility)
        self.assets = assets  # List of assets owned by the agent
        self.daily_profile = pd.DataFrame()  # Daily load profile for the agent
        self.states = pd.DataFrame()  # DataFrame to hold the agent's state over time
        self.costs = pd.DataFrame()  # Store detailed costs/revenues/payments
        self.member_static_attributes = {}

    def __repr__(self):
        attrs = ", ".join(f"{k}={v!r}" for k, v in self.__dict__.items())
        return f"{self.__class__.__name__}({attrs})"

    # Member static attributes functions

    def set_member_attributes(self, from_dict: dict = None):
        self.member_static_attributes.update(from_dict)
        for key, value in self.member_static_attributes.items():
            setattr(self, key, value)

    def save_member_attributes(self, dir_path: str = None):
        if self.member_static_attributes:
            with open(f"{dir_path}/member_{self.member_id}.json", "w") as f:
                payload = {
                    "member_id": self.member_id,
                    "member_type": self.member_type,
                    **self.member_static_attributes,
                }
                json.dump(payload, f, indent=4)

    # Member Dynamic states functions

    def reset_member_states(self):
        self.states = pd.DataFrame()
        self.daily_profile = pd.DataFrame()

    def create_member_states(self, weather: pd.DataFrame):
        # Create a state for the member based on the daily profile and weather data
        self.daily_profile = get_daily_profile(self.occupancy_schedule)  # Daily load profile for the member
        self.daily_profile = self.daily_profile.merge(weather, on='hour', how='right')  # Merge with weather data
        # Create a new state for the member at the given time step from the weather data
        states_list = []
        for time_step in weather['Timestamp']:
            member_state = MemberState(time_step, 0, 0, 0)  # Initialize state with zeros
            states_list.append([member_state.time_step, member_state.consumption,
                                member_state.generation, member_state.net_balance])
        self.states = pd.DataFrame(states_list, columns=['Timestamp', 'consumption', 'generation', 'net_balance'])

    def update_electricity_surplus_and_deficit(self) -> pd.DataFrame:
        self.states['deficit'] = -self.states.loc[self.states['net_balance'] < 0, 'net_balance']  # deficit
        self.states['surplus'] = self.states.loc[self.states['net_balance'] > 0, 'net_balance']  # surplus
        self.states['deficit'].fillna(0, inplace=True)
        self.states['surplus'].fillna(0, inplace=True)
        return self.states

    def calculate_hourly_costs(self, tariffs: pd.DataFrame, FIT: float = None):
        if self.states.empty:
            raise ValueError("Member states DataFrame is empty. Cannot calculate costs.")
        df = self.states.copy()
        tariff_vector = normalize_tariff_vector(df["Timestamp"], tariffs, FIT)
        # Calculate time resolution in hours
        if len(df) > 1:
            time_deltas = df['Timestamp'].diff().dropna().dt.total_seconds() / 3600
            avg_resolution = time_deltas.mean()
        else:
            avg_resolution = 1.0  # fallback to 1 hour if single record
        # Calculate hourly cost, revenue, payment
        df["ToU"] = tariff_vector["ToU"].to_numpy(dtype=float)
        df["FiT"] = tariff_vector["FiT"].to_numpy(dtype=float)
        df['cost'] = df['deficit'] * df['ToU'] * avg_resolution
        df['revenue'] = df['surplus'] * df['FiT'] * avg_resolution
        df['payment'] = df['cost'] - df['revenue']  # Payment is cost minus revenue
        self.costs = df[['Timestamp', 'ToU', 'FiT', 'cost', 'revenue', 'payment']]
        return self.costs

    # Member Asset Management and Operations

    def reset_member_assets(self):
        self.assets = []

    def add_asset(self, asset: Asset):
        # Add an asset to the member's portfolio
        if isinstance(asset, Asset):
            self.assets.append(asset)
            asset.owner = self  # set back-reference
        else:
            raise ValueError("Asset must be an instance of Asset class")

    def remove_asset(self, asset_name: str):
        # Remove an asset from the member's portfolio by name
        self.assets = [asset for asset in self.assets if asset.asset_name != asset_name]

    def simulate_assets_operation(self, weather: pd.DataFrame):
        # Loop through assets and simulate the operation of each asset for the current weather conditions
        for asset in self.assets:
            asset.set_mode(False)  # Set asset to simulation mode
            asset_power = asset.operate(weather)  # Simulate operation of the asset

    def simulate_non_battery_assets_operation(self, weather: pd.DataFrame):
        for asset in self.assets:
            if asset.__class__.__name__ == "BatteryAsset" or getattr(asset, "asset_type", "") == "BatteryAsset":
                continue
            asset.set_mode(False)
            asset.operate(weather)

    def simulate_battery_assets_operation(self):
        weather = self.states[["Timestamp"]].copy()
        for asset in self.assets:
            if asset.__class__.__name__ == "BatteryAsset" or getattr(asset, "asset_type", "") == "BatteryAsset":
                asset.set_mode(False)
                asset.simulate_operation(weather)

    def reset_to_pre_battery_state(self):
        if hasattr(self, "pre_battery_states"):
            self.states = self.pre_battery_states.copy()
        if hasattr(self, "pre_battery_all_assets_states"):
            self.all_assets_states = self.pre_battery_all_assets_states.copy()
        for asset in self.assets:
            if asset.__class__.__name__ == "BatteryAsset" or getattr(asset, "asset_type", "") == "BatteryAsset":
                asset.states = pd.DataFrame()
                if hasattr(asset, "operating_mode_states"):
                    asset.operating_mode_states = pd.DataFrame()

    def update_member_state(self, time_step: pd.Timestamp, power: float):
        # Update the member's state at a specific time step
        if time_step in self.states['Timestamp'].values:
            current_idx = self.states.index[self.states['Timestamp'] == time_step]
            # Update the state with the latest consumption, generation, and net balance
            if power < 0:  # If power is negative, it's consumption
                self.states.loc[current_idx, 'consumption'] += -power
            else:
                self.states.loc[current_idx, 'generation'] += power
            self.states.loc[current_idx, 'net_balance'] = self.states.loc[current_idx, 'generation'] - self.states.loc[
                current_idx, 'consumption']
        else:
            raise ValueError("Time step not found in member's state")

    def get_state(self, time_step: pd.Timestamp):
        # Get the member's state at a specific time step
        # print(f"Getting state for member {self.member_id} at time step {time_step} with {len(self.states)} records")
        if time_step in self.states['Timestamp'].values:
            return self.states[self.states['Timestamp'] == time_step]
        else:
            raise ValueError("Time step not found in member's state")

    def aggregate_assets_states(self):
        # Aggregate all states of all assets of the member
        self.all_assets_states = pd.concat([a.states.assign(asset_name=a.asset_name,
                                                            asset_type=a.__class__.__name__) for a in self.assets if
                                            not a.states.empty])
        # Group by timestamp and sum consumption, generation, and power to calculate the member's state
        self.states = self.all_assets_states.groupby('Timestamp').agg({
            'consumption': 'sum',
            'generation': 'sum',
            'power': 'sum'
        }).reset_index()
        self.states['net_balance'] = self.states['generation'] - self.states['consumption']  # Calculate net balance
        self.states = self.update_electricity_surplus_and_deficit()
        return self.all_assets_states
