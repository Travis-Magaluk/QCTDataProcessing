"""
acs_data_processing — Stage 1: raw ACS CSV ingestion and single-year cleaning.

Responsibilities:
  - Read Census Bureau ACS CSV exports for one or more years.
  - Clean and normalize raw field values (special ACS markers, extra rows).
  - Apply the qualification threshold to assign Q / NQ status to each tract.
  - Write one processed CSV per year to the output directory.

Depends on:
  value_column_processing  (determine_threshold_by_year)

Used by:
  census_tract_data_processing.ipynb  (tract workflow)
  city_data_processing.ipynb          (city workflow)

Input file naming conventions:
  Tracts:  ACSDT5Y{year}.B19113-Data.csv
  Cities:  ACSST5Y{year}.S1701-Data.csv

Output file naming conventions:
  Tracts:  Tracts-{year}.csv
  Cities:  {output_prefix}_{year}.csv
"""

import pandas as pd
from typing import Dict
import os
import Helpers.value_column_processing as dp


CITY_COLS = ["GEO_ID", "NAME", "S1701_C01_001E", "S1701_C03_001E", "S1701_C03_001M"]

def transform_city_df(raw: pd.DataFrame, keep_all: bool) -> pd.DataFrame:
    """
    Transform a raw ACS S1701 city-place extract into a cleaned/filtered city DataFrame.

    This function is pure (no IO). It:
      - selects CITY_COLS
      - drops the first row (ACS metadata row)
      - cleans the two numeric poverty columns (estimate + MOE), coercing special markers to 0
      - extracts the place name portion before the first comma
      - keeps only rows whose place name ends with "city" (case-insensitive)
      - removes a trailing " city"/"City"/"CITY" suffix from the name
      - computes Total = estimate + MOE
      - optionally filters to cities meeting minimum Total and maximum population constraints

    Args:
        raw: Raw ACS DataFrame for a given year (must contain CITY_COLS).
        keep_all: If True, keeps all city rows after cleaning.
                  If False, filters to rows where Total >= 15.5 and population < 1,000,000.

    Returns:
        A cleaned DataFrame with columns CITY_COLS plus:
          - Total (float): S1701_C03_001E + S1701_C03_001M
        Index is reset to 0..n-1.
    """
    df = raw.loc[:, CITY_COLS].copy()
    df = df.iloc[1:].copy()

    for col in ["S1701_C03_001E", "S1701_C03_001M"]:
        df[col] = df[col].replace(["**", "-", "*"], "0").fillna("0").astype(float)

    df["NAME"] = df["NAME"].astype(str).str.split(",", n=1).str[0]
    df = df[df["NAME"].str.strip().str.lower().str.endswith("city")].copy()

    # safer “remove city” (handles City/CITY and only at end)
    df["NAME"] = df["NAME"].str.strip().str.replace(r"\s+city$", "", case=False, regex=True)

    df["S1701_C01_001E"] = pd.to_numeric(df["S1701_C01_001E"], errors="coerce").fillna(0).astype('int64')

    df["Total"] = df["S1701_C03_001E"] + df["S1701_C03_001M"]

    if not keep_all:
        df = df[df["Total"] >= 15.5].copy()
        df = df[df["S1701_C01_001E"].astype(int) < 1_000_000].copy()

    return df.reset_index(drop=True)


def process_city_data(years, input_dir, output_dir, output_prefix, keep_all):
    """
    Read raw ACS city S1701 CSVs for multiple years, transform them, and write processed outputs.

    This is an IO wrapper around `transform_city_df`. For each year, it:
      1) builds the expected ACS input filename:
            {input_dir}/ACSST5Y{year}.S1701-Data.csv
      2) reads the CSV into a DataFrame
      3) applies `transform_city_df(raw, keep_all=keep_all)`
      4) writes the transformed DataFrame to:
            {output_dir}/{output_prefix}_{year}.csv

    Args:
        years: Iterable of year strings (e.g. ["2020", "2021", "2022"]).
        input_dir: Directory containing the raw ACS S1701 files.
        output_dir: Directory to write processed CSV outputs.
        output_prefix: Prefix for output filenames (e.g. "City" or "City_Unfiltered").
        keep_all: Passed through to `transform_city_df`. If False, applies the stricter
            Total/population filters; if True, keeps all city rows after cleaning.

    Returns:
        None. Writes one output CSV per year.
    """
    for year in years:
        in_file = f"{input_dir}/ACSST5Y{year}.S1701-Data.csv"
        out_file = f"{output_dir}/{output_prefix}_{year}.csv"

        raw = pd.read_csv(in_file)
        cleaned = transform_city_df(raw, keep_all=keep_all)

        cleaned.to_csv(out_file, index=False)

