import pandas as pd

import Helpers.csv_combining_process_refactor as ccp


class TestCensusTractDataProcessingIO:
    def test_census_tract_data_processing_wires_components(self, monkeypatch, tmp_path):
        year_prefixes = ["2021", "2022"]
        input_directory = "some/prefix/Tracts-"
        output_file = tmp_path / "out_tracts.csv"

        fake_merged = pd.DataFrame(
            {
                "GEO_ID": ["t1"],
                "NAME": ["Census Tract 1, X County"],
                "QCT_Status": ["Q"],
                "QCT_Status_dup1": ["Q"],
            }
        )

        fake_transformed = pd.DataFrame(
            {
                "GEO_ID": ["t1"],
                "NAME": ["Census Tract 1, X County"],
                "Year_Published": ["2024"],
                "Last_Year": ["2022"],
                "Qualification_Code": ["2"],
                "Qualifies_Until": ["2027"],
                "Status_Change": [3],
            }
        )

        calls = {"load": 0, "transform": 0, "save": 0}

        def fake_load_and_combine_csv_files(*, year_prefixes, input_directory, is_city):
            calls["load"] += 1
            assert year_prefixes == ["2021", "2022"]
            assert input_directory == "some/prefix/Tracts-"
            assert is_city is False
            return fake_merged

        def fake_transform(merged_df, year_prefixes):
            calls["transform"] += 1
            # ensure we pass through the merged dataframe
            assert merged_df is fake_merged
            assert year_prefixes == ["2021", "2022"]
            return fake_transformed

        def fake_save_dataframe_remove_existing(*, dataframe, output_file):
            calls["save"] += 1
            assert dataframe is fake_transformed
            assert output_file == str(output_file_path)
            return dataframe

        # NOTE: careful: tmp_path / "out_tracts.csv" gives a Path; your function passes a string to dp.save...
        output_file_path = output_file

        monkeypatch.setattr(ccp.dp, "load_and_combine_csv_files", fake_load_and_combine_csv_files)
        monkeypatch.setattr(ccp, "transform_combined_tract_status_df", fake_transform)

        def fake_save(*, dataframe, output_file):
            calls["save"] += 1
            assert_frame = dataframe
            assert isinstance(output_file, str)
            return assert_frame

        monkeypatch.setattr(ccp.dp, "save_dataframe_remove_existing", fake_save)

        out = ccp.census_tract_data_processing(
            year_prefixes=year_prefixes,
            input_directory=input_directory,
            output_file=str(output_file_path),
        )

        assert calls == {"load": 1, "transform": 1, "save": 1}
        assert out is fake_transformed


class TestMergeCsvFilesKeepStatusOnlyIO:
    def test_merge_csv_files_keep_status_only_wires_components(self, monkeypatch, tmp_path):
        year_prefixes = ["2021", "2022"]
        input_directory = "some/prefix/City-"
        output_file = tmp_path / "out_city.csv"

        fake_merged = pd.DataFrame(
            {
                "GEO_ID": ["c1"],
                "NAME": ["Alpha city"],
                "Qual_Year": ["2021"],
                "Qual_Year_dup1": ["2022"],
            }
        )

        fake_transformed = pd.DataFrame(
            {
                "GEO_ID": ["c1"],
                "NAME": ["Alpha city"],
                "Year_Published": ["2024"],
                "City_Last_Year": ["2022"],
                "City_Qualifies_Until": ["2027"],
                "City_SHPO_Code": ["2"],
                "City_Status_Change": [3],
                "City": [1],
            }
        )

        calls = {"load": 0, "transform": 0, "save": 0}

        def fake_load_and_combine_csv_files(*, year_prefixes, input_directory, is_city):
            calls["load"] += 1
            assert year_prefixes == ["2021", "2022"]
            assert input_directory == "some/prefix/City-"
            assert is_city is True
            return fake_merged

        def fake_transform(merged_df, year_prefixes):
            calls["transform"] += 1
            assert merged_df is fake_merged
            assert year_prefixes == ["2021", "2022"]
            return fake_transformed

        def fake_save(*, dataframe, output_file):
            calls["save"] += 1
            assert dataframe is fake_transformed
            assert isinstance(output_file, str)
            return dataframe

        monkeypatch.setattr(ccp.dp, "load_and_combine_csv_files", fake_load_and_combine_csv_files)
        monkeypatch.setattr(ccp, "transform_combined_city_status_df", fake_transform)
        monkeypatch.setattr(ccp.dp, "save_dataframe_remove_existing", fake_save)

        out = ccp.merge_csv_files_keep_status_only(
            year_prefixes=year_prefixes,
            input_directory=input_directory,
            output_file=str(output_file),
        )

        assert calls == {"load": 1, "transform": 1, "save": 1}
        assert out is fake_transformed

