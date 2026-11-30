from pathlib import Path
from zoneinfo import ZoneInfo
import datetime
import feedparser
import json
import re
import sys
import urllib.request

# Setup robust file paths based on the location of this script
src_dir = Path(__file__).parent
project_root = src_dir.parent
readme_path = project_root / 'README.md'
footer_template_path = project_root / 'FOOTER.md'

# Constants
EASTERN_TZ = ZoneInfo("America/New_York")
FEED_TIMEOUT_SECONDS = 15
YOUTUBE_CHANNEL_ID = "UC0gbzQXghnt-4cgci-VpodQ"
YOUTUBE_CACHE_PATH = src_dir / 'youtube_cache.json'
FEEDS = [
    {"name": "Fudge.org", "url": "https://fudge.org/feed.xml"},
# cleanup    {"name": "YouTube", "url": f"https://www.youtube.com/feeds/videos.xml?channel_id={YOUTUBE_CHANNEL_ID}"},
    {"name": "Cuthrell.consulting", "url": "https://cuthrell.consulting/feed.xml"}

]


def update_footer():
    """Generates the footer from FOOTER.md with the current timestamp."""
    now = datetime.datetime.now(EASTERN_TZ)
    template = footer_template_path.read_text(encoding="utf-8").strip()
    rendered = template.format(timestamp=now.strftime("%c %Z"))
    return f"<!-- footer_start -->\n{rendered}\n<!-- footer_end -->"


def normalize_entry(entry):
    """Normalizes a feedparser entry or cached dict into a consistent dict."""
    updated = entry.get("updated_parsed")
    published = entry.get("published_parsed")
    enclosures = entry.get("enclosures") or []
    return {
        "title": entry.get("title", ""),
        "link": entry.get("link", ""),
        "updated_parsed": tuple(updated[:6]) if updated else None,
        "published_parsed": tuple(published[:6]) if published else None,
        "enclosures": [{"type": e.get("type", "")} for e in enclosures if isinstance(e, dict)],
    }


def fetch_rss_entries(rss_feed_url, limit=7):
    """Fetches and parses an RSS feed with an explicit network timeout."""
    try:
        headers = {"User-Agent": getattr(feedparser, "USER_AGENT", "JayCuthrell-README-Updater/1.0")}
        req = urllib.request.Request(rss_feed_url, headers=headers)
        with urllib.request.urlopen(req, timeout=FEED_TIMEOUT_SECONDS) as response:
            raw_data = response.read()
        rss_feed = feedparser.parse(raw_data)
        if rss_feed.bozo:
            print(f"Warning: Malformed feed at {rss_feed_url}. Bozo reason: {rss_feed.bozo_exception}")
        return [normalize_entry(e) for e in rss_feed.entries[:limit]]
    except Exception as e:
        print(f"Error fetching or parsing RSS feed at {rss_feed_url}: {e}")
        return []


def fetch_youtube_entries(channel_id, limit=7, cache_path=YOUTUBE_CACHE_PATH):
    """
    Fetches and parses a YouTube RSS feed with caching.
    Returns normalized entries from live feed if successful, otherwise from cache.
    """
    rss_feed_url = f"https://www.youtube.com/feeds/videos.xml?channel_id={channel_id}"
    live_entries = fetch_rss_entries(rss_feed_url, limit)

    if live_entries:
        # Save successful fetch to cache
        with open(cache_path, 'w', encoding='utf-8') as f:
            json.dump(live_entries, f, indent=2)
        return live_entries

    print("Fetching YouTube feed failed. Attempting to load from cache.")
    if cache_path.exists():
        try:
            cached = json.loads(cache_path.read_text(encoding="utf-8"))
            return [normalize_entry(e) for e in cached[:limit]]
        except Exception as e:
            print(f"Error reading YouTube cache at {cache_path}: {e}")

    return []


def get_entry_timestamp(item):
    """Returns preferred timestamp tuple (published_parsed, falling back to updated_parsed)."""
    return item.get("published_parsed") or item.get("updated_parsed")


if __name__ == "__main__":
    all_entries = []
    for feed in FEEDS:
        if "youtube.com" in feed["url"]:
            all_entries.extend(fetch_youtube_entries(YOUTUBE_CHANNEL_ID))
        else:
            all_entries.extend(fetch_rss_entries(feed["url"]))

    # Filter out entries that do not have a valid timestamp tuple
    valid_entries = [item for item in all_entries if get_entry_timestamp(item)]

    # Sort the valid entries by preferred publication date
    sorted_entries = sorted(valid_entries, key=get_entry_timestamp, reverse=True)

    if not sorted_entries:
        print("Warning: No valid feed entries retrieved. Skipping README update to preserve existing content.")
        sys.exit(0)

    posts_md_lines = []
    for item in sorted_entries[:7]:
        ts = get_entry_timestamp(item)
        published_dt = datetime.datetime(*ts[:6], tzinfo=datetime.timezone.utc).astimezone(EASTERN_TZ)
        published_date = published_dt.strftime('%Y %b %d')
        link = item.get("link", "")
        safe_title = item.get("title", "").replace("[", r"\[").replace("]", r"\]")
        if "youtube.com" in link:
            emoji_char = "📹"
        elif any('audio' in e.get('type', '') for e in item.get('enclosures', [])):
            emoji_char = "🎙️"
        else:
            emoji_char = "📰"

        posts_md_lines.append(f" - {emoji_char} [{safe_title}]({link}) {published_date}")

    posts_md = "\n".join(posts_md_lines)

    readme_text = readme_path.read_text(encoding="utf-8")

    # Use regex with callable replacements so backslashes in feed content are not parsed as regex escapes
    updated_posts_readme = re.sub(
        r"(?s)<!-- recent_posts_start -->.*<!-- recent_posts_end -->",
        lambda _: f"<!-- recent_posts_start -->\n{posts_md}\n<!-- recent_posts_end -->",
        readme_text
    )

    if updated_posts_readme == readme_text:
        print("No changes in recent posts. Skipping README update.")
        sys.exit(0)

    # Use regex to find and replace the content between the footer markers
    footer_html = update_footer()
    updated_readme = re.sub(
        r"(?s)<!-- footer_start -->.*<!-- footer_end -->",
        lambda _: footer_html,
        updated_posts_readme
    )

    with open(readme_path, "w", encoding="utf-8") as f:
        f.write(updated_readme)