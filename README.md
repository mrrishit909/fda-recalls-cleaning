# Cleaning FDA recall records: where did the recalled products go?

Every FDA recall since 2012 is published as an enforcement report: 87,508 records for food, drugs and medical devices.
The fields an analyst most wants are free text. *Where was it distributed?* is a sentence, for example
"Nationwide", "CA, NV and AZ", "TEXAS and LOUISIANA" or "Worldwide Distribution - USA including AK, AL, ...".
*How much?* and *why?* are free text too. This project turns that text into fields you can count, and measures how
well it worked against labels written by hand.

Build log: https://mrrishit909.github.io/projects/fda-recalls-cleaning/

## Data

openFDA enforcement reports (food, drug and device), bulk download, export of 2026-09-28: every record from June 2012
on. `download.py` fetches them; the raw JSON (490 MB) is not committed. `results/pull.json` has the record counts and
the export date.

```
./venv/bin/python download.py    # data/raw/*.json
./venv/bin/python clean.py       # data/recalls.parquet, results/*.csv
./venv/bin/python check.py
./venv/bin/python charts.py
```

## Steps

1. **Units.** A recall *event* (one firm, one problem) covers many product rows. There are 87,508 rows and 27,613
   events, and one event has 470 rows. Counting rows would inflate food recalls 3.7 times and devices 2.7 times,
   so every event-level figure below uses one row per event.
2. **Dates.** 2,978 rows have impossible dates, and they are set aside, not repaired:
   - 2,958 were reported before their classification date (probably reclassified later);
   - 15 were classified before the recall started;
   - 3 have no classification date;
   - 2 started "before 2000", including the year 0212.
3. **Distribution → states.** `states_in()` finds state codes and names. It has to handle several traps:
   - codes that are also words (IN, OR, ME, OK, HI);
   - "Washington" versus "Washington, D.C.";
   - two-letter country codes after a foreign-distribution marker (CA Canada, IN India, DE Germany).

   `classify_distribution()` then labels each event: nationwide; named states; outside the US only; US, states not
   named; contradictory ("nationwide … only TX"); or not parsed.
4. **Reason and quantity.** Ordered regex rules put each recall reason into one class (Listeria, undeclared allergen,
   sterility, …). A number and unit are extracted where the quantity text gives one.
5. **Check.** `check.py` scores the parser against hand labels and recomputes the counts from the raw JSON in DuckDB.
6. **Charts**, including real distribution texts beside what the parser makes of them (`charts/00_parser.png`).

## How well the parser works

- **Development labels:** 40 events, read by hand while the rules were written. 40/40 get the right class and the
  right set of states. Nine are nationwide lists of 40+ states, where only the class is checked.
- **Holdout 1:** 30 random events, labelled when the rules were first frozen. **26/30 are right.** The misses:
  - "Domestic distribution only-PR" → *US, states not named* (should be Puerto Rico);
  - "No US distribution. Foreign distribution to …" → *US, states not named* (the "US" in "No US" fooled it);
  - "Natonwide" (a typo) → *not parsed*;
  - "Worldwide distribution." → *outside the US only* (labelled nationwide, since worldwide includes the US).
- **A bug found after holdout 1.** Picking examples for the write-up showed that lists separated only by spaces lost
  the codes that are also words. "CT FL GA IA IL IN MA NH NJ PA TX WI" came out without GA, IN, MA and PA. Holdout 1
  never sampled that pattern, but it hit 197 events (0.7%), and in the states table Pennsylvania and Ohio were
  undercounted by 116 and 113 events. A run of three or more codes now counts as a list. All 40 development labels and holdout 1 still
  pass.
- **Holdout 2:** changing the rules meant holdout 1 was no longer a blind test, so 30 new random events were drawn and
  labelled from the text alone. **26/30 are right.** The misses:
  - "Nationwide Foreign: AR AU BE … CA …" (country codes read as Arkansas and California);
  - "Worldwide distribution." again;
  - "National distribution" (*not parsed*);
  - "NY and New England" (New England isn't expanded to its six states).

  Across both holdouts it is 52/60, so expect roughly 85–90% right on new text, not 100%.
- **Independent recompute:** DuckDB reads the raw JSON directly and gets the same 87,508 rows, 27,613 events, 2,978
  date problems and all nine classification-lag medians.

## Results

**The text is messy.** The 14,659 nationwide events are written 8,913 different ways, and the distribution field has
19,930 distinct values.

![where](charts/01_where.png)

| Events | Nationwide | Named states | Outside the US only | Unclear |
|---|---|---|---|---|
| Food (7,891) | 15% | 79% | 1% | 5% |
| Drug (4,693) | 81% | 16% | 0% | 3% |
| Device (15,029) | 65% | 26% | 5% | 4% |

Food recalls are mostly regional: a food recall that names its states names a median of 4 (devices 7). Drugs and devices go nationwide.
California, Texas, New York and Florida are the states named most often.

![lag](charts/02_lag.png)

**Time to classification.** This is the median number of days from the start of a recall to FDA classifying it.
For drugs it fell from 76 days (2012) to 15–21 days since 2018. Food takes about 20–30 days. Devices take about
40 days, the slowest of the three.

![reasons](charts/03_reasons.png)

**Why.** Food recalls are mostly undeclared allergens (36%), then Salmonella and Listeria (12% each). Drug recalls
are mostly potency, dissolution or impurity problems (32%). Device recalls are mostly defects and malfunctions (39%).

**Quantity is the weakest field.** 36–44% of rows have no number, or a unit the rules don't recognise.

## What this does not do

- The reason classes are rules that were not checked against hand labels: only the distribution parser was. 28% of
  device events fall into "other".
- "Named states" is where the firm says it shipped, not where the products were sold or eaten.
- Recalls only appear once FDA classifies them, so recalls from the last year or two that are still being
  classified are missing. That makes recent years look a little faster.
- The quantity is extracted but not converted between units (cases, pounds and bottles are left as they are).
