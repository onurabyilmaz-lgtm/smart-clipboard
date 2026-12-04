import requests
from bs4 import BeautifulSoup

TIMEOUT_SECONDS = 5  # wait at most this long for the server
# Some sites refuse the default "python-requests" name, so send a browser-like one.
HEADERS = {"User-Agent": "Mozilla/5.0 (Smart Clipboard Manager)"}


class TitleError(Exception):
    """Raised when the page was downloaded but no title could be taken from it."""


def normalize_url(url):
    """Remove spaces around the URL and add https:// if it starts with www."""
    url = url.strip()
    if url.lower().startswith("www."):
        url = "https://" + url
    return url


def extract_title(html):
    """Return the text of the <title> tag (spaces cleaned), or None if there is no title."""
    soup = BeautifulSoup(html, "html.parser")
    if soup.title is None:
        return None

    # split() + join() turns new lines, tabs and double spaces into single spaces.
    title = " ".join(soup.title.get_text().split())
    if title == "":
        return None
    return title


def fetch_title(url):
    """Download the page at url and return its title; raise an error if it fails."""
    url = normalize_url(url)
    # stream=True: only the headers are read first, the body is read later.
    with requests.get(url, timeout=TIMEOUT_SECONDS, headers=HEADERS, stream=True) as response:
        response.raise_for_status()  # 404, 500 ... -> requests.HTTPError

        content_type = response.headers.get("Content-Type", "").lower()
        if "html" not in content_type:
            raise TitleError("Bu adres bir HTML sayfası değil")

        # Bytes (not text) are given to BeautifulSoup, so it can read the
        # <meta charset> of the page and show Turkish letters correctly.
        html = response.content

    title = extract_title(html)
    if title is None:
        raise TitleError("Sayfada başlık bulunamadı")
    return title
