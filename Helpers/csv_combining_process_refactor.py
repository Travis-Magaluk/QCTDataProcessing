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
    into the final tract status output (Last_Year, Qualification_Code, etc.).

    Expects merged_df to contain:
      - GEO_ID
      - one or more NAME columns (from merges)
      - one QCT_Status column per year (from per-year tract processing)
    """
    name_columns = [col for col in merged_df.columns if "NAME" in col]
    qct_status_columns = [col for col in merged_df.columns if "QCT_Status" in col]

    columns_to_keep = ["GEO_ID"] + [name_columns[0]] + qct_status_columns
    df = merged_df[columns_to_keep].copy()
    df.rename(columns={name_columns[0]: "NAME"}, inplace=True)

    # Rename QCT_Status cols to <year>_QCT_Status (assumes dp.load... returns them in same order)
    for i, col in enumerate(qct_status_columns):
        df.rename(columns={col: f"{year_prefixes[i]}_QCT_Status"}, inplace=True)

    year_columns = [f"{y}_QCT_Status" for y in year_prefixes]

    df["Year_Published"] = dp.add_x_years(max(year_prefixes), number_of_years_add=2)

    df["Last_Year"] = df.apply(dp.get_last_year_tract, axis=1, year_columns=year_columns)
    df["Last_Year"] = df["Last_Year"].apply(dp.add_x_years, args=(0,))

    df["Qualification_Code"] = df["Last_Year"].apply(lambda x: dp.shpo_coding(x, year_prefixes))
    df["Qualifies_Until"] = df["Last_Year"].apply(dp.add_x_years, args=(5,))
    df["Status_Change"] = df.apply(dp.determine_status_change, axis=1, year_columns=year_columns)

    df.drop(columns=year_columns, inplace=True)
    df[["Last_Year", "Qualifies_Until"]] = df[["Last_Year", "Qualifies_Until"]].replace("0", np.nan)

    return df.reset_index(drop=True)


def census_tract_data_processing(year_prefixes: List[str], input_directory: str, output_file: str) -> pd.DataFrame:
    merged_df = dp.load_and_combine_csv_files(
        year_prefixes=year_prefixes,
        input_directory=input_directory,
        is_city=False,
    )

    out_df = transform_combined_tract_status_df(merged_df, year_prefixes=year_prefixes)

    out_df = dp.save_dataframe_remove_existing(dataframe=out_df, output_file=output_file)
    return out_df


def transform_combined_city_status_df(
    merged_df: pd.DataFrame,
    year_prefixes: List[str],
) -> pd.DataFrame:
    """
    Transform an already-combined city DataFrame (merged on GEO_ID across years)
    into the final city status output (City_Last_Year, City_SHPO_Code, etc.).

    Expects merged_df to contain:
      - GEO_ID
      - one or more NAME columns (from merges)
      - one Qual_Year column per year (added during dp.load_and_combine_csv_files when is_city=True)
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

    year_columns = [f"{y}_City_Qual_Year" for y in year_prefixes]

    df["Year_Published"] = dp.add_x_years(max(year_prefixes), number_of_years_add=2)

    df["City_Last_Year"] = df.apply(dp.get_last_year_city, axis=1, year_columns=year_columns)
    df["City_Last_Year"] = df["City_Last_Year"].apply(dp.add_x_years, args=(0,))

    df["City_SHPO_Code"] = df["City_Last_Year"].apply(lambda x: dp.shpo_coding(x, year_prefixes))

    df.fillna("NQ", inplace=True)

    df["City_Status_Change"] = df.apply(dp.determine_status_change, axis=1, year_columns=year_columns)
    df["City"] = 1
    df["City_Qualifies_Until"] = df["City_Last_Year"].apply(dp.add_x_years, args=(5,))

    df = df[
        ["GEO_ID", "NAME", "Year_Published",
         "City_Last_Year", "City_Qualifies_Until",
         "City_SHPO_Code", "City_Status_Change", "City"]
    ].copy()

    return df.reset_index(drop=True)


def merge_csv_files_keep_status_only(year_prefixes: List[str], input_directory: str, output_file: str) -> pd.DataFrame:
    merged_df = dp.load_and_combine_csv_files(
        year_prefixes=year_prefixes,
        input_directory=input_directory,
        is_city=True,
    )

    out_df = transform_combined_city_status_df(merged_df, year_prefixes=year_prefixes)

    out_df = dp.save_dataframe_remove_existing(dataframe=out_df, output_file=output_file)
    return out_df
