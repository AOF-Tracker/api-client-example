# AOF Tracker for Python

[Website](https://aoftracker.org/) · [Project overview](https://github.com/AOF-Tracker/AOF-Tracker) · [API reference](https://aoftracker.org/docs) · [Examples](examples/) · [Detection resources](https://aoftracker.org/resources)

AOF Tracker collects IP addresses, domains and URLs associated with agentic offensive frameworks. These tools use AI agents to plan and carry out security testing or attacks. The feed brings together honeypot sightings, community observations and public research so defenders can compare an alert with earlier activity.

Use this client to search the feed, inspect sightings, export records to a threat intelligence platform or publish observations. It runs on Python 3.10+ with no third-party runtime dependencies.

## Get started

Install from this repository in a virtual environment.

```sh
git clone https://github.com/AOF-Tracker/api-client-example.git
cd api-client-example
python3 -m venv .venv
source .venv/bin/activate
python -m pip install .
python examples/preview.py
```

If you only need the library, run `python -m pip install git+https://github.com/AOF-Tracker/api-client-example.git`.

```python
from aoftracker import Client

client = Client()
page = client.indicators(limit=5)
print(page["total"], page["full_access"])
for item in page["items"]:
    print(item["type"], item["value"], item["last_seen"], item["confidence"])

if page["items"]:
    record = client.detail(page["items"][0]["id"])
    print(record["observations"])
```

Public queries always cover the same ten most recent indicators. Filters apply within that preview. A public search with zero matches tells you nothing about older sightings.

## Full feed

[Register](https://aoftracker.org/#access) using your email and matching LinkedIn profile. Verify your email for immediate Explorer access. In [API Keys](https://aoftracker.org/#keys), choose **Request approval**. Once approved, generate a key and supply it as `AOF_API_KEY` through your secret manager.

```python
from aoftracker import Client

client = Client.from_env()
for item in client.iter_indicators(framework="ARTEX", type="ipv4", limit=100):
    print(item["id"], item["last_seen"], item["sources"])
```

`Client()` always uses the public preview. `Client.from_env()` requires a key. You can also pass `Client(api_key=key, timeout=15)`. An authenticated listing that falls back to the preview raises `AuthenticationError`. Before an authenticated CSV, STIX or MISP export, the client makes a one-record JSON request to check access because those formats omit `full_access`.

## Examples

Run from the checkout after installation. The first four commands work without a key.

| Command | Result |
| --- | --- |
| `python examples/preview.py` | Show the latest records and the first record’s sighting history. |
| `python examples/search.py --framework ARTEX --min-confidence 60` | Count matching indicators by type. Add `--full` to use an approved key. |
| `python examples/export.py stix exports/preview` | Write one file per page in a new directory. Choose `json`, `csv`, `stix` or `misp`. |
| `python examples/submit.py` | Print a synthetic report template locally. |
| `python examples/export.py json exports/full --full` | Page through the approved feed and save each response. |
| `python examples/submit.py reports.json` | Check the shape of your batch locally. |
| `python examples/submit.py reports.json --submit` | Publish your validated observations immediately. |

Valid reports publish automatically. New unique indicators may also be shared with the VirusTotal community. Never submit the synthetic template. Remove private addresses, identifying details, credentials and raw logs. Review the [report schema](https://aoftracker.org/docs#reports) before sending.

## Client methods

| Method | Returns |
| --- | --- |
| `indicators(**filters)` | A dict with `items`, `total`, `limit`, `offset`, `next_offset` and `full_access`. |
| `iter_indicators(**filters)` | An iterator that follows `next_offset`. The limit sets page size. |
| `detail(indicator_id)` | A record with `observations` and `related`, for a UUID from a listing. |
| `export(format, **filters)` | One `ExportPage` with `content` as bytes, `total` and `next_offset`. |
| `submit_reports(reports)` | A dict with `status` (published, updated or duplicate), `ids`, `accepted`, `updated` and `duplicates`. |
| `health()` and `stats()` | Service status and aggregate feed statistics. |

[Filters](https://aoftracker.org/docs#search) include `q`, `type`, `value`, `framework`, `source`, `tag`, `min_confidence`, `since`, `updated_since`, `sort`, `limit` and `offset`. Use RFC 3339 timestamps. When syncing, deduplicate by ID and periodically refresh the full snapshot to reconcile withdrawals.

## Error handling

`APIError` exposes `status` and `retry_after` in seconds when available. `AuthenticationError` is a subclass. The client leaves retries to the caller. Check a failed write’s outcome before repeating it.

```python
from aoftracker import APIError, Client

try:
    records = Client.from_env().indicators(limit=100)
except APIError as error:
    if error.status == 429:
        print("Retry after", error.retry_after, "seconds")
    else:
        raise
```

## Development

Run `python -m unittest discover -s tests -v` after installation. Tests use simulated responses and need no credentials. See [security reporting](SECURITY.md) for private disclosures.
