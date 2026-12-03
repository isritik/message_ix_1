"""Extract bilateral energy trade from the BACI zip (CEPII, HS92, V202601).

Keeps coal (2701), crude oil (2709), oil products (2710) and LNG (271111) for
the chosen years, maps countries to R12 regions, converts tonnes to energy
with default net calorific values (IPCC 2006 / IEA defaults) and writes
data/baci_energy_trade.csv: year, fuel, origin, destination, tonnes, GWa.
Flows within a region are kept separately (they are not trade between regions).
"""

import zipfile
from pathlib import Path

import pandas as pd

from gravity_shares import iso_to_r12

ZIP = Path(r"C:\Users\ritika\Downloads\BACI_HS92_V202601.zip")
OUT = Path(__file__).parent / "data" / "baci_energy_trade.csv"
YEARS = [2015, 2018, 2020]

# HS code prefix -> fuel; net calorific value in GJ per tonne
HS = {"2701": "coal", "2709": "crudeoil", "2710": "oil products", "271111": "LNG"}
NCV = {"coal": 25.8, "crudeoil": 42.3, "oil products": 43.0, "LNG": 48.0}
GJ_PER_GWA = 3.1536e7


def fuel(k):
    k = str(k).zfill(6)
    for prefix in sorted(HS, key=len, reverse=True):
        if k.startswith(prefix):
            return HS[prefix]
    return None


def main():
    z = zipfile.ZipFile(ZIP)
    countries = pd.read_csv(z.open("country_codes_V202601.csv"))
    iso = dict(zip(countries["country_code"], countries["country_iso3"]))
    r12 = iso_to_r12()
    rows = []
    for year in YEARS:
        for chunk in pd.read_csv(z.open(f"BACI_HS92_Y{year}_V202601.csv"), chunksize=2_000_000,
                                 dtype={"k": str}, na_values=["NA", "           NA"]):
            chunk["fuel"] = chunk["k"].map(fuel)
            rows.append(chunk.dropna(subset=["fuel"]))
        print(year, "read")
    df = pd.concat(rows)
    df["q"] = pd.to_numeric(df["q"], errors="coerce")
    df["origin"] = "R12_" + df["i"].map(iso).map(r12)
    df["destination"] = "R12_" + df["j"].map(iso).map(r12)
    df = df.dropna(subset=["origin", "destination", "q"])
    out = df.groupby(["t", "fuel", "origin", "destination"], as_index=False)["q"].sum()
    out = out.rename(columns={"t": "year", "q": "tonnes"})
    out["GWa"] = out["tonnes"] * out["fuel"].map(NCV) / GJ_PER_GWA
    OUT.parent.mkdir(exist_ok=True)
    out.to_csv(OUT, index=False)
    inter = out[out.origin != out.destination]
    print("interregional trade (EJ):")
    print((inter.groupby(["fuel", "year"])["GWa"].sum().unstack() * 0.031536).round(1))


if __name__ == "__main__":
    main()
