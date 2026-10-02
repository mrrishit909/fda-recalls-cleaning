"""Steps 2-4: turn 87,508 recall records' free text into fields an analyst can count.

    ./venv/bin/python clean.py    -> data/recalls.parquet, results/*.csv

  units        product rows vs recall events (one event covers many products)
  dates        recall initiated -> FDA classified, with impossible dates set aside
  distribution which US states a recall reached, from free text ("Nationwide", "CA, NV and AZ", "TEXAS and LOUISIANA")
  reason       what went wrong, by rules (Listeria, undeclared allergen, sterility, ...)
  quantity     a number and a unit, where the text gives one
"""
import json
import re
from pathlib import Path

import pandas as pd

HERE = Path(__file__).parent
R = HERE / "results"
STATES = {"AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas", "CA": "California", "CO": "Colorado", "CT": "Connecticut",
          "DE": "Delaware", "DC": "District of Columbia", "FL": "Florida", "GA": "Georgia", "HI": "Hawaii", "ID": "Idaho", "IL": "Illinois",
          "IN": "Indiana", "IA": "Iowa", "KS": "Kansas", "KY": "Kentucky", "LA": "Louisiana", "ME": "Maine", "MD": "Maryland",
          "MA": "Massachusetts", "MI": "Michigan", "MN": "Minnesota", "MS": "Mississippi", "MO": "Missouri", "MT": "Montana",
          "NE": "Nebraska", "NV": "Nevada", "NH": "New Hampshire", "NJ": "New Jersey", "NM": "New Mexico", "NY": "New York",
          "NC": "North Carolina", "ND": "North Dakota", "OH": "Ohio", "OK": "Oklahoma", "OR": "Oregon", "PA": "Pennsylvania",
          "RI": "Rhode Island", "SC": "South Carolina", "SD": "South Dakota", "TN": "Tennessee", "TX": "Texas", "UT": "Utah",
          "VT": "Vermont", "VA": "Virginia", "WA": "Washington", "WV": "West Virginia", "WI": "Wisconsin", "WY": "Wyoming", "PR": "Puerto Rico"}
WORDLIKE = {"IN", "OR", "ME", "OK", "HI", "ID", "DE", "MA", "CO", "LA", "PA", "AL", "GA", "MD", "NE", "OH", "WA", "MO", "ND", "MS", "MT", "SD"}
# full names, longest first so "West Virginia" wins over "Virginia"; "Washington" only when not "Washington, DC" / "D.C."
NAMES = sorted(((n, c) for c, n in STATES.items()), key=lambda x: -len(x[0]))
# a run of 3+ two-letter codes ("CT FL GA IN MA", "GA. NH, MA") is a list even with only spaces between them
CODE_RUN = re.compile(r"(?<![A-Za-z])(?:[A-Z]{2}(?![A-Za-z])[\s,;/&.]*){3,}")
NATIONWIDE = re.compile(r"nation\s*-?\s*wide|all (50 )?states|all u\.?s\.? states|throughout the (us|u\.s\.|united states)|entire (us|u\.s\.|united states)", re.I)
FOREIGN = re.compile(r"worldwide|international|foreign|overseas|canada|mexico|puerto rico only|europe|japan|china|australia|"
                     r"united kingdom|\buk\b|germany|korea|taiwan|brazil|india|israel|philippines|guam", re.I)
REASONS = [("Listeria", r"listeria"), ("Salmonella", r"salmonella"), ("E. coli", r"e\.?\s?coli|stec\b|o157"),
           ("Undeclared allergen", r"undeclared|allergen|(?:contains?|may contain) (?:milk|egg|peanut|tree nut|soy|wheat|fish|shellfish|sesame)"),
           ("Foreign material", r"foreign (?:material|object|matter)|metal|glass|plastic (?:piece|fragment)|rubber"),
           ("Sterility / microbial", r"steril|microbial|bacteria|mold|yeast|fungal|contaminat"),
           ("Potency / dissolution / impurity", r"potency|dissolution|subpotent|superpotent|impurit|degradation|nitrosamine|ndma|out of specification|oos\b"),
           ("Labeling / packaging", r"label|mislabel|packag|incorrect (?:expir|lot)|missing"),
           ("CGMP / manufacturing", r"cgmp|good manufacturing|manufactur|deviation"),
           ("Regulatory / approval", r"510\s?\(k\)|clearance|without (?:fda )?approv|unapproved|not approved|regulatory|premarket"),
           ("Product defect / malfunction", r"malfunction|fail|software|defect|crack|break|leak|inaccurate|incorrect|error|kink|disconnect|"
                                         r"particle|data loss|loss of|unable to|may not|could not|does not|did not|interrupt|overheat|"
                                         r"electrical|battery|alarm|display|occlusion|detach|fractur|separat")]
