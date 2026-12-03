"""Download country GDP|PPP and Population from the IIASA SSP Scenario Explorer.

Writes data/ssp_gdp_pop_country.csv (REBUILD.md D2), the replacement for
ssp_basic_drivers_release_3.2.beta_full.xlsx. Regional aggregates
("... (R5)", "(R9)", "(R10)", World) are dropped so that each country is
counted once.

Uses the public (anonymous) API through pyam's connection, but posts the
query itself: pyam's own parser does not work with pandas 3.
"""

import json
from io import StringIO
from pathlib import Path

import pandas as pd
import pyam
import requests

OUT = Path(__file__).parent / "data" / "ssp_gdp_pop_country.csv"
MODELS = {"GDP|PPP": "OECD ENV-Growth 2023", "Population": "IIASA-WiC POP 2023"}
SSPS = ["SSP1", "SSP2", "SSP3", "SSP4", "SSP5"]


def main():
    conn = pyam.iiasa.Connection("ssp")
    headers = conn.auth().copy()
    headers["Content-Type"] = "application/json"
    runs = pd.read_json(StringIO(requests.get(f"{conn._base_url}/runs?getOnlyDefaultRuns=true",
                                              headers=headers).text))
    frames = []
    for variable, model in MODELS.items():
        ids = runs.loc[(runs.model == model) & runs.scenario.isin(SSPS), "run_id"].tolist()
        assert len(ids) == 5, (model, ids)
        body = {"filters": {"regions": [], "variables": [variable], "runs": ids,
                            "years": [], "units": [], "timeslices": []}}
        r = requests.post(f"{conn._base_url}/runs/bulk/ts", headers=headers, data=json.dumps(body))
        r.raise_for_status()
        r.encoding = "utf-8"
        frames.append(pd.read_json(StringIO(r.text), orient="records"))
    df = pd.concat(frames)[["model", "scenario", "region", "variable", "unit", "year", "value"]]
    df = df[~df["region"].str.contains(r"\(|World", regex=True)]
    dup = df.duplicated(["scenario", "region", "variable", "year"]).sum()
    assert dup == 0, f"{dup} duplicate rows"
    OUT.parent.mkdir(exist_ok=True)
    df.to_csv(OUT, index=False)
    print(df.groupby("variable")["region"].nunique().to_dict(), len(df), sorted(df.year.unique())[:3])


if __name__ == "__main__":
    main()
