import urllib.parse

__all__ = ["sanitize_url_path"]


def sanitize_url_path(url: str, *, fallback: str = "/") -> str:
    """Return url's path if it is a local path, fallback otherwise"""
    if not url or not isinstance(url, str):
        return fallback

    # backslashes and control characters can turn a path into another host in browsers
    if "\\" in url or any(ord(c) < 0x20 or ord(c) == 0x7F for c in url):
        return fallback

    if not url.startswith("/") or url.startswith("//"):
        return fallback

    parsed = urllib.parse.urlparse(url)
    if parsed.scheme or parsed.netloc:
        return fallback

    return parsed.path