UNITS = [("pounds", r"pounds?|lbs?\.?"), ("cases", r"cases?|cs\b"), ("bottles", r"bottles?"), ("units", r"units?|each|ea\b|pieces?|pcs?\b"),
         ("devices", r"devices?|kits?|systems?"), ("packages", r"packages?|pkgs?|packs?|boxes|cartons?|bags?|pouches"), ("vials", r"vials?|syringes?|ampoules?")]


def states_in(text):
    """Set of USPS codes a distribution text names, by code or full name. Codes that are also English words count only
    inside a list (next to a comma, 'and' or a slash, or in a run of 3+ codes) or when the text is not written in capitals."""
    if not text:
        return set()
    # two-letter codes after a foreign-distribution marker are countries (CA Canada, IN India, DE Germany ...), not states
    cut = re.search(r"countr(?:y|ies)|internationally|\bO\.?U\.?S\.?\b|outside (?:the )?(?:us|u\.s\.|united states)|foreign distribution|international distribution", text, re.I)
    found, t = set(), (text[:cut.start()] if cut else text)
    for name, code in NAMES:
        pat = rf"\b{re.escape(name)}\b" + (r"(?!\s*,?\s*D\.?\s?C\.?)" if name == "Washington" else "")
        if re.search(pat, t, re.I):
            found.add(code)
            t = re.sub(pat, " ", t, flags=re.I)
    if re.search(r"\bD\.\s?C\.?", t):                              # "Washington, D.C." / "D.C."
        found.add("DC")
    caps = sum(ch.isupper() for ch in t) > 0.6 * max(1, sum(ch.isalpha() for ch in t))
    runs = [m.span() for m in CODE_RUN.finditer(t)
            if sum(c in STATES for c in re.findall(r"[A-Z]{2}", m.group(0))) >= max(3, 0.8 * len(re.findall(r"[A-Z]{2}", m.group(0))))]
    for m in re.finditer(r"(?<![A-Za-z])([A-Z]{2})(?![A-Za-z])", t):
        code = m.group(1)
        if code not in STATES:
            continue
        before, after = t[max(0, m.start() - 6):m.start()], t[m.end():m.end() + 6]
        in_list = bool(re.search(r"[,/;&]\s*$|\band\s*$|\(\s*$", before, re.I) or re.match(r"\s*[,/;)&]|\s+and\b", after, re.I)
                       or any(a <= m.start() < b for a, b in runs))
        if code in WORDLIKE and caps and not in_list and t.strip().upper() != code:
            continue
        found.add(code)
    return found


def classify_distribution(text):
    s = states_in(text)
    nat = bool(NATIONWIDE.search(text or ""))
    only = bool(re.search(r"\bonly\b", text or "", re.I))
    if nat and only and 0 < len(s) <= 3:
        return "contradictory (nationwide ... only)", s
    if nat:
        return "nationwide", s
    if s - {"PR"}:
        return "named states", s
    if re.search(r"\b(?:united states|usa|u\.s\.a?\.?|us distribution|domestic)", text or "", re.I):
        return "US, states not named", s
    if s:
        return "named states", s
    if FOREIGN.search(text or ""):
        return "outside the US only", s
    return "not parsed", s


def quantity(text):
    m = re.search(r"(\d[\d,]*(?:\.\d+)?)\s*(?:total\s+)?([A-Za-z.]+(?:\s[A-Za-z.]+)?)?", text or "")
    if not m:
        return None, "no number"
    n = float(m.group(1).replace(",", ""))
    unit = next((u for u, p in UNITS if m.group(2) and re.match(p, m.group(2), re.I)), "other or none")
    return n, unit


