# reference_table_creation_refactor.py

from __future__ import annotations

from typing import Dict, List
import pandas as pd


# ---------- Small pure helpers ----------

def rename_city_columns_prepare_for_merge(dataframe: pd.DataFrame, year: str) -> pd.DataFrame:
    """
    Rename raw city columns to year-stamped, human-readable names.

    Mapping:
      - S1701_C01_001E -> Population {year}
      - S1701_C03_001E -> Percent Poverty {year}
      - S1701_C03_001M -> Poverty MOE {year}
      - Total          -> Total Percent Poverty {year}
    """
    rename_dictionary = {
        "S1701_C01_001E": f"Population {year}",
        "S1701_C03_001E": f"Percent Poverty {year}",
        "S1701_C03_001M": f"Poverty MOE {year}",
        "Total": f"Total Percent Poverty {year}",
    }
    return dataframe.rename(columns=rename_dictionary)


def rename_tract_columns_prepare_for_merge(dataframe: pd.DataFrame, year: str) -> pd.DataFrame:
    """
    Rename raw tract columns to year-stamped, human-readable names.

    Mapping:
      - B19113_001E  -> Median Family Income {year}
      - B19113_001M  -> Median Family Income MOE {year}
      - MFIminusMOE  -> MFI Minus MOE {year}
      - QCT_Status   -> QCT Status {year}
    """
    rename_dictionary = {
        "B19113_001E": f"Median Family Income {year}",
        "B19113_001M": f"Median Family Income MOE {year}",
        "MFIminusMOE": f"MFI Minus MOE {year}",
        "QCT_Status": f"QCT Status {year}",
    }
    return dataframe.rename(columns=rename_dictionary)


def format_currency(amount: float) -> str:
    """Format a numeric amount as currency with $ and comma separators, no decimals."""
    return "${:,.0f}".format(amount)


# ---------- City: build + format (pure) ----------

def build_city_reference_table(
    dfs_by_year: Dict[str, pd.DataFrame],
    year_prefixes: List[str],
) -> pd.DataFrame:
    """
    Build the merged city reference table from already-loaded, per-year city DataFrames.

    Expects each per-year DataFrame to include:
      GEO_ID, NAME, S1701_C01_001E, S1701_C03_001E, S1701_C03_001M, Total
    """
    # Rename columns for each year's DataFrame
    renamed: Dict[str, pd.DataFrame] = {
        year: rename_city_columns_prepare_for_merge(dfs_by_year[year], year)
        for year in year_prefixes
    }

    merged_df = renamed[year_prefixes[0]].copy()

    # Add qualify column for first year
    first_year = year_prefixes[0]
    merged_df[f"Qualify {first_year}"] = merged_df[f"Total Percent Poverty {first_year}"].apply(
        lambda x: "Q" if x >= 15.5 else "NQ"
    )

    # Merge remaining years + qualify columns
    for year in year_prefixes[1:]:
        merged_df = pd.merge(
            merged_df,
            renamed[year],
            on="GEO_ID",
            suffixes=("", f"_dup{year}"),
            how="outer",
        )
        merged_df[f"Qualify {year}"] = merged_df[f"Total Percent Poverty {year}"].apply(
            lambda x: "Q" if x >= 15.5 else "NQ"
        )

    # Consolidate NAME columns and remove duplicates
    name_columns = [col for col in merged_df.columns if "NAME" in col]
    merged_df["NAME"] = merged_df[name_columns].bfill(axis=1).iloc[:, 0]
    merged_df = merged_df.drop(columns=name_columns[1:])

    return merged_df


def format_city_reference_table_for_excel(
    df: pd.DataFrame,
    year_prefixes: List[str],
) -> pd.DataFrame:
    """
    Apply formatting rules for the city reference table:
      - round float columns to 1 decimal (as strings, matching current behavior)
      - format population columns with comma separators
      - rename NAME -> City
      - drop GEO_ID
    """
    out = df.copy()

    # Round floating point columns to 1 decimal place (string formatting to preserve prior output behavior)
    float_columns = out.select_dtypes(include=["float64"]).columns
    out[float_columns] = out[float_columns].apply(
        lambda col: col.map(lambda x: f"{x:.1f}" if pd.notnull(x) else "")
    )

    # Format population columns with comma separators
    population_columns = [col for col in out.columns if "Population" in col]
    for col in population_columns:
        out[col] = out[col].apply(lambda x: "{:,}".format(int(x)) if pd.notnull(x) else x)

    # Rename 'NAME' to 'City' and remove 'GEO_ID'
    out.rename(columns={"NAME": "City"}, inplace=True)
    if "GEO_ID" in out.columns:
        out = out.drop(columns=["GEO_ID"])

    return out


# ---------- Tracts: build + format + statewide row (pure) ----------


def add_statewide_row(
    df: pd.DataFrame,
    year_prefixes: List[str],
    threshold_dictionary: Dict[str, int],
) -> pd.DataFrame:
    """
    Insert a 'StateWide' summary row at the top of the tract reference table.

    - County = "StateWide"
    - Census Tract = "N/A"
    - For each year, populate:
        * Median Family Income {year}
        * Median Family Income MOE {year}
        * MFI Plus MOE {year}
        * QCT Status {year} note
    Numeric values are preserved (no currency formatting).
    """
    state_row = {col: None for col in df.columns}
    state_row["County"] = "StateWide"
    state_row["Census Tract"] = "N/A"

    for year in year_prefixes:
        mfi = threshold_dictionary.get(f"{year}_MFI", 0)
        moe = threshold_dictionary.get(f"{year}_MOE", 0)

        state_row[f"Median Family Income {year}"] = mfi
        state_row[f"Median Family Income MOE {year}"] = moe
        state_row[f"MFI Plus MOE {year}"] = mfi + moe
        state_row[f"QCT Status {year}"] = (
            "Statewide threshold: MFI + MOE used for eligibility comparison"
        )

    state_df = pd.DataFrame([state_row])
    return pd.concat([state_df, df], ignore_index=True)

