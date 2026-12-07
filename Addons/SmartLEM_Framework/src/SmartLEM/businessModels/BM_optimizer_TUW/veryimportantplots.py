import pandas as pd
import matplotlib.pyplot as plt
import matplotlib.colors as mcolors
import os
import numpy as np


def _lighten(color, amount=0.50):
    r, g, b = mcolors.to_rgb(color)
    return (r + (1 - r) * amount, g + (1 - g) * amount, b + (1 - b) * amount)


def _finish_plot(fig, output_path: str, *, save: bool):
    if save:
        os.makedirs(os.path.dirname(output_path), exist_ok=True)
        fig.savefig(output_path, dpi=300, bbox_inches="tight")
        plt.close(fig)
        return None
    return fig


def plot_PV_pie(base_dir: str, *, save: bool = True):
    output_dir = os.path.join(base_dir, "output")
    os.makedirs(output_dir, exist_ok=True)

    csv_path = os.path.join(output_dir, "real_agents.csv")
    df = pd.read_csv(csv_path)

    cols = [
    "PV Export LEM",
    "Grid Feedin PV",
    "Self Consumption",
    "Charging battery PV",
    ]

    totals = df[cols].apply(pd.to_numeric, errors="coerce").fillna(0.0).sum()
    grand_total = totals.sum()
    if grand_total <= 0:
        print("WARNING: Pie chart skipped because sum of selected totals is 0.")
        return None
    percent = (totals / grand_total) * 100

    mask = totals > 0
    totals_nz = totals[mask]

    label_map = {
        "PV Export LEM": "LEC Export",
        "Grid Feedin PV": "Grid feed-in",
        "Self Consumption": "Self-consumption",
        "Charging battery PV": "Charging battery",
    }

    color_map = {
        "PV Export LEM": "#B05090",
        "Grid Feedin PV": "#009E73",
        "Self Consumption": "#F0E442",
        "Charging battery PV": "#E69F00",
    }

    colors = [_lighten(color_map.get(c, "#999999"), amount=0.50) for c in totals_nz.index]

    legend_labels = [f"{label_map.get(c, c)}" for c in totals_nz.index]

    fig, ax = plt.subplots(figsize=(7, 6))

    wedges, texts, autotexts = ax.pie(
        totals_nz.values,
        labels=None,                
        colors=colors,
        startangle=90,
        counterclock=False,        
        autopct="%1.1f%%",
        pctdistance=0.75,           
        wedgeprops={"edgecolor": "white", "linewidth": 1.5}, 
        textprops={"fontsize": 11},  
    )

    plt.setp(autotexts, fontsize=11)

    centre_circle = plt.Circle((0, 0), 0.55, fc="white")
    ax.add_artist(centre_circle)
    mwh = grand_total / 1000.0

    ax.text(
        0, 0,
        f"{mwh:,.0f} MWh".replace(",", " "),
        ha="center", va="center",
        fontsize=14, fontweight="bold",
        color="black"
    )

    ax.axis("equal")

    ax.legend(
        wedges,
        legend_labels,
        loc="center left",
        bbox_to_anchor=(1.0, 0.5),
        frameon=False,
        fontsize=11,
    )

    plt.tight_layout()

    output_path = os.path.join(output_dir, "plots", "pies", "PV_pie.png")
    return _finish_plot(fig, output_path, save=save)


def plot_load_pie(base_dir: str, *, save: bool = True):
    output_dir = os.path.join(base_dir, "output")
    os.makedirs(output_dir, exist_ok=True)

    csv_path = os.path.join(output_dir, "real_agents.csv")
    df = pd.read_csv(csv_path)

    cols = [
        "LEM Import Load",
        "Grid Supply Load",
        "Self Consumption",
        "Discharging battery Load",
    ]

    totals = df[cols].apply(pd.to_numeric, errors="coerce").fillna(0.0).sum()
    grand_total = totals.sum()
    if grand_total <= 0:
        print("WARNING: Pie chart skipped because sum of selected totals is 0.")
        return None
    
    percent = (totals / grand_total) * 100

    mask = totals > 0
    totals_nz = totals[mask]

    label_map = {
        "LEM Import Load": "LEC Import",
        "Grid Supply Load": "Grid supply",
        "Self Consumption": "Own PV",
        "Discharging battery Load": "Discharging battery",
    }

    color_map = {
        "LEM Import Load": "#CC79A7",
        "Grid Supply Load": "#CC3333",
        "Self Consumption": "#F0E442",
        "Discharging battery Load": "#56B4E9",
    }

    colors = [_lighten(color_map.get(c, "#999999"), amount=0.50) for c in totals_nz.index]

    legend_labels = [f"{label_map.get(c, c)}" for c in totals_nz.index]

    fig, ax = plt.subplots(figsize=(7, 6))

    wedges, texts, autotexts = ax.pie(
        totals_nz.values,
        labels=None,                
        colors=colors,
        startangle=90,
        counterclock=False,        
        autopct="%1.1f%%",
        pctdistance=0.75,           
        wedgeprops={"edgecolor": "white", "linewidth": 1.5}, 
        textprops={"fontsize": 11},  
    )

    plt.setp(autotexts, fontsize=11)

    centre_circle = plt.Circle((0, 0), 0.55, fc="white")
    ax.add_artist(centre_circle)
    mwh = grand_total / 1000.0

    ax.text(
        0, 0,
        f"{mwh:,.0f} MWh".replace(",", " "),
        ha="center", va="center",
        fontsize=14, fontweight="bold",
        color="black"
    )

    ax.axis("equal")

    ax.legend(
        wedges,
        legend_labels,
        loc="center left",
        bbox_to_anchor=(1.0, 0.5),
        frameon=False,
        fontsize=11,
    )

    plt.tight_layout()

    output_path = os.path.join(output_dir, "plots", "pies", "load_pie.png")
    return _finish_plot(fig, output_path, save=save)


