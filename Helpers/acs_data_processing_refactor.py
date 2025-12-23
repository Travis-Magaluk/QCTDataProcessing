import pandas as pd
from typing import List, Dict
import os 
import Helpers.value_column_processing as dp


CITY_COLS = ["GEO_ID", "NAME", "S1701_C01_001E", "S1701_C03_001E", "S1701_C03_001M"]

def transform_city_df(raw: pd.DataFrame, keep_all: bool) -> pd.DataFrame:
    df = raw.loc[:, CITY_COLS].copy()
    df = df.iloc[1:].copy()

    for col in ["S1701_C03_001E", "S1701_C03_001M"]:
        df[col] = df[col].replace(["**", "-", "*"], "0").fillna("0").astype(float)

    df["NAME"] = df["NAME"].astype(str).str.split(",", n=1).str[0]
    df = df[df["NAME"].str.strip().str.lower().str.endswith("city")].copy()

    # safer “remove city” (handles City/CITY and only at end)
    df["NAME"] = df["NAME"].str.strip().str.replace(r"\s+city$", "", case=False, regex=True)

    df["Total"] = df["S1701_C03_001E"] + df["S1701_C03_001M"]

    if not keep_all:
        df = df[df["Total"] >= 15.5].copy()
        df = df[df["S1701_C01_001E"].astype(int) < 1_000_000].copy()

    return df.reset_index(drop=True)


def process_city_data(years, input_dir, output_dir, output_prefix, keep_all):
    for year in years:
        in_file = f"{input_dir}/ACSST5Y{year}.S1701-Data.csv"
        out_file = f"{output_dir}/{output_prefix}_{year}.csv"

        raw = pd.read_csv(in_file)
        cleaned = transform_city_df(raw, keep_all=keep_all)

        cleaned.to_csv(out_file, index=False)

TRACT_COLS = ["GEO_ID", "NAME", "B19113_001E", "B19113_001M"]

def transform_tract_df(raw: pd.DataFrame, threshold: float) -> pd.DataFrame:
    df = raw.loc[:, TRACT_COLS].copy()
    df = df.iloc[1:].copy()

    df["B19113_001E"] = (
        df["B19113_001E"]
        .replace({"250,000+": "251000", "2,500-": "2499"})
        .replace(["**", "-", "*", "***"], "0")
        .fillna("0")
        .astype(float)
    )
    df["B19113_001M"] = (
        df["B19113_001M"]
        .replace(["**", "-", "*", "***"], "0")
        .fillna("0")
        .astype(float)
    )

    df = df[df["NAME"].str.strip().str.lower().str.startswith("census tract")].copy()

    df["MFIminusMOE"] = df["B19113_001E"] - df["B19113_001M"]
    df["QCT_Status"] = df["MFIminusMOE"].apply(lambda x: "Q" if x < threshold else "NQ")

    return df.reset_index(drop=True)


def get_threshold_for_year(year: str, threshold_dict: Dict[str, int]) -> float:
    return dp.determine_threshold_by_year(year, threshold_dict)


def process_tract_data_multi(years, input_dir, output_dir, threshold_dict):
    for year in years:
        in_file = f"{input_dir}/ACSDT5Y{year}.B19113-Data.csv"
        out_file = f"{output_dir}/Tracts-{year}.csv"

        if not os.path.exists(in_file):
            raise FileNotFoundError(f"Input file does not exist: {in_file}")

        raw = pd.read_csv(in_file)
        threshold = get_threshold_for_year(year, threshold_dict)
        cleaned = transform_tract_df(raw, threshold=threshold)

        cleaned.to_csv(out_file, index=False)

