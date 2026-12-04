from helpers import check

import requests
import scraper
from scraper import TitleError, extract_title, fetch_title, normalize_url

# None of these tests use the internet: extract_title() gets HTML written here,
# and for fetch_title() requests.get is replaced with a fake one.


def test_normal_page():
    """A normal page gives the text of its <title>."""
    html = "<html><head><title>Python</title></head><body><h1>Merhaba</h1></body></html>"
    check("normal page -> 'Python'", extract_title(html) == "Python")


def test_no_title():
    """A page without <title>, or with an empty one, gives None."""
    check("no <title> -> None", extract_title("<html><body><p>Başlık yok</p></body></html>") is None)
    check("empty <title> -> None", extract_title("<html><head><title>   </title></head></html>") is None)
    check("not HTML at all -> None", extract_title("sadece düz bir metin") is None)
    check("empty string -> None", extract_title("") is None)


def test_spaces_and_lines():
    """Spaces, tabs and new lines in the title become single spaces."""
    html = "<title>\n    Smart   Clipboard\n\t Manager  \r\n</title>"
    check("multi-line title -> one clean line", extract_title(html) == "Smart Clipboard Manager")


def test_turkish_title():
    """Turkish letters stay correct, both from text and from bytes with <meta charset>."""
    title = "Çiğköfte Şöleni — İzmir'de ılık bir gün"
    html = f'<html><head><meta charset="utf-8"><title>{title}</title></head></html>'
    check("Turkish title from str", extract_title(html) == title)
    check("Turkish title from utf-8 bytes", extract_title(html.encode("utf-8")) == title)

    old_html = f'<html><head><meta charset="windows-1254"><title>{title}</title></head></html>'
    check("Turkish title from windows-1254 bytes",
          extract_title(old_html.encode("windows-1254")) == title)


def test_normalize_url():
    """www. addresses get https://, other addresses only lose the spaces around them."""
    check("www. gets https://", normalize_url("www.python.org") == "https://www.python.org")
    check("spaces removed", normalize_url("  https://a.com \n") == "https://a.com")
    check("http stays http", normalize_url("http://a.com") == "http://a.com")


class FakeResponse:
    """A small stand-in for requests' Response, used instead of a real download."""

    def __init__(self, content, content_type="text/html; charset=utf-8", status_code=200):
        self.content = content
        self.headers = {"Content-Type": content_type}
        self.status_code = status_code

    def iter_content(self, chunk_size):
        """Give the content in pieces of chunk_size bytes, like the real Response."""
        for start in range(0, len(self.content), chunk_size):
            yield self.content[start:start + chunk_size]

    def raise_for_status(self):
        """Raise HTTPError for 4xx/5xx codes, like the real Response."""
        if self.status_code >= 400:
            raise requests.HTTPError(f"{self.status_code} error", response=self)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def fake_get(response, calls):
    """Return a fake requests.get that remembers its arguments and gives back response."""
    def get(url, **kwargs):
        calls.append((url, kwargs))
        return response
    return get


def test_fetch_title():
    """fetch_title() uses a timeout of at most 3 s, returns the title and raises TitleError for bad pages."""
    real_get = scraper.requests.get
    calls = []
    try:
        scraper.requests.get = fake_get(FakeResponse("<title>Örnek Site</title>".encode("utf-8")), calls)
        check("fetch: title returned", fetch_title("www.ornek.com") == "Örnek Site")
        check("fetch: www. address fixed", calls[-1][0] == "https://www.ornek.com")
        check("fetch: timeout is at most 3 seconds", 0 < calls[-1][1]["timeout"] <= 3)

        scraper.requests.get = fake_get(FakeResponse(b"%PDF-1.7", "application/pdf"), calls)
        try:
            fetch_title("https://a.com/belge.pdf")
            check("fetch: PDF raises TitleError", False)
        except TitleError as error:
            check("fetch: PDF raises TitleError", "HTML" in str(error))

        scraper.requests.get = fake_get(FakeResponse(b"<html><body>yok</body></html>"), calls)
        try:
            fetch_title("https://a.com")
            check("fetch: no title raises TitleError", False)
        except TitleError as error:
            check("fetch: no title raises TitleError", "başlık" in str(error))

        scraper.requests.get = fake_get(FakeResponse(b"", status_code=404), calls)
        try:
            fetch_title("https://a.com/yok")
            check("fetch: 404 raises HTTPError", False)
        except requests.HTTPError:
            check("fetch: 404 raises HTTPError", True)
    finally:
        scraper.requests.get = real_get


def test_read_limited():
    """A huge page is read only up to MAX_BYTES; a too slow page raises Timeout."""
    big_page = b"<title>Buyuk</title>" + b"x" * (5 * scraper.MAX_BYTES)
    data = scraper.read_limited(FakeResponse(big_page))
    check("big page: stops near MAX_BYTES", scraper.MAX_BYTES <= len(data) < scraper.MAX_BYTES + scraper.CHUNK_SIZE)
    check("big page: title still found", extract_title(data) == "Buyuk")

    # Fake clock: every call is 2 seconds later, so the deadline passes quickly.
    real_monotonic = scraper.time.monotonic
    fake_now = [0]

    def fake_monotonic():
        fake_now[0] += 2
        return fake_now[0]

    scraper.time.monotonic = fake_monotonic
    try:
        scraper.read_limited(FakeResponse(b"y" * (4 * scraper.CHUNK_SIZE)))
        check("slow page raises Timeout", False)
    except requests.Timeout:
        check("slow page raises Timeout", True)
    finally:
        scraper.time.monotonic = real_monotonic


def run():
    """Run all scraper tests (no internet needed)."""
    test_normal_page()
    test_no_title()
    test_spaces_and_lines()
    test_turkish_title()
    test_normalize_url()
    test_fetch_title()
    test_read_limited()
