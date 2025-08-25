from typing import List
import pandas as pd



def rename_city_columns_prepare_for_merge(dataframe, year):
    """
    Renames columns in a city-level dataset to include the specified year.

    Args:
        dataframe (pd.DataFrame): The input DataFrame containing city-level data.
        year (str): The year to append to column names.

    Returns:
        pd.DataFrame: The DataFrame with renamed columns.
    """
    rename_dictionary = {
        'S1701_C01_001E': f'Population {year}',
        'S1701_C03_001E': f'Percent Poverty {year}',
        'S1701_C03_001M': f'Poverty MOE {year}',
        'Total': f'Total Percent Poverty {year}'
    }

    dataframe = dataframe.rename(columns=rename_dictionary)

    return dataframe

def rename_tract_columns_prepare_for_merge(dataframe, year):
    """
    Renames columns in a tract-level dataset to include the specified year.

    Args:
        dataframe (pd.DataFrame): The input DataFrame containing tract-level data.
        year (str): The year to append to column names.

    Returns:
        pd.DataFrame: The DataFrame with renamed columns.
    """
    rename_dictionary = {
        'B19113_001E': f'Median Family Income {year}',
        'B19113_001M': f'Median Family Income MOE {year}',
        'MFIminusMOE': f'MFI Minus MOE {year}',
        'QCT_Status': f'QCT Status {year}'
    }

    dataframe = dataframe.rename(columns=rename_dictionary)

    return dataframe

def format_currency(amount):
    """
    Formats a numeric amount as currency with a dollar sign and comma separators.

    Args:
        amount (float): The numerical value to format.

    Returns:
        str: The formatted currency string.
    """
    return '${:,.0f}'.format(amount)

def create_city_reference_table(year_prefixes: List[str], input_directory: str, output_directory: str, output_filename: str):
    """
    Processes city-level ACS data files, renames columns, merges datasets, and saves the result.

    Args:
        year_prefixes (List[str]): List of years corresponding to CSV file names.
        input_directory (str): Directory containing input CSV files.
        output_directory (str): Directory where the output file will be saved.
        output_filename (str): Name of the output Excel file.

    Returns:
        pd.DataFrame: The merged city reference table.
    """
    # Generate file paths for the specified years
    csv_files = [f'{input_directory}{year}.csv' for year in year_prefixes]

    # Read CSV files into a dictionary of DataFrames
    dataframes = {year_prefixes[i]: pd.read_csv(csv_files[i]) for i in range(len(year_prefixes))}

    # Rename columns for each year's DataFrame
    for key in dataframes.keys():
        dataframes[key] = rename_city_columns_prepare_for_merge(dataframes[key], key)

    # Merge datasets, starting with the first year
    merged_df = dataframes[year_prefixes[0]]

    # Add a qualification column based on poverty percentage threshold
    merged_df[f'Qualify {year_prefixes[0]}'] = merged_df[f'Total Percent Poverty {year_prefixes[0]}'].apply(lambda x: 'Q' if x >= 15.5 else 'NQ')

    for year in year_prefixes[1:]:
        merged_df = pd.merge(merged_df, dataframes[year], on="GEO_ID", suffixes=('', f'_dup{year}'), how='outer')
        merged_df[f'Qualify {year}'] = merged_df[f'Total Percent Poverty {year}'].apply(lambda x: 'Q' if x >= 15.5 else 'NQ')

    # Consolidate NAME columns and remove duplicates
    name_columns = [col for col in merged_df.columns if "NAME" in col]
    merged_df['NAME'] = merged_df[name_columns].bfill(axis=1).iloc[:, 0]
    merged_df = merged_df.drop(columns=name_columns[1:])

    # Round floating point columns to 1 decimal place
    float_columns = merged_df.select_dtypes(include=['float64']).columns
    merged_df[float_columns] = merged_df[float_columns].apply(lambda col: col.map(lambda x: f"{x:.1f}" if pd.notnull(x) else ""))

    # Format population columns with comma separators
    population_columns = [col for col in merged_df.columns if 'Population' in col]
    for col in population_columns:
        merged_df[col] = merged_df[col].apply(lambda x: "{:,}".format(int(x)) if pd.notnull(x) else x)

    # Rename 'NAME' to 'City' and remove 'GEO_ID'
    merged_df.rename(columns={'NAME': 'City'}, inplace=True)
    merged_df = merged_df.drop(columns=['GEO_ID'])

    # Save to Excel
    merged_df.to_excel(f'{output_directory}{output_filename}', index=False, engine='openpyxl')

    return merged_df

def create_tracts_reference_table(year_prefixes: List[str], input_directory: str, output_directory: str, output_filename: str, threshold_dictionary: dict):
    """
    Processes tract-level ACS data files, renames columns, merges datasets, and adds state-level thresholds.

    Args:
        year_prefixes (List[str]): List of years corresponding to CSV file names.
        input_directory (str): Directory containing input CSV files.
        output_directory (str): Directory where the output file will be saved.
        output_filename (str): Name of the output Excel file.
        threshold_dictionary (dict): Dictionary containing state-level MFI and MOE thresholds.

    Returns:
        pd.DataFrame: The merged tract reference table.
    """
    # Generate file paths
    csv_files = [f'{input_directory}{year}.csv' for year in year_prefixes]

    # Read CSV files into a dictionary of DataFrames
    dataframes = {year_prefixes[i]: pd.read_csv(csv_files[i]) for i in range(len(year_prefixes))}

    # Rename columns for each year's DataFrame
    for key in dataframes.keys():
        dataframes[key] = rename_tract_columns_prepare_for_merge(dataframes[key], key)

    # Merge datasets
    merged_df = dataframes[year_prefixes[0]]
    for year in year_prefixes[1:]:
        merged_df = pd.merge(merged_df, dataframes[year], on="GEO_ID", suffixes=('', f'_dup{year}'), how='outer')

    # Extract county and census tract number from NAME column
    name_columns = [col for col in merged_df.columns if "NAME" in col]
    merged_df['NAME'] = merged_df[name_columns].bfill(axis=1).iloc[:, 0]
    merged_df = merged_df.drop(columns=name_columns[1:])

    new_cols = merged_df['NAME'].str.extract(r'Census Tract (\d+\.?\d*), ([^,]+) County')
    new_cols.columns = ['Census Tract', 'County']

    merged_df = merged_df.drop(columns=['NAME', 'GEO_ID'])
    for i, col in enumerate(new_cols.columns):
        merged_df.insert(0, col, new_cols[col])

    # Format float columns as currency
    for col in merged_df.columns:
        if merged_df[col].dtype == 'float64':
            merged_df[col] = merged_df[col].apply(format_currency)

    # Add state-level row based on threshold values
    state_row = {col: "N/A" for col in merged_df.columns}
    state_row["County"] = "StateWide"
    for year in year_prefixes:
        mfi = threshold_dictionary.get(f"{year}_MFI", 0)
        moe = threshold_dictionary.get(f"{year}_MOE", 0)
        state_row[f"Median Family Income {year}"] = format_currency(mfi)
        state_row[f"Median Family Income MOE {year}"] = format_currency(moe)
        state_row[f"MFI Plus MOE {year}"] = format_currency(mfi + moe)
        state_row[f"QCT Status {year}"] = "Statewide threshold: MFI + MOE used for eligibility comparison"

    # Insert state row at the top
    state_df = pd.DataFrame([state_row])
    merged_df = pd.concat([state_df, merged_df], ignore_index=True)

    merged_df.to_excel(f'{output_directory}{output_filename}', index=False, engine='openpyxl')
    return merged_df
