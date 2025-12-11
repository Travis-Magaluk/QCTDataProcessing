import pandas as pd
import pytest

from Helpers.value_column_processing import (
    determine_status_change,
    add_x_years,
    shpo_coding,
    add_qual_year
)


def test_determine_status_change_all_paths():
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
def test_add_x_years(last_year, years_to_add, expected):
    assert add_x_years(last_year, years_to_add) == expected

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
def test_shpo_coding(last_year, year_prefixes, expected):
    assert shpo_coding(last_year, year_prefixes) == expected


def test_add_qual_year():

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