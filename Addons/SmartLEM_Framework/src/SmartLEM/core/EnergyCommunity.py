import pandas as pd

from .Utils.Utils import *
from .Member import Member

class EnergyCommunity:

    def __init__(self, latitude: float, longitude: float, TOU: float, FIT: float):
        self.latitude = latitude  # Latitude of the community
        self.longitude = longitude  # Longitude of the community
        self.TOU = TOU  # Time-of-Use price
        self.FIT = FIT  # Feed-in Tariff
        self.weather_data = pd.DataFrame()  # DataFrame to hold weather data
        self.members = []  # List to hold agents in the community
        self.all_states = pd.DataFrame()

    def get_weather_from_csv(self, weather_file: str = None):
        # Return the weather data for the community
        if weather_file is None:
            raise ValueError("Weather file path must be provided")
        self.weather_data = get_weather_from_csv(weather_file)
        return self.weather_data

    def get_weather_from_api(self):
        # Return the weather data for the community
        self.weather_data = get_api_weather(self.latitude, self.longitude)
        return self.weather_data

    def add_member(self, member: Member):
        # Add an agent to the community
        self.members.append(member)

    def reset_community(self):
        # Reset the community by clearing members and weather data
        self.members = []

    def aggregate_members_states(self):
        # Aggregate states of all members in the community
        self.all_states = pd.concat(
            [a.states.assign(member_id=a.member_id) for a in self.members if not a.states.empty])
        return self.all_states

    def aggregate_members_costs(self):
        # Aggregate costs, revenues and payments of all members in the community
        self.all_costs = pd.concat([a.costs.assign(member_id=a.member_id) for a in self.members if not a.costs.empty])
        return self.all_costs

    def compute_aggregated_community_states(self):
        # Create a DataFrame to hold the community's state over time
        if self.all_states.empty:
            self.all_states = self.aggregate_members_states()  # Aggregate member states if not already done
        self.community_states = self.all_states.groupby('Timestamp').agg({
            'consumption': 'sum',
            'generation': 'sum',
            'net_balance': 'sum',
        }).reset_index()
        return self.community_states