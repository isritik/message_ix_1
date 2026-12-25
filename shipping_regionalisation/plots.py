"""Plots for the nine runs: economy CO2, regional primary energy mix, regional ship fuel mix.

    python plots.py            (reads the scenarios, caches data/plot_data.csv, draws plots/*.png and plots/all.pdf)
    python plots.py --cached   (redraws from data/plot_data.csv)

Primary energy (direct equivalent) per region = domestic extraction + imports - exports
for coal, oil and gas; land-use biomass + net biomass/ethanol trade; electricity from
nuclear, hydro/geothermal, solar and wind. Ship fuel = activity of each bunker
technology by region (fuel input). All energy in EJ, 2025-2100.
"""

import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
from matplotlib.backends.backend_pdf import PdfPages

HERE = Path(__file__).parent
DATA = HERE / "data" / "plot_data.csv"
OUT = HERE / "plots"
MODEL = "MESSAGEix Materials R12"
YEARS = [2025, 2030, 2035, 2040, 2045, 2050, 2055, 2060, 2070, 2080, 2090, 2100]
REGIONS = ["R12_AFR", "R12_CHN", "R12_EEU", "R12_FSU", "R12_LAM", "R12_MEA",
           "R12_NAM", "R12_PAO", "R12_PAS", "R12_RCPA", "R12_SAS", "R12_WEU"]
SSPS = ["SSP1", "SSP2", "SSP3"]
NAMES = {"R12_AFR": "Sub-Saharan Africa", "R12_CHN": "China", "R12_EEU": "Eastern Europe", "R12_FSU": "Former Soviet Union",
         "R12_LAM": "Latin America", "R12_MEA": "Middle East & N. Africa", "R12_NAM": "North America",
         "R12_PAO": "Pacific OECD", "R12_PAS": "Other Pacific Asia", "R12_RCPA": "Other centrally planned Asia",
         "R12_SAS": "South Asia", "R12_WEU": "Western Europe"}
POLICIES = ["no policy", "1000f", "600f"]
EJ = 0.031536

# reference categorical palette, fixed order (dataviz skill, light mode)
PALETTE = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]
INK, QUIET, GRID = "#191919", "#666666", "#e6e6e6"

PE = ["Coal", "Oil", "Gas", "Biomass", "Nuclear", "Hydro & geothermal", "Solar", "Wind"]
# energy colours by convention (fossil dark/brown, renewables by resource), checked for neighbours apart
PE_COLOR = {"Coal": "#3d3d3d", "Oil": "#8c5a3c", "Gas": "#f2a600", "Biomass": "#4f9a3a",
            "Nuclear": "#8e6bd6", "Hydro & geothermal": "#1f6fc5", "Solar": "#ffd23f", "Wind": "#7cc6f2"}
SHIP = ["Fuel oil", "Light oil", "LNG", "Methanol", "Ethanol", "Hydrogen", "Ammonia", "Electricity"]
SHIP_COLOR = {"Fuel oil": "#3d3d3d", "Light oil": "#a87b5a", "LNG": "#f2a600", "Methanol": "#e2725b",
              "Ethanol": "#4f9a3a", "Hydrogen": "#7cc6f2", "Ammonia": "#8e6bd6", "Electricity": "#1f6fc5"}
# policy stringency: grey (none) -> amber -> red
POLICY_COLOR = {"no policy": "#6b6b6b", "1000f": "#f2a600", "600f": "#d9343a"}
SEGMENTS = ["Container", "Bulk", "Oil tanker", "Chemical tanker", "Gas carrier", "General cargo", "Ro-ro"]
SEGMENT_COLOR = {"Container": "#257de0", "Bulk": "#8c5a3c", "Oil tanker": "#3d3d3d", "Chemical tanker": "#ee7fac",
                 "Gas carrier": "#f2a600", "General cargo": "#00b894", "Ro-ro": "#6a4ce2"}
SEGMENT_OF = {"bulk": "Bulk", "solid": "Bulk", "container": "Container", "general": "General cargo", "roro": "Ro-ro",
              "oil": "Oil tanker", "chemical": "Chemical tanker", "LNG": "Gas carrier"}
