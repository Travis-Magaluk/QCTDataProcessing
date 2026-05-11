"""
test_value_column_processing_io — IO tests for value_column_processing.py.

Tests functions that load CSVs from disk or write CSVs to disk, using
tmp_path fixtures and targeted monkeypatching.

Coverage:
  test_load_and_combine_csv_files_city_uses_add_qual_year_three_years
      — Verifies add_qual_year is called once per year (monkeypatched) and
        that the resulting merge includes year-specific columns with correct suffixes.
  test_load_and_combine_csv_files_outer_join_missing_geo_ids
      — Verifies that tracts present in only some years are retained via outer
        join, with NaN in missing year columns.
  test_save_dataframe_creates_new_file
      — Creates a new CSV and returns the original DataFrame.
  test_save_dataframe_overwrites_existing
      — Deletes the existing file and writes new contents; confirms the
        deletion message is printed to stdout.
"""
import pandas as pd
from pandas.testing import assert_frame_equal
import Helpers.value_column_processing as vcp


def test_load_and_combine_csv_files_city_uses_add_qual_year_three_years(tmp_path, monkeypatch):
    """
    When is_city=True and three years are provided, ensure add_qual_year
    is called once per year and its output is merged correctly.
    """
    year_prefixes = ["2021", "2022", "2023"]
    prefix = tmp_path / "City-"

    # Base CSVs for 3 years
    df_2021 = pd.DataFrame(
        {
            "GEO_ID": ["1400000US36001000201", "1400000US36001000202"],
            "Base_Val": [1, 2],
        }
    )
    df_2021.to_csv(f"{prefix}2021.csv", index=False)

    df_2022 = pd.DataFrame(
        {
            "GEO_ID": ["1400000US36001000201", "1400000US36001000202"],
            "Base_Val": [10, 20],
        }
    )
    df_2022.to_csv(f"{prefix}2022.csv", index=False)

    df_2023 = pd.DataFrame(
        {
            "GEO_ID": ["1400000US36001000201", "1400000US36001000202"],
            "Base_Val": [100, 200],
        }
    )
    df_2023.to_csv(f"{prefix}2023.csv", index=False)

    # Stub for add_qual_year
    calls = []

    def fake_add_qual_year(df: pd.DataFrame, year: str) -> pd.DataFrame:
        """
        Simple stub: add a column QualYear_<year> with a constant value,
        and record that we were called.
        """
        calls.append(year)
        df = df.copy()
        df[f"QualYear_{year}"] = year
        return df

    # Monkeypatch it into the module under test
    monkeypatch.setattr(vcp, "add_qual_year", fake_add_qual_year)

    # Act
    merged = vcp.load_and_combine_csv_files(
        year_prefixes=year_prefixes,
        input_directory=str(prefix),
        is_city=True,
    )

    merged = merged.sort_values("GEO_ID").reset_index(drop=True)

    # Assert that add_qual_year was called with the right years in order
    assert calls == ["2021", "2022", "2023"]

    # And that the merged DF includes our stubbed columns and expected suffixes
    expected_cols = {
        "GEO_ID",
        "Base_Val",          # from first df
        "Base_Val_dup1",     # from second df
        "Base_Val_dup2",     # from third df
        "QualYear_2021",
        "QualYear_2022",
        "QualYear_2023",
    }
    assert expected_cols.issubset(set(merged.columns))

    # Spot-check a row to ensure merge lined up by GEO_ID
    row_001 = merged.loc[merged["GEO_ID"] == "1400000US36001000201"].iloc[0]
    assert row_001["QualYear_2021"] == "2021"
    assert row_001["QualYear_2022"] == "2022"
    assert row_001["QualYear_2023"] == "2023"


