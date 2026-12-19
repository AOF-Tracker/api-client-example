"""Write one file per API page, preserving CSV headers and individual JSON bundles."""

import argparse
from pathlib import Path

from aoftracker import Client

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("format", choices=("json", "csv", "stix", "misp"))
parser.add_argument("directory", type=Path, help="A new directory for this export")
parser.add_argument("--full", action="store_true", help="Require AOF_API_KEY")
args = parser.parse_args()

client = Client.from_env() if args.full else Client()
args.directory.mkdir(parents=True, exist_ok=False, mode=0o700)
extension = "csv" if args.format == "csv" else "json"
offset = 0
while True:
    page = client.export(args.format, limit=500, offset=offset)
    path = args.directory / f"{args.format}-{offset:08d}.{extension}"
    with path.open("xb") as file:
        file.write(page.content)
    print(f"Wrote {path} (total matching records: {page.total})")
    if page.next_offset is None:
        break
    offset = page.next_offset
