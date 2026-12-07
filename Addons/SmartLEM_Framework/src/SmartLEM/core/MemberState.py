import pandas as pd

class MemberState:

    def __init__(self, time_step: pd.Timestamp, consumption: float, generation: float, net_balance: float):
        self.time_step = time_step  # datetime object
        self.consumption = consumption  # Total consumption at this time step
        self.generation = generation  # Total generation at this time step
        self.net_balance = net_balance  # Net balance (generation - consumption)