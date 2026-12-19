"""Read the public preview and inspect a sighting without opening the indicator."""

from aoftracker import Client

client = Client()
page = client.indicators(limit=3)
print(f"{page['total']} visible indicators, full access = {page['full_access']}")
for item in page["items"]:
    print(item["id"], item["type"], item["frameworks"], item["last_seen"])

if page["items"]:
    detail = client.detail(page["items"][0]["id"])
    for observation in detail["observations"]:
        print(observation["observed_at"], observation["source"], observation["confidence"])
    print("Related records:", len(detail["related"]))
