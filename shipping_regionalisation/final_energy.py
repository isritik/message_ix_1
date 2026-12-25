"""Final energy by carrier for the nine runs, in the same style as the primary-energy
plots of plots.py, plus one comparison plot of primary vs final energy.

Final energy = energy carriers delivered at MESSAGE's "final" level (ACT x output,
matched by vintage; unit GWa only, so material flows in tonnes are left out).
Bunker fuel for ships is not included (it sits at its own "bunker" level).

    python final_energy.py            reads the scenarios, writes data/final_energy.csv and the plots
    python final_energy.py --cached   redraws from data/final_energy.csv

Plots (primary-energy plots are not touched):
    plots/3b_final_energy_<SSP>_<policy>.png   final energy by carrier, all regions
    plots/8_final_vs_primary_SSP2.png          primary vs final, four regions
"""

import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

from plots import (DATA, EJ, HERE, MODEL, NAMES, OUT, POLICIES, POLICY_COLOR, REGIONS, SSPS, YEARS,
                   scenario_names, stacked, style)

FINAL = HERE / "data" / "final_energy.csv"
CARRIER = {"electr": "Electricity", "gas": "Gas", "lightoil": "Oil products", "fueloil": "Oil products",
           "coal": "Coal", "biomass": "Biomass", "d_heat": "Heat", "hydrogen": "Hydrogen", "lh2": "Hydrogen",
           "methanol": "Methanol & ethanol", "ethanol": "Methanol & ethanol"}
FE = ["Coal", "Oil products", "Gas", "Biomass", "Methanol & ethanol", "Hydrogen", "Heat", "Electricity"]
FE_COLOR = {"Coal": "#3d3d3d", "Oil products": "#8c5a3c", "Gas": "#f2a600", "Biomass": "#4f9a3a",
            "Methanol & ethanol": "#e2725b", "Hydrogen": "#7cc6f2", "Heat": "#ee7fac", "Electricity": "#1f6fc5"}
COMPARE_NODES = ["R12_MEA", "R12_RCPA", "R12_FSU", "R12_WEU"]


def extract():
    import ixmp
    import message_ix

    mp = ixmp.Platform("local", jvmargs=["-Xmx16G"])
    rows = []
    keys = ["node_loc", "technology", "year_vtg", "year_act", "mode", "commodity"]
    for ssp, policy, name in scenario_names():
        s = message_ix.Scenario(mp, MODEL, name)
        out = s.par("output", filters={"level": ["final"], "year_act": YEARS})
        out = out[out.unit == "GWa"]
        out = out.groupby(keys, as_index=False)["value"].sum()
        act = s.var("ACT", filters={"technology": list(out.technology.unique()), "year_act": YEARS})
        act = act.groupby(keys[:-1], as_index=False)["lvl"].sum()
        m = act.merge(out, on=keys[:-1])
        m["category"] = m.commodity.map(CARRIER).fillna("Other")
        fe = (m.lvl * m.value * EJ).groupby([m.node_loc, m.year_act, m.category]).sum()
        for (node, year, cat), v in fe.items():
            rows.append((ssp, policy, "final energy (EJ)", node, year, cat, v))
        print("read", name, flush=True)
    mp.close_db()
    df = pd.DataFrame(rows, columns=["ssp", "policy", "variable", "node", "year", "category", "value"])
    df.to_csv(FINAL, index=False)
    return df


def compare(fe, pe, ssp="SSP2", policies=("no policy", "1000f"), nodes=COMPARE_NODES):
    """Primary (solid) vs final (dashed) energy per region."""
    tot = lambda d: d.groupby(["policy", "node", "year"], as_index=False)["value"].sum()
    fe, pe = tot(fe[fe.ssp == ssp]), tot(pe[(pe.variable == "primary energy (EJ)") & (pe.ssp == ssp)])
    if len(nodes) == 12:
        fig, axes = plt.subplots(3, 4, figsize=(13, 8.5), sharex=True)
    else:
        fig, axes = plt.subplots(1, len(nodes), figsize=(16, 4.2))
    axes = axes.flat
    for ax, node in zip(axes, nodes):
        for pol in policies:
            for d, ls, kind in [(pe, "-", "primary"), (fe, "--", "final")]:
                x = d[(d.policy == pol) & (d.node == node)].sort_values("year")
                ax.plot(x.year, x.value, color=POLICY_COLOR[pol], lw=2, ls=ls, label=f"{kind}, {pol}")
        ax.set_title(NAMES[node], loc="left", fontsize=11)
        ax.set_ylim(bottom=0)
        style(ax)
    axes[0].set_ylabel("EJ/yr")
    fig.legend(*axes[0].get_legend_handles_labels(), loc="lower center", ncol=2 * len(policies), frameon=False,
               fontsize=8)
    fig.suptitle(f"{ssp}: primary energy (solid) vs final energy (dashed), EJ/yr", x=0.01, ha="left",
                 fontweight="bold")
    fig.tight_layout(rect=(0, 0.05 if len(nodes) == 12 else 0.08, 1, 0.95))
    return fig


def main():
    fe = pd.read_csv(FINAL) if "--cached" in sys.argv else extract()
    OUT.mkdir(exist_ok=True)
    figs = []
    for s in SSPS:
        for p in POLICIES:
            figs.append((f"3b_final_energy_{s}_{p.replace(' ', '')}",
                         stacked(fe, "final energy (EJ)", s, p, FE, FE_COLOR, "Final energy by carrier", "EJ/yr")))
    pe = pd.read_csv(DATA)
    figs.append(("8_final_vs_primary_SSP2", compare(fe, pe)))
    for s in SSPS:  # all 12 regions, all three policies
        figs.append((f"8b_final_vs_primary_{s}", compare(fe, pe, s, POLICIES, REGIONS)))
    for name, fig in figs:
        fig.savefig(OUT / f"{name}.png", dpi=150)
        plt.close(fig)
    print(f"{len(figs)} plots in {OUT}", flush=True)


if __name__ == "__main__":
    main()
