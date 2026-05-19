"""
csv_combining_process — Stage 2: multi-year combination and qualification coding.

Responsibilities:
  - Outer-join per-year processed CSVs (tracts or cities) on GEO_ID.
  - Forward-fill missing yearly statuses introduced by the outer join.
  - Derive consolidated output columns:
      Tracts: Last_Year, Qualification_Code (0/1/2), Status_Change (0–3),
              Qualifies_Until, Year_Published
      Cities: City_Last_Year, City_SHPO_Code, City_Status_Change,
              City_Qualifies_Until, City, Year_Published
  - Write the final combined DataFrame to disk (overwriting any existing file).

Depends on:
  value_column_processing  (coding logic, CSV loading, file saving)

Used by:
  census_tract_data_processing.ipynb  (via census_tract_data_processing wrapper)
  city_data_processing.ipynb          (via merge_csv_files_keep_status_only wrapper)
"""

import pandas as pd
from typing import List
import numpy as np
import Helpers.value_column_processing as dp


def transform_combined_tract_status_df(
    merged_df: pd.DataFrame,
    year_prefixes: List[str],
) -> pd.DataFrame:
    """
    Transform an already-combined tract DataFrame (merged on GEO_ID across years)
    into the final tract status output.

    Expects merged_df to contain:
      - GEO_ID
      - one or more NAME columns (produced by the outer merge)
      - one QCT_Status column per year (from per-year tract processing)

    Output columns added:
      - Year_Published: most recent data year + 2 (accounts for ACS release lag)
      - Last_Year: most recent data year in which the tract qualified ('Q'); NaN if never
      - Qualification_Code:
            '0' = does not qualify (never qualified or qualification fully expired)
            '1' = qualifies but status will expire (last qualifying year is not the most recent)
            '2' = currently qualifies (last qualifying year == most recent year in year_prefixes)
      - Qualifies_Until: Last_Year + 5 (federal grace period); NaN if not qualifying
      - Status_Change:
            0 = did not qualify in either of the two most recent years
            1 = lost qualification (was Q, now NQ)
            2 = gained qualification (was NQ, now Q)
            3 = qualified in both of the two most recent years

    Notes:
      Missing QCT_Status values (introduced by the outer merge for tracts that only
      appear in some years) are forward-filled oldest -> newest before coding.
      Individual yearly QCT_Status columns are dropped from the final output.

    Args:
        merged_df: Wide DataFrame produced by load_and_combine_csv_files with is_city=False.
        year_prefixes: Ordered list of years (oldest -> newest), e.g. ["2022", "2023", "2024"].

    Returns:
        DataFrame with GEO_ID, NAME, Year_Published, Last_Year, Qualification_Code,
        Qualifies_Until, and Status_Change. Index is reset to 0..n-1.
    """
    # Extract column names for NAME and QCT_Status
    name_columns = [col for col in merged_df.columns if "NAME" in col]
    qct_status_columns = [col for col in merged_df.columns if "QCT_Status" in col]

    # Retain only GEO_ID, one NAME column, and all QCT_Status columns
    columns_to_keep = ["GEO_ID"] + [name_columns[0]] + qct_status_columns
    df = merged_df[columns_to_keep].copy()

    # Rename the first NAME column to 'NAME'
    df.rename(columns={name_columns[0]: "NAME"}, inplace=True)

    # Rename QCT_Status cols to <year>_QCT_Status (assumes dp.load... returns them in same order)
    for i, col in enumerate(qct_status_columns):
        df.rename(columns={col: f"{year_prefixes[i]}_QCT_Status"}, inplace=True)

    # Generate a list of year-prefixed QCT_Status columns for processing
    year_columns = [f"{y}_QCT_Status" for y in year_prefixes]

    # NEW: Carry-forward missing yearly statuses (NaN from merges) from oldest -> newest.
    # - Only fills forward (no backfill)
    # - Only applies to the yearly status columns
    df[year_columns] = df[year_columns].ffill(axis=1)

    # Adding a column to report the year this layer will be published for ease of record keeping
    df["Year_Published"] = dp.add_x_years(max(year_prefixes), number_of_years_add=2)

    # Determine the last year with a qualifying status
    df["Last_Year"] = df.apply(dp.get_last_year_tract, axis=1, year_columns=year_columns)
    df["Last_Year"] = df["Last_Year"].apply(dp.add_x_years, args=(0,))

    # Generate a qualification code based on the last qualifying year
    df["Qualification_Code"] = df["Last_Year"].apply(lambda x: dp.shpo_coding(x, year_prefixes))

    # Calculate the year until which the qualification remains valid
    df["Qualifies_Until"] = df["Last_Year"].apply(dp.add_x_years, args=(5,))

    # Determine if there was a change in status over the years
    df["Status_Change"] = df.apply(dp.determine_status_change, axis=1, year_columns=year_columns)

    # Remove the individual year-specific QCT_Status columns
    df.drop(columns=year_columns, inplace=True)
    df[["Last_Year", "Qualifies_Until"]] = df[["Last_Year", "Qualifies_Until"]].replace("0", np.nan).infer_objects(copy=False)

    return df.reset_index(drop=True)


