# SMART-LEM Energy Community Simulator

## Overview

The SMART-LEM Energy Community Simulator is a Python-based tool for modeling and simulating the operation of energy communities, including residential, commercial, and utility members. It supports asset-level simulation (PV, wind, battery, EV, heat pump, baseline load), market clearing mechanisms, and KPIs analitycs.

## Features

- **Community Setup:** Add members with customizable assets and attributes.
- **Asset Simulation:** Simulate operation of PV, wind, battery, EV, heat pump, and baseline load assets.
- **Weather Integration:** Uses weather data for realistic simulation.
- **Market Simulation:** Supports Local Energy Market (LEM) clearing with configurable pricing mechanisms.
- **Visualization:** Interactive plots for consumption, generation, market results, and weather.
- **Metrics:** Calculates costs, payments, revenues, and market volatility.

## Getting Started

### Prerequisites

Install required packages:

pip install -r requirements.txt


### Running the Simulator

Run the main app with Streamlit:

streamlit run app.py


### Usage

- Configure community parameters in the sidebar (latitude, longitude, TOU, FIT, member counts, PV capacity, pricing mechanism, target date).
- Click **Run Simulation** to execute the workflow.
- Explore results in the interactive dashboard.

## Workflow

1. **Community Initialization:** Members are created and assigned assets.
2. **Asset Simulation:** Each asset simulates its operation based on weather and member profile.
3. **Aggregation:** Member and community states are aggregated.
4. **Market Simulation:** LEM market is simulated for the selected day.
5. **Visualization:** Results are plotted and displayed.

## Diagrams

Refer to the [Diagrams](Diagrams) folder for visual documentation:

- **Class Diagrams:**  
  - [EC_model_classes.mmd](Diagrams/EC_model_classes.mmd): EnergyCommunity, Member, Asset, and asset subclasses.
  - [LEM_model_classes.mmd](Diagrams/LEM_model_classes.mmd): LEMAgent, LEMCommunity, market interactions.

- **Sequence Diagrams:**  
  - [sequence_diagram_Step1.mmd](Diagrams/sequence_diagram_Step1.mmd): Community setup and asset initialization.
  - [sequence_diagram_Step2.mmd](Diagrams/sequence_diagram_Step2.mmd): Asset operation and aggregation.
  - [sequence_diagram_Step3.mmd](Diagrams/sequence_diagram_Step3.mmd): Market simulation and trading.

## Pseudocode and Mathematical Models

The [Templates](Templates) folder contains detailed pseudocode and mathematical definitions for each asset and market mechanism:

- [Asset_baselineload.tex](Templates/Asset_baselineload.tex): Baseline load generation and calibration.
- [Asset_PVAsset.tex](Templates/Asset_PVAsset.tex): PV asset operation and power calculation.
- [Asset_WindAsset.tex](Templates/Asset_WindAsset.tex): Wind asset operation and generation.
- [Asset_BatteryAsset.tex](Templates/Asset_BatteryAsset.tex): Battery asset charging/discharging logic.
- [Asset_HeatPump.tex](Templates/Asset_HeatPump.tex): Heat pump operation with insulation factor.
- [Asset_EVAsset.tex](Templates/Asset_EVAsset.tex): Electric vehicle charging profile.
- [LEM_UniformPrice.tex](Templates/LEM_UniformPrice.tex): Uniform price auction mechanism for LEM.
- [LEM_AdjustedUniformPrice.tex][Templates/LEM_AdjustedUniformPrice.tex]: Uniform price auction mechanism for LEM.
These documents provide the theoretical foundation and algorithms implemented in the code.

## Code Structure

- [`core/EC_model.py`](Framework/core/EC_model.py): Defines EnergyCommunity and Member classes.
- [`core/Assets/`](Framework/assets/): Contains asset classes (BaselineLoad, PVAsset, WindAsset, BatteryAsset, HeatPumpAsset, EVAsset).
- [`BM_LEM/LEM_agents.py`](Framework/businessModels/LEM_agents.py): Implements LEMAgent and LEMCommunity classes for market simulation.
- [`LEM_utils/metrics.py`](Framework/core/Utils/metrics.py): Provides metrics and post-processing functions.
- [`visualization/plots.py`](Framework/core/Visualization/plots.py): Plotting utilities for Streamlit and Plotly.
- [`app.py`](app.py): Main Streamlit application. Handles community setup, asset simulation, market clearing, and visualization.

