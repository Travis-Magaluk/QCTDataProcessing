import pandas as pd
from typing import List, Dict
import os
import Helpers.value_column_processing as dp


def process_city_data(years: list[str], input_dir: str, output_dir: str, output_prefix: str, keep_all: bool):
    """
    Processes city-level data from ACS CSV files, cleans and filters it, 
    and saves the processed data to separate CSV files for each year.

    Args:
        years (list[str]): List of years to process (e.g., ["2020", "2021", "2022"]).
        input_dir (str): Directory path containing raw input CSV files.
        output_dir (str): Directory path to save processed CSV files.
        output_prefix (str): Prefix for the output filename - the prefix will be followed by the year. 
        keep_all (bool)

    Process:
        1. Reads ACS CSV files for specified years.
        2. Filters relevant columns: GEO_ID, NAME, and specific S1701 variables.
        3. Cleans and transforms data:
            - Standardizes missing values and converts numeric columns.
            - Extracts and simplifies city names from the NAME column.
        4. Filters data to include only rows for cities with:
            - A combined population estimate (`Total`) of 15 or more.
            - A total population (`S1701_C01_001E`) less than 1,000,000.
        5. Saves cleaned data to output CSV files, one per year.

    Output:
        The cleaned and filtered data for each year is saved as a CSV file in the specified output directory.

    Example:
        process_city_data(
            years=["2020", "2021", "2022"],
            input_dir="./Raw Data/ACS Cities",
            output_dir="./Processed Data/Cities"
        )
    """
    for year in years:
        # input and output file paths
        in_file = f'{input_dir}/ACSST5Y{year}.S1701-Data.csv'
        out_file = f'{output_dir}/{output_prefix}_{year}.csv'

        # Read the CSV file
        df = pd.read_csv(in_file)

        # Select relevant columns
        cols_to_keep = cols_to_keep = ['GEO_ID', 'NAME',"S1701_C01_001E", 'S1701_C03_001E', 'S1701_C03_001M']
        df = df[cols_to_keep]

        # Skip the first row (metadata/header row)
        df = df.iloc[1:]

        # Clean numeric column by replacing invalid values and converting to float
        df['S1701_C03_001E'] = df['S1701_C03_001E'].replace(["**", "-", "*"], '0').fillna(0).astype(float)
        df['S1701_C03_001M'] = df['S1701_C03_001M'].replace(["**", "-", "*"], '0').fillna(0).astype(float)

        # Extract the city name by splitting at the first comma
        df["NAME"] = df['NAME'].str.split(',', n=1).str[0]

        # Filter rows for entries ending with 'city' (case insensitive)
        df = df[df["NAME"].str.strip().str.lower().str.endswith('city')]

        # Remove the word 'city' from the NAME column
        df["NAME"]= df['NAME'].str.replace(' city', '')

        # Calculate the total estimate plus margin of error
        df['Total'] = df['S1701_C03_001E'] + df['S1701_C03_001M']

        if keep_all is False:
            # Filter rows with a Total >= 15 and population < 1,000,000
            df = df[df['Total'] >= 15.5]
            df = df[df['S1701_C01_001E'].astype(int) < 1000000]

        # Save the processed DataFrame to a CSV file
        df.to_csv(out_file, index=False)
        print(f'Processed data for year {year}, saved to {out_file}')





