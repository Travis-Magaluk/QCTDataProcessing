"""
test_acs_data_processing_io — IO-wrapper tests for acs_data_processing.py.

Tests the file-reading and file-writing behavior of the IO wrappers using
tmp_path fixtures and monkeypatching of the underlying pure transforms.

Coverage:
  TestProcessCityData         — writes one output CSV per year with correct naming convention,
                                passes keep_all through to transform, output matches
                                transform_city_df applied to the same raw file.
  TestProcessTractDataMulti   — raises FileNotFoundError for missing input, writes output
                                and matches transform_tract_df, calls get_threshold_for_year
                                once per year in order.
"""
import pandas as pd
import pytest
from pandas.testing import assert_frame_equal

import Helpers.acs_data_processing as acs


class TestProcessCityData:
    def test_process_city_data_writes_one_file_per_year(self, tmp_path, monkeypatch):
        years = ["2021", "2022"]
        input_dir = tmp_path / "raw"
        output_dir = tmp_path / "out"
        input_dir.mkdir()
        output_dir.mkdir()

        # Create minimal raw inputs with required columns.
        # We include a dummy "metadata row" + one city row so transform can run if needed.
        for year in years:
            in_file = input_dir / f"ACSST5Y{year}.S1701-Data.csv"
            pd.DataFrame(
                {
                    "GEO_ID": ["META", "1400000US50001000100"],
                    "NAME": ["Metadata row", "Albany city, New York"],
                    "S1701_C01_001E": ["0", "100"],
                    "S1701_C03_001E": ["0", "10"],
                    "S1701_C03_001M": ["0", "6"],
                }
            ).to_csv(in_file, index=False)

        # Stub transform_city_df so this test focuses on IO plumbing, not transformation logic.
        def fake_transform_city_df(raw_df: pd.DataFrame, keep_all: bool) -> pd.DataFrame:
            return pd.DataFrame({"GEO_ID": ["X"], "NAME": ["Stub"], "Total": [999.0]})

        monkeypatch.setattr(acs, "transform_city_df", fake_transform_city_df)

        acs.process_city_data(
            years=years,
            input_dir=str(input_dir),
            output_dir=str(output_dir),
            output_prefix="City",
            keep_all=False,
        )

        # Assert outputs created
        for year in years:
            out_file = output_dir / f"City_{year}.csv"
            assert out_file.exists()

            out_df = pd.read_csv(out_file)
            assert out_df["GEO_ID"].tolist() == ["X"]
            assert out_df["NAME"].tolist() == ["Stub"]
            assert out_df["Total"].tolist() == [999.0]

    def test_process_city_data_passes_keep_all_through_to_transform(self, tmp_path, monkeypatch):
        year = "2022"
        input_dir = tmp_path / "raw"
        output_dir = tmp_path / "out"
        input_dir.mkdir()
        output_dir.mkdir()

        in_file = input_dir / f"ACSST5Y{year}.S1701-Data.csv"
        pd.DataFrame(
            {
                "GEO_ID": ["META", "1400000US50001000100"],
                "NAME": ["Metadata row", "Albany city, New York"],
                "S1701_C01_001E": ["0", "100"],
                "S1701_C03_001E": ["0", "10"],
                "S1701_C03_001M": ["0", "6"],
            }
        ).to_csv(in_file, index=False)

        calls = []

        def fake_transform_city_df(raw_df: pd.DataFrame, keep_all: bool) -> pd.DataFrame:
            calls.append(keep_all)
            return pd.DataFrame({"GEO_ID": ["X"], "NAME": ["Stub"], "Total": [1.0]})

        monkeypatch.setattr(acs, "transform_city_df", fake_transform_city_df)

        acs.process_city_data(
            years=[year],
            input_dir=str(input_dir),
            output_dir=str(output_dir),
            output_prefix="City",
            keep_all=True,
        )

        assert calls == [True]

    def test_process_city_data_output_matches_transform_city_df(self, tmp_path):
        # Arrange
        input_dir = tmp_path / "raw"
        output_dir = tmp_path / "out"
        input_dir.mkdir()
        output_dir.mkdir()

        years = ["2022"]
        output_prefix = "City"
        keep_all = False
        year = "2022"

        in_file = input_dir / f"ACSST5Y{year}.S1701-Data.csv"

        raw_df = pd.DataFrame(
            {
                "GEO_ID": ["META", "USNY1", "USNY2"],
                "NAME": ["Metadata row", "Alpha city, NY", "Beta city, NY"],
                "S1701_C01_001E": ["0", "999999", "50000"],
                "S1701_C03_001E": ["0", "10.0", "10.0"],
                "S1701_C03_001M": ["0", "5.5", "5.49"],  # Alpha total 15.5 keep; Beta 15.49 drop
            }
        )
        raw_df.to_csv(in_file, index=False)

        # What we *expect* the IO wrapper to write:
        expected = acs.transform_city_df(raw_df, keep_all=keep_all)

        # Act
        acs.process_city_data(
            years=years,
            input_dir=str(input_dir),
            output_dir=str(output_dir),
            output_prefix=output_prefix,
            keep_all=keep_all,
        )

        # Read what was written and compare
        out_file = output_dir / f"{output_prefix}_{year}.csv"
        actual = pd.read_csv(out_file)

        # Normalize ordering and index (usually not needed here, but good habit)
        expected = expected.sort_values("GEO_ID").reset_index(drop=True)
        actual = actual.sort_values("GEO_ID").reset_index(drop=True)

        assert_frame_equal(actual, expected)


