"""Settings shared by the shipping notebooks: folders, model names, regions, GAMS and Java.

Use it at the top of a notebook, before ixmp is imported:

    import config
    config.set_solver_path()
    import ixmp
"""

import os
from pathlib import Path

# Folders
HERE = Path(__file__).parent                        # shipping_regionalisation
DATA = HERE / "data"                                # shares and other inputs made by our own code
RUNS_FILE = HERE / "runs.csv"                       # the run register
DOCUMENTS = Path(r"C:\Users\ritika\OneDrive - NTNU\Documents")
MESSAGE_INPUTS = DOCUMENTS / "Message model"        # MariTEAM levels and carbon prices (read only)

# Input files
SHARES = DATA / "gravity_shares_domestic.csv"            # written by 2_demand_to_message.ipynb
LEVELS = {   # main case: "gravity_anchored"; "old" is the sensitivity case
    "old": MESSAGE_INPUTS / "mariteam_compiled.csv",     # MariTEAM levels (sensitivity case)
    "gravity": DATA / "mariteam_levels_gravity.csv",     # written by 2_demand_to_message.ipynb
    "gravity_anchored": DATA / "mariteam_levels_gravity_anchored.csv",  # same, but starts at the MariTEAM 2025 level (main case)
}

# Programs
CONDA_ENV = r"C:\Users\ritika\AppData\Local\anaconda3\envs\message"
GAMS = r"C:\GAMS\48"

# MESSAGE names
PLATFORM = "local"
MODEL = "MESSAGEix Materials R12"
BASE = "SSP2 v6.6 IIASA"                            # the energy system is SSP2 for every shipping SSP

# Regions, in the order used in every table and figure
REGION_NAMES = {
    "R12_AFR": "Sub-Saharan Africa", "R12_CHN": "China", "R12_EEU": "Eastern Europe",
    "R12_FSU": "Former Soviet Union", "R12_LAM": "Latin America", "R12_MEA": "Middle East & N. Africa",
    "R12_NAM": "North America", "R12_PAO": "Pacific OECD", "R12_PAS": "Other Pacific Asia",
    "R12_RCPA": "Other centrally planned Asia", "R12_SAS": "South Asia", "R12_WEU": "Western Europe",
}
REGIONS = list(REGION_NAMES)


def set_solver_path():
    """Put GAMS and Java on the PATH. Call this before importing ixmp."""
    java = CONDA_ENV + r"\Library\lib\jvm"
    os.environ["JAVA_HOME"] = java
    folders = [CONDA_ENV, CONDA_ENV + r"\Scripts", CONDA_ENV + r"\Library\bin", java + r"\bin", GAMS]
    os.environ["PATH"] = ";".join(folders + [os.environ["PATH"]])
