import json
import random
from pathlib import Path
from typing import Optional, Union

from ..Member import Member
from ...assets.BaselineLoadAsset import BaselineLoad
from ...assets.BatteryAsset import BatteryAsset
from ...assets.EVAsset import EVAsset
from ...assets.HeatPumpAsset import HeatPumpAsset
from ...assets.PVAsset import PVAsset
from ...assets.WindAsset import WindAsset


def load_member_attributes(member_id, attributes_dir: Union[str, Path] = "data/members") -> Optional[dict]:
    path = Path(attributes_dir) / f"member_{member_id}.json"
    if not path.exists():
        return None
    with path.open("r", encoding="utf-8") as file:
        return json.load(file)


def _with_member_defaults(member_type: str, attrs: dict) -> dict:
    member_params = dict(attrs)
    member_params.setdefault("occupancy_schedule", "daytime")
    member_params.setdefault("building_size", 1 if member_type != "commercial" else 5)
    member_params.setdefault("building_surface_area", 100)
    member_params.setdefault("occupants", 1 if member_type != "commercial" else 10)
    member_params.setdefault("appliances", 5 if member_type != "commercial" else 10)
    member_params.setdefault("load_capacity", 5)
    installed_power_factor = 0.3 if member_type == "residential" else 0.5
    member_params.setdefault("installed_power", float(member_params["load_capacity"]) * installed_power_factor)

    if member_type != "utility":
        member_params.setdefault("heating_system", "none")
        member_params.setdefault("heating_type", "individual" if member_type == "residential" else "central")
        member_params.setdefault("cooling_system", "none")
        member_params.setdefault("water_heating_system", member_params["heating_system"])

    has_battery = bool(member_params.get("battery_storage")) or "battery_capacity" in member_params
    if has_battery:
        member_params.setdefault("battery_storage", True)
        member_params.setdefault("battery_capacity", 10.0)
        member_params.setdefault("battery_power", float(member_params["battery_capacity"]) / 2)
        member_params.setdefault("battery_efficiency", 0.98)
        member_params.setdefault("min_soc", 0.1)
        member_params.setdefault("max_soc", 0.98)

    if member_params.get("solar_panels") and "solar_panel_capacity" not in member_params:
        member_params["solar_panel_capacity"] = 5.0
    if member_params.get("wind_turbines") and "wind_turbine_capacity" not in member_params:
        member_params["wind_turbine_capacity"] = 5.0

    return member_params


def _build_member_from_attributes(energy_community, member_id, member_type: str, member_params: dict) -> Member:
    member_params = _with_member_defaults(member_type, member_params)
    synt_member = Member(member_id=member_id, member_type=member_type, assets=[])
    synt_member.set_member_attributes(member_params)
    synt_member.create_member_states(energy_community.weather_data)

    if "load_capacity" in member_params:
        synt_member.add_asset(BaselineLoad(
            asset_name="BaselineLoad",
            installed_power=synt_member.installed_power,
            daily_profile=synt_member.daily_profile,
            building_size=synt_member.building_size,
            occupants=synt_member.occupants,
            appliances=synt_member.appliances
        ))
    if "hvac_power" in member_params:
        synt_member.add_asset(HeatPumpAsset(
            asset_name="HP",
            hvac_power=synt_member.hvac_power
        ))
    if member_params.get("battery_storage") or "battery_capacity" in member_params:
        synt_member.add_asset(BatteryAsset(
            asset_name="BESS",
            capacity=synt_member.battery_capacity,
            min_soc=synt_member.min_soc,
            max_soc=synt_member.max_soc,
            rated_power=synt_member.battery_power,
            efficiency=synt_member.battery_efficiency
        ))
    if "ev_type" in member_params and member_params.get("ev_charging", False):
        synt_member.add_asset(EVAsset(
            asset_name="EV",
            daily_distance_km=getattr(synt_member, "daily_distance_km", 30),
            ev_charging_level=getattr(synt_member, "ev_charging_level", "level 2"),
            ev_efficiency_kWh_per_km=getattr(synt_member, "ev_efficiency_kWh_per_km", 0.2),
            charging_efficiency=getattr(synt_member, "ev_charging_efficiency", 0.9),
        ))
    if "solar_panel_capacity" in member_params:
        synt_member.add_asset(PVAsset(
            asset_name="PV",
            longitude=energy_community.longitude,
            latitude=energy_community.latitude,
            rated_power=synt_member.solar_panel_capacity
        ))
    if "wind_turbine_capacity" in member_params:
        synt_member.add_asset(WindAsset(
            asset_name="WT",
            rated_power=synt_member.wind_turbine_capacity
        ))

    synt_member.simulate_non_battery_assets_operation(energy_community.weather_data)
    synt_member.aggregate_assets_states()
    synt_member.pre_battery_states = synt_member.states.copy()
    synt_member.pre_battery_all_assets_states = synt_member.all_assets_states.copy()
    energy_community.add_member(synt_member)
    return synt_member

