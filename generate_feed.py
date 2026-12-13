import csv
import json
import html
import os
import random
import re
import time
import urllib.request
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path

REPO = os.environ["WORLD_EXPLORER_REPO"]

API = "https://commons.wikimedia.org/w/api.php"

HEADERS = {
    "User-Agent": (
        "WorldExplorerTravelFeed/2.0 "
        f"(https://github.com/{REPO})"
    ),
    "Accept": "application/json"
}

DESTINATIONS = [
    ("Nepal", "Annapurna Himalayas landscape"),
    ("Nepal", "Mount Everest landscape"),
    ("Switzerland", "Swiss Alps mountain lake"),
    ("Canada", "Canadian Rockies landscape"),
    ("Italy", "Dolomites landscape"),
    ("Iceland", "Iceland waterfall landscape"),
    ("Norway", "Norwegian fjord landscape"),
    ("Japan", "Mount Fuji landscape"),
    ("Maldives", "Maldives island aerial"),
    ("New Zealand", "New Zealand mountain lake"),
    ("Scotland", "Scottish Highlands landscape"),
    ("Greece", "Santorini landscape"),
    ("Indonesia", "Bali landscape"),
    ("USA", "Yosemite landscape"),
    ("Australia", "Australia coastal landscape"),
    ("Austria", "Austrian Alps landscape"),
    ("France", "French Alps landscape"),
    ("Chile", "Torres del Paine landscape"),
    ("South Africa", "Cape Town Table Mountain"),
    ("Peru", "Machu Picchu landscape"),
    ("Japan", "Tokyo skyline"),
    ("UAE", "Dubai skyline"),
    ("Finland", "Northern lights Finland"),
    ("Vietnam", "Ha Long Bay landscape"),
    ("China", "Zhangjiajie landscape"),
    ("Tanzania", "Serengeti landscape"),
    ("Croatia", "Plitvice lakes landscape"),
    ("Portugal", "Madeira landscape"),
    ("Spain", "Canary Islands landscape"),
    ("Argentina", "Patagonia Fitz Roy landscape")
]

def clean(value):
    value = re.sub(r"<[^>]+>", " ", value or "")
    return " ".join(html.unescape(value).split())

def request(params):
    url = API + "?" + urllib.parse.urlencode(params)

    for attempt in range(3):
        try:
            req = urllib.request.Request(
                url, headers=HEADERS
            )

            with urllib.request.urlopen(
                req, timeout=45
            ) as response:
                data = json.load(response)

            if "error" in data:
                raise RuntimeError(data["error"])

            return data

        except Exception:
            if attempt == 2:
                raise

            time.sleep(10 * (attempt + 1))

def find_images(country, query):
    data = request({
        "action": "query",
        "format": "json",
        "formatversion": "2",
        "generator": "search",
        "gsrsearch": query,
        "gsrnamespace": "6",
        "gsrlimit": "50",
        "prop": "imageinfo",
        "iiprop": "url|size|mime|sha1|extmetadata",
        "iiurlwidth": "1920",
        "iiextmetadatafilter":
            "Artist|Credit|LicenseShortName|LicenseUrl|"
            "Attribution|Restrictions",
        "maxlag": "5"
    })

    candidates = []
    pages = data.get("query", {}).get("pages", [])
    print("API returned", len(pages), "files")

    for page in data.get("query", {}).get("pages", []):
        infos = page.get("imageinfo", [])

        if not infos:
            continue

        info = infos[0]

        w = info.get("width", 0)
        h = info.get("height", 0)

        if w < 1600 or h < 900:
            continue

        if not 1.3 <= w / h <= 2.5:
            continue

        if info.get("mime") not in ("image/jpeg", "image/png"):
            continue

        meta = info.get("extmetadata", {})

        def field(name):
            return clean(
                meta.get(name, {}).get("value", "")
            )

        license_name = field("LicenseShortName")
        license_url = field("LicenseUrl")
        artist = field("Artist")
        attribution = field("Attribution") or artist

        allowed = (
            license_name.startswith("CC BY ")
            or license_name.startswith("CC BY-SA ")
            or license_name == "CC0"
        )

        if not allowed or field("Restrictions"):
            print("Licence rejected:", license_name, field("Restrictions"))
            continue

        if not artist or not license_url:
            continue

        url = info.get("thumburl") or ""

        if not url.startswith(
            "https://upload.wikimedia.org/"
        ):
            continue

        if not url:
            continue

        title = page["title"].removeprefix("File:")
        title = re.sub(
            r"\.jpe?g$", "", title, flags=re.I
        ).replace("_", " ")

        candidates.append({
            "id": info.get("sha1") or str(page["pageid"]),
            "country": country,
            "title": title,
            "url": url,
            "artist": artist,
            "attribution": attribution,
            "credit": field("Credit"),
            "license": license_name,
            "license_url": license_url,
            "source": info.get("descriptionurl", ""),
            "original_width": w,
            "original_height": h
        })

    random.shuffle(candidates)

    return candidates

# Load duplicate history

history_file = Path("history.json")

try:
    history = json.loads(history_file.read_text())
except (FileNotFoundError, ValueError):
    history = []

recent = set(history[-2000:])

selected = []
seen = set()

print("Searching worldwide destinations...")

for country, query in DESTINATIONS:
    try:
        candidates = find_images(country, query)

        fresh = [
            x for x in candidates
            if x["id"] not in recent
            and x["id"] not in seen
        ]

        if not fresh:
            fresh = [
                x for x in candidates
                if x["id"] not in seen
            ]

        if fresh:
            item = fresh[0]
            selected.append(item)
            seen.add(item["id"])

            print("Selected:", country, item["title"])
        else:
            print("No suitable photo:", country)

    except Exception as error:
        print("Source unavailable:", country, error)

    time.sleep(2)

# Preserve previous feed on failure

if len(selected) < 10:
    raise RuntimeError(
        "Fewer than 10 valid photos. Feed not replaced."
    )

random.shuffle(selected)

# Generate Aerial Views CSV

with open(
    "travel.csv.tmp",
    "w",
    newline="",
    encoding="utf-8"
) as f:

    writer = csv.writer(f, quoting=csv.QUOTE_ALL)

    writer.writerow(["url", "description"])

    for item in selected:
        description = (
            f"{item['country']} | "
            f"{item['title']} | "
            f"{item['attribution']} | "
            f"{item['license']} | "
            f"{item['license_url']} | "
            f"{item['source']}"
        )

        writer.writerow([
            item["url"], description
        ])

os.replace("travel.csv.tmp", "travel.csv")

Path("attribution.json").write_text(
    json.dumps(
        selected, ensure_ascii=False, indent=2
    ),
    encoding="utf-8"
)

history.extend(x["id"] for x in selected)

history_file.write_text(
    json.dumps(history[-2000:], indent=2)
)

Path("status.json").write_text(
    json.dumps({
        "project": "WORLD EXPLORER",
        "updated_utc": datetime.now(
            timezone.utc
        ).isoformat(),
        "photographs": len(selected),
        "refresh": "hourly",
        "source": "Wikimedia Commons",
        "requested_width": 1920
    }, indent=2)
)

print("SUCCESS:", len(selected), "photographs")
