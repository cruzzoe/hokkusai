#!/usr/bin/env python3
"""Download the original images referenced by the Wikimedia Commons gallery."""

import json
import os
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import shutil
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

API = "https://commons.wikimedia.org/w/api.php"
HEADERS = {"User-Agent": os.environ.get("HOKUSAI_USER_AGENT", "HokusaiGalleryDownloader/1.1 (personal use)")}
RETRIES = 4
REQUEST_INTERVAL = 5
_last_request = 0.0


def open_with_retry(request):
    global _last_request
    for attempt in range(RETRIES):
        wait = REQUEST_INTERVAL - (time.monotonic() - _last_request)
        if wait > 0:
            time.sleep(wait)
        _last_request = time.monotonic()
        try:
            return urllib.request.urlopen(request, timeout=60)
        except (urllib.error.URLError, TimeoutError) as error:
            if isinstance(error, urllib.error.HTTPError) and error.code not in (429, 500, 502, 503, 504):
                raise
            if attempt == RETRIES - 1:
                raise
            delay = 60 * (2 ** attempt) if isinstance(error, urllib.error.HTTPError) and error.code == 429 else 2 ** attempt
            if isinstance(error, urllib.error.HTTPError):
                retry_after = error.headers.get("Retry-After", "")
                if retry_after.isdigit():
                    delay = max(delay, int(retry_after))
                elif retry_after:
                    try:
                        retry_date = parsedate_to_datetime(retry_after)
                        if retry_date.tzinfo is None:
                            retry_date = retry_date.replace(tzinfo=timezone.utc)
                        delay = max(delay, (retry_date - datetime.now(timezone.utc)).total_seconds())
                    except (TypeError, ValueError, OverflowError):
                        pass
            print(f"Request failed ({error}); retrying in {delay:.0f}s...", file=sys.stderr, flush=True)
            time.sleep(delay)


def get_json(params):
    url = API + "?" + urllib.parse.urlencode(params)
    request = urllib.request.Request(url, headers=HEADERS)
    with open_with_retry(request) as response:
        return json.load(response)


def main():
    data = get_json({
        "action": "parse",
        "page": "36 Views of Mount Fuji",
        "prop": "images",
        "format": "json",
    })
    titles = data["parse"]["images"]
    def download(item):
        i, title = item
        try:
            data = get_json({
            "action": "query",
            "titles": "File:" + title,
            "prop": "imageinfo",
            "iiprop": "url",
            "format": "json",
            })
            page = next(iter(data["query"]["pages"].values()))
            if "imageinfo" not in page:
                raise ValueError("No download URL returned")
            url = page["imageinfo"][0]["url"]
            name = Path(urllib.parse.unquote(urllib.parse.urlparse(url).path)).name
            destination = Path(name)
            if destination.is_file() and destination.stat().st_size > 0:
                print(f"{i}/{len(titles)}: {name} (already exists)", flush=True)
                return None
            print(f"{i}/{len(titles)}: {name}", flush=True)
            request = urllib.request.Request(url, headers=HEADERS)
            temporary = destination.with_name(destination.name + ".part")
            try:
                with open_with_retry(request) as response, temporary.open("wb") as output:
                    shutil.copyfileobj(response, output)
                temporary.replace(destination)
            finally:
                temporary.unlink(missing_ok=True)
        except (urllib.error.URLError, TimeoutError, OSError, ValueError, KeyError) as error:
            if isinstance(error, urllib.error.HTTPError) and error.code == 429:
                raise
            print(f"Failed to download {title}: {error}", file=sys.stderr, flush=True)
            return title
        return None

    try:
        failed = [title for item in enumerate(titles, 1) if (title := download(item))]
    except urllib.error.HTTPError as error:
        if error.code != 429:
            raise
        print("Wikimedia is still rate limiting requests. Stop and try again later.", file=sys.stderr)
        return 1
    if failed:
        print(f"Finished with {len(failed)} failed download(s). Run the script again to retry.", file=sys.stderr)
        return 1
    print("Done.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
