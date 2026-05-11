"""
test_value_column_processing — Pure-function tests for value_column_processing.py.

Tests all shared utility functions using in-memory DataFrames and Series.
No file I/O performed.

Coverage:
  Test_add_qual_year               — Qual_Year column added with correct value.
  Test_add_x_years                 — parametrized: '0' pass-through, normal forward-add,
                                     zero-add, negative add.
  Test_determine_status_change     — all four status-change codes (0–3) via DataFrame.apply.
  Test_determine_threshold_by_year — basic computation, parametrized multi-year, missing-key
                                     error, float inputs, integer year key.
  Test_get_last_year_city          — parametrized single-row, DataFrame.apply, out-of-order
                                     columns (documents ordering dependency).
  Test_get_last_year_tract         — DataFrame.apply, parametrized single-row cases.
  Test_shpo_coding                 — parametrized: code 0 (non-qualifying), code 1 (expiring),
                                     code 2 (current).
"""
import pandas as pd
import pytest
import numpy as np

from Helpers.value_column_processing import (
    determine_status_change,
    add_x_years,
    shpo_coding,
    add_qual_year, 
    get_last_year_city,
    determine_threshold_by_year,
    get_last_year_tract
)

class Test_add_qual_year:

    def test_add_qual_year(self):

        df = pd.DataFrame(
            {
                "GEOID": ["NYUS1111", "NYUS2222", "NYUS3333", "NYUS4444"],
                "Name": ["Albany", "Buffalo", "Utica", "Troy"]
            })
        
        output = add_qual_year(df, 2022)

        from pandas.testing import assert_frame_equal

        expected =     df = pd.DataFrame(
            {
                "GEOID": ["NYUS1111", "NYUS2222", "NYUS3333", "NYUS4444"],
                "Name": ["Albany", "Buffalo", "Utica", "Troy"],
                'Qual_Year': [2022, 2022, 2022, 2022]
            })
        
        assert_frame_equal(output, expected)


class Test_add_x_years:

    @pytest.mark.parametrize(
        "last_year, years_to_add, expected",
        [
            ("0", 3, "0"),       # special case: non-qualifying
            ("0", 0, "0"),       # still "0"
            ("2021", 3, "2024"), # normal forward add
            ("1999", 10, "2009"),
            ("2025", 0, "2025"), # adding zero years
            ("2025", -1, "2024"), # negative add should still just use int math
        ],
    )
    def test_add_x_years(self, last_year, years_to_add, expected):
        assert add_x_years(last_year, years_to_add) == expected


class Test_determine_status_change:

    def test_determine_status_change_all_paths(self):
        """
        Ensure determine_status_change returns the correct code
        for all combinations of the last two year columns.
        """
        year_columns = ["Status_2022", "Status_2023"]

        # Build a tiny DataFrame that hits all four branches:
        # 0: NQ -> NQ
        # 1: Q  -> NQ
        # 2: NQ -> Q
        # 3: Q  -> Q
        df = pd.DataFrame(
            {
                "Status_2022": ["NQ", "Q", "NQ", "Q"],
                "Status_2023": ["NQ", "NQ", "Q", "Q"],
            }
        )

        # Apply row-wise just like you would in your pipeline
        result = df.apply(determine_status_change, axis=1, year_columns=year_columns)

        assert result.tolist() == [0, 1, 2, 3]


class Test_determine_threshold_by_year:

    def test_determine_threshold_by_year_basic(self):
        threshold_dict = {
            "2020_MFI": 80000,
            "2020_MOE": 500,
            "2021_MFI": 90000,
            "2021_MOE": 1000,
        }

        result_2020 = determine_threshold_by_year("2020", threshold_dict)
        result_2021 = determine_threshold_by_year("2021", threshold_dict)

        assert result_2020 == 80500.0
        assert result_2021 == 91000.0

    @pytest.mark.parametrize(
        "year, expected",
        [
            ("2020", 80500.0),
            ("2021", 91000.0),
        ],
    )
    def test_determine_threshold_by_year_param(self, year, expected):
        threshold_dict = {
            "2020_MFI": 80000,
            "2020_MOE": 500,
            "2021_MFI": 90000,
            "2021_MOE": 1000,
        }

        assert determine_threshold_by_year(year, threshold_dict) == expected

    def test_determine_threshold_by_year_missing_keys_raises(self):
        threshold_dict = {
            "2020_MFI": 80000,
            # missing 2020_MOE
        }

        with pytest.raises(TypeError):
            determine_threshold_by_year("2020", threshold_dict)

    def test_determine_threshold_by_year_float_values(self):
        threshold_dict = {
            "2020_MFI": 80000.5,
            "2020_MOE": 99.5,
        }

        result = determine_threshold_by_year("2020", threshold_dict)

        assert result == pytest.approx(80100.0)

    def test_determine_threshold_by_year_year_as_int_ok(self):
        threshold_dict = {"2020_MFI": 80000, "2020_MOE": 500}
        result = determine_threshold_by_year(2020, threshold_dict)
        assert result == 80500.0


