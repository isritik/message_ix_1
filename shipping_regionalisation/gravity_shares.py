"""Stage 2/3: regional shares of exogenous shipping demand from the gravity model
(REBUILD.md sections 3.1 and 4).

For every MariTEAM voyage record in final_compiled.csv (2020 energy, origin,
destination, ship type, distance), energy in year t is
    energy_2020 x growth(origin, destination, ship type, t)
where growth comes from Diogo's gravity model (bilateral_energy.csv, written by
gravity_model-main/src/resume_gravity_model.py) relative to 2025. Domestic
routes (not in the gravity model) grow with the origin country's export growth
for that ship type. Energy is booked on the origin (exporting) region; haul is
short below 1,000 km voyage distance. Shares are normalised per segment, haul
and year.

Output: data/gravity_shares.csv (ssp, segment, haul, year, node, share).
"""

from pathlib import Path

import numpy as np
import pandas as pd

DATA_DIR = Path(r"C:\Users\ritika\OneDrive - NTNU\Documents\Message model")
DROP_ISO = {"BLM", "GGY", "IOT", "JEY", "MAF"}  # < 0.01% of energy, not in the R12 code list
GRAVITY = Path(r"C:\Users\ritika\OneDrive - NTNU\Documents\gravity_model-main\gravity_model-main"
               r"\outputs\dataframes\bilateral_energy.csv")
OUT = Path(__file__).parent / "data" / "gravity_shares.csv"

SEGMENT = {
    "bulk_carriers": "bulk", "chemical_tankers": "chemical", "container_ships": "container",
    "crude_oil_tankers": "oil", "oil_product_tankers": "oil", "gas_tankers": "LNG",
    "general_cargo_ships": "general", "refrigerated_cargo_ships": "general", "ro-ro_cargo_ships": "roro",
}
SHORT_KM = 1000
MODEL_YEARS = [2020, 2025, 2030, 2035, 2040, 2045, 2050, 2055, 2060, 2070, 2080, 2090, 2100, 2110]


def iso_to_r12():
    """Country ISO3 code -> R12 region name without prefix (e.g. "WEU")."""
    from message_ix_models.model.structure import get_codes

    world = [c for c in get_codes("node/R12") if c.id == "World"][0]
    return {country.id: region.id.replace("R12_", "") for region in world.child for country in region.child}


def growth_table(ssp: str) -> pd.DataFrame:
    g = pd.read_csv(GRAVITY)
    g = g[(g["ssp"] == ssp) & (g["iso3_o"] != "World") & (g["iso3_d"] != "World")]
    g["ship_type"] = g["variable"].str.replace("energy_mj_", "", regex=False)
    years = [c for c in g.columns if c.isdigit()]
    g = g.groupby(["iso3_o", "iso3_d", "ship_type"])[years].sum()
    rel = g.div(g["2025"], axis=0).replace([np.inf, -np.inf], np.nan)
    # export growth per country and ship type, for domestic routes
    exp = g.groupby(level=["iso3_o", "ship_type"]).sum()
    exp = exp.div(exp["2025"], axis=0)
    return rel, exp


def shares_for(ssp):
    rel, exp = growth_table(f"{ssp}-Baseline")
    f = pd.read_csv(DATA_DIR / "final_compiled.csv", index_col=0)
    f = f[f["ship_type"].isin(SEGMENT) & ~f["iso3_o"].isin(DROP_ISO) & ~f["iso3_d"].isin(DROP_ISO)]
    # haul from the route distance (CEPII population-weighted, as in the gravity
    # model); domestic routes are short
    dist = pd.read_csv(DATA_DIR / "bilateral_data.csv", usecols=["iso3_o", "iso3_d", "distw_harmonic"]) \
        .drop_duplicates(["iso3_o", "iso3_d"]).set_index(["iso3_o", "iso3_d"])["distw_harmonic"]
    f = f.groupby(["iso3_o", "iso3_d", "ship_type"], as_index=False)["energy_mj"].sum()
    d = dist.reindex(pd.MultiIndex.from_frame(f[["iso3_o", "iso3_d"]])).values
    d = np.where(f["iso3_o"].values == f["iso3_d"].values, 0.0, d)
    f["haul"] = np.where(d < SHORT_KM, "short", "long")
    m = iso_to_r12()
    f["node"] = "R12_" + f["iso3_o"].map(m)
    f = f.dropna(subset=["node"])
    f = f[f["node"] != "R12_nan"]

    years = [c for c in rel.columns]
    key = pd.MultiIndex.from_frame(f[["iso3_o", "iso3_d", "ship_type"]])
    gr = rel.reindex(key)
    dom = exp.reindex(pd.MultiIndex.from_frame(f[["iso3_o", "ship_type"]]))
    gr = pd.DataFrame(np.where(np.isnan(gr.values), dom.values, gr.values), columns=years)
    gr = gr.fillna(1.0)  # countries with no gravity data keep their 2020 energy
    share_unmatched = f.loc[rel.reindex(key).isna().all(axis=1).values, "energy_mj"].sum() / f["energy_mj"].sum()
    e = gr.mul(f["energy_mj"].values, axis=0)
    e[["node", "segment", "haul"]] = f[["node", "ship_type", "haul"]].values
    e["segment"] = e["segment"].map(SEGMENT)
    e = e.groupby(["segment", "haul", "node"])[years].sum()
    rows = []
    for year in MODEL_YEARS:
        col = str(min(max(year, 2025), 2100))
        s = e[col] / e[col].groupby(level=["segment", "haul"]).transform("sum")
        rows.append(s.rename("share").reset_index().assign(year=year))
    out = pd.concat(rows).assign(ssp=ssp)[["ssp", "segment", "haul", "year", "node", "share"]]
    short = f.loc[f.haul == "short", "energy_mj"].sum() / f["energy_mj"].sum()
    print(f"voyage energy matched to gravity routes: {1 - share_unmatched:.1%}; short haul {short:.1%}")
    for haul in ("long", "short"):
        c = out[(out.segment == "container") & (out.haul == haul) & out.year.isin([2020, 2050, 2100])]
        print(f"container {haul}:\n", (c.pivot(index="node", columns="year", values="share") * 100).round(1))
    return out


def main(ssps=("SSP1", "SSP2", "SSP3")):
    out = pd.concat([shares_for(s) for s in ssps])
    OUT.parent.mkdir(exist_ok=True)
    out.to_csv(OUT, index=False)


if __name__ == "__main__":
    main()
