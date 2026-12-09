import time

import requests
from bs4 import BeautifulSoup

TIMEOUT_SECONDS = 3       # wait at most this long for the server (and for the whole page body)
MAX_BYTES = 512 * 1024    # the <title> is near the top, so half a megabyte is more than enough
CHUNK_SIZE = 16 * 1024    # read the page in small pieces
# Some sites refuse the default "python-requests" name, so send a browser-like one.
HEADERS = {"User-Agent": "Mozilla/5.0 (Smart Clipboard Manager)"}


class TitleError(Exception):
    """Raised when the page was downloaded but no title could be taken from it."""


def normalize_url(url):
    """Remove spaces around the URL and add https:// if it starts with www."""
    if not isinstance(url, str):
        return ""
    url = url.strip()
    if url.lower().startswith("www."):
        url = "https://" + url
    return url


def extract_title(html):
    """Return the text of the <title> tag (spaces cleaned), or None if there is no title."""
    if not isinstance(html, (str, bytes)):
        return None
    soup = BeautifulSoup(html, "html.parser")
    if soup.title is None:
        return None

    # split() + join() turns new lines, tabs and double spaces into single spaces.
    title = " ".join(soup.title.get_text().split())
    if title == "":
        return None
    return title


def read_limited(response):
    """Read the page body, but at most MAX_BYTES and for at most TIMEOUT_SECONDS."""
    deadline = time.monotonic() + TIMEOUT_SECONDS
    html = b""
    for chunk in response.iter_content(chunk_size=CHUNK_SIZE):
        html += chunk
        if len(html) >= MAX_BYTES:
            break  # enough data: the title is surely in the first part
        if time.monotonic() > deadline:
            raise requests.Timeout("the page took too long to download")
    return html


def fetch_title(url):
    """Download the page at url and return its title; raise an error if it fails."""
    url = normalize_url(url)
    # stream=True: only the headers are read first, the body is read later.
    with requests.get(url, timeout=TIMEOUT_SECONDS, headers=HEADERS, stream=True) as response:
        response.raise_for_status()  # 404, 500 ... -> requests.HTTPError

        content_type = response.headers.get("Content-Type", "").lower()
        if "html" not in content_type:
            raise TitleError("Bu adres bir HTML sayfası değil")

        # requests' timeout only limits the wait for EACH piece of data, not the whole
        # download. So the body is read in pieces, with a size limit and a time limit,
        # so a huge or very slow page cannot freeze the window for long.
        # Bytes (not text) are kept, so BeautifulSoup can read the page's
        # <meta charset> and show Turkish letters correctly.
        html = read_limited(response)

    title = extract_title(html)
    if title is None:
        raise TitleError("Sayfada başlık bulunamadı")
    return title
