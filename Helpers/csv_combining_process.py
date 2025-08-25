
import pandas as pd
from typing import List
import numpy as np
import Helpers.value_column_processing as dp



def census_tract_data_processing(year_prefixes: List[str], input_directory: str, output_file: str) -> pd.DataFrame:
    """
    Processes and combines Census tract data from multiple CSV files into a single output file.
    Includes renaming, column filtering, and derived calculations for analysis.

    Args:
        year_prefixes (List[str]): List of year prefixes (e.g., ["2020", "2021", "2022"]) for the CSV files.
        input_directory (str): Directory path where the input CSV files are located.
        output_file (str): Path where the merged and processed output CSV file will be saved.

    Returns:
        pd.DataFrame: The processed and combined DataFrame.

    Process:
        1. Loads and combines multiple CSV files based on 'GEO_ID'.
        2. Filters and renames columns, keeping only 'GEO_ID', one 'NAME', and QCT_Status columns.
        3. Performs the following calculations:
           - `Last_Year`: Determines the last valid year for QCT_Status.
           - `Q_Code`: Encodes qualification status.
           - `Qualifies Until`: Predicts the expiration year for qualifications.
           - `Status_Change`: Tracks changes in QCT_Status over the years.
        4. Saves the processed DataFrame to the specified output file.
    """
    # Load and merge the input CSV files
    merged_df = dp.load_and_combine_csv_files(year_prefixes=year_prefixes, input_directory=input_directory, is_city=False)

    # Extract column names for NAME and QCT_Status
    name_columns = [col for col in merged_df.columns if "NAME" in col]
    qct_status_columns = [col for col in merged_df.columns if "QCT_Status" in col]

    # Retain only GEO_ID, one NAME column, and all QCT_Status columns
    columns_to_keep = ["GEO_ID"] + [name_columns[0]] + qct_status_columns
    merged_df = merged_df[columns_to_keep]

    # Rename the first NAME column to 'NAME'
    merged_df.rename(columns={name_columns[0]: "NAME"}, inplace=True)

    # Rename QCT_Status columns with year prefixes
    for i, col in enumerate(qct_status_columns):
        new_name = f"{year_prefixes[i]}_QCT_Status"
        merged_df.rename(columns={col: new_name}, inplace=True)

    # Generate a list of year-prefixed QCT_Status columns for processing
    year_columns = [f'{year}_QCT_Status' for year in year_prefixes]

    # Adding a column to report the year this layer will be published for ease of record keeping
    year_published = dp.add_x_years(max(year_prefixes), number_of_years_add=2)

    merged_df["Year_Published"] = year_published

    # Determine the last year with a qualifying status
    merged_df['Last_Year'] = merged_df.apply(dp.get_last_year_tract, axis=1, year_columns = year_columns)

    merged_df['Last_Year'] = merged_df['Last_Year'].apply(dp.add_x_years, args=(0,))

    # Generate a qualification code based on the last qualifying year
    merged_df['Qualification_Code'] = merged_df['Last_Year'].apply(lambda x: dp.shpo_coding(x, year_prefixes))

    # Calculate the year until which the qualification remains valid
    merged_df['Qualifies_Until'] = merged_df['Last_Year'].apply(dp.add_x_years, args=(5,))

    # Determine if there was a change in status over the years
    merged_df['Status_Change'] = merged_df.apply(dp.determine_status_change, axis=1, year_columns=year_columns)

    # Remove the individual year-specific QCT_Status columns
    merged_df.drop(year_columns, axis=1, inplace=True)

    merged_df[['Last_Year', 'Qualifies_Until']] = merged_df[['Last_Year', 'Qualifies_Until']].replace('0', np.nan)

    # Save the processed DataFrame and ensure no existing file conflicts
    merged_df = dp.save_dataframe_remove_existing(dataframe=merged_df, output_file=output_file)

    return merged_df



