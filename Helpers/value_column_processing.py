"""
value_column_processing — Shared utilities used across all pipeline stages.

Responsibilities:
  - Compute the annual QCT qualification threshold (MFI + MOE).
  - Assign SHPO codes (0 / 1 / 2) based on last-qualifying-year logic.
  - Determine year-over-year status change codes (0–3).
  - Load and outer-join per-year CSVs on GEO_ID.
  - Retrieve the most recent qualifying year from a row.
  - Persist DataFrames to disk with overwrite semantics.

Depends on:
  pandas, os  (standard library / third-party only; no Helpers imports)

Used by:
  acs_data_processing.py       (get_threshold_for_year delegates here)
  csv_combining_process.py     (status coding, combining, saving)
  reference_table_creation.py  (threshold values for the statewide row)
"""

import pandas as pd
from typing import List, Dict
import os


# General Processing Functions


def determine_status_change(row: pd.Series, year_columns: List[str]) -> int:
    """
    Determine the status change based on values in the last two year columns.

    Args:
        row (pd.Series): A row of the DataFrame.
        year_columns (List[str]): List of year column names.

    Returns:
        int: Status change code:
            0 - No qualification in both years.
            1 - Lost qualification in the last year.
            2 - Gained qualification in the last year.
            3 - Qualifies in both Years
    """
    
    last_year_col = year_columns[-1]
    second_to_last_year_col = year_columns[-2]

    if row[last_year_col] == 'NQ' and row[second_to_last_year_col] == 'NQ':
        return 0
    elif row[last_year_col] == 'NQ' and row[second_to_last_year_col] != 'NQ':
        return 1
    elif row[second_to_last_year_col] == 'NQ' and row[last_year_col] != 'NQ':
        return 2
    else:
        return 3


def add_x_years(last_year: str, number_of_years_add: int) -> str:
    """
    Add a number of years to the provided year string.

    Args:
        last_year (str): Year as a string (e.g. "2022"), or '0' indicating no qualifying year.
        number_of_years_add (int): Number of years to add (e.g. 5 for Qualifies_Until,
            0 for a no-op pass-through, 2 for Year_Published).

    Returns:
        str: The resulting year as a string, or '0' if last_year was '0'.
    """

    if last_year == '0':
        return '0'
    else:
        return str(int(last_year) + number_of_years_add)
    

def shpo_coding(last_year: str, year_prefixes: List[str]) -> str:
    """
    Provide coding for Census tracts based on eligibility criteria.

    Args:
        last_year (str): Value in the 'Last Year' column.
        year_prefixes (List[str]): List of year prefixes used for CSV files.

    Returns:
        str: Code indicating eligibility status:
            0 - Does not qualify.
            1 - Qualifies but will expire.
            2 - Qualifies.
    """
    if last_year == '0':
        return '0'
    elif last_year != year_prefixes[-1]:
        return '1'
    else: 
        return '2'


def load_and_combine_csv_files(year_prefixes: List[str], input_directory: str, is_city: bool) -> pd.DataFrame:     
    """
    Load and merge CSV files from multiple years into a single DataFrame.

    Args:
        year_prefixes (List[str]): List of year prefixes for the CSV files.
        input_directory (str): Directory containing the input CSV files. 
            note: example of input directory: './Processed Data/City/City-'
                - Must have prefix of filename included. 
        is_city (bool): Whether the data pertains to cities (applies specific processing).

    Returns:
        pd.DataFrame: Combined DataFrame with all years merged on 'GEO_ID'.
    """

    # Generate file paths for the specified years
    csv_files = [f'{input_directory}{year}.csv' for year in year_prefixes]

    # Read all CSV files into a list of DataFrames
    dataframes = [pd.read_csv(file) for file in csv_files]

    # Apply city-specific processing if necessary
    if is_city: 
        dataframes = [add_qual_year(dataframe, year_prefixes[i]) for i, dataframe in enumerate(dataframes)]

    # Perform successive merges on 'GEO_ID'
    merged_df = dataframes[0]
    for i, df in enumerate(dataframes[1:], start=1):
        merged_df = pd.merge(merged_df, df, on="GEO_ID", suffixes=('', f'_dup{i}'), how='outer')

    return merged_df


def save_dataframe_remove_existing(dataframe: pd.DataFrame, output_file: str) -> pd.DataFrame: 
    """
    Save a DataFrame to a CSV file, replacing any existing file.

    Args:
        dataframe (pd.DataFrame): The DataFrame to save.
        output_file (str): Path to the output CSV file.

    Returns:
        pd.DataFrame: The saved DataFrame (unchanged).
    """
    if os.path.exists(output_file): 
        os.remove(output_file)
        print(f'Deleted existing output file: {output_file}')

    dataframe.to_csv(output_file, index=False)
    return dataframe


# City Processing Functions


def add_qual_year(city_datarame: pd.DataFrame, year: str) -> pd.DataFrame:
    """
    Add a Qual_Year column to a city DataFrame, recording which ACS year the row came from.

    Used by load_and_combine_csv_files before merging multi-year city data so that
    get_last_year_city can identify the most recent qualifying year after the merge.

    Args:
        city_datarame (pd.DataFrame): DataFrame with city data for a single year.
        year (str): The ACS data year to record (e.g. "2022").

    Returns:
        pd.DataFrame: The input DataFrame with an added 'Qual_Year' column set to year.
    """
    city_datarame['Qual_Year'] = year
    return city_datarame


def get_last_year_city(row, year_columns):
    """
    Retrieve the most recent qualifying year from a row. 
    
    NOTE: This relies on the *ORDER* of the year columns
    they should be entered in cronological order starting from oldest and 
    ending with the newest

    Args:
        row (pd.Series): A row of the DataFrame.
        year_columns (List[str]): List of year column names, ordered by year.

    Returns:
        str: The most recent year as a string, or '0' if no year qualifies.
    """
    for col in reversed(year_columns):
        if pd.notna(row[col]):
            var = row[col]
            return var
    return '0'

# Census Tract Processing Functions


def determine_threshold_by_year(year: str, threshold_dict: Dict[str, int]) -> int: 

    """Determines the threshold for qualification in the base criteria based on the average
    Median Family Income (MFI) across the state of new york. Each Year's state averages are 
    stored in a dictionary along with the margin or error. 

    Args: 
        year (str): Year to compute threshold for
        threshold_dict (Dict[str, int]): dictionary containing values for both MOE and MFI per year.
        eg: threshold_dictionary = {
                    '2020_MFI': 87270,
                    '2020_MOE': 405,
                    '2021_MFI': 92731,
                    '2021_MOE': 449
                    }

    Returns:
        int: The threshold that will be used to assign qualification status to census tracts. 
    """

    MFI = threshold_dict.get(f'{year}_MFI')
    MOE = threshold_dict.get(f'{year}_MOE')

    threshold = float(MFI + MOE)

    return threshold


def get_last_year_tract(row, year_columns: List[str]) -> str:

    """Retrives the most recent qualifying year from a row. To be used with the .apply() method. 

    Args:
        row (pd.Series): A row of the dataframe
        year_columns (List[str]): List of columns containing qualification status for each year.

    Returns:
        str: Returns the last qualifying year for that particular census tract. Eg. 2021. 
        Returns '0' if the census tract does not qualify for any of the years.
    """

    qualifying_years = [col.split('_')[0] for col in year_columns if row[col] == 'Q']

    max_year = max(qualifying_years) if qualifying_years else '0'

    return max_year