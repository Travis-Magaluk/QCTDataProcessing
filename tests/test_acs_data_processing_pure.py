"""
test_acs_data_processing_pure — Pure-function tests for acs_data_processing.py.

Tests the transformation logic in isolation from file I/O using in-memory DataFrames.

Coverage:
  TestTransformCityDf       — metadata row removal, city name extraction and suffix stripping
                              (case-insensitive), ACS special-marker coercion to 0,
                              Total/population filter (keep_all=False), index reset.
  TestTransformTractDf      — metadata row removal, Census Tract filtering, special-marker
                              handling ('250,000+', '2,500-', '**', '***', NaN),
                              MFIminusMOE computation, threshold boundary (x < threshold),
                              case-insensitive name matching, index reset.
  TestGetThresholdForYear   — basic delegation to value_column_processing, parametrized
                              multi-year check, monkeypatch delegation test, missing-key error.
"""
import numpy as np
import pandas as pd
import pytest

from Helpers.acs_data_processing import transform_city_df
from Helpers.acs_data_processing import transform_tract_df
from Helpers.acs_data_processing import get_threshold_for_year


class TestTransformCityDf:
    def test_drops_metadata_row_and_selects_expected_columns(self):
        raw = pd.DataFrame(
            {
                "GEO_ID": ["META", "1400000US50001000100"],
                "NAME": ["Metadata row", "Albany city, New York"],
                "S1701_C01_001E": ["0", "98000"],
                "S1701_C03_001E": ["0", "10"],
                "S1701_C03_001M": ["0", "5.5"],
                "EXTRA": ["x", "y"],
            }
        )

        out = transform_city_df(raw, keep_all=True)

        # Metadata row dropped -> only one row
        assert len(out) == 1

        # Output columns include the 5 base cols + Total
        expected_cols = {
            "GEO_ID", "NAME", "S1701_C01_001E", "S1701_C03_001E", "S1701_C03_001M", "Total"
        }
        assert expected_cols == set(out.columns)

    def test_city_name_extraction_and_city_suffix_removal_is_case_insensitive(self):
        raw = pd.DataFrame(
            {
                "GEO_ID": ["META", "1", "2", "3"],
                "NAME": [
                    "Metadata row",
                    "Albany city, New York",
                    "Buffalo CITY, New York",
                    "Some town, New York",
                ],
                "S1701_C01_001E": ["0", "100", "100", "100"],
                "S1701_C03_001E": ["0", "1", "1", "1"],
                "S1701_C03_001M": ["0", "1", "1", "1"],
            }
        )

        out = transform_city_df(raw, keep_all=True)

        # "Some town" should be removed; city names should be cleaned to bare place names
        assert out["GEO_ID"].tolist() == ["1", "2"]
        assert out["NAME"].tolist() == ["Albany", "Buffalo"]

    def test_numeric_cleaning_replaces_special_markers_with_zero(self):
        raw = pd.DataFrame(
            {
                "GEO_ID": ["META", "1", "2"],
                "NAME": ["Metadata row", "Alpha city, NY", "Beta city, NY"],
                "S1701_C01_001E": ["0", "100", "100"],
                "S1701_C03_001E": ["0", "**", "-"],
                "S1701_C03_001M": ["0", "*", np.nan],
            }
        )

        out = transform_city_df(raw, keep_all=True).sort_values("GEO_ID").reset_index(drop=True)

        # Alpha: ** + * => 0 + 0 => Total 0
        alpha = out.loc[out["GEO_ID"] == "1"].iloc[0]
        assert alpha["S1701_C03_001E"] == 0.0
        assert alpha["S1701_C03_001M"] == 0.0
        assert alpha["Total"] == 0.0

        # Beta: - + NaN => 0 + 0 => Total 0
        beta = out.loc[out["GEO_ID"] == "2"].iloc[0]
        assert beta["S1701_C03_001E"] == 0.0
        assert beta["S1701_C03_001M"] == 0.0
        assert beta["Total"] == 0.0

    def test_keep_all_false_applies_total_and_population_filters(self):
        raw = pd.DataFrame(
            {
                "GEO_ID": ["META", "1", "2", "3"],
                "NAME": ["Metadata row", "Alpha city, NY", "Beta city, NY", "Gamma city, NY"],
                # population: Alpha ok, Beta ok, Gamma too large
                "S1701_C01_001E": ["0", "999999", "50000", "1000000"],
                # Total: Alpha = 15.5 keep, Beta = 15.49 drop, Gamma = 20 keep by Total but drop by pop
                "S1701_C03_001E": ["0", "10.0", "10.0", "20.0"],
                "S1701_C03_001M": ["0", "5.5", "5.49", "0.0"],
            }
        )

        out = transform_city_df(raw, keep_all=False)

        assert out["GEO_ID"].tolist() == ["1"]
        assert out["NAME"].tolist() == ["Alpha"]
        assert out["Total"].iloc[0] == 15.5

    def test_output_index_is_reset(self):
        raw = pd.DataFrame(
            {
                "GEO_ID": ["META", "1", "2"],
                "NAME": ["Metadata row", "Alpha city, NY", "Beta city, NY"],
                "S1701_C01_001E": ["0", "100", "100"],
                "S1701_C03_001E": ["0", "1", "1"],
                "S1701_C03_001M": ["0", "1", "1"],
            },
            index=[10, 20, 30],  # weird index on purpose
        )

        out = transform_city_df(raw, keep_all=True)

        assert out.index.tolist() == [0, 1]


