from __future__ import annotations
import pandas as pd

import warnings
warnings.filterwarnings('ignore')

from ..core.Asset import Asset

import pvlib

class PVAsset(Asset):
    def __init__(self, asset_name: str, rated_power: float, tilt: float=30, orientation: float=180, efficiency: float=0.9, latitude: float=44.44, longitude: float=26.26):
        super().__init__(asset_name, 'PVAsset', False)
        self.rated_power = rated_power
        self.tilt = tilt
        self.orientation = orientation
        self.efficiency = efficiency
        self.latitude = latitude
        self.longitude = longitude

    def simulate_operation(self, weather: pd.DataFrame):
        # Simulate PV asset operation based on weather data
        required_columns = ['Timestamp', 'shortwave_radiation', 'direct_radiation',
                    'diffuse_radiation', 'direct_normal_irradiance', 'temperature', 'windspeed']
        missing = [col for col in required_columns if col not in weather.columns]
        if missing:
            raise KeyError(f"Weather DataFrame missing columns: {missing}")

        super().create_asset_states(weather)  # Initialize asset state with weather data
        # PV asset generates power based on weather and installed capacity
        rated_power=self.rated_power*1000 #set to W for the model
        # Extract necessary weather data
        df = weather[['Timestamp','shortwave_radiation', 'direct_radiation',
                    'diffuse_radiation', 'direct_normal_irradiance', 'temperature', 'windspeed']].copy()
        df.set_index(pd.to_datetime(df['Timestamp']), inplace=True)
        # Compute plane of array (POA) irradiance components based on weather data
        # If 'direct_normal_irradiance' and 'diffuse_radiation' are not available then df['POA_Irradiance'] = df['shortwave_radiation']
        solar_position = pvlib.solarposition.get_solarposition(time=df.index, 
                        latitude=self.latitude,  longitude=self.longitude,
                        altitude=100,  # optional: elevation above sea level in meters
                        pressure=None,  # optional: if you have pressure data
                        temperature=df['temperature'] if 'temperature' in df.columns else 15,  # default temperature if not provided
                        )
        df['solar_zenith'] = solar_position['apparent_zenith']
        df['solar_azimuth'] = solar_position['azimuth']
        poa_components = pvlib.irradiance.get_total_irradiance(surface_tilt=self.tilt, surface_azimuth=self.orientation,
                        dni=df['direct_normal_irradiance'],
                        ghi=df['shortwave_radiation'],
                        dhi=df['diffuse_radiation'],
                        solar_zenith=df['solar_zenith'],
                        solar_azimuth=df['solar_azimuth']
                        )
        df['poa_direct'] = poa_components['poa_direct']
        df['poa_sky_diffuse'] = poa_components['poa_sky_diffuse']
        df['poa_ground_diffuse'] = poa_components['poa_ground_diffuse']
        # Compute total POA irradiance
        df['POA_Irradiance'] = df['poa_direct'] + df['poa_sky_diffuse'] + df['poa_ground_diffuse']

        # Retrieve modules
        modules = pvlib.pvsystem.retrieve_sam('SandiaMod') 
        module=modules['Solar_World_SW175_Mono_Sun_Module__2009__E__']


        # Select an inverter 
        cec_inverters = pvlib.pvsystem.retrieve_sam('sandiainverter')
        inverter = cec_inverters['SMA_America__STP15000TL_US_10__480V_']
        inverter['pdc0']=inverter['Pdco']

        # **Check if 'Pdc0' exists, if not, compute from Vmpo * Impo**
        if 'Pdc0' in module:
            pdc0 = module['Pdc0']
        else:
            # Compute Pdc0 if missing (Vmpo * Impo as a fallback)
            if 'V_mp_ref' in module and 'I_mp_ref' in module:
                pdc0 = module['V_mp_ref'] * module['I_mp_ref']
            elif 'Vmpo' in module and 'Impo' in module:
                pdc0 = module['Vmpo'] * module['Impo']
            else:
                raise KeyError("Neither 'Pdc0' nor ('V_mp_ref' * 'I_mp_ref') available in module parameters!")

        # **Check and set gamma_pdc**
        if 'gamma_pdc' in module:
            gamma_pdc = module['gamma_pdc']
        elif 'gamma_pmp' in module:
            gamma_pdc = module['gamma_pmp']  # Equivalent
        elif 'gamma_r' in module:
            gamma_pdc = module['gamma_r']  # Equivalent
        else:
            gamma_pdc = -0.004  # Default assumption for crystalline silicon PV modules
        
        # Define PV system
        pv_system = pvlib.pvsystem.PVSystem(
            module_parameters=module,
            inverter_parameters=inverter,
            surface_tilt=self.tilt,
            surface_azimuth=self.orientation #azimuth in degrees
        )

        # Compute cell temperature
        temperature_model_parameters = pvlib.temperature.TEMPERATURE_MODEL_PARAMETERS['sapm']['open_rack_glass_glass']
        cell_temperature = pvlib.temperature.sapm_cell(df['POA_Irradiance'], df['temperature'], df['windspeed'], **temperature_model_parameters)

        # Compute DC power output using the corrected 'Pdc0'
        dc_power = pvlib.pvsystem.pvwatts_dc(df['POA_Irradiance'], cell_temperature, pdc0, gamma_pdc)

        # Compute AC power output
        ac_power = pv_system.get_ac(model='pvwatts', p_dc=dc_power)
        ac_power2=pvlib.inverter.pvwatts(dc_power, pdc0, eta_inv_nom=0.96, eta_inv_ref=0.9637)

        #Scale to the installed power
        dc_power_system = dc_power * (rated_power / pdc0)*1.2 #correction factor
        #ac_power = pv_system.get_ac(model='pvwatts', p_dc=dc_power_system)
        ac_power2=pvlib.inverter.pvwatts(dc_power_system, rated_power, eta_inv_nom=0.96, eta_inv_ref=0.9637)
        # Store results in DataFrame
        df['dc_Power (W)'] = dc_power_system
        df['Generation PV (kWh)'] = ac_power2    
        df['Generation PV (kWh)']=self.efficiency*df['Generation PV (kWh)']/1000 #set to kWh 
        power= df['Generation PV (kWh)'].to_numpy()  # Convert to numpy array for further processing
        super().update_asset_states(power)  # Update asset state with generation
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