"""Preview a local report batch. Sending requires a file, --submit and an API key."""

import argparse
import json
from pathlib import Path

from aoftracker import Client

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("file", nargs="?", type=Path, help="JSON object containing a reports array")
parser.add_argument("--submit", action="store_true", help="Publish the supplied reports immediately")
args = parser.parse_args()
if args.file is None:
    if args.submit:
        parser.error("Supply your own reviewed observation file to submit")
    print(json.dumps({"reports": [{
        "type": "domain", "value": "sensor.example", "framework": "DEMO",
        "observed_at": "2026-01-10T15:12:00Z", "confidence": 75,
        "tags": ["example"], "metadata": {"protocol": "https", "port": 443}
    }]}, indent=2))
else:
    payload = json.loads(args.file.read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or set(payload) != {"reports"}:
        parser.error("Expected an object containing only reports")
    reports = payload["reports"]
    if not isinstance(reports, list) or not 1 <= len(reports) <= 50:
        parser.error("Expected 1 to 50 reports")
    if not all(isinstance(r, dict) and {"type", "value", "framework", "observed_at", "confidence"} <= r.keys() for r in reports):
        parser.error("Each report must include type, value, framework, observed_at and confidence")
    if args.submit:
        print(json.dumps(Client.from_env().submit_reports(reports), indent=2))
    else:
        print(f"Dry run for {len(reports)} observations. No data sent.")