class Test_get_last_year_city:

    @pytest.mark.parametrize(
        "values, expected",
        [
            # latest column non-null → return that
            ({"Y2019": "2019", "Y2020": "2020", "Y2021": "2021"}, "2021"),
            # latest is NaN, previous non-null → return previous
            ({"Y2019": "2019", "Y2020": "2020", "Y2021": np.nan}, "2020"),
            # only the first year is non-null
            ({"Y2019": "2019", "Y2020": np.nan, "Y2021": np.nan}, "2019"),
            # all are null → return "0"
            ({"Y2019": np.nan, "Y2020": np.nan, "Y2021": np.nan}, "0"),
        ],
    )
    def test_get_last_year_city_single_row(self, values, expected):
        year_columns = ["Y2019", "Y2020", "Y2021"]
        row = pd.Series(values)

        result = get_last_year_city(row, year_columns)

        assert result == expected

    def test_get_last_year_city_with_apply(self):
        year_columns = ["Y2019", "Y2020", "Y2021"]

        df = pd.DataFrame(
            {
                "GEO_ID": ["001", "002", "003", "004"],
                "Y2019": ["2019", "2019", np.nan,  np.nan],
                "Y2020": ["2020", np.nan,  "2020", np.nan],
                "Y2021": ["2021", np.nan,  np.nan, np.nan],
            }
        )

        results = df.apply(get_last_year_city, axis=1, year_columns=year_columns)

        # Row by row expectations:
        # 001: 2019, 2020, 2021   → "2021"
        # 002: 2019, NaN,  NaN    → "2019"
        # 003: NaN,  2020, NaN    → "2020"
        # 004: all NaN            → "0"
        assert results.tolist() == ["2021", "2019", "2020", "0"]

    def test_get_last_year_city_out_of_order_columns(self):
        """
        Document that get_last_year_city relies on the *order* of year_columns.
        When provided out of order, it will return the first non-null value
        in the REVERSED order of the list.
        """

        # Notice: columns intentionally OUT OF ORDER
        year_columns = ["Y2021", "Y2019", "Y2020"]

        row = pd.Series(
            {
                "Y2019": "2019",
                "Y2020": "2020",
                "Y2021": "2021",
            }
        )

        # reversed(year_columns) = ["Y2020", "Y2019", "Y2021"]
        # First non-null in that order is "2020"
        result = get_last_year_city(row, year_columns)

        assert result == "2020"


class Test_get_last_year_tract: 

    def test_get_last_year_tract_with_apply(self):
        year_columns = ["2019_QCT_Status", "2020_QCT_Status", "2021_QCT_Status"]

        df = pd.DataFrame(
            {
                "GEO_ID": ["NY001", "NY002", "NY003", "NY004"],
                "2019_QCT_Status": ["Q", "NQ", "Q",  "NQ"],
                "2020_QCT_Status": ["NQ", "Q",  "NQ", "NQ"],
                "2021_QCT_Status": ["NQ", "NQ",  "Q", "NQ"],
            }
        )

        results = df.apply(get_last_year_tract, axis=1, year_columns=year_columns)

        # Row by row expectations:
        # 001: Q, NQ, NQ          → "2019"
        # 002: NQ, Q,  NQ         → "2020"  
        # 003: Q,  NQ, Q          → "2021"
        # 004: all NQ             → "0"

        assert results.tolist() == ["2019", "2020", "2021", "0"]

    @pytest.mark.parametrize(
        "values, expected",
        [
            # latest column Q
            ({"2019_QCT_Status": "Q", "2020_QCT_Status": "NQ", "2021_QCT_Status": "Q"}, "2021"),
            # latest is NQ, previous Q → return previous
            ({"2019_QCT_Status": "NQ", "2020_QCT_Status": "Q", "2021_QCT_Status": "NQ"}, "2020"),
            # only the first year is Q
            ({"2019_QCT_Status": "Q", "2020_QCT_Status": "NQ", "2021_QCT_Status": "NQ"}, "2019"),
            # all are NQ → return "0"
            ({"2019_QCT_Status": "NQ", "2020_QCT_Status": "NQ", "2021_QCT_Status": "NQ"}, "0"),
        ],
    )
    def test_get_last_year_tract_single_row(self, values, expected):
        year_columns = ["2019_QCT_Status", "2020_QCT_Status", "2021_QCT_Status"]
        row = pd.Series(values)

        result = get_last_year_tract(row, year_columns)

        assert result == expected   


class Test_shpo_coding:

    @pytest.mark.parametrize(
        "last_year, year_prefixes, expected",
        [
            ("0", ["2021", "2022", "2023"], "0"),   # does not qualify
            ("2021", ["2021", "2022", "2023"], "1"),# qualifies but will expire
            ("2022", ["2021", "2022", "2023"], "1"),# also "will expire"
            ("2023", ["2021", "2022", "2023"], "2"),# current year ⇒ fully qualifies
            ("2018", ["2021", "2022", "2023"], "1"),# earlier than known list ⇒ "1"
        ],
    )
    def test_shpo_coding(self, last_year, year_prefixes, expected):
        assert shpo_coding(last_year, year_prefixes) == expected