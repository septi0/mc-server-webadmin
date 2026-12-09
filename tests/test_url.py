import pytest
from mcadmin.utils.url import sanitize_url_path


@pytest.mark.parametrize("url", ["/dashboard", "/instances/1/backups", "/a/b?c=d"])
def test_local_paths_pass(url):
    assert sanitize_url_path(url, fallback="/x/") == url.split("?")[0]


@pytest.mark.parametrize("url", [
    "",
    "dashboard",
    "//evil.com",
    "/\\evil.com",
    "\\\\evil.com",
    "https://evil.com",
    "/\tevil.com",
    "/dash\nboard",
    "javascript:alert(1)",
])
def test_unsafe_urls_fall_back(url):
    assert sanitize_url_path(url, fallback="/x/") == "/x/"