class TestProcessTractDataMulti:
    def test_raises_file_not_found_when_input_missing(self, tmp_path):
        input_dir = tmp_path / "raw"
        output_dir = tmp_path / "out"
        input_dir.mkdir()
        output_dir.mkdir()

        with pytest.raises(FileNotFoundError):
            acs.process_tract_data_multi(
                years=["2022"],
                input_dir=str(input_dir),
                output_dir=str(output_dir),
                threshold_dict={"2022_MFI": 80000, "2022_MOE": 500},
            )

    def test_writes_output_and_matches_transform_tract_df(self, tmp_path, monkeypatch):
        input_dir = tmp_path / "raw"
        output_dir = tmp_path / "out"
        input_dir.mkdir()
        output_dir.mkdir()

        year = "2022"
        input_file = input_dir / f"ACSDT5Y{year}.B19113-Data.csv"
        output_file = output_dir / f"Tracts-{year}.csv"

        # Create a tiny raw ACS-like input with a metadata row (row 0) that should be dropped.
        raw_df = pd.DataFrame(
            {
                "GEO_ID": ["META", "1400000US50001000100", "1400000US50001000200", "1400000US50001000300"],
                "NAME": [
                    "Metadata row",
                    "Census Tract 1, Windham County, Vermont",   # keep
                    "Some Place, Vermont",                       # drop (not a tract)
                    "Census Tract 2, Windham County, Vermont",   # keep
                ],
                "B19113_001E": ["0", "50000", "60000", "250,000+"],  # includes special value
                "B19113_001M": ["0", "1000", "2000", "***"],         # includes special marker
                "EXTRA": ["x", "y", "z", "w"],
            }
        )
        raw_df.to_csv(input_file, index=False)

        # Force a known threshold so the test doesn't depend on dp.determine_threshold_by_year here.
        monkeypatch.setattr(acs, "get_threshold_for_year", lambda y, d: 60000.0)

        # Act
        acs.process_tract_data_multi(
            years=[year],
            input_dir=str(input_dir),
            output_dir=str(output_dir),
            threshold_dict={"ignored": 1},
        )

        assert output_file.exists()

        # Load actual output
        actual = pd.read_csv(output_file)

        # Build expected output using the same raw file read path as the wrapper uses
        raw_loaded = pd.read_csv(input_file)
        expected_df = acs.transform_tract_df(raw_loaded, threshold=60000.0)

        # IMPORTANT: round-trip expected through CSV read to align dtype inference with `actual`
        expected_path = tmp_path / "expected.csv"
        expected_df.to_csv(expected_path, index=False)
        expected = pd.read_csv(expected_path)

        # Compare (dtype differences can still happen across environments; check_dtype=False keeps this robust)
        assert_frame_equal(actual, expected, check_dtype=False)

    def test_calls_get_threshold_for_each_year_and_writes_each_output(self, tmp_path, monkeypatch):
        input_dir = tmp_path / "raw"
        output_dir = tmp_path / "out"
        input_dir.mkdir()
        output_dir.mkdir()

        years = ["2021", "2022"]

        # Create input files for both years
        for year in years:
            input_file = input_dir / f"ACSDT5Y{year}.B19113-Data.csv"
            pd.DataFrame(
                {
                    "GEO_ID": ["META", "1"],
                    "NAME": ["Metadata row", "Census Tract 1, X"],
                    "B19113_001E": ["0", "50000"],
                    "B19113_001M": ["0", "0"],
                }
            ).to_csv(input_file, index=False)

        # Track calls
        calls = []

        def fake_get_threshold_for_year(year, threshold_dict):
            calls.append(year)
            return 999999.0

        monkeypatch.setattr(acs, "get_threshold_for_year", fake_get_threshold_for_year)

        # Act
        acs.process_tract_data_multi(
            years=years,
            input_dir=str(input_dir),
            output_dir=str(output_dir),
            threshold_dict={"doesnt": "matter"},
        )

        # Assert threshold called once per year, in order
        assert calls == years

        # Assert output files exist
        for year in years:
            assert (output_dir / f"Tracts-{year}.csv").exists()