TRACT_COLS = ["GEO_ID", "NAME", "B19113_001E", "B19113_001M"]

def transform_tract_df(raw: pd.DataFrame, threshold: float) -> pd.DataFrame:
    """
    Transform a raw ACS B19113 tract extract into a cleaned/filtered tract DataFrame
    with derived qualification fields.

    This function is pure (no IO). It:
      - selects TRACT_COLS
      - drops the first row (ACS metadata row)
      - cleans and coerces income estimate and MOE to floats, standardizing special ACS markers:
          * '250,000+' -> 251000
          * '2,500-'   -> 2499
          * '**', '-', '*', '***' -> 0
      - filters to rows whose NAME starts with "Census Tract" (case-insensitive)
      - computes:
          * MFIminusMOE = B19113_001E - B19113_001M
          * QCT_Status = 'Q' if MFIminusMOE < threshold else 'NQ'

    Args:
        raw: Raw ACS DataFrame for a given year (must contain TRACT_COLS).
        threshold: Threshold value used to determine QCT_Status.

    Returns:
        A cleaned DataFrame with columns TRACT_COLS plus:
          - MFIminusMOE (float)
          - QCT_Status (str): 'Q' or 'NQ'
        Index is reset to 0..n-1.
    """
    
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
    """
    Retrieve the qualification threshold for a given year.

    This function acts as a thin adapter between the ACS processing logic
    and the underlying threshold calculation implementation. It delegates
    to `determine_threshold_by_year` while providing a stable interface for
    testing, mocking, and future logic changes.

    Args:
        year: The year for which to retrieve the threshold (e.g. "2021").
        threshold_dict: Dictionary containing per-year Median Family Income
            (MFI) and Margin of Error (MOE) values, keyed as
            "<year>_MFI" and "<year>_MOE".

    Returns:
        The computed threshold value as a float.

    Raises:
        Any exception raised by the underlying threshold computation if
        required keys are missing or invalid.
    """
    return dp.determine_threshold_by_year(year, threshold_dict)


def process_tract_data_multi(years, input_dir, output_dir, threshold_dict):
    """
    Process ACS tract-level income data for multiple years and write cleaned outputs.

    For each year in `years`, this function:
      1) Constructs the expected ACS input filename:
         "{input_dir}/ACSDT5Y{year}.B19113-Data.csv"
      2) Validates the input file exists (raises FileNotFoundError if not).
      3) Reads the raw CSV into a DataFrame.
      4) Computes the year-specific qualification threshold via `get_threshold_for_year`.
      5) Cleans/transforms the raw data using `transform_tract_df` (pure transform).
      6) Writes the processed output to:
         "{output_dir}/Tracts-{year}.csv"

    Args:
        years: Iterable of year strings (e.g., ["2020", "2021", "2022"]).
        input_dir: Directory containing raw ACS tract CSVs.
        output_dir: Directory to write processed tract outputs.
        threshold_dict: Dictionary containing per-year threshold inputs (e.g., "<year>_MFI" and "<year>_MOE")
            used by `get_threshold_for_year`.

    Returns:
        None. Writes one CSV per year to `output_dir`.

    Raises:
        FileNotFoundError: If any year’s input file does not exist.
        Any exception raised by `get_threshold_for_year` or `transform_tract_df` if inputs are invalid.
    """
    for year in years:
        in_file = f"{input_dir}/ACSDT5Y{year}.B19113-Data.csv"
        out_file = f"{output_dir}/Tracts-{year}.csv"

        if not os.path.exists(in_file):
            raise FileNotFoundError(f"Input file does not exist: {in_file}")

        raw = pd.read_csv(in_file)
        threshold = get_threshold_for_year(year, threshold_dict)
        cleaned = transform_tract_df(raw, threshold=threshold)

        cleaned.to_csv(out_file, index=False)

