#!/usr/bin/env python3
"""
Local smoke test for the Streamlit app (no Snowflake needed).

Builds the marts in DuckDB (via validate_models_local), fakes `snowflake.snowpark.context.get_active_session`
so the app's SQL runs against DuckDB, then drives every page and several filter combinations with Streamlit's
AppTest and fails on any exception.

    pip install streamlit altair duckdb sqlglot jinja2 pyyaml
    python scripts/smoke_test_streamlit.py
"""
import contextlib
import io
import sys
import types
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import validate_models_local as v  # noqa: E402

# ---- build marts in DuckDB (keep the connection) ----------------------------------------------
_orig_connect, holder = duckdb.connect, {}


def _grab(*a, **k):
    holder["con"] = _orig_connect(*a, **k)
    return holder["con"]


duckdb.connect = _grab
sys.argv = ["x", "--batches", "1", "2"]
with contextlib.redirect_stdout(io.StringIO()):
    try:
        v.main()
    except SystemExit as e:
        assert e.code == 0, "model validation failed - fix that first"
con = holder["con"]


# ---- fake Snowpark session ---------------------------------------------------------------------
class _Result:
    def __init__(self, df):
        self._df = df

    def to_pandas(self):
        df = self._df.copy()
        df.columns = [c.upper() for c in df.columns]      # Snowflake returns upper-case column names
        return df


class _Session:
    def sql(self, q):
        return _Result(con.cursor().execute(q.replace("RETAIL360.MARTS.", "MARTS.")).df())


for name in ("snowflake", "snowflake.snowpark", "snowflake.snowpark.context"):
    sys.modules[name] = types.ModuleType(name)
sys.modules["snowflake.snowpark.context"].get_active_session = lambda: _Session()

from streamlit.testing.v1 import AppTest  # noqa: E402

APP = str(ROOT / "streamlit" / "streamlit_app.py")
PAGES = ["Customer 360", "Sales & Revenue", "Inventory Monitoring", "Promotion Impact"]
failures = 0


def run(label, setup=None):
    global failures
    at = AppTest.from_file(APP, default_timeout=120).run()
    if setup:
        setup(at)
        at.run()
    if at.exception:
        failures += 1
        print(f"  FAIL  {label}: {at.exception[0].value}")
    else:
        print(f"  PASS  {label}  (metrics={len(at.metric)}, dataframes={len(at.dataframe)}, charts={len(at.get('arrow_vega_lite_chart'))})")
    return at


print("Pages")
for p in PAGES:
    run(p, lambda at, p=p: at.sidebar.radio[0].set_value(p))

print("Filters")
for p in PAGES:
    def f(at, p=p):
        at.sidebar.radio[0].set_value(p)
        at.sidebar.multiselect[0].set_value(["Electronics", "Fashion"])    # category
        at.sidebar.multiselect[1].set_value(["Gold"])                      # loyalty tier
    run(f"{p} | category=Electronics,Fashion + tier=Gold", f)

at = AppTest.from_file(APP, default_timeout=120).run()
promo_opts = list(at.sidebar.selectbox[0].options)
for opt in (promo_opts[1], promo_opts[2], promo_opts[3]):
    def f(at, opt=opt):
        at.sidebar.selectbox[0].set_value(opt)
    for p in ("Sales & Revenue", "Promotion Impact"):
        run(f"{p} | promotion={opt}", lambda at, p=p, f=f: (at.sidebar.radio[0].set_value(p), f(at)))

print(f"\n{'SMOKE TEST PASSED' if not failures else str(failures) + ' FAILURE(S)'}")
sys.exit(1 if failures else 0)