BAR_YEARS = [2025, 2050, 2070, 2100]
BUNKER = {"foil_bunker": "Fuel oil", "loil_bunker": "Light oil", "LNG_bunker": "LNG", "meth_bunker": "Methanol",
          "eth_bunker": "Ethanol", "LH2_bunker": "Hydrogen", "NH3_bunker": "Ammonia", "elec_bunker": "Electricity"}


def pe_sign(tec):
    """(category, +1/-1) for technologies that make up primary energy, else None."""
    t = tec
    if t.endswith("_mpen"):  # methane-penalty mirrors of extraction, not extra supply
        return None
    if t in ("coal_extr", "lignite_extr", "coal_imp"):
        return "Coal", 1
    if t == "coal_exp":
        return "Coal", -1
    if t.startswith("oil_extr") or t in ("oil_imp", "loil_imp", "foil_imp"):
        return "Oil", 1
    if t in ("oil_exp", "loil_exp", "foil_exp"):
        return "Oil", -1
    if t.startswith("gas_extr") or t in ("gas_imp", "LNG_imp"):
        return "Gas", 1
    if t == "LNG_exp" or t.startswith("gas_exp_"):
        return "Gas", -1
    if t in ("land_use_biomass", "biomass_imp", "eth_imp"):
        return "Biomass", 1
    if t in ("biomass_exp", "eth_exp"):
        return "Biomass", -1
    if t.startswith("nuc_"):
        return "Nuclear", 1
    if t.startswith("hydro_") or t == "geo_ppl":
        return "Hydro & geothermal", 1
    if t.startswith("solar_res") or t.startswith("csp_"):
        return "Solar", 1
    if t.startswith("wind_re"):
        return "Wind", 1
    return None


def scenario_names():
    for ssp in SSPS:
        base = f"SSP2 v6.6 shipping bilateral {ssp}-Baseline"
        yield ssp, "no policy", base
        for p in ["1000f", "600f"]:
            yield ssp, p, f"{base} tax{p} fy2025"


def extract():
    import ixmp
    import message_ix

    mp = ixmp.Platform("local", jvmargs=["-Xmx16G"])
    rows = []
    for ssp, policy, name in scenario_names():
        s = message_ix.Scenario(mp, MODEL, name)
        techs = [t for t in s.set("technology") if pe_sign(t) or t in BUNKER]
        act = s.var("ACT", filters={"technology": techs, "year_act": YEARS})
        act = act.groupby(["node_loc", "technology", "year_act"], as_index=False)["lvl"].sum()
        for (node, tec, year, v) in act.itertuples(index=False):
            if tec in BUNKER:
                rows.append((ssp, policy, "ship fuel (EJ)", node, year, BUNKER[tec], v * EJ))
            else:
                cat, sign = pe_sign(tec)
                rows.append((ssp, policy, "primary energy (EJ)", node, year, cat, sign * v * EJ))
        # shipping service by segment = what the bunker technologies deliver (exogenous + trade-linked)
        shp = [c for c in s.set("commodity") if c.startswith("shp_")]
        out = s.par("output", filters={"commodity": shp, "year_act": YEARS})
        out = out.drop_duplicates(["node_loc", "technology", "year_act", "mode", "commodity"])
        a = s.var("ACT", filters={"technology": list(out.technology.unique()), "year_act": YEARS})
        a = a.groupby(["node_loc", "technology", "year_act", "mode"], as_index=False)["lvl"].sum()
        m = a.merge(out, on=["node_loc", "technology", "year_act", "mode"])
        m["segment"] = m.commodity.str.split("_").str[1].map(SEGMENT_OF)
        for (node, year, seg), v in (m.lvl * m.value).groupby([m.node_loc, m.year_act, m.segment]).sum().items():
            rows.append((ssp, policy, "shipping service (EJ)", node, year, seg, v * EJ))
        e = s.var("EMISS", filters={"emission": ["TCE_CO2"], "year": YEARS})
        for (node, year), v in e.groupby(["node", "year"])["lvl"].sum().items():
            rows.append((ssp, policy, "CO2 (GtCO2)", node, year, "CO2", v * 44 / 12 / 1000))
        print("read", name)
    mp.close_db()
    df = pd.DataFrame(rows, columns=["ssp", "policy", "variable", "node", "year", "category", "value"])
    df = df.groupby(["ssp", "policy", "variable", "node", "year", "category"], as_index=False)["value"].sum()
    DATA.parent.mkdir(exist_ok=True)
    df.to_csv(DATA, index=False)
    return df


