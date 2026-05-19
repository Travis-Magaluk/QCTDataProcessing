"""
test_csv_combining_process_pure — Pure-function tests for csv_combining_process.py.

Tests the multi-year combination transforms in isolation using in-memory
DataFrames. No file I/O performed.

Coverage:
  TestTransformCombinedTractStatusDf
      — happy-path two-year output columns and spot-checks (Last_Year, Status_Change,
        Year_Published), non-qualifying tracts produce NaN Last_Year/Qualifies_Until.
  TestTransformCombinedCityStatusDf
      — happy-path two-year output column order, NAME backfill consolidation,
        City flag, Year_Published, Status_Change.
  TestTransformCombinedTractStatusCarryForward
      — NaN statuses introduced by outer merge are forward-filled oldest→newest
        (not backfilled); leading NaN years are left as NaN.
"""
import numpy as np
import pandas as pd

from Helpers.csv_combining_process import (
    transform_combined_tract_status_df,
    transform_combined_city_status_df,
)


class TestTransformCombinedTractStatusDf:
    def test_basic_happy_path_two_years(self):
        year_prefixes = ["2021", "2022"]

        # Simulate a merged df: one NAME column, two QCT_Status columns
        merged_df = pd.DataFrame(
            {
                "GEO_ID": ["t1", "t2"],
                "NAME": ["Census Tract 1, X County", "Census Tract 2, X County"],
                "QCT_Status": ["Q", "NQ"],       # (assumed corresponds to 2021)
                "QCT_Status_dup1": ["Q", "Q"],   # (assumed corresponds to 2022)
            }
        )

        out = transform_combined_tract_status_df(merged_df, year_prefixes=year_prefixes)

        # Output should have derived columns and should not retain year status columns
        expected_cols = {
            "GEO_ID",
            "NAME",
            "Year_Published",
            "Last_Year",
            "Qualification_Code",
            "Qualifies_Until",
            "Status_Change",
        }
        assert expected_cols == set(out.columns)

        # Spot-check logic:
        # t1: Q in both years => Last_Year should be "2022", Status_Change should indicate qualifies both years (3)
        row_t1 = out.loc[out["GEO_ID"] == "t1"].iloc[0]
        assert row_t1["Last_Year"] == "2022"
        assert row_t1["Status_Change"] == 3

        # t2: NQ then Q => gained qualification => Status_Change = 2, Last_Year = 2022
        row_t2 = out.loc[out["GEO_ID"] == "t2"].iloc[0]
        assert row_t2["Last_Year"] == "2022"
        assert row_t2["Status_Change"] == 2

        # Year_Published should be max(year_prefixes)+2 => 2024
        assert out["Year_Published"].unique().tolist() == ["2024"]

    def test_last_year_zero_becomes_nan(self):
        year_prefixes = ["2021", "2022"]

        # Both years NQ -> Last_Year should become NaN after replace("0", np.nan)
        merged_df = pd.DataFrame(
            {
                "GEO_ID": ["t1"],
                "NAME": ["Census Tract 1, X County"],
                "QCT_Status": ["NQ"],
                "QCT_Status_dup1": ["NQ"],
            }
        )

        out = transform_combined_tract_status_df(merged_df, year_prefixes=year_prefixes)

        assert pd.isna(out.loc[0, "Last_Year"])
        assert pd.isna(out.loc[0, "Qualifies_Until"])


class TestTransformCombinedCityStatusDf:
    def test_basic_happy_path_two_years(self):
        year_prefixes = ["2021", "2022"]

        # Simulate merged df: multiple NAME columns, and Qual_Year columns from per-year city processing
        merged_df = pd.DataFrame(
            {
                "GEO_ID": ["c1", "c2"],
                "NAME": [np.nan, "Beta city"],   # first NAME missing for c1
                "NAME_dup1": ["Alpha city", np.nan],
                "Qual_Year": ["2021", "NQ"],     # assumed corresponds to 2021
                "Qual_Year_dup1": ["2022", "2022"],  # assumed corresponds to 2022
            }
        )

        out = transform_combined_city_status_df(merged_df, year_prefixes=year_prefixes)

        expected_cols = [
            "GEO_ID",
            "NAME",
            "Year_Published",
            "City_Last_Year",
            "City_Qualifies_Until",
            "City_SHPO_Code",
            "City_Status_Change",
            "City",
        ]
        assert out.columns.tolist() == expected_cols

        # NAME consolidation should pick first non-null across NAME columns
        assert out.loc[out["GEO_ID"] == "c1", "NAME"].iloc[0] == "Alpha city"
        assert out.loc[out["GEO_ID"] == "c2", "NAME"].iloc[0] == "Beta city"

        # City flag
        assert out["City"].unique().tolist() == [1]

        # Year_published = 2024
        assert out["Year_Published"].unique().tolist() == ["2024"]

        # c1: 2021 then 2022 => gained? (depending on dp.determine_status_change logic with "NQ" sentinel)
        # Here both are not NQ => qualifies both years => 3
        assert out.loc[out["GEO_ID"] == "c1", "City_Status_Change"].iloc[0] == 3

        # c2: NQ then 2022 => gained => 2
        assert out.loc[out["GEO_ID"] == "c2", "City_Status_Change"].iloc[0] == 2


class TestTransformCombinedTractStatusCarryForward:
    def test_carry_forward_fills_missing_status_forward_only(self):
        year_prefixes = ["2021", "2022", "2023"]

        merged_df = pd.DataFrame(
            {
                "GEO_ID": ["t1", "t2"],
                "NAME": ["Census Tract 1, X County", "Census Tract 2, X County"],
                # After merging, year status columns may be NaN where tract missing that year
                "QCT_Status": ["Q", "NQ"],              # treat as 2021
                "QCT_Status_dup1": [np.nan, np.nan],    # treat as 2022 (missing)
                "QCT_Status_dup2": ["NQ", "Q"],         # treat as 2023
            }
        )

        out = transform_combined_tract_status_df(merged_df, year_prefixes=year_prefixes)

        # t1: 2021=Q, 2022=NaN -> should carry-forward to Q, then 2023=NQ.
        # Therefore last qualifying year should be 2022 (because 2022 becomes Q).
        row_t1 = out[out["GEO_ID"] == "t1"].iloc[0]
        assert row_t1["Last_Year"] == "2022"

        # t2: 2021=NQ, 2022=NaN -> should carry-forward to NQ, then 2023=Q.
        # Therefore last qualifying year should be 2023.
        row_t2 = out[out["GEO_ID"] == "t2"].iloc[0]
        assert row_t2["Last_Year"] == "2023"

    def test_carry_forward_does_not_backfill_leading_missing_years(self):
        year_prefixes = ["2021", "2022"]

        merged_df = pd.DataFrame(
            {
                "GEO_ID": ["t3"],
                "NAME": ["Census Tract 3, X County"],
                "QCT_Status": [np.nan],   # treat as 2021 missing
                "QCT_Status_dup1": ["Q"], # treat as 2022 present
            }
        )

        out = transform_combined_tract_status_df(merged_df, year_prefixes=year_prefixes)

        # No backfill: 2021 stays NaN, 2022 is Q -> last qualifying year should be 2022
        row = out.iloc[0]
        assert row["Last_Year"] == "2022"