def plot_paper_costs(base_dir: str, C_grid: float, sort_by_net: bool = False, *, save: bool = True):
    output_dir = os.path.join(base_dir, "output")
    csv_file = os.path.join(output_dir, "real_agents.csv")
    
    if not os.path.exists(csv_file):
        return

    df = pd.read_csv(csv_file)

    # --- Datenvorbereitung ---
    cols = [
        "Grid Supply Load", "Charging battery Grid",
        "Grid Feedin PV", "Discharging battery Grid",
        "PV Export LEM", "Discharging battery LEM",
        "LEM Import",
        "Day-Ahead price (ct/kWh)",
        "LEM selling price (ct/kWh)",
        "LEM buying price (ct/kWh)",
    ]
    for col in cols:
        df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0.0)

    # Cashflows berechnen
    df["C_Load"] = (df["Grid Supply Load"] * (df["Day-Ahead price (ct/kWh)"] + C_grid)) / 100.0
    df["C_LEM"]  = (df["LEM Import"] * df["LEM buying price (ct/kWh)"]) / 100.0
    df["R_PV_G"] = (df["Grid Feedin PV"] * df["Day-Ahead price (ct/kWh)"]) / 100.0
    df["R_PV_L"] = (df["PV Export LEM"] * df["LEM selling price (ct/kWh)"]) / 100.0
    df["C_Batt"] = (df["Charging battery Grid"]* (df["Day-Ahead price (ct/kWh)"] + C_grid)) / 100.0
    df["R_BT_G"] = (df["Discharging battery Grid"]* df["Day-Ahead price (ct/kWh)"]) / 100.0
    df["R_BT_L"] = (df["Discharging battery LEM"]* df["LEM selling price (ct/kWh)"]) / 100.0
    
    plot_data = []
    # Haushalte numerisch sortieren (1, 2, 3...)
    h_list = sorted(df["Household"].unique(), key=lambda x: int(x))
    
    for h in h_list:
        dh = df[df["Household"] == h]
        costs = {
            "Grid Load": -dh["C_Load"].sum(),
            "Grid Battery": -dh["C_Batt"].sum(),
            "LEM Buy": -dh["C_LEM"].sum()
        }

        revs = {
            "Feedin PV": dh["R_PV_G"].sum(),
            "Feedin Battery": dh["R_BT_G"].sum(), 
            "LEM Sell PV": dh["R_PV_L"].sum(), 
            "LEM Sell Battery": dh["R_BT_L"].sum()
        }
        net = sum(revs.values()) + sum(costs.values())
        plot_data.append({"HH": str(h), **costs, **revs, "Net": net})

    pdf = pd.DataFrame(plot_data)
    # Sortierung nach Haushalt ID sicherstellen
    pdf["HH_int"] = pdf["HH"].astype(int)
    pdf = pdf.sort_values("HH_int").drop(columns="HH_int")

    # --- Plot Design ---
    fig, ax = plt.subplots(figsize=(9, 5), dpi=300)
    
    colors = {
        "Grid Load": "#CC3333", "Grid Battery": "#E08585", "LEM Buy": "#CC79A7",
        "Feedin PV": "#009E73", "Feedin Battery": "#66C5AB",
        "LEM Sell PV": "#E6BCD3", "LEM Sell Battery": "#EDD0E0"
    }

    x = np.arange(len(pdf))
    b_pos = np.zeros(len(pdf))
    b_neg = np.zeros(len(pdf))

    # Balken zeichnen
    cat_order = ["Feedin PV", "Feedin Battery", "LEM Sell PV", "LEM Sell Battery", 
                 "Grid Load", "Grid Battery", "LEM Buy"]
    
    for cat in cat_order:
        vals = pdf[cat].values
        # Nur zeichnen, wenn Werte vorhanden sind
        if np.any(np.abs(vals) > 1e-6):
    
            is_positive = np.all(vals >= 0)
            bottom = b_pos if is_positive else b_neg

            ax.bar(x, vals, bottom=bottom, color=colors[cat], label=cat, width=0.65)

            if is_positive:
                b_pos += vals
            else:
                b_neg += vals

    # Netto-Marker
    ax.scatter(x, pdf["Net"], color="black", marker="D", s=35, label="Net Cashflow", zorder=10)

    # Styling ohne Titel
    ax.set_ylabel("Annual Cashflow in €", fontsize=11)
    ax.axhline(0, color="black", linewidth=0.8)
    ax.set_xticks(x)
    ax.set_xticklabels(pdf["HH"])
    
    ax.spines['top'].set_visible(False)
    ax.spines['right'].set_visible(False)
    ax.grid(axis='y', linestyle='--', alpha=0.3)

    # Legende bereinigen (keine Dubletten, nur existierende)
    handles, labels = ax.get_legend_handles_labels()
    by_label = dict(zip(labels, handles))
    # Reihenfolge in der Legende fixieren
    legend_order = [c for c in cat_order if c in by_label] + ["Net Cashflow"]
    final_handles = [by_label[l] for l in legend_order if l in by_label]
    
    ax.legend(final_handles, [l for l in legend_order if l in by_label], 
              loc='center left', bbox_to_anchor=(1, 0.5), frameon=False)

    plt.tight_layout()
    
    plot_path = os.path.join(output_dir, "plots", "costs", "paper_economic_plot.png")
    return _finish_plot(fig, plot_path, save=save)