def process_tract_data_multi(years: List[str], input_dir: str, output_dir: str, threshold_dict: Dict[str, int]):
    """
    Processes multiple CSV files based on years, applying the same data cleaning and processing logic.

    Args:
        years (list): List of years to process, e.g., ['2020', '2021', '2022'].
        input_dir (str): Directory path containing raw input CSV files.
        output_dir (str): Directory path to save processed CSV files.
        threshold (int): Threshold value for calculating QCT_Status.

    Process:
        1. Reads raw data files for each year.
        2. Cleans and formats relevant columns, replacing invalid values.
        3. Filters rows corresponding to Census tracts.
        4. Calculates new columns, including `MFIminusMOE` and `QCT_Status`.
        5. Saves processed data to specified output directory.
    """
    for year in years:
        # Construct file paths based on year
        in_file = f"{input_dir}/ACSDT5Y{year}.B19113-Data.csv"
        out_file = f"{output_dir}/Tracts-{year}.csv"

        # check if the input file exists
        if not os.path.exists(in_file):
            print(f'Input file for your {year} does not exist: {in_file}')

        # Delete the output file if it exists
        if os.path.exists(out_file): 
            os.remove(out_file)
            print(f'Deleted existing output file: {out_file}')

        # Read the input CSV file
        df = pd.read_csv(in_file)

        # Skip the first row
        df = df.iloc[1:]

        # Keep only relevant columns
        cols_to_keep = ['GEO_ID', "NAME", 'B19113_001E', 'B19113_001M']
        df = df[cols_to_keep]

        # Clean and standardize the 'B19113_001E' (Median Family Income Estimate) column
        df['B19113_001E'] = df['B19113_001E'].replace('250,000+', '251000')
        df['B19113_001E'] = df['B19113_001E'].replace('2,500-', '2499')
        df['B19113_001E'] = df['B19113_001E'].replace(["**", "-", "*", "***"], '0').fillna(0).astype(float)
        
        # Clean and convert 'B19113_001M' (Margin of Error)
        df['B19113_001M'] = df['B19113_001M'].replace(["**", "-", "*", "***"], '0').fillna(0).astype(float)

        # Filter rows where the 'NAME' column indicates a Census tract
        df = df[df['NAME'].str.strip().str.lower().str.startswith('census tract')]

        # Get Threshold for the particular year
        threshold = dp.determine_threshold_by_year(year, threshold_dict)

        # Calculate MFIminusMOE and QCT_Status
        df['MFIminusMOE'] = df['B19113_001E'] - df['B19113_001M']
        df['QCT_Status'] = df['MFIminusMOE'].apply(lambda x: 'Q' if x < threshold else 'NQ')

        # Save the processed file to the output CSV file
        df.to_csv(out_file, index=False)
        print(f"Processed data for year {year} saved to {out_file}")



def process_city_data_keep_all(years: list[str], input_dir: str, output_dir: str):
    """
    Processes city-level data from ACS CSV files, cleans and filters it, 
    and saves the processed data to separate CSV files for each year.

    Args:
        years (list[str]): List of years to process (e.g., ["2020", "2021", "2022"]).
        input_dir (str): Directory path containing raw input CSV files.
        output_dir (str): Directory path to save processed CSV files.

    Process:
        1. Reads ACS CSV files for specified years.
        2. Filters relevant columns: GEO_ID, NAME, and specific S1701 variables.
        3. Cleans and transforms data:
            - Standardizes missing values and converts numeric columns.
            - Extracts and simplifies city names from the NAME column.
        4. Does not filter any cities out, but keeps all cities so data can be verified if questioned. 
        5. Saves cleaned data to output CSV files, one per year.

    Output:
        The cleaned data for each year is saved as a CSV file in the specified output directory.

    Example:
        process_city_data(
            years=["2020", "2021", "2022"],
            input_dir="./Raw Data/ACS Cities",
            output_dir="./Processed Data/Cities"
        )
    """
    for year in years:
        # input and output file paths
        in_file = f'{input_dir}/ACSST5Y{year}.S1701-Data.csv'
        out_file = f'{output_dir}/City_Unfiltered_{year}.csv'

        # Read the CSV file
        df = pd.read_csv(in_file)

        # Select relevant columns
        cols_to_keep = cols_to_keep = ['GEO_ID', 'NAME',"S1701_C01_001E", 'S1701_C03_001E', 'S1701_C03_001M']
        df = df[cols_to_keep]

        # Skip the first row (metadata/header row)
        df = df.iloc[1:]

        # Clean numeric column by replacing invalid values and converting to float
        df['S1701_C03_001E'] = df['S1701_C03_001E'].replace(["**", "-", "*"], '0').fillna(0).astype(float)
        df['S1701_C03_001M'] = df['S1701_C03_001M'].replace(["**", "-", "*"], '0').fillna(0).astype(float)

        # Extract the city name by splitting at the first comma
        df["NAME"] = df['NAME'].str.split(',', n=1).str[0]

        # Filter rows for entries ending with 'city' (case insensitive)
        df = df[df["NAME"].str.strip().str.lower().str.endswith('city')]

        # Remove the word 'city' from the NAME column
        df["NAME"]= df['NAME'].str.replace(' city', '')

        # Calculate the total estimate plus margin of error
        df['Total'] = df['S1701_C03_001E'] + df['S1701_C03_001M']

        # # Filter rows with a Total >= 15 and population < 1,000,000
        # df = df[df['Total'] >= 15.5]
        # df = df[df['S1701_C01_001E'].astype(int) < 1000000]

        # Save the processed DataFrame to a CSV file
        df.to_csv(out_file)
        print(f'Processed data for year {year}, saved to {out_file}')