def transform_combined_city_status_df(
    merged_df: pd.DataFrame,
    year_prefixes: List[str],
) -> pd.DataFrame:
    """
    Transform an already-combined city DataFrame (merged on GEO_ID across years)
    into the final city status output.

    Expects merged_df to contain:
      - GEO_ID
      - one or more NAME columns (produced by the outer merge)
      - one Qual_Year column per year (added by add_qual_year during load_and_combine_csv_files
        when is_city=True; contains the ACS year string if the city appeared in that year's data,
        NaN otherwise)

    Output columns added:
      - Year_Published: most recent data year + 2 (ACS release lag)
      - City_Last_Year: most recent ACS year in which the city appeared in qualifying data
      - City_SHPO_Code:
            '0' = does not qualify
            '1' = qualifies but will expire (last qualifying year is not the most recent)
            '2' = currently qualifies
      - City_Status_Change: same 0–3 encoding as tract Status_Change, applied to Qual_Year columns
      - City: flag column set to 1 for all rows (used downstream to mark city records)
      - City_Qualifies_Until: City_Last_Year + 5; '0' if city does not qualify

    Notes:
      Any remaining NaN values after merging are replaced with 'NQ' before status coding.
      Intermediate Qual_Year columns are dropped; final output contains only the summary columns.

    Args:
        merged_df: Wide DataFrame produced by load_and_combine_csv_files with is_city=True.
        year_prefixes: Ordered list of years (oldest -> newest), e.g. ["2022", "2023", "2024"].

    Returns:
        DataFrame with GEO_ID, NAME, Year_Published, City_Last_Year, City_Qualifies_Until,
        City_SHPO_Code, City_Status_Change, and City. Index is reset to 0..n-1.
    """
    name_columns = [col for col in merged_df.columns if "NAME" in col]
    df = merged_df.copy()

    # Consolidate NAME columns
    df["NAME"] = df[name_columns].bfill(axis=1).iloc[:, 0]
    df = df.drop(columns=name_columns[1:])

    city_qual_year_cols = [col for col in df.columns if "Qual_Year" in col]
    df = df[["GEO_ID", "NAME"] + city_qual_year_cols].copy()

    # Rename Qual_Year columns to <year>_City_Qual_Year
    for i, col in enumerate(city_qual_year_cols):
        df.rename(columns={col: f"{year_prefixes[i]}_City_Qual_Year"}, inplace=True)

    # List of qualifying year columns with new names
    year_columns = [f"{y}_City_Qual_Year" for y in year_prefixes]

    # Adding a column to report the year this layer will be published for ease of record keeping
    df["Year_Published"] = dp.add_x_years(max(year_prefixes), number_of_years_add=2)

    # Calculate the last qualifying year
    df["City_Last_Year"] = df.apply(dp.get_last_year_city, axis=1, year_columns=year_columns)
    df["City_Last_Year"] = df["City_Last_Year"].apply(dp.add_x_years, args=(0,))

    # Derive SHPO_Code based on the last qualifying year
    df["City_SHPO_Code"] = df["City_Last_Year"].apply(lambda x: dp.shpo_coding(x, year_prefixes))

    # Replace any remaining NaN values with 'NQ' (Not Qualified)
    df.fillna("NQ", inplace=True)

    # Determine if there was a status change between qualifying years
    df["City_Status_Change"] = df.apply(dp.determine_status_change, axis=1, year_columns=year_columns)

    # Add a column to flag the data as city-specific
    df["City"] = 1

    # Calculate the qualification expiration year (Last_Year + 3 years)
    df["City_Qualifies_Until"] = df["City_Last_Year"].apply(dp.add_x_years, args=(5,))

    # Finalize the output DataFrame with specific columns
    df = df[
        ["GEO_ID", "NAME", "Year_Published",
         "City_Last_Year", "City_Qualifies_Until",
         "City_SHPO_Code", "City_Status_Change", "City"]
    ].copy()

    return df.reset_index(drop=True)


