import pandas as pd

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

