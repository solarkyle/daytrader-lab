"""bars_schema must stay in lock-step with engine/schema.py."""
import importlib.util
from datetime import datetime
from pathlib import Path

import polars as pl

import bars_schema as bs

ENGINE_SCHEMA_PY = Path(__file__).resolve().parents[2] / "engine" / "schema.py"


def _load_engine_schema():
    import sys
    spec = importlib.util.spec_from_file_location("engine_schema", ENGINE_SCHEMA_PY)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["engine_schema"] = mod          # dataclasses needs this
    spec.loader.exec_module(mod)
    return mod


def test_matches_engine_bar_schema():
    eng = _load_engine_schema()
    expected = {k: v for k, v in eng.BAR_SCHEMA.items() if k != "halted"}
    assert bs.BAR_SCHEMA == expected
    assert bs.BAR_COLUMNS == list(expected)


def test_engine_normalize_accepts_our_output():
    eng = _load_engine_schema()
    df = pl.DataFrame({
        "ticker": ["XXXX"], "ts": [datetime(2024, 1, 2, 9, 30)],
        "open": [1.0], "high": [1.2], "low": [0.9], "close": [1.1],
        "volume": [1000.0],
    })
    out = eng.normalize_bars(bs.finalize_bars(df))
    assert out.height == 1
    assert out["rth"][0] is True and out["halted"][0] is False


def test_epoch_ns_to_et_winter_and_summer():
    # 2024-01-02 14:30:00 UTC == 09:30 ET (EST); 2024-07-02 13:30 UTC == 09:30 EDT
    winter_ns = 1704205800 * 10**9
    summer_ns = 1719927000 * 10**9
    df = pl.DataFrame({"w": [winter_ns, summer_ns]}).with_columns(
        bs.et_naive_from_epoch_ns(pl.col("w")).alias("ts"))
    assert df["ts"].to_list() == [datetime(2024, 1, 2, 9, 30),
                                  datetime(2024, 7, 2, 9, 30)]
    assert df.schema["ts"] == pl.Datetime("us")


def test_utc_string_to_et():
    df = pl.DataFrame({"t": ["2024-01-02T14:30:00Z", "2024-07-02T13:30:00Z"]})
    df = df.with_columns(bs.et_naive_from_utc_string(pl.col("t")).alias("ts"))
    assert df["ts"].to_list() == [datetime(2024, 1, 2, 9, 30),
                                  datetime(2024, 7, 2, 9, 30)]


def test_finalize_sorts_dedupes_casts():
    df = pl.DataFrame({
        "ticker": ["B", "A", "A"],
        "ts": [datetime(2024, 1, 2, 9, 31)] * 2 + [datetime(2024, 1, 2, 9, 31)],
        "open": [1, 2, 2], "high": [1, 2, 2], "low": [1, 2, 2],
        "close": [1, 2, 2], "volume": [10, 20, 20],
    })
    out = bs.finalize_bars(df)
    assert out.height == 2                       # dup (A, ts) collapsed
    assert out["ticker"].to_list() == ["A", "B"]  # sorted
    assert out.schema == pl.Schema(bs.BAR_SCHEMA)


def test_write_day_parquet_refuses_empty(tmp_path):
    import pytest
    with pytest.raises(ValueError):
        bs.write_day_parquet(bs.empty_bars(), tmp_path / "x.parquet")
