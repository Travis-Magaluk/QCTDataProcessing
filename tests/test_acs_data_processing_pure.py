import numpy as np
import pandas as pd
import pytest
from pandas.testing import assert_frame_equal

from Helpers.acs_data_processing import transform_city_df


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