class TestTransformTractDf:
    def test_drops_metadata_row_filters_to_census_tracts_and_adds_derived_columns(self):
        raw = pd.DataFrame(
            {
                "GEO_ID": ["META", "1400000US50001000100", "1400000US50001000200"],
                "NAME": ["Metadata row", "Census Tract 1, Windham County, Vermont", "Some Place, Vermont"],
                "B19113_001E": ["0", "50000", "60000"],
                "B19113_001M": ["0", "1000", "2000"],
                "EXTRA": ["x", "y", "z"],
            }
        )

        out = transform_tract_df(raw, threshold=60000)

        # Only the Census Tract row remains
        assert out["GEO_ID"].tolist() == ["1400000US50001000100"]

        # Derived columns exist
        assert "MFIminusMOE" in out.columns
        assert "QCT_Status" in out.columns

        # Correct computation
        assert out["MFIminusMOE"].iloc[0] == 49000.0
        assert out["QCT_Status"].iloc[0] == "Q"  # 49000 < 60000

    def test_special_string_replacements_and_numeric_cleaning(self):
        raw = pd.DataFrame(
            {
                "GEO_ID": ["META", "1", "2", "3", "4"],
                "NAME": [
                    "Metadata row",
                    "Census Tract 1, X",
                    "Census Tract 2, X",
                    "Census Tract 3, X",
                    "Census Tract 4, X",
                ],
                "B19113_001E": ["0", "250,000+", "2,500-", "**", "***"],
                "B19113_001M": ["0", "1000", "*", "-", np.nan],
            }
        )

        out = transform_tract_df(raw, threshold=999999).sort_values("GEO_ID").reset_index(drop=True)

        # GEO_ID 1: 250,000+ -> 251000 ; MOE 1000 -> 1000
        row1 = out[out["GEO_ID"] == "1"].iloc[0]
        assert row1["B19113_001E"] == 251000.0
        assert row1["B19113_001M"] == 1000.0

        # GEO_ID 2: 2,500- -> 2499 ; MOE "*" -> 0
        row2 = out[out["GEO_ID"] == "2"].iloc[0]
        assert row2["B19113_001E"] == 2499.0
        assert row2["B19113_001M"] == 0.0

        # GEO_ID 3: "**" -> 0 ; MOE "-" -> 0
        row3 = out[out["GEO_ID"] == "3"].iloc[0]
        assert row3["B19113_001E"] == 0.0
        assert row3["B19113_001M"] == 0.0

        # GEO_ID 4: "***" -> 0 ; MOE NaN -> 0
        row4 = out[out["GEO_ID"] == "4"].iloc[0]
        assert row4["B19113_001E"] == 0.0
        assert row4["B19113_001M"] == 0.0

    def test_threshold_boundary_is_not_qualifying_when_equal(self):
        # MFIminusMOE == threshold should be NQ because condition is x < threshold
        raw = pd.DataFrame(
            {
                "GEO_ID": ["META", "1"],
                "NAME": ["Metadata row", "Census Tract 1, X"],
                "B19113_001E": ["0", "50000"],
                "B19113_001M": ["0", "1000"],
            }
        )

        threshold = 49000.0  # 50000 - 1000 = 49000
        out = transform_tract_df(raw, threshold=threshold)

        assert out["MFIminusMOE"].iloc[0] == 49000.0
        assert out["QCT_Status"].iloc[0] == "NQ"

    def test_filters_name_case_insensitively_and_strips_whitespace(self):
        raw = pd.DataFrame(
            {
                "GEO_ID": ["META", "1", "2"],
                "NAME": ["Metadata row", "  CENSUS TRACT 9, X", "census tract 10, X"],
                "B19113_001E": ["0", "10000", "20000"],
                "B19113_001M": ["0", "0", "0"],
            }
        )

        out = transform_tract_df(raw, threshold=999999)

        # both should remain
        assert out["GEO_ID"].tolist() == ["1", "2"]

    def test_output_index_is_reset(self):
        raw = pd.DataFrame(
            {
                "GEO_ID": ["META", "1", "2"],
                "NAME": ["Metadata row", "Census Tract 1, X", "Census Tract 2, X"],
                "B19113_001E": ["0", "10000", "20000"],
                "B19113_001M": ["0", "0", "0"],
            },
            index=[10, 20, 30],
        )

        out = transform_tract_df(raw, threshold=999999)

        assert out.index.tolist() == [0, 1]


class TestGetThresholdForYear:
    def test_returns_threshold_for_year(self):
        threshold_dict = {
            "2020_MFI": 80000,
            "2020_MOE": 500,
            "2021_MFI": 90000,
            "2021_MOE": 1000,
        }

        result = get_threshold_for_year("2021", threshold_dict)

        assert result == 91000.0

    @pytest.mark.parametrize(
    "year, expected",
    [
        ("2020", 80500.0),
        ("2021", 91000.0),
    ],
)
    def test_get_threshold_for_year_multiple_years(self, year, expected):
        threshold_dict = {
            "2020_MFI": 80000,
            "2020_MOE": 500,
            "2021_MFI": 90000,
            "2021_MOE": 1000,
        }
    
        assert get_threshold_for_year(year, threshold_dict) == expected

    def test_get_threshold_for_year_delegates_to_value_column_processing(self, monkeypatch):
        import Helpers.acs_data_processing as acs
    
        def fake_determine_threshold_by_year(year, threshold_dict):
            return 12345.0
    
        monkeypatch.setattr(
            acs.dp,
            "determine_threshold_by_year",
            fake_determine_threshold_by_year,
        )
    
        result = acs.get_threshold_for_year("2022", {})
    
        assert result == 12345.0

    def test_get_threshold_for_year_missing_keys_raises(self):
        threshold_dict = {
            "2021_MFI": 90000,
            # missing 2021_MOE
        }
    
        with pytest.raises(TypeError):
            get_threshold_for_year("2021", threshold_dict)
