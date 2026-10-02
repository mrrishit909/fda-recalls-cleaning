"""Step 1: FDA enforcement reports (recalls) for food, drugs and devices from openFDA, every record since 2012.

    ./venv/bin/python download.py   -> data/raw/{food,drug,device}.json (not committed), results/pull.json
"""
import io
import json
import ssl
import urllib.request
import zipfile
from pathlib import Path

import certifi

HERE = Path(__file__).parent
RAW = HERE / "data" / "raw"
CTX = ssl.create_default_context(cafile=certifi.where())


def get(url):
    return urllib.request.urlopen(url, context=CTX, timeout=600).read()


def main():
    RAW.mkdir(parents=True, exist_ok=True)
    index = json.loads(get("https://api.fda.gov/download.json"))["results"]
    meta = {}
    for kind in ["food", "drug", "device"]:
        e = index[kind]["enforcement"]
        z = zipfile.ZipFile(io.BytesIO(get(e["partitions"][0]["file"])))
        (RAW / f"{kind}.json").write_bytes(z.read(z.namelist()[0]))
        meta[kind] = {"export_date": e["export_date"], "records": e["total_records"]}
    (HERE / "results").mkdir(exist_ok=True)
    (HERE / "results" / "pull.json").write_text(json.dumps(meta, indent=2) + "\n")
    print(meta)


if __name__ == "__main__":
    main()