def combine_yearly_status_files(
    year_prefixes: List[str],
    input_directory: str,
    output_file: str,
    is_city: bool,
) -> pd.DataFrame:
    """
    Combine already-processed yearly CSV files into a single, final status output.

    This is an orchestration/wrapper function that:
      1) Loads multiple per-year CSV files (city or tract) and merges them on GEO_ID.
      2) Applies the appropriate "combined status" transform (city vs tract).
      3) Saves the final DataFrame to `output_file` (overwriting any existing file).

    Assumptions / Expectations:
      - `dp.load_and_combine_csv_files(...)` will read files using the pattern:
            f"{input_directory}{year}.csv"
        so `input_directory` should include any desired filename prefix and separator.
        Examples:
          - Tracts: input_directory="./Processed Data/Tracts-"  -> Tracts-2020.csv, Tracts-2021.csv, ...
          - City:   input_directory="./Processed Data/City/City_" -> City_2020.csv, City_2021.csv, ...
      - If `is_city=True`, the loader will add a `Qual_Year` column to each year’s DataFrame
        prior to merging (via dp.add_qual_year), which is used by the city transform.

    Args:
        year_prefixes (List[str]): List of years to load and combine (e.g., ["2020", "2021", "2022"]).
            These should be ordered from oldest -> newest.
        input_directory (str): Directory + filename prefix used to locate the per-year CSVs.
            (See assumptions above.)
        output_file (str): Full path to write the combined output CSV.
        is_city (bool): Controls which data type is being combined and which transform is applied.
            - False: census tract status workflow (uses QCT_Status columns)
            - True:  city status workflow (uses Qual_Year columns)

    Returns:
        pd.DataFrame: The final transformed DataFrame that was saved to `output_file`.

    Raises:
        Any exception raised by:
          - dp.load_and_combine_csv_files (e.g., missing files, parse errors)
          - transform_combined_city_status_df / transform_combined_tract_status_df
          - dp.save_dataframe_remove_existing (e.g., permissions, invalid path)
    """
    # Load and merge the per-year CSVs on GEO_ID.
    # NOTE: dp.load_and_combine_csv_files expects `input_directory` to include the filename prefix.
    merged_df = dp.load_and_combine_csv_files(
        year_prefixes=year_prefixes,
        input_directory=input_directory,
        is_city=is_city,
    )

    # Apply the correct transform to convert the merged wide DataFrame into the final status output.
    # Keeping these transforms separate preserves clarity because city vs tract schemas differ.
    if is_city:
        out_df = transform_combined_city_status_df(merged_df, year_prefixes=year_prefixes)
    else:
        out_df = transform_combined_tract_status_df(merged_df, year_prefixes=year_prefixes)

    # Save to disk, overwriting any existing output file (helper handles deletion + write).
    dp.save_dataframe_remove_existing(dataframe=out_df, output_file=output_file)

    # Return the final DataFrame for callers that want to inspect or further process it.
    return out_df


def census_tract_data_processing(
    year_prefixes: List[str],
    input_directory: str,
    output_file: str,
) -> pd.DataFrame:
    """
    Backwards-compatible wrapper for the tract combining workflow.

    This function preserves the original public API name used elsewhere in the project,
    while delegating the actual work to `combine_yearly_status_files(...)`.

    Use this when combining tract-level per-year processed files (containing QCT_Status).

    Args:
        year_prefixes (List[str]): List of years to load and combine (oldest -> newest).
        input_directory (str): Directory + filename prefix for input files, e.g. "./Processed Data/Tracts-".
        output_file (str): Full path to write the final combined tract status CSV.

    Returns:
        pd.DataFrame: The final combined tract status DataFrame.
    """
    return combine_yearly_status_files(
        year_prefixes=year_prefixes,
        input_directory=input_directory,
        output_file=output_file,
        is_city=False,
    )


def merge_csv_files_keep_status_only(
    year_prefixes: List[str],
    input_directory: str,
    output_file: str,
) -> pd.DataFrame:
    """
    Backwards-compatible wrapper for the city combining workflow.

    This function preserves the original public API name used elsewhere in the project,
    while delegating the actual work to `combine_yearly_status_files(...)`.

    Use this when combining city-level per-year processed files. When `is_city=True`,
    the underlying loader adds a `Qual_Year` column per year that the city transform uses.

    Args:
        year_prefixes (List[str]): List of years to load and combine (oldest -> newest).
        input_directory (str): Directory + filename prefix for input files, e.g. "./Processed Data/City/City_".
        output_file (str): Full path to write the final combined city status CSV.

    Returns:
        pd.DataFrame: The final combined city status DataFrame.
    """
    return combine_yearly_status_files(
        year_prefixes=year_prefixes,
        input_directory=input_directory,
        output_file=output_file,
        is_city=True,
    )
