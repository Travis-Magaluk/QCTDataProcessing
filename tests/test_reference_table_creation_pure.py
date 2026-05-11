"""
test_reference_table_creation_pure — Pure-function tests for reference_table_creation.py.

Tests column renaming, layer-status classification, and status-change classification
using in-memory DataFrames. No file I/O performed.

Coverage:
  test_add_layer_qualifying_status_column_uses_last_three_years_only
      — Only the last 3 years of QCT Status columns drive the Qualifies / In Grace Period /
        Does Not Qualify result; older years are ignored regardless of their status.
  test_rename_city_columns_prepare_for_merge_basic
      — All four city ACS columns are renamed with the year suffix; other columns unchanged.
  test_rename_city_columns_does_not_touch_unrelated_columns
      — Columns not in the rename map are preserved as-is.
  test_rename_tract_columns_prepare_for_merge_basic
      — All four tract ACS columns renamed with year suffix.
  test_rename_tract_columns_missing_columns_is_safe
      — Missing columns in the rename map are silently skipped (pandas rename behavior).
  test_add_status_change_column_last_four_year_rules
      — All five status-change labels are exercised:
        Entering Grace Period (Year 1), Leaving Grace Period (Year 2),
        Fully Not Qualifying, Newly Qualifying, Status Unchanged.
  test_add_status_change_column_raises_keyerror_when_required_status_column_missing
      — Raises KeyError with the missing column name when a required year is absent.
"""
import pandas as pd
import pytest
from pandas.testing import assert_frame_equal

from Helpers.reference_table_creation import (
    rename_city_columns_prepare_for_merge,
    rename_tract_columns_prepare_for_merge,
    add_layer_qualifying_status_column,
    add_status_change_column
)


def test_add_layer_qualifying_status_column_uses_last_three_years_only():
    year_prefixes = ["2019", "2020", "2021", "2022", "2023"]

    df = pd.DataFrame(
        {
            "County": ["A", "B", "C"],
            "Census Tract": ["1", "2", "3"],
            # older years (ignored)
            "QCT Status 2019": ["Q", "Q", "NQ"],
            "QCT Status 2020": ["Q", "NQ", "Q"],
            # last three years (used)
            "QCT Status 2021": ["Q", "Q", "NQ"],
            "QCT Status 2022": ["NQ", "NQ", "NQ"],
            "QCT Status 2023": ["NQ", "Q", "NQ"],
        }
    )

    out = add_layer_qualifying_status_column(df, year_prefixes)
    col = "Qualifying Status (2025 Layer)"  # 2023 + 2

    # Row 0: last three = 2021=Q, 2022=NQ, 2023=NQ => grace (NOT "qualifies" even though 2019/2020 are Q)
    assert out.loc[0, col] == "In Grace Period"

    # Row 1: last is Q => qualifies
    assert out.loc[1, col] == "Qualifies"

    # Row 2: last three = NQ, NQ, NQ => does not qualify (older Q ignored)
    assert out.loc[2, col] == "Does Not Qualify"
    

def test_rename_city_columns_prepare_for_merge_basic():
    df = pd.DataFrame(
        {
            "GEO_ID": ["1", "2"],
            "NAME": ["Albany", "Buffalo"],
            "S1701_C01_001E": [100000, 200000],
            "S1701_C03_001E": [12.3, 15.7],
            "S1701_C03_001M": [1.2, 1.5],
            "Total": [13.5, 17.2],
        }
    )

    out = rename_city_columns_prepare_for_merge(df, year="2022")

    expected = pd.DataFrame(
        {
            "GEO_ID": ["1", "2"],
            "NAME": ["Albany", "Buffalo"],
            "Population 2022": [100000, 200000],
            "Percent Poverty 2022": [12.3, 15.7],
            "Poverty MOE 2022": [1.2, 1.5],
            "Total Percent Poverty 2022": [13.5, 17.2],
        }
    )

    assert_frame_equal(out, expected)


