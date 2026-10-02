"""The project's check: the parser against hand labels, and the headline numbers recomputed from the raw files in SQL.

    ./venv/bin/python check.py

1. Distribution parser, development labels (tests/distribution_labels.csv, 40 events read by hand while the rules
   were written): every one must get the right class and the right set of states ("*" in a label: a long list,
   so only the class is checked).
2. Distribution parser, two holdouts of 30 random events each, never used to change the rules: the scores are reported,
   and the check fails if either falls below the 26/30 it scored. Holdout 1 (tests/distribution_holdout.csv) was
   labelled when the rules were first frozen. A later look found that space-separated code lists ("CT FL GA IN MA")
   lost the codes that are also words; that was fixed, so holdout 1 was no longer blind, and holdout 2
   (tests/distribution_holdout2.csv) was drawn and labelled from the text alone after the fix.
3. DuckDB reads the raw openFDA JSON directly, without pandas or clean.py, and recomputes the row, recall and event
   counts, the date problems, and the days from initiation to classification per event. Every one must equal results/.
"""
from pathlib import Path

import duckdb
import pandas as pd

from clean import classify_distribution

HERE = Path(__file__).parent
R = HERE / "results"
HOLDOUT_SCORE = 26


def score(labels, ev):
    misses = []
    for _, row in pd.read_csv(labels, dtype=str, keep_default_na=False).iterrows():
        text = ev.loc[row["event_id"], "distribution"]
        cls, states = classify_distribution(text)
        want = row["expected_states"]                       # "*": long list, only the class is checked
        if cls != row["expected_class"] or (want != "*" and states != set(want.split())):
            misses.append(f'{row["event_id"]}: {text[:70]!r} -> {cls} {" ".join(sorted(states))}; '
                          f'expected {row["expected_class"]} {row["expected_states"]}')
    return misses


def main():
    d = pd.read_parquet(HERE / "data" / "recalls.parquet")
    ev = d.sort_values("recall_number").groupby("event_id").first()
    dev = score(HERE / "tests" / "distribution_labels.csv", ev)
    assert not dev, "\n".join(dev)
    hold = score(HERE / "tests" / "distribution_holdout.csv", ev)
    hold2 = score(HERE / "tests" / "distribution_holdout2.csv", ev)
    assert 30 - len(hold) >= HOLDOUT_SCORE and 30 - len(hold2) >= HOLDOUT_SCORE, "\n".join(hold + hold2)

    con = duckdb.connect()
    con.execute("CREATE TABLE raw AS " + " UNION ALL ".join(
        f"""SELECT '{k}' AS product_type, unnest(results, recursive := false) AS r
              FROM read_json('{HERE}/data/raw/{k}.json', maximum_object_size = 1000000000,
                             columns = {{results: 'JSON[]'}})""" for k in ["food", "drug", "device"]))
    con.execute("""CREATE TABLE t AS
        SELECT product_type, r->>'recall_number' AS recall_number, r->>'event_id' AS event_id, r->>'classification' AS classification,
               try_strptime(r->>'recall_initiation_date', '%Y%m%d') AS initiated,
               try_strptime(r->>'center_classification_date', '%Y%m%d') AS classified,
               try_strptime(r->>'report_date', '%Y%m%d') AS reported
          FROM raw""")
    con.execute("""CREATE TABLE t2 AS
        SELECT *, (initiated IS NULL OR classified IS NULL OR initiated < DATE '2000-01-01' OR classified < initiated
                   OR coalesce(reported < classified, false)) AS date_problem FROM t""")
    units = dict(con.execute("""SELECT 'product rows (records)', count(*) FROM t2 UNION ALL
                                SELECT 'recall numbers', count(DISTINCT recall_number) FROM t2 UNION ALL
                                SELECT 'recall events', count(DISTINCT event_id) FROM t2 UNION ALL
                                SELECT 'rows with a date problem', count(*) FILTER (date_problem) FROM t2""").fetchall())
    assert units == pd.read_csv(R / "units.csv").set_index("what")["count"].to_dict(), units
    by_type = con.execute("SELECT product_type, count(*) AS rows, count(DISTINCT event_id) AS events FROM t2 GROUP BY ALL").df()
    exp = pd.read_csv(R / "events_by_type.csv")
    assert by_type.merge(exp, on=["product_type", "rows", "events"]).shape[0] == 3, by_type
    lag = con.execute("""
        WITH e AS (SELECT product_type, event_id, arg_min(classification, recall_number) AS classification,
                          arg_min(CASE WHEN NOT date_problem THEN datediff('day', initiated, classified) END, recall_number) AS days
                     FROM t2 GROUP BY ALL)
        SELECT product_type, classification, count(days) AS events, median(days) AS median_days
          FROM e WHERE days IS NOT NULL GROUP BY ALL""").df()
    j = lag.merge(pd.read_csv(R / "classification_lag.csv"), on=["product_type", "classification"], suffixes=("", "_py"))
    assert len(j) == 9 and (j["events"] == j["events_py"]).all() and ((j["median_days"] - j["median_days_py"]).abs() < 1e-9).all(), j

    print(f"OK: distribution parser {40 - len(dev)}/40 on development labels, {30 - len(hold)}/30 and {30 - len(hold2)}/30 on the two holdouts; "
          f"DuckDB on the raw JSON reproduces {units['product rows (records)']:,} rows, {units['recall events']:,} events, "
          f"{units['rows with a date problem']:,} date problems and all 9 classification-lag medians")
    for m in hold + hold2:
        print("  holdout miss:", m)


if __name__ == "__main__":
    main()
