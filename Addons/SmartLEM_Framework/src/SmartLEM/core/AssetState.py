import pandas as pd

class AssetState:
    def __init__(self, time_step: pd.Timestamp, consumption: float, generation: float, power: float):
        self.time_step = time_step  # datetime object
        self.consumption = consumption  # Total consumption at this time step
        self.generation = generation  # Generation of the asset at this time step
        self.power = power  # Power output of the asset at this time step