def test_rename_city_columns_does_not_touch_unrelated_columns():
    df = pd.DataFrame(
        {
            "GEO_ID": ["1"],
            "Custom_Column": ["keep me"],
            "S1701_C01_001E": [50000],
        }
    )

    out = rename_city_columns_prepare_for_merge(df, year="2020")

    assert "Custom_Column" in out.columns
    assert out.loc[0, "Custom_Column"] == "keep me"
    assert "Population 2020" in out.columns


def test_rename_tract_columns_prepare_for_merge_basic():
    df = pd.DataFrame(
        {
            "GEO_ID": ["1400000US50001000100"],
            "NAME": ["Census Tract 1, Albany County, New York"],
            "B19113_001E": [75000],
            "B19113_001M": [2500],
            "MFIminusMOE": [72500],
            "QCT_Status": ["Q"],
        }
    )

    out = rename_tract_columns_prepare_for_merge(df, year="2021")

    expected = pd.DataFrame(
        {
            "GEO_ID": ["1400000US50001000100"],
            "NAME": ["Census Tract 1, Albany County, New York"],
            "Median Family Income 2021": [75000],
            "Median Family Income MOE 2021": [2500],
            "MFI Minus MOE 2021": [72500],
            "QCT Status 2021": ["Q"],
        }
    )

    assert_frame_equal(out, expected)


def test_rename_tract_columns_missing_columns_is_safe():
    df = pd.DataFrame(
        {
            "GEO_ID": ["1"],
            "NAME": ["Census Tract 1, X County"],
            "B19113_001E": [60000],
        }
    )

    out = rename_tract_columns_prepare_for_merge(df, year="2020")

    # Only the present column should be renamed
    assert "Median Family Income 2020" in out.columns
    assert "Median Family Income MOE 2020" not in out.columns



def test_add_status_change_column_last_four_year_rules():
    year_prefixes = ["2020", "2021", "2022", "2023"]  # y = 2023

    df = pd.DataFrame(
        {
            "County": ["A", "B", "C", "D", "E"],
            "Census Tract": ["1", "2", "3", "4", "5"],
            "QCT Status 2020": ["Q",  "Q",  "Q",  "Q",  "NQ"],
            "QCT Status 2021": ["Q",  "Q",  "NQ", "Q",  "NQ"],
            "QCT Status 2022": ["Q",  "NQ", "NQ", "NQ", "NQ"],
            "QCT Status 2023": ["NQ", "NQ", "NQ", "Q",  "NQ"],
        }
    )

    out = add_status_change_column(df, year_prefixes=year_prefixes)
    col = "Status Change: 2024 Layer to 2025 Layer"

    # Row 0: Q Q Q NQ  -> qualified last year, now NQ => entering grace period year 1
    assert out.loc[0, col] == "Entering Grace Period (Year 1)"

    # Row 1: Q Q NQ NQ -> was Q two years ago, NQ for last two => leaving grace period year 2
    assert out.loc[1, col] == "Leaving Grace Period (Year 2)"

    # Row 2: Q NQ NQ NQ -> was Q three years ago, NQ for last three => fully not qualifying
    assert out.loc[2, col] == "Fully Not Qualifying"

    # Row 3: Q Q NQ Q  -> newly qualifying in most recent year
    assert out.loc[3, col] == "Newly Qualifying"

    # Row 4: NQ NQ NQ NQ -> never qualified in any of the four years
    assert out.loc[4, col] == "Status Unchanged"


def test_add_status_change_column_raises_keyerror_when_required_status_column_missing():
    year_prefixes = ["2020", "2021", "2022", "2023"]

    # Missing "QCT Status 2022"
    df = pd.DataFrame(
        {
            "County": ["A"],
            "Census Tract": ["1"],
            "QCT Status 2020": ["Q"],
            "QCT Status 2021": ["Q"],
            # "QCT Status 2022": ["Q"],  # intentionally omitted
            "QCT Status 2023": ["NQ"],
        }
    )

    with pytest.raises(KeyError) as excinfo:
        add_status_change_column(df, year_prefixes=year_prefixes)

    # Optional: ensure error message mentions the missing column
    assert "QCT Status 2022" in str(excinfo.value)