def build_tract_reference_table(
    dfs_by_year: Dict[str, pd.DataFrame],
    year_prefixes: List[str],
) -> pd.DataFrame:
    """
    Build the merged tract reference table from already-loaded, per-year tract DataFrames.

    Pure function (no IO). This function:
      1) Renames per-year tract columns to year-specific names (e.g., "Median Family Income 2021")
      2) Outer-merges all years on GEO_ID
      3) Consolidates duplicated NAME columns into one
      4) Extracts "Census Tract" and "County" from NAME
      5) Drops GEO_ID and NAME, and inserts the extracted fields at the front

    Expects each per-year DataFrame to include at least:
      - GEO_ID
      - NAME  (e.g. "Census Tract 12.34, Albany County, New York")
      - B19113_001E, B19113_001M, MFIminusMOE, QCT_Status (or whatever your rename function maps)

    Args:
        dfs_by_year: Mapping of year -> processed tract DataFrame.
        year_prefixes: Ordered list of years that determines merge order and renaming.

    Returns:
        pd.DataFrame: Merged tract reference table with numeric columns preserved.
    """
    # 1) Rename columns per year
    renamed: Dict[str, pd.DataFrame] = {}
    for year in year_prefixes:
        df = dfs_by_year[year].copy()
        df = rename_tract_columns_prepare_for_merge(df, year)  # uses your existing helper
        renamed[year] = df

    # 2) Merge all years on GEO_ID (outer join)
    merged_df = renamed[year_prefixes[0]].copy()
    for year in year_prefixes[1:]:
        merged_df = pd.merge(
            merged_df,
            renamed[year],
            on="GEO_ID",
            how="outer",
            suffixes=("", f"_dup{year}"),
        )

    # 3) Consolidate NAME columns (take first non-null across NAME-like columns)
    name_columns = [col for col in merged_df.columns if "NAME" in col]
    if not name_columns:
        raise KeyError("Expected at least one NAME column after merge, found none.")

    merged_df["NAME"] = merged_df[name_columns].bfill(axis=1).iloc[:, 0]
    merged_df = merged_df.drop(columns=[c for c in name_columns if c != "NAME"])

    # 4) Extract Census Tract and County
    extracted = merged_df["NAME"].astype(str).str.extract(
        r"Census Tract (\d+\.?\d*), ([^,]+) County"
    )
    extracted.columns = ["Census Tract", "County"]

    # 5) Drop GEO_ID and NAME; insert extracted fields first
    if "GEO_ID" not in merged_df.columns:
        raise KeyError("Expected GEO_ID column in merged_df before dropping.")

    merged_df = merged_df.drop(columns=["NAME", "GEO_ID"])
    merged_df.insert(0, "County", extracted["County"])
    merged_df.insert(0, "Census Tract", extracted["Census Tract"])

    return merged_df


def format_tract_reference_table_for_excel(
    df: pd.DataFrame,
    year_prefixes: List[str],
    threshold_dictionary: Dict[str, int],
) -> pd.DataFrame:
    """
    Final enrichment step for the tracts reference table.

    Current responsibilities:
      - Insert the statewide threshold row at the top
      - Preserve numeric types (no currency formatting)
    """
    out = df.copy()
    out = add_statewide_row(
        out,
        year_prefixes=year_prefixes,
        threshold_dictionary=threshold_dictionary,
    )
    return out


# ---------- IO wrappers (thin) ----------

def create_city_reference_table(
    year_prefixes: List[str],
    input_directory: str,
    output_directory: str,
    output_filename: str,
) -> pd.DataFrame:
    """
    IO wrapper: reads per-year city CSVs, builds + formats the table, writes Excel, returns DataFrame.
    """
    csv_files = [f"{input_directory}{year}.csv" for year in year_prefixes]
    dfs_by_year = {year_prefixes[i]: pd.read_csv(csv_files[i]) for i in range(len(year_prefixes))}

    merged = build_city_reference_table(dfs_by_year=dfs_by_year, year_prefixes=year_prefixes)
    formatted = format_city_reference_table_for_excel(merged, year_prefixes=year_prefixes)

    formatted.to_excel(f"{output_directory}{output_filename}", index=False, engine="openpyxl")
    return formatted

def create_tracts_reference_table(
    year_prefixes: List[str],
    input_directory: str,
    output_directory: str,
    output_filename: str,
    threshold_dictionary: Dict[str, int],
) -> pd.DataFrame:
    """
    IO wrapper: reads per-year tract CSVs, builds + formats the table,
    writes Excel, returns the final DataFrame.

    Workflow:
      1) Read CSVs into dfs_by_year
      2) build_tract_reference_table (pure)
      3) format_tract_reference_table_for_excel (pure; inserts statewide row)
      4) Write Excel
    """
    csv_files = [f"{input_directory}{year}.csv" for year in year_prefixes]
    dfs_by_year = {
        year_prefixes[i]: pd.read_csv(csv_files[i])
        for i in range(len(year_prefixes))
    }

    merged = build_tract_reference_table(
        dfs_by_year=dfs_by_year,
        year_prefixes=year_prefixes,
        threshold_dictionary=threshold_dictionary,
    )

    formatted = format_tract_reference_table_for_excel(
        merged,
        year_prefixes=year_prefixes,
        threshold_dictionary=threshold_dictionary,
    )

    formatted.to_excel(
        f"{output_directory}{output_filename}",
        index=False,
        engine="openpyxl",
    )
    return formatted