def main():
    rows = []
    for kind in ["food", "drug", "device"]:
        for r in json.load(open(HERE / "data" / "raw" / f"{kind}.json"))["results"]:
            rows.append({"product_type": kind, "recall_number": r.get("recall_number"), "event_id": r.get("event_id"),
                         "classification": r.get("classification"), "status": r.get("status"), "firm": r.get("recalling_firm"),
                         "voluntary_mandated": r.get("voluntary_mandated"), "distribution": r.get("distribution_pattern") or "",
                         "quantity_text": r.get("product_quantity") or "", "reason": r.get("reason_for_recall") or "",
                         "initiated": r.get("recall_initiation_date"), "classified": r.get("center_classification_date"), "reported": r.get("report_date")})
    d = pd.DataFrame(rows)
    for c in ["initiated", "classified", "reported"]:
        d[c] = pd.to_datetime(d[c], format="%Y%m%d", errors="coerce")
    d["date_problem"] = (d["initiated"].isna() | d["classified"].isna() | (d["initiated"] < "2000-01-01")
                         | (d["classified"] < d["initiated"]) | (d["reported"] < d["classified"]))
    d["days_to_classify"] = (d["classified"] - d["initiated"]).dt.days.where(~d["date_problem"])
    dist = d["distribution"].map(classify_distribution)
    d["distribution_class"] = dist.map(lambda x: x[0])
    d["states"] = dist.map(lambda x: ",".join(sorted(x[1])))
    d["n_states"] = dist.map(lambda x: len(x[1]))
    d["reason_class"] = d["reason"].map(lambda t: next((n for n, p in REASONS if re.search(p, t, re.I)), "other"))
    q = d["quantity_text"].map(quantity)
    d["quantity"], d["quantity_unit"] = q.map(lambda x: x[0]), q.map(lambda x: x[1])
    d.to_parquet(HERE / "data" / "recalls.parquet", index=False)

    out = lambda name, df: df.to_csv(R / f"{name}.csv", index=False)
    out("units", pd.DataFrame([{"what": "product rows (records)", "count": len(d)},
                               {"what": "recall numbers", "count": d["recall_number"].nunique()},
                               {"what": "recall events", "count": d["event_id"].nunique()},
                               {"what": "rows with a date problem", "count": int(d["date_problem"].sum())}]))
    out("events_by_type", d.groupby("product_type").agg(rows=("recall_number", "size"), events=("event_id", "nunique")).reset_index()
                           .assign(rows_per_event=lambda x: (x["rows"] / x["events"]).round(2)))
    ev = d.sort_values("recall_number").groupby("event_id").first()      # one row per event for event-level questions
    out("distribution_classes", ev.groupby(["product_type", "distribution_class"]).size().rename("events").reset_index())
    st = ev[ev["distribution_class"] == "named states"]["states"].str.split(",").explode()
    out("states_named", st.value_counts().rename_axis("state").rename("events").reset_index())
    out("reasons", ev.groupby(["product_type", "reason_class"]).size().rename("events").reset_index().sort_values(["product_type", "events"], ascending=[True, False]))
    out("quantity_units", d.groupby(["product_type", "quantity_unit"]).size().rename("rows").reset_index())
    lag = ev[ev["days_to_classify"].notna()]
    out("classification_lag", lag.groupby(["product_type", "classification"])["days_to_classify"]
        .agg(events="size", median_days="median", p90_days=lambda x: x.quantile(0.9)).round(1).reset_index())
    lag_y = lag.assign(year=lag["initiated"].dt.year)
    out("lag_by_year", lag_y[lag_y["year"].between(2012, 2025)].groupby(["product_type", "year"])["days_to_classify"].median().rename("median_days").reset_index())
    for f in ["units", "events_by_type", "distribution_classes", "reasons", "quantity_units", "classification_lag"]:
        print(f"== {f}\n", pd.read_csv(R / f"{f}.csv").to_string(index=False))


if __name__ == "__main__":
    main()
