# Tests

This directory contains the pytest test suite for the QCT Data Processing pipeline.

---

## Running Tests

Run the full suite from the project root:

```bash
pytest tests/
```

Run a specific test file:

```bash
pytest tests/test_value_column_processing.py
```

Run a specific test class or function:

```bash
pytest tests/test_acs_data_processing_pure.py::TestTransformTractDf
pytest tests/test_acs_data_processing_pure.py::TestTransformTractDf::test_threshold_boundary_is_not_qualifying_when_equal
```

Run with verbose output to see each test name:

```bash
pytest tests/ -v
```

**Environment:** The `data_eng` conda environment has all required packages. Activate it before running tests or use `conda run -n data_eng pytest tests/`.

---

## Test Organization: Pure vs. IO

Test files are split into **pure** and **IO** variants for each module:

| Pattern | What it tests | Speed | Side effects |
|---------|--------------|-------|--------------|
| `test_*_pure.py` | Transform functions only — accepts DataFrames, returns DataFrames | Fast | None (no disk access) |
| `test_*_io.py` | File-reading and file-writing wrappers | Slower | Reads/writes to `tmp_path` |

**Why the split?** Pure functions are the core logic; they're fast to test exhaustively with parametrize and edge-case inputs. IO wrappers are tested separately and use `monkeypatch` to stub out the pure transforms, keeping IO tests focused on file plumbing rather than re-testing transformation correctness.

---

## Test File Index

| File | Module under test | What's covered |
|------|------------------|----------------|
| `test_acs_data_processing_pure.py` | `acs_data_processing.py` | City and tract DataFrame cleaning, special ACS marker handling, threshold boundary, name extraction |
| `test_acs_data_processing_io.py` | `acs_data_processing.py` | `process_city_data` and `process_tract_data_multi` file I/O, output naming, keep_all pass-through |
| `test_value_column_processing.py` | `value_column_processing.py` | All shared utility functions: threshold calculation, SHPO coding, status-change codes, last-qualifying-year retrieval, year arithmetic |
| `test_value_column_processing_io.py` | `value_column_processing.py` | `load_and_combine_csv_files` outer join behavior, `save_dataframe_remove_existing` create/overwrite |
| `test_csv_combining_process_pure.py` | `csv_combining_process.py` | Tract and city combined-status transforms: output columns, Name consolidation, forward-fill (no backfill) for missing years |
| `test_csv_combining_processing_io.py` | `csv_combining_process.py` | `combine_yearly_status_files` orchestration (wiring of load → transform → save), backwards-compat wrapper delegation |
| `test_reference_table_creation_pure.py` | `reference_table_creation.py` | Column renaming helpers, `add_layer_qualifying_status_column` (last-3-years rule), `add_status_change_column` (last-4-years, all 5 labels) |

---

## Key Fixtures and Patterns

**`tmp_path`** (built-in pytest fixture) — provides a temporary directory unique to each test. IO tests write all input/output files here so nothing is left behind after the run.

**`monkeypatch`** (built-in pytest fixture) — used in IO tests to stub out pure transforms (e.g. `monkeypatch.setattr(acs, "transform_city_df", fake_fn)`). This keeps IO tests focused on plumbing rather than re-testing transformation logic.

**`@pytest.mark.parametrize`** — used heavily in `test_value_column_processing.py` and `test_acs_data_processing_pure.py` to cover multiple input/output combinations in a single test function.

---

## Known Issues / Warnings

**pandas FutureWarning** — `csv_combining_process.py` produces a deprecation warning about `replace` downcasting behavior in newer versions of pandas. This is a library-level change; the `.infer_objects(copy=False)` call suppresses the behavior change but the warning itself remains until the `replace` call is rewritten. Tests pass; this is informational only.