def merge_csv_files_keep_status_only(year_prefixes: List[str], input_directory: str, output_file: str) -> pd.DataFrame:
    """
    Merges multiple city-level CSV files, keeps qualifying year status, 
    and performs transformations and calculations for final output.

    Args:
        year_prefixes (List[str]): List of prefixes representing years (e.g., ["2020", "2021", "2022"]).
        input_directory (str): Directory path containing input CSV files to merge.
        output_file (str): Path to save the final processed output CSV file.

    Returns:
        pd.DataFrame: A DataFrame containing merged and transformed city-level data.

    Process:
        1. Reads and combines input CSV files based on `GEO_ID`.
        2. Retains one consistent `NAME` column across all files.
        3. Extracts and renames columns for qualifying years (`Qual_Year`).
        4. Calculates:
            - `Last_Year`: The most recent year a city qualified.
            - `SHPO_Code`: A status code derived from the last qualifying year.
            - `Qualifies_Until`: Year of eligibility expiration (last year + 3 years).
            - `Status_Change`: Whether the city's status changed between years.
        5. Flags the data as city-specific and outputs the final cleaned DataFrame.

    Output:
        The cleaned and transformed data is saved to a specified CSV file and returned as a DataFrame.

    Example:
        merge_csv_files_keep_status_only(
            year_prefixes=["2020", "2021", "2022"],
            input_directory="./Processed Data/City/City_",
            output_file="./city_processing_test.csv"
        )
    """
    # Load and combine CSV files for the specified years
    merged_df = dp.load_and_combine_csv_files(year_prefixes=year_prefixes, input_directory=input_directory, is_city=True)

    # Handle the NAME column: backfill and keep only one consistent column
    name_columns = [col for col in merged_df.columns if "NAME" in col]
    merged_df['NAME'] = merged_df[name_columns].bfill(axis=1).iloc[:,0]
    merged_df = merged_df.drop(columns=name_columns[1:])

    # Extract columns related to qualifying years
    city_qual_year = [col for col in merged_df.columns if "Qual_Year" in col]

    # Select relevant columns: GEO_ID, NAME, and qualifying year columns
    columns_to_keep = ["GEO_ID", "NAME"] + city_qual_year
    merged_df = merged_df[columns_to_keep]

    # Rename NAME column to ensure consistency
    merged_df.rename(columns={name_columns[0]: "NAME"}, inplace=True)

    # Rename QCT_Status columns with year prefixes
    for i, col in enumerate(city_qual_year):
        new_name = f"{year_prefixes[i]}_City_Qual_Year"
        merged_df.rename(columns={col: new_name}, inplace=True)

    # List of qualifying year columns with new names
    year_columns = [f'{year}_City_Qual_Year' for year in year_prefixes]

    
    # Adding a column to report the year this layer will be published for ease of record keeping
    year_published = dp.add_x_years(max(year_prefixes), number_of_years_add=2)

    merged_df["Year_Published"] = year_published

    # Calculate the last qualifying year
    merged_df['City_Last_Year'] = merged_df.apply(dp.get_last_year_city, axis=1, year_columns = year_columns)

    merged_df['City_Last_Year'] = merged_df['City_Last_Year'].apply(dp.add_x_years, args=(0,))

    # Derive SHPO_Code based on the last qualifying year
    merged_df['City_SHPO_Code'] = merged_df['City_Last_Year'].apply(lambda x: dp.shpo_coding(x, year_prefixes))

    # Replace any remaining NaN values with 'NQ' (Not Qualified)
    merged_df.fillna('NQ', inplace=True)

    # Determine if there was a status change between qualifying years
    merged_df['City_Status_Change'] = merged_df.apply(dp.determine_status_change, axis=1, year_columns = year_columns)

    # Add a column to flag the data as city-specific
    merged_df['City'] = 1

    # Calculate the qualification expiration year (Last_Year + 3 years)
    merged_df['City_Qualifies_Until'] = merged_df["City_Last_Year"].apply(dp.add_x_years, args=(5,))

    # Finalize the output DataFrame with specific columns
    merged_df = merged_df[['GEO_ID', 'NAME', 'Year_Published','City_Last_Year', 'City_Qualifies_Until', 'City_SHPO_Code', 'City_Status_Change', 'City']]

    # Save the processed DataFrame to the specified output file
    merged_df = dp.save_dataframe_remove_existing(dataframe=merged_df, output_file=output_file)

    return merged_df