def generate_synthetic_member(
        energy_community,
        member_id,
        member_type: str,
        can_have_self_gen: bool = True,
        force_solar_gen: bool = False,
        force_wind_gen: bool = False,
        override_params: dict = None,
        attributes_dir: Union[str, Path] = "data/members",
        use_saved_attributes: bool = False,
        save_attributes: bool = False ) -> Member:
    if override_params is None:
        override_params = {}
    if member_type not in ["residential", "commercial", "utility"]:
        raise ValueError("Member type must be 'residential', 'commercial' or 'utility'.")

    if use_saved_attributes:
        saved_params = load_member_attributes(member_id, attributes_dir)
        if saved_params is None:
            raise FileNotFoundError(f"Missing saved member attributes: {Path(attributes_dir) / f'member_{member_id}.json'}")
        saved_params.update(override_params)
        return _build_member_from_attributes(energy_community, member_id, member_type, saved_params)

    member_params = {}

    # Configuring Member Attributes
    if member_type == "residential":
        member_params.update({
            "building_size": random.randint(1, 5),
            "building_surface_area": random.randint(30, 200),  # Surface area in square meters
            "occupants": random.randint(1, 5),
            "appliances": random.randint(1, 20),
            "heating_type": 'individual',
            "heating_system": random.choice(['gas', 'electric', 'heat pump', 'wood/coal', 'none']),
            "occupancy_schedule": 'daytime' # random.choice(['daytime', 'evening', 'night']), the other schedules are not implemented yet
        })
    elif member_type == "commercial":
        member_params.update({
            "building_size": random.randint(5, 20),  # Larger buildings
            "building_surface_area": random.randint(100, 1000),  # Surface area in square meters
            "occupants": random.randint(10, 100),  # More occupants
            "appliances": random.randint(10, 50),  # More appliances
            "heating_type": 'central',
            "heating_system": random.choice(['gas', 'electric', 'heat pump', 'wood/coal', 'none']),
            "occupancy_schedule": 'daytime',  # random.choice(['daytime', 'evening', 'night']), the other schedules are not implemented yet
            "activity_type": random.choice(['office', 'retail', 'industrial', 'hospitality'])
        })
    elif member_type == "utility":
        member_params.update({
            "building_size": random.randint(1, 5),
            "building_surface_area": random.randint(30, 200),  # Surface area in square meters
            "occupancy_schedule": 'daytime', # random.choice(['daytime', 'evening', 'night']), the other schedules are not implemented yet
            "occupants": random.randint(10, 100),  # More occupants
            "appliances": random.randint(10, 50)  # More appliances
        })
        if random.choice(["SolarPanel", "WindTurbine"]) == "SolarPanel": # Has SolarPanel
            member_params.update({
                "solar_panel_capacity": round(random.uniform(3, 20), 2)
            })
        else: # Has WindTurbines
            member_params.update({
                "wind_turbine_capacity": round(random.uniform(2, 10), 2)
            })

    # Configuring baseline load
    load_capacity = random.randint(6, 9)
    member_params.update({
        "load_capacity": load_capacity,
        "installed_power": load_capacity * random.uniform(0.28, 0.32)
    })

    # Configuring heat system
    if member_type != "utility":
        member_params.update({
            "hvac_power": round(random.uniform(3, member_params['load_capacity'] / 2), 2),
            "cooling_system": random.choice(['air conditioning', 'cooler', 'none']) if member_params['heating_system'] == "gas" else "heat pump",
            "water_heating_system": member_params['heating_system']
        })

    # Configuring electric vehicle
    hasEV = any(k in override_params for k in ["ev_type", "ev_charging", "ev_charging_level"])
    if random.randint(0, 1) == 1 or hasEV:
        ev_type = random.choice(['battery', 'fuel cell', 'hybrid', 'none'])
        member_params.update({
            "ev_type": ev_type,
            "daily_distance_km": random.randint(10, 100),
            "ev_charging": False if ev_type in ['none', 'fuel cell'] else random.choice([True, False]),
            "ev_charging_level": 'none' if ev_type in ['none', 'fuel cell'] else random.choice(['none', 'level 1', 'level 2', 'level 3']),
            "ev_efficiency_kWh_per_km": random.uniform(0.15, 0.25),
            "ev_charging_efficiency": random.uniform(0.58, 0.95)
        })

    # Configuring battery storage
    hasBattery = any(k in override_params for k in ["battery_storage", "battery_capacity", "battery_power", "battery_efficiency", "min_soc", "max_soc"])
    if random.randint(0, 1) == 1 or hasBattery:
        battery_storage = round(random.uniform(3, 15), 2)
        member_params.update({
            "battery_storage": battery_storage,
            "battery_capacity": round(random.uniform(10, 40), 2),
            "battery_power": round(battery_storage / 2, 2),
            "battery_efficiency": random.uniform(0.90, 0.99),
            "min_soc": random.uniform(0.05, 0.15),
            "max_soc": random.uniform(0.85, 0.99)
        })

    if can_have_self_gen:
        # Configuring solar panel
        hasPV = any(k in override_params for k in ["solar_panel_capacity"])
        if member_type != "utility":
            if random.randint(0, 1) == 1 or force_solar_gen or hasPV:
                member_params.update({
                    "solar_panel_capacity": round(random.uniform(3, 20), 2)
                })

        # Configuring wind turbine
        hasWT = any(k in override_params for k in ["wind_turbine_capacity"])
        if member_type != "utility":
            if random.randint(0, 1) == 1 or force_wind_gen or hasWT:
                member_params.update({
                    "wind_turbine_capacity": round(random.uniform(2, 10), 2)
                })

    member_params.update(override_params)
    synt_member = _build_member_from_attributes(energy_community, member_id, member_type, member_params)
    if save_attributes:
        Path(attributes_dir).mkdir(parents=True, exist_ok=True)
        synt_member.save_member_attributes(str(attributes_dir))
    return synt_member
