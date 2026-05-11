"""
test_csv_combining_processing_io — IO-orchestration tests for csv_combining_process.py.

Verifies that combine_yearly_status_files correctly wires together load,
transform, and save calls. All heavy dependencies are monkeypatched so
tests remain fast and focused on orchestration logic.

Coverage:
  TestCombineYearlyStatusFilesIO
      — tract path: correct is_city=False routing, load/transform/save call
        counts, return value, city transform NOT called.
      — city path: correct is_city=True routing, load/transform/save call
        counts, return value, tract transform NOT called.
  TestWrapperAliasIO
      — census_tract_data_processing delegates to combine_yearly_status_files
        with is_city=False and correct arguments (backwards-compat wrapper).
"""
import pandas as pd
import Helpers.csv_combining_process as ccp


class TestCombineYearlyStatusFilesIO:
    def test_combine_yearly_status_files_tract_path_wires_components(self, monkeypatch, tmp_path):
        year_prefixes = ["2021", "2022"]
        input_directory = "some/prefix/Tracts-"
        expected_output_file = str(tmp_path / "out_tracts.csv")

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

        calls = {"load": 0, "transform_tract": 0, "transform_city": 0, "save": 0}

        def fake_load_and_combine_csv_files(*, year_prefixes, input_directory, is_city):
            calls["load"] += 1
            assert year_prefixes == ["2021", "2022"]
            assert input_directory == "some/prefix/Tracts-"
            assert is_city is False
            return fake_merged

        def fake_transform_tract(merged_df, year_prefixes):
            calls["transform_tract"] += 1
            assert merged_df is fake_merged
            assert year_prefixes == ["2021", "2022"]
            return fake_transformed

        def fake_transform_city(*args, **kwargs):
            # Should not be called in tract path
            calls["transform_city"] += 1
            raise AssertionError("City transform should not be called when is_city=False")

        def fake_save(*, dataframe, output_file):
            calls["save"] += 1
            assert dataframe is fake_transformed
            assert output_file == expected_output_file  # verify pass-through
            assert isinstance(output_file, str)
            return dataframe

        monkeypatch.setattr(ccp.dp, "load_and_combine_csv_files", fake_load_and_combine_csv_files)
        monkeypatch.setattr(ccp, "transform_combined_tract_status_df", fake_transform_tract)
        monkeypatch.setattr(ccp, "transform_combined_city_status_df", fake_transform_city)
        monkeypatch.setattr(ccp.dp, "save_dataframe_remove_existing", fake_save)

        out = ccp.combine_yearly_status_files(
            year_prefixes=year_prefixes,
            input_directory=input_directory,
            output_file=expected_output_file,
            is_city=False,
        )

        assert calls == {"load": 1, "transform_tract": 1, "transform_city": 0, "save": 1}
        assert out is fake_transformed

    def test_combine_yearly_status_files_city_path_wires_components(self, monkeypatch, tmp_path):
        year_prefixes = ["2021", "2022"]
        input_directory = "some/prefix/City-"
        expected_output_file = str(tmp_path / "out_city.csv")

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

        calls = {"load": 0, "transform_tract": 0, "transform_city": 0, "save": 0}

        def fake_load_and_combine_csv_files(*, year_prefixes, input_directory, is_city):
            calls["load"] += 1
            assert year_prefixes == ["2021", "2022"]
            assert input_directory == "some/prefix/City-"
            assert is_city is True
            return fake_merged

        def fake_transform_city(merged_df, year_prefixes):
            calls["transform_city"] += 1
            assert merged_df is fake_merged
            assert year_prefixes == ["2021", "2022"]
            return fake_transformed

        def fake_transform_tract(*args, **kwargs):
            # Should not be called in city path
            calls["transform_tract"] += 1
            raise AssertionError("Tract transform should not be called when is_city=True")

        def fake_save(*, dataframe, output_file):
            calls["save"] += 1
            assert dataframe is fake_transformed
            assert output_file == expected_output_file  # verify pass-through
            assert isinstance(output_file, str)
            return dataframe

        monkeypatch.setattr(ccp.dp, "load_and_combine_csv_files", fake_load_and_combine_csv_files)
        monkeypatch.setattr(ccp, "transform_combined_city_status_df", fake_transform_city)
        monkeypatch.setattr(ccp, "transform_combined_tract_status_df", fake_transform_tract)
        monkeypatch.setattr(ccp.dp, "save_dataframe_remove_existing", fake_save)

        out = ccp.combine_yearly_status_files(
            year_prefixes=year_prefixes,
            input_directory=input_directory,
            output_file=expected_output_file,
            is_city=True,
        )

        assert calls == {"load": 1, "transform_tract": 0, "transform_city": 1, "save": 1}
        assert out is fake_transformed


class TestWrapperAliasIO:
    def test_census_tract_data_processing_delegates_to_combine(self, monkeypatch, tmp_path):
        year_prefixes = ["2021", "2022"]
        input_directory = "some/prefix/Tracts-"
        expected_output_file = str(tmp_path / "out_tracts.csv")

        calls = {"combine": 0}

        def fake_combine(*, year_prefixes, input_directory, output_file, is_city):
            calls["combine"] += 1
            assert year_prefixes == ["2021", "2022"]
            assert input_directory == "some/prefix/Tracts-"
            assert output_file == expected_output_file  # verify pass-through
            assert is_city is False
            return pd.DataFrame({"ok": [1]})

        monkeypatch.setattr(ccp, "combine_yearly_status_files", fake_combine)

        out = ccp.census_tract_data_processing(
            year_prefixes=year_prefixes,
            input_directory=input_directory,
            output_file=expected_output_file,
        )

        assert calls == {"combine": 1}
        assert list(out.columns) == ["ok"]