def merge_city_data_reference_table(year_prefixes: List[str], input_directory: str, output_file: str) -> pd.DataFrame:
    """
    Merges multiple city-level CSV files, keeps qualifying year status, 
    and performs transformations and calculations for final output.

    Args:
        year_prefixes (List[str]): List of prefixes representing years (e.g., ["2020", "2021", "2022"]).
        input_directory (str): Directory path containing input CSV files to merge.
        output_file (str): Path to save the final processed output CSV file.

    Returns:
        pd.DataFrame: A DataFrame containing merged and transformed city-level data.

    Process:
        1. Reads and combines input CSV files based on `GEO_ID`.
        2. Retains one consistent `NAME` column across all files.
        3. Extracts and renames columns for qualifying years (`Qual_Year`).
        4. Calculates:
            - `Last_Year`: The most recent year a city qualified.
            - `SHPO_Code`: A status code derived from the last qualifying year.
            - `Qualifies_Until`: Year of eligibility expiration (last year + 3 years).
            - `Status_Change`: Whether the city's status changed between years.
        5. Flags the data as city-specific and outputs the final cleaned DataFrame.

    Output:
        The cleaned and transformed data is saved to a specified CSV file and returned as a DataFrame.

    Example:
        merge_csv_files_keep_status_only(
            year_prefixes=["2020", "2021", "2022"],
            input_directory="./Processed Data/City/City_",
            output_file="./city_processing_test.csv"
        )
    """
    # Load and combine CSV files for the specified years
    merged_df = dp.load_and_combine_csv_files(year_prefixes=year_prefixes, input_directory=input_directory, is_city=True)

    # Handle the NAME column: backfill and keep only one consistent column
    name_columns = [col for col in merged_df.columns if "NAME" in col]
    merged_df['NAME'] = merged_df[name_columns].bfill(axis=1).iloc[:,0]
    merged_df = merged_df.drop(columns=name_columns[1:])

    # Extract columns related to qualifying years
    city_qual_year = [col for col in merged_df.columns if "Qual_Year" in col]

    # Select relevant columns: GEO_ID, NAME, and qualifying year columns
    columns_to_keep = ["GEO_ID", "NAME"] + city_qual_year
    merged_df = merged_df[columns_to_keep]

    # Rename NAME column to ensure consistency
    merged_df.rename(columns={name_columns[0]: "NAME"}, inplace=True)

    # Rename QCT_Status columns with year prefixes
    for i, col in enumerate(city_qual_year):
        new_name = f"{year_prefixes[i]}_City_Qual_Year"
        merged_df.rename(columns={col: new_name}, inplace=True)

    # List of qualifying year columns with new names
    year_columns = [f'{year}_City_Qual_Year' for year in year_prefixes]

    
    # Adding a column to report the year this layer will be published for ease of record keeping
    year_published = dp.add_x_years(max(year_prefixes), number_of_years_add=2)

    merged_df["Year_Published"] = year_published

    # Calculate the last qualifying year
    merged_df['City_Last_Year'] = merged_df.apply(dp.get_last_year_city, axis=1, year_columns = year_columns)

    merged_df['City_Last_Year'] = merged_df['City_Last_Year'].apply(dp.add_x_years, args=(0,))

    # Derive SHPO_Code based on the last qualifying year
    merged_df['City_SHPO_Code'] = merged_df['City_Last_Year'].apply(lambda x: dp.shpo_coding(x, year_prefixes))

    # Replace any remaining NaN values with 'NQ' (Not Qualified)
    merged_df.fillna('NQ', inplace=True)

    # Determine if there was a status change between qualifying years
    merged_df['City_Status_Change'] = merged_df.apply(dp.determine_status_change, axis=1, year_columns = year_columns)

    # Add a column to flag the data as city-specific
    merged_df['City'] = 1

    # Calculate the qualification expiration year (Last_Year + 3 years)
    merged_df['City_Qualifies_Until'] = merged_df["City_Last_Year"].apply(dp.add_x_years, args=(5,))

    # Finalize the output DataFrame with specific columns
    merged_df = merged_df[['GEO_ID', 'NAME', 'Year_Published','City_Last_Year', 'City_Qualifies_Until', 'City_SHPO_Code', 'City_Status_Change', 'City']]

    # Save the processed DataFrame to the specified output file
    merged_df = dp.save_dataframe_remove_existing(dataframe=merged_df, output_file=output_file)

    return merged_df