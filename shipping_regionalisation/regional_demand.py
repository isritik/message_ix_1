"""Stage 1: regional shares of shipping demand (REBUILD.md section 2.1).

Only shares leave this module. Levels stay MariTEAM's global totals, so the
regional demand adds up exactly to the scenario's global demand.

Inputs (in DATA_DIR, the "Message model" folder):
- final_compiled.csv: MariTEAM 2020 energy per country pair and ship type
  (ship_type, iso3_o, iso3_d, energy_mj).
- bilateral_data.csv: country GDP and population per SSP, 2025-2100
  (columns <year>_gdp_o, <year>_pop_o, keyed by iso3_o and ssp).
- mariteam_compiled.csv: global demand per SSP, sector and year (levels).

Deviation from the original: the original took GDP and population from the
SSP database 3.2.beta with 2020 as the base year. bilateral_data.csv starts in
2025, so growth here is measured from 2025 (routes are held at their 2020
energy until 2025). The technical report found that moving the base year
from 2020 to 2025 changes shares by at most 2 percentage points.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

DATA_DIR = Path(r"C:\Users\ritika\OneDrive - NTNU\Documents\Message model")
OUT_DIR = Path(__file__).parent / "data"

# MariTEAM ship type -> model segment. Fishing, cruise, offshore, passenger and
# other service vessels are dropped.
SHIP_TYPE_SEGMENT = {
    "bulk_carriers": "bulk",
    "chemical_tankers": "chemical",
    "container_ships": "container",
    "crude_oil_tankers": "oil",
    "oil_product_tankers": "oil",
    "gas_tankers": "LNG",
    "general_cargo_ships": "general",
    "refrigerated_cargo_ships": "general",
    "ro-ro_cargo_ships": "roro",
}

# Kramel et al. (2024), Table 1: (GDP origin, GDP destination, pop origin,
# pop destination). Non-significant coefficients are 0.
GRAVITY = {
    "bulk": (0.81, 0.83, -0.39, -0.03),
    "chemical": (1.16, 0.99, 0.0, -0.14),
    "container": (1.01, 1.27, -0.05, -0.43),
    "general": (1.01, 1.27, -0.05, -0.43),
    "LNG": (1.02, 1.22, -0.25, -0.42),
    "oil": (0.94, 1.27, -0.55, 0.0),
    "roro": (1.59, 1.38, -0.83, -0.56),
}

DROP_ISO = {"BLM", "GGY", "IOT", "JEY", "MAF"}
MODEL_YEARS = [1990, 1995, 2000, 2005, 2010, 2015, 2020, 2025, 2030, 2035, 2040,
               2045, 2050, 2055, 2060, 2070, 2080, 2090, 2100, 2110]
BASE_YEAR = 2020


def iso_to_r12() -> dict[str, str]:
    from message_ix_models.model.structure import get_codes

    world = [c for c in get_codes("node/R12") if c.id == "World"][0]
    out = {}
    for region in world.child:
        for country in region.child:
            out[country.id] = region.id.replace("R12_", "")
    return out


def route_matrix(path: Path | None = None) -> pd.DataFrame:
    """2020 energy (GWa) per origin region, destination region and segment."""
    df = pd.read_csv(path or DATA_DIR / "final_compiled.csv")
    df = df[df["ship_type"].isin(SHIP_TYPE_SEGMENT)]
    df = df[~df["iso3_o"].isin(DROP_ISO) & ~df["iso3_d"].isin(DROP_ISO)]
    m = iso_to_r12()
    df = df.assign(
        segment=df["ship_type"].map(SHIP_TYPE_SEGMENT),
        o=df["iso3_o"].map(m),
        d=df["iso3_d"].map(m),
    )
    missing = df[df["o"].isna() | df["d"].isna()]
    if len(missing):
        share = missing["energy_mj"].sum() / df["energy_mj"].sum()
        print(f"unmapped countries ({share:.3%} of energy):",
              sorted(set(missing.loc[missing.o.isna(), "iso3_o"]) | set(missing.loc[missing.d.isna(), "iso3_d"])))
        df = df.dropna(subset=["o", "d"])
    gwa = df["energy_mj"] * 1e6 / 3.1536e16  # MJ -> GWa
    return df.assign(value=gwa).groupby(["o", "d", "segment"], as_index=False)["value"].sum()


def country_iso3(name: str) -> str | None:
    import pycountry

    fixes = {"Turkey": "TUR", "Micronesia": "FSM", "Kosovo": "XKX", "Taiwan": "TWN",
             "Democratic Republic of the Congo": "COD", "Republic of Korea": "KOR",
             "Korea": "KOR", "Laos": "LAO", "Cape Verde": "CPV", "Swaziland": "SWZ",
             "Curacao": "CUW", "Reunion": "REU", "Ivory Coast": "CIV",
             "United States Virgin Islands": "VIR"}
    if name in fixes:
        return fixes[name]
    # the API returns some accented names with "?" in place of the letter
    for start, code in (("C?te d", "CIV"), ("Cura", "CUW"), ("R?union", "REU")):
        if name.startswith(start):
            return code
    try:
        return pycountry.countries.lookup(name).alpha_3
    except LookupError:
        try:
            return pycountry.countries.search_fuzzy(name)[0].alpha_3
        except LookupError:
            return None


def drivers_ssp_db(path: Path | None = None) -> pd.DataFrame:
    """GDP and population per R12 region, SSP and year from the SSP database
    (data/ssp_gdp_pop_country.csv, written by fetch_ssp_drivers.py)."""
    df = pd.read_csv(path or OUT_DIR / "ssp_gdp_pop_country.csv")
    names = df["region"].unique()
    iso = {n: country_iso3(n) for n in names}
    missing = [n for n, i in iso.items() if i is None]
    if missing:
        print("SSP regions without ISO3 (dropped):", missing)
    m = iso_to_r12()
    df["region"] = df["region"].map(iso).map(m)
    df = df.dropna(subset=["region"])
    df["var"] = df["variable"].map({"GDP|PPP": "gdp", "Population": "pop"})
    df["ssp"] = df["scenario"].str[-1].astype(int)
    out = df.pivot_table(index=["ssp", "region", "year"], columns="var", values="value", aggfunc="sum")
    return out.reset_index()


def drivers(path: Path | None = None) -> pd.DataFrame:
    """GDP and population per R12 region, SSP and year (from bilateral_data.csv)."""
    path = path or DATA_DIR / "bilateral_data.csv"
    header = pd.read_csv(path, nrows=0).columns
    cols = ["iso3_o", "ssp"] + [c for c in header if c.endswith(("_gdp_o", "_pop_o"))]
    df = pd.read_csv(path, usecols=cols).drop_duplicates(["iso3_o", "ssp"])
    df = df.melt(id_vars=["iso3_o", "ssp"])
    df[["year", "var"]] = df["variable"].str.extract(r"(\d{4})_(gdp|pop)_o")
    df["year"] = df["year"].astype(int)
    df["region"] = df["iso3_o"].map(iso_to_r12())
    df = df.dropna(subset=["region"])
    out = df.pivot_table(index=["ssp", "region", "year"], columns="var", values="value", aggfunc="sum")
    return out.reset_index()


def shares(routes: pd.DataFrame, drv: pd.DataFrame, attribution: str = "origin") -> pd.DataFrame:
    """Regional share per segment, year and SSP."""
    rows = []
    for ssp, d in drv.groupby("ssp"):
        d = d.set_index(["region", "year"])
        years = sorted(d.index.get_level_values("year").unique())
        for year in MODEL_YEARS:
            y = min(max(year, BASE_YEAR), years[-1])  # flat before base, after 2100
            ratio = d.xs(y, level="year") / d.xs(BASE_YEAR, level="year")
            for seg, (b1, b2, b3, b4) in GRAVITY.items():
                r = routes[routes["segment"] == seg]
                g = (ratio.loc[r["o"], "gdp"].values ** b1 * ratio.loc[r["d"], "gdp"].values ** b2
                     * ratio.loc[r["o"], "pop"].values ** b3 * ratio.loc[r["d"], "pop"].values ** b4)
                e = r["value"].values * g
                if attribution == "origin":
                    reg = pd.Series(e, index=r["o"].values)
                elif attribution == "destination":
                    reg = pd.Series(e, index=r["d"].values)
                else:
                    reg = pd.concat([pd.Series(e / 2, index=r["o"].values), pd.Series(e / 2, index=r["d"].values)])
                reg = reg.groupby(level=0).sum()
                for region, v in (reg / reg.sum()).items():
                    rows.append((f"SSP{int(ssp)}", seg, year, f"R12_{region}", v))
    return pd.DataFrame(rows, columns=["ssp", "segment", "year", "node", "share"])


def main(attribution: str = "origin") -> pd.DataFrame:
    OUT_DIR.mkdir(exist_ok=True)
    routes = route_matrix()
    intra = routes.loc[routes.o == routes.d, "value"].sum() / routes["value"].sum()
    print(f"route energy {routes['value'].sum():.1f} GWa, intra-region {intra:.1%}")
    sh = shares(routes, drivers_ssp_db(), attribution)
    sh.to_csv(OUT_DIR / "regional_shipping_shares.csv", index=False)
    check = sh[(sh.ssp == "SSP2") & (sh.segment == "container") & sh.year.isin([2020, 2050, 2100])]
    print((check.pivot(index="node", columns="year", values="share") * 100).round(1))
    return sh


if __name__ == "__main__":
    main()
