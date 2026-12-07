import requests
import datetime as dt
from datetime import timezone
import pytz
from timezonefinder import TimezoneFinder
import random
import pandas as pd
import warnings
warnings.filterwarnings("ignore")
import oracledb 
from sqlalchemy import create_engine
from sqlalchemy.types import TIMESTAMP, FLOAT
from scipy.interpolate import interp1d

def get_connection(): #To be defined
        pass

# Get weather data from Open Meteo API for a given latitude, longitude and timezone
def get_api_weather(latitude, longitude):
    response=requests.get("https://api.open-meteo.com/v1/forecast?latitude="+str(latitude)+"&longitude="+str(longitude)+"&hourly=temperature_2m,relativehumidity_2m,dewpoint_2m,apparent_temperature,precipitation_probability,precipitation,weathercode,surface_pressure,cloudcover,cloudcover_low,cloudcover_mid,cloudcover_high,visibility,evapotranspiration,windspeed_10m,winddirection_10m,windgusts_10m,uv_index,uv_index_clear_sky,cape,shortwave_radiation,direct_radiation,diffuse_radiation,direct_normal_irradiance,terrestrial_radiation,shortwave_radiation_instant,direct_radiation_instant,diffuse_radiation_instant,direct_normal_irradiance_instant,terrestrial_radiation_instant&past_days=2")
    json_data = response.json()
    df=pd.DataFrame.from_dict(json_data['hourly'])
    df['time']=pd.to_datetime(df['time'])

    df['time'] = df['time'].dt.tz_localize(timezone.utc) # using UTC since it's GMT

    tz = TimezoneFinder().timezone_at(lat=latitude, lng=longitude)
    my_timezone = pytz.timezone(tz)
    df['time'] = df['time'].dt.tz_convert(my_timezone)
    df.rename(columns={'time':'Timestamp'}, inplace=True)
    df.rename(columns={'apparent_temperature': 'temperature', 'windspeed_10m':'windspeed'}, inplace=True)
    df['Timestamp'] = pd.to_datetime(df['Timestamp']).dt.tz_localize(None)
    df['hour'] = df['Timestamp'].dt.hour
    return df
    
# Get historical weather data from csv files
def get_weather_from_csv(file_name):
    df=pd.read_csv(file_name)
    df['Timestamp']=pd.to_datetime(df['Timestamp'])
    df['hour'] = df['Timestamp'].dt.hour
    return df

 # daily profiles
def get_daily_profile(occupancy_schedule: str = 'daytime'):
    """
    Generate a daily load profile for a given agent type and occupancy schedule.
    
    Args:
        agent_type (str): 'residential' or 'commercial'
        occupancy_schedule (str): 'daytime', 'evening', or 'night'
    
    Returns:
        pd.DataFrame: DataFrame with 'hour' and 'load_multiplier' columns.
    """
    hours = [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23]

    if occupancy_schedule == 'daytime':
        multipliers = [0.7, 0.65, 0.64, 0.63, 0.64, 0.68, 
                       0.75, 0.8, 0.83, 0.84, 0.83, 0.8,  
                       0.8, 0.85, 0.85, 0.9, 0.94, 0.95, 
                       0.96, 0.97, 0.97, 0.96, 0.95, 0.9]
    elif occupancy_schedule == 'evening':
        multipliers = [0.7, 0.65, 0.64, 0.63, 0.64, 0.7, 
                       0.75, 0.8, 0.83, 0.84, 0.83, 0.8,  
                       0.8, 0.85, 0.85, 0.9, 0.94, 0.95, 
                       0.96, 0.97, 0.97, 0.96, 0.95, 0.9]
    elif occupancy_schedule == 'night':
        multipliers = [0.7, 0.65, 0.64, 0.63, 0.64, 0.7, 
                       0.75, 0.8, 0.83, 0.84, 0.83, 0.8,  
                       0.8, 0.85, 0.85, 0.9, 0.94, 0.95, 
                       0.96, 0.97, 0.97, 0.96, 0.95, 0.9]
    else:
        raise ValueError(f"Unknown occupancy_schedule: {occupancy_schedule}")



    # Create an interpolation function
    interp_multiplier = interp1d(hours, multipliers, kind='linear', fill_value="extrapolate")
    # Apply interpolation on a full day
    full_day_hours = range(0, 25)
    daily_profile = interp_multiplier(full_day_hours)
    
    # Create DataFrame
    df = pd.DataFrame({
        'hour': full_day_hours,
        'load_multiplier': daily_profile
    })
    
    return df

""" def create_asset_from_template(template: dict, parameter_values: dict):
    if template['asset_type'] == 'Asset':
        params = {}
        for param_name, param_info in template['parameters'].items():
            if param_name in parameter_values:
                params[param_name] = parameter_values[param_name]
            elif 'default' in param_info:
                params[param_name] = param_info['default']
            elif param_info.get("required"):
                raise ValueError(f"Missing required parameter: {param_name}")
        return Asset(**params)
    else:
        raise NotImplementedError(f"Asset type {template['asset_type']} is not supported.") """


