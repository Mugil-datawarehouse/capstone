#!/usr/bin/env python3
"""
Local logic check for the dbt models (no Snowflake needed).

Loads the generated CSVs into DuckDB as the RAW tables, renders every dbt model's Jinja with the project's own
macros and vars, transpiles Snowflake SQL -> DuckDB with sqlglot, runs the models in dependency order, then runs
the generic tests (unique / not_null / accepted_values / relationships / accepted_range) and the custom tests in
dbt_retail360/tests.  It is a developer safety net, NOT a replacement for `dbt build` on Snowflake.

    pip install duckdb sqlglot jinja2 pyyaml
    python scripts/validate_models_local.py [--batches 1 2]
"""
import argparse
import re
import sys
from pathlib import Path

import duckdb
import jinja2
import sqlglot
import yaml

ROOT = Path(__file__).resolve().parents[1]
DBT = ROOT / "dbt_retail360"
LAYERS = {"staging": "STAGING", "intermediate": "INTERMEDIATE", "marts": "MARTS"}


def load_raw(con, batches):
    for s in ("RAW", "STAGING", "INTERMEDIATE", "MARTS"):
        con.execute(f"create schema if not exists {s}")
    cols = {"customers": 6, "products": 6, "promotions": 6, "orders": 5, "order_items": 6}
    for ent in cols:
        parts = []
        for b in batches:
            f = ROOT / "data" / f"batch_{b:03d}" / f"{ent}_batch_{b:03d}.csv"
            parts.append(
                f"select *, '{f.name}' as _source_file, row_number() over () as _source_row_number "
                f"from read_csv('{f.as_posix()}', header=true, all_varchar=true, "
                f"delim=',', quote='\"', escape='\"', nullstr='')")
        # row_number() over () on a single file is positional, same idea as METADATA$FILE_ROW_NUMBER
        con.execute(f"create or replace table RAW.{ent} as " + " union all ".join(parts))
        con.execute(f"alter table RAW.{ent} add column _loaded_at timestamp default current_timestamp")


def make_env(config, vars_):
    refs = {}

    def ref(name):
        return refs[name]

    def source(src, tbl):
        return f"RAW.{tbl}"

    _missing = object()

    def var(name, default=_missing):
        if name in vars_:
            return vars_[name]
        if default is _missing:
            raise KeyError(f"var {name} not defined")
        return default

    env = jinja2.Environment(undefined=jinja2.StrictUndefined, extensions=["jinja2.ext.do"])
    # dbt `var('x', none)` style calls: jinja has no `none` literal conflict, 'none' works as None
    macros_src = (DBT / "macros" / "retail_helpers.sql").read_text(encoding="utf-8")
    g = {"ref": ref, "source": source, "var": var, "config": lambda **k: ""}
    env.globals.update(g)
    tmpl = env.from_string(macros_src + "{{ '' }}")
    mod = tmpl.make_module(vars=g)
    for n in ("latest_record", "standardize_order_status", "as_of_date", "loyalty_tier"):
        env.globals[n] = getattr(mod, n)
    return env, refs


def to_duckdb(sql):
    return sqlglot.transpile(sql, read="snowflake", write="duckdb")[0]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--batches", type=int, nargs="+", default=[1])
    a = ap.parse_args()

    project = yaml.safe_load((DBT / "dbt_project.yml").read_text(encoding="utf-8"))
    vars_ = dict(project["vars"])
    con = duckdb.connect()
    load_raw(con, a.batches)
    env, refs = make_env({}, vars_)

    # model order: staging -> intermediate -> marts, resolved by dependency
    models = {}
    for layer in LAYERS:
        for f in (DBT / "models" / layer).glob("*.sql"):
            models[f.stem] = (layer, f.read_text(encoding="utf-8"))
    for name in list(models):
        refs[name] = f"{LAYERS[models[name][0]]}.{name}"
    done, pending = set(), dict(models)
    while pending:
        progressed = False
        for name, (layer, text) in list(pending.items()):
            deps = set(re.findall(r"ref\('([\w]+)'\)", text))
            if deps <= done:
                sql = env.from_string(text).render()
                con.execute(f"create or replace table {LAYERS[layer]}.{name} as {to_duckdb(sql)}")
                n = con.execute(f"select count(*) from {LAYERS[layer]}.{name}").fetchone()[0]
                print(f"  built {LAYERS[layer]}.{name:<28} {n:>8,} rows")
                done.add(name)
                del pending[name]
                progressed = True
        if not progressed:
            sys.exit(f"cannot resolve dependencies: {list(pending)}")

    failures = 0

    def check(label, sql):
        nonlocal failures
        bad = con.execute(sql).fetchone()[0]
        status = "PASS" if bad == 0 else f"FAIL ({bad})"
        if bad:
            failures += 1
        print(f"  {status:<10} {label}")

    print("\nGeneric tests (from the model YAML)")
    for f in (DBT / "models").rglob("_*.yml"):
        doc = yaml.safe_load(f.read_text(encoding="utf-8"))
        for m in doc.get("models", []):
            sch = LAYERS[models[m["name"]][0]]
            tbl = f"{sch}.{m['name']}"
            for t in m.get("data_tests", []):
                if isinstance(t, dict) and "dbt_utils.unique_combination_of_columns" in t:
                    cols = ", ".join(t["dbt_utils.unique_combination_of_columns"]["arguments"]["combination_of_columns"])
                    check(f"{m['name']} unique({cols})",
                          f"select count(*) from (select {cols} from {tbl} group by {cols} having count(*)>1)")
            for c in m.get("columns", []):
                col = c["name"]
                for t in c.get("data_tests", []):
                    tname, args = (t, {}) if isinstance(t, str) else next(iter(t.items()))
                    args = (args or {}).get("arguments", args or {})
                    lbl = f"{m['name']}.{col} {tname}"
                    if tname == "unique":
                        check(lbl, f"select count(*) from (select {col} from {tbl} group by {col} having count(*)>1)")
                    elif tname == "not_null":
                        check(lbl, f"select count(*) from {tbl} where {col} is null")
                    elif tname == "accepted_values":
                        vals = ",".join("'" + v.replace("'", "''") + "'" for v in args["values"])
                        check(lbl, f"select count(*) from {tbl} where {col} is not null and {col} not in ({vals})")
                    elif tname == "relationships":
                        to = re.match(r"ref\('(\w+)'\)", args["to"]).group(1)
                        check(f"{lbl} -> {to}.{args['field']}",
                              f"select count(*) from {tbl} where {col} is not null and {col} not in "
                              f"(select {args['field']} from {refs[to]})")
                    elif tname == "dbt_utils.accepted_range":
                        cond = []
                        inc = args.get("inclusive", True)
                        if "min_value" in args:
                            cond.append(f"{col} {'<' if inc else '<='} {args['min_value']}")
                        if "max_value" in args:
                            cond.append(f"{col} {'>' if inc else '>='} {args['max_value']}")
                        check(lbl, f"select count(*) from {tbl} where {col} is not null and ({' or '.join(cond)})")

    print("\nCustom business-rule tests (dbt_retail360/tests)")
    for f in sorted((DBT / "tests").glob("*.sql")):
        sql = to_duckdb(env.from_string(f.read_text(encoding="utf-8")).render())
        check(f.stem, f"select count(*) from ({sql})")

    print(f"\n{'ALL CHECKS PASSED' if not failures else str(failures) + ' CHECK(S) FAILED'}")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
