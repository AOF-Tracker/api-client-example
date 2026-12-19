"""Count matching records by network indicator type, following pagination."""

import argparse
from collections import Counter

from aoftracker import Client

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--framework", default="ARTEX")
parser.add_argument("--min-confidence", type=int, default=0)
parser.add_argument("--full", action="store_true", help="Require AOF_API_KEY")
args = parser.parse_args()

client = Client.from_env() if args.full else Client()
records = client.iter_indicators(
    framework=args.framework, min_confidence=args.min_confidence, limit=100
)
counts = Counter(item["type"] for item in records)
print("Full feed" if args.full else "Public preview", args.framework, dict(counts))