def test_load_and_combine_csv_files_outer_join_missing_geo_ids(tmp_path):
    """
    Verify that load_and_combine_csv_files performs an outer join on GEO_ID
    so that tracts present in only some years still appear, with NaNs where
    data is missing.
    """
    year_prefixes = ["2021", "2022", "2023"]
    prefix = tmp_path / "Tracts-"

    # 2021 has GEO_IDs 001, 002
    df_2021 = pd.DataFrame(
        {
            "GEO_ID": ["1400000US36001000201", "1400000US36001000202"],
            "Val_2021": [10, 20],
        }
    )
    df_2021.to_csv(f"{prefix}2021.csv", index=False)

    # 2022 has GEO_IDs 002, 003
    df_2022 = pd.DataFrame(
        {
            "GEO_ID": ["1400000US36001000202", "1400000US36001000403"],
            "Val_2022": [200, 300],
        }
    )
    df_2022.to_csv(f"{prefix}2022.csv", index=False)

    # 2023 has GEO_IDs 003, 004
    df_2023 = pd.DataFrame(
        {
            "GEO_ID": ["1400000US36001000403", "1400000US36001000404"],
            "Val_2023": [3000, 4000],
        }
    )
    df_2023.to_csv(f"{prefix}2023.csv", index=False)

    # Act
    merged = vcp.load_and_combine_csv_files(
        year_prefixes=year_prefixes,
        input_directory=str(prefix),
        is_city=False,
    )

    merged = merged.sort_values("GEO_ID").reset_index(drop=True)

    # We expect an OUTER join on GEO_ID:
    # GEO_IDs should be: 001 (only 2021), 002 (2021+2022), 003 (2022+2023), 004 (only 2023)
    assert merged["GEO_ID"].tolist() == ["1400000US36001000201", 
                                         "1400000US36001000202", 
                                         "1400000US36001000403", 
                                         "1400000US36001000404"]

    # 001: only from 2021
    row_001 = merged.loc[merged["GEO_ID"] == "1400000US36001000201"].iloc[0]
    assert row_001["Val_2021"] == 10
    assert pd.isna(row_001["Val_2022"])
    assert pd.isna(row_001["Val_2023"])

    # 002: present in 2021 and 2022 only
    row_002 = merged.loc[merged["GEO_ID"] == "1400000US36001000202"].iloc[0]
    assert row_002["Val_2021"] == 20
    assert row_002["Val_2022"] == 200
    assert pd.isna(row_002["Val_2023"])

    # 003: present in 2022 and 2023 only
    row_003 = merged.loc[merged["GEO_ID"] == "1400000US36001000403"].iloc[0]
    assert pd.isna(row_003["Val_2021"])
    assert row_003["Val_2022"] == 300
    assert row_003["Val_2023"] == 3000

    # 004: only from 2023
    row_004 = merged.loc[merged["GEO_ID"] == "1400000US36001000404"].iloc[0]
    assert pd.isna(row_004["Val_2021"])
    assert pd.isna(row_004["Val_2022"])
    assert row_004["Val_2023"] == 4000


def test_save_dataframe_creates_new_file(tmp_path):
    df = pd.DataFrame({"A": [1, 2], "B": ["x", "y"]})
    output_file = tmp_path / "out.csv"

    assert not output_file.exists()

    returned_df = vcp.save_dataframe_remove_existing(df, str(output_file))

    # File now exists
    assert output_file.exists()

    # Contents match the original DataFrame
    loaded = pd.read_csv(output_file)
    assert_frame_equal(loaded, df)

    # Function returns the same data (we don't care if it's the same object here)
    assert_frame_equal(returned_df, df)

def test_save_dataframe_overwrites_existing(tmp_path, capsys):
    # Initial file with different contents
    output_file = tmp_path / "out.csv"
    original_df = pd.DataFrame({"A": [0], "B": ["old"]})
    original_df.to_csv(output_file, index=False)

    # New data to overwrite with
    new_df = pd.DataFrame({"A": [1, 2], "B": ["new1", "new2"]})

    # Act
    vcp.save_dataframe_remove_existing(new_df, str(output_file))

    # File still exists, but contents should now match new_df
    loaded = pd.read_csv(output_file)
    assert_frame_equal(loaded, new_df)

    # Check that the delete message was printed
    captured = capsys.readouterr()
    assert "Deleted existing output file" in captured.out
    assert str(output_file) in captured.out

