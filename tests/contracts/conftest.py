"""Every shared check runs without external HTTP/provider access."""
import urllib.request

import httpx
import pytest


@pytest.fixture(autouse=True)
def no_external_network(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("Shared contract checks must not call external services")
    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", forbidden)
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", forbidden)
    monkeypatch.setattr(urllib.request, "urlopen", forbidden)