def style(ax):
    ax.grid(axis="y", color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(QUIET)
    ax.tick_params(colors=QUIET, labelsize=8)
    ax.set_xlim(2025, 2100)
    ax.set_xticks([2025, 2050, 2075, 2100])


def emissions_global(df):
    d = df[(df.variable == "CO2 (GtCO2)") & (df.node == "World")]
    fig, axes = plt.subplots(1, 3, figsize=(12, 3.8), sharey=True)
    for ax, ssp in zip(axes, SSPS):
        for p in POLICIES:
            x = d[(d.ssp == ssp) & (d.policy == p)].sort_values("year")
            ax.plot(x.year, x.value, color=POLICY_COLOR[p], linewidth=2, label=p)
            dy = {"no policy": 0, "1000f": 6 if "600f" in POLICIES else 0, "600f": -6}[p]  # the two price paths end close together
            ax.annotate(p, (x.year.iloc[-1], x.value.iloc[-1]), xytext=(4, dy), textcoords="offset points",
                        fontsize=8, color=INK, va="center")
        ax.axhline(0, color=QUIET, linewidth=0.8)
        ax.set_title(f"{ssp} shipping demand", fontsize=10, color=INK, loc="left")
        style(ax)
        ax.set_xlim(2025, 2112)
    axes[0].set_ylabel("Global CO2 (GtCO2/yr)", color=QUIET, fontsize=9)
    fig.suptitle("Economy-wide CO2 turns net-negative around 2070 under a carbon price", x=0.01, ha="left",
                 fontsize=12, color=INK, fontweight="bold")
    fig.legend(*axes[0].get_legend_handles_labels(), loc="upper right", ncol=3, frameon=False, fontsize=8)
    fig.tight_layout(rect=(0, 0, 1, 0.95))
    return fig


def emissions_regional(df, ssp):
    d = df[(df.variable == "CO2 (GtCO2)") & (df.ssp == ssp)]
    fig, axes = plt.subplots(3, 4, figsize=(13, 8.5), sharex=True)
    for ax, node in zip(axes.flat, REGIONS):
        for p in POLICIES:
            x = d[(d.node == node) & (d.policy == p)].sort_values("year")
            ax.plot(x.year, x.value, color=POLICY_COLOR[p], linewidth=2, label=p)
        ax.axhline(0, color=QUIET, linewidth=0.8)
        ax.set_title(NAMES[node], fontsize=10, color=INK, loc="left")
        style(ax)
    fig.suptitle(f"CO2 by region, {ssp} (GtCO2/yr)", x=0.01, ha="left", fontsize=12, color=INK, fontweight="bold")
    fig.legend(*axes.flat[0].get_legend_handles_labels(), loc="upper right", ncol=3, frameon=False, fontsize=9)
    fig.tight_layout(rect=(0, 0, 1, 0.95))
    return fig


def stacked(df, variable, ssp, policy, cats, colors, title, unit, sharey=False, bars=False):
    d = df[(df.variable == variable) & (df.ssp == ssp) & (df.policy == policy) & df.node.isin(REGIONS)]
    fig, axes = plt.subplots(3, 4, figsize=(13, 8.5), sharex=True, sharey=sharey)
    for ax, node in zip(axes.flat, REGIONS):
        p = d[d.node == node].pivot_table(index="year", columns="category", values="value", aggfunc="sum")
        p = p.reindex(index=YEARS, columns=cats).fillna(0).clip(lower=0)
        if bars:  # one stacked bar per model year
            bottom = 0
            for c in cats:
                ax.bar(p.index, p[c], 3.6, bottom=bottom, color=colors[c], label=c, edgecolor="white", linewidth=0.3)
                bottom = bottom + p[c]
        else:
            ax.stackplot(p.index, [p[c] for c in cats], colors=[colors[c] for c in cats], labels=cats,
                         edgecolor="white", linewidth=0.6)
        ax.set_title(NAMES[node], fontsize=10, color=INK, loc="left")
        style(ax)
        if bars:
            ax.set_xlim(2021, 2104)
            ax.grid(axis="x", visible=False)
        ax.tick_params(labelleft=True)
    fig.suptitle(f"{title}, {ssp}, {policy} ({unit})", x=0.01, ha="left", fontsize=12, color=INK,
                 fontweight="bold")
    handles, labels = axes.flat[0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="upper right", ncol=len(cats), frameon=False, fontsize=8)
    fig.tight_layout(rect=(0, 0, 1, 0.94))
    return fig


def segment_panel(ax, d, label_size=6.5):
    """Bars per year and policy, stacked by segment, for the rows in d (summed over nodes)."""
    w = 0.8 / len(POLICIES)
    for i, p in enumerate(POLICIES):
        x = d[d.policy == p].pivot_table(index="year", columns="category", values="value", aggfunc="sum")
        x = x.reindex(index=BAR_YEARS, columns=SEGMENTS).fillna(0)
        pos = [j + (i - (len(POLICIES) - 1) / 2) * w for j in range(len(BAR_YEARS))]
        bottom = [0.0] * len(BAR_YEARS)
        for seg in SEGMENTS:
            ax.bar(pos, x[seg], w * 0.92, bottom=bottom, color=SEGMENT_COLOR[seg], label=seg,
                   edgecolor="white", linewidth=0.4)
            bottom = [b + v for b, v in zip(bottom, x[seg])]
        if label_size:
            for px, b in zip(pos, bottom):
                ax.annotate({"no policy": "NP", "1000f": "1000", "600f": "600"}[p], (px, b), xytext=(0, 1.5),
                            textcoords="offset points", ha="center", va="bottom", fontsize=label_size, color=QUIET)
    ax.set_xticks(range(len(BAR_YEARS)))
    ax.set_xticklabels(BAR_YEARS)
    ax.grid(axis="y", color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    ax.tick_params(colors=QUIET, labelsize=8)


def bars_title():
    return ", ".join({"no policy": "NP = no policy", "1000f": "1000 = 1000f", "600f": "600 = 600f"}[p]
                     for p in POLICIES)


def segments_regional(df, ssp):
    """Shipping service by segment for each region (fuel bunkered there), one figure per SSP."""
    d = df[(df.variable == "shipping service (EJ)") & (df.ssp == ssp)]
    fig, axes = plt.subplots(3, 4, figsize=(13, 8.5))
    for ax, node in zip(axes.flat, REGIONS):
        segment_panel(ax, d[d.node == node], label_size=0)
        ax.tick_params(labelleft=True)
        ax.set_title(NAMES[node], fontsize=10, color=INK, loc="left")
    fig.suptitle(f"Shipping by segment and region, {ssp} (EJ/yr; left bar {POLICIES[0]}, then "
                 + ", ".join(POLICIES[1:]) + ")", x=0.01, ha="left", fontsize=12, color=INK, fontweight="bold")
    h, l = axes.flat[0].get_legend_handles_labels()
    fig.legend(h[:len(SEGMENTS)], l[:len(SEGMENTS)], loc="lower center", ncol=len(SEGMENTS), frameon=False, fontsize=8)
    fig.tight_layout(rect=(0, 0.04, 1, 0.95))
    return fig


def segments_bars(df):
    """Global shipping service by segment: one panel per SSP, bars per year and policy."""
    d = df[(df.variable == "shipping service (EJ)") & df.node.isin(REGIONS)]
    fig, axes = plt.subplots(1, 3, figsize=(13, 4.6), sharey=True)
    w = 0.8 / len(POLICIES)
    for ax, ssp in zip(axes, SSPS):
        for i, p in enumerate(POLICIES):
            x = d[(d.ssp == ssp) & (d.policy == p)].pivot_table(index="year", columns="category", values="value",
                                                                 aggfunc="sum")
            x = x.reindex(index=BAR_YEARS, columns=SEGMENTS).fillna(0)
            pos = [j + (i - (len(POLICIES) - 1) / 2) * w for j in range(len(BAR_YEARS))]
            bottom = [0.0] * len(BAR_YEARS)
            for seg in SEGMENTS:
                ax.bar(pos, x[seg], w * 0.92, bottom=bottom, color=SEGMENT_COLOR[seg], label=seg,
                       edgecolor="white", linewidth=0.4)
                bottom = [b + v for b, v in zip(bottom, x[seg])]
            for px, b in zip(pos, bottom):
                ax.text(px, b + 0.15, {"no policy": "NP", "1000f": "1000", "600f": "600"}[p], ha="center",
                        va="bottom", fontsize=6.5, color=QUIET)
        ax.set_xticks(range(len(BAR_YEARS)))
        ax.set_xticklabels(BAR_YEARS)
        ax.set_title(f"{ssp} shipping demand", fontsize=10, color=INK, loc="left")
        ax.grid(axis="y", color=GRID, linewidth=0.8)
        ax.set_axisbelow(True)
        for side in ("top", "right"):
            ax.spines[side].set_visible(False)
        ax.tick_params(colors=QUIET, labelsize=8)
    axes[0].set_ylabel("Shipping service (EJ/yr, fuel-oil equivalent)", color=QUIET, fontsize=9)
    fig.suptitle("Global shipping by segment (bars: " + ", ".join({"no policy": "NP = no policy", "1000f": "1000 = 1000f",
                 "600f": "600 = 600f"}[p] for p in POLICIES) + ")", x=0.01, ha="left", fontsize=12, color=INK,
                 fontweight="bold")
    h, l = axes[0].get_legend_handles_labels()
    fig.legend(h[:len(SEGMENTS)], l[:len(SEGMENTS)], loc="lower center", ncol=len(SEGMENTS), frameon=False, fontsize=8)
    fig.tight_layout(rect=(0, 0.06, 1, 0.94))
    return fig


def main():
    global POLICIES, OUT
    df = pd.read_csv(DATA) if "--cached" in sys.argv and DATA.exists() else extract()
    if "--deck" in sys.argv:  # no policy and 1000f only, for the slide deck
        POLICIES = ["no policy", "1000f"]
        OUT = HERE / "plots" / "deck"
    OUT.mkdir(parents=True, exist_ok=True)
    figs = [("1_co2_global", emissions_global(df))]
    figs += [(f"2_co2_regions_{s}", emissions_regional(df, s)) for s in SSPS]
    for s in SSPS:
        for p in POLICIES:
            tag = p.replace(" ", "")
            figs.append((f"3_primary_energy_{s}_{tag}",
                         stacked(df, "primary energy (EJ)", s, p, PE, PE_COLOR, "Primary energy by source", "EJ/yr")))
    for s in SSPS:
        for p in POLICIES:
            tag = p.replace(" ", "")
            figs.append((f"4_ship_fuel_{s}_{tag}",
                         stacked(df, "ship fuel (EJ)", s, p, SHIP, SHIP_COLOR, "Ship fuel by region", "EJ/yr")))
    figs.append(("5_shipping_segments", segments_bars(df)))
    figs += [(f"6_shipping_segments_{s}", segments_regional(df, s)) for s in SSPS]
    for s in SSPS:
        for p in POLICIES:
            figs.append((f"7_shipping_segments_{s}_{p.replace(' ', '')}",
                         stacked(df, "shipping service (EJ)", s, p, SEGMENTS, SEGMENT_COLOR,
                                 "Shipping by segment", "EJ/yr", bars=True)))
    with PdfPages(OUT / "all.pdf") as pdf:
        for name, fig in figs:
            fig.savefig(OUT / f"{name}.png", dpi=150)
            pdf.savefig(fig)
            plt.close(fig)
    print(f"{len(figs)} plots in {OUT}")


if __name__ == "__main__":
    main()