def plot_autarky_per_agent(base_dir: str, *, save: bool = True):
    output_dir = os.path.join(base_dir, "output")
    analysis_dir = os.path.join(output_dir, "analysis")
    csv_path = os.path.join(analysis_dir, "autarky_analysis.csv")
    df = pd.read_csv(csv_path)

    df = df[df["Household"] != "ALL_HOUSEHOLDS"].copy()
    df["Household"] = pd.to_numeric(df["Household"], errors="coerce")
    df = df.dropna(subset=["Household"])
    df = df.sort_values("Household")

    df["System_Autarky_with_LEM_%"] = pd.to_numeric(df["System_Autarky_with_LEM_%"], errors="coerce")
    df["System_Autarky_without_LEM_%"] = pd.to_numeric(df["System_Autarky_without_LEM_%"], errors="coerce")

    labels = df["Household"].astype(int).astype(str).tolist()
    values_with = df["System_Autarky_with_LEM_%"].to_numpy(dtype=float)
    values_without = df["System_Autarky_without_LEM_%"].to_numpy(dtype=float)

    plt.rcParams.update({
        "font.size": 12,
        "axes.labelsize": 13,
        "legend.fontsize": 12,
        "xtick.labelsize": 12,
        "ytick.labelsize": 12,
        "axes.linewidth": 0.9,
        "xtick.major.width": 0.9,
        "ytick.major.width": 0.9,
        "xtick.direction": "out",
        "ytick.direction": "out",
    })

    x = np.arange(len(labels))
    width = 0.3

    fig, ax = plt.subplots(figsize=(max(9, len(labels) * 0.9), 5.2))

    c_without = "#A6A6A6"
    c_with = "#009E73"

    bars_without = ax.bar(
        x - width / 2, values_without, width,
        label="Without LEC",
        color=c_without, edgecolor="black", linewidth=0.7
    )
    bars_with = ax.bar(
        x + width / 2, values_with, width,
        label="With LEC",
        color=c_with, edgecolor="black", linewidth=0.7
    )

    ax.set_ylabel("Autarky rate (%)")
    ax.set_xlabel("Agent")
    ax.set_xticks(x)
    ax.set_xticklabels(labels, rotation=0)
    ax.set_ylim(0, 100)

    ax.grid(True, axis="y", linewidth=0.7, alpha=0.25)
    ax.grid(False, axis="x")

    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)

    ax.legend(frameon=False, loc="upper left")

    for bars in (bars_without, bars_with):
        for b in bars:
            h = b.get_height()
            if np.isnan(h):
                continue
            ax.text(
                b.get_x() + b.get_width() / 2,
                h + 1.5,
                f"{h:.1f}%",
                ha="center", va="bottom", fontsize=9
            )

    fig.tight_layout()

    out_png = os.path.join(output_dir, "plots", "autarky", "autarky_rate_per_agent.png")
    return _finish_plot(fig, out_png, save=save)
