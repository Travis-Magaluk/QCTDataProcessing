import pandas as pd
from pandas.testing import assert_frame_equal

import Helpers.acs_data_processing_refactor as acs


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

        assert_frame_equal(actual, expected, check_dtype=False)
