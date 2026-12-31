"""browserx links must read HTML and never pass off an empty result as a normal one."""

from __future__ import annotations

import json

import pytest
import requests

from agent_clis import browserx

URL = "https://x.test/docs"


def test_links_asks_for_html_from_sites_that_serve_markdown_to_agents(monkeypatch, capsys):
    """Mimics nextjs.org: an "agent" User-Agent gets Markdown unless HTML is requested."""

    class FakeResponse:
        status_code = 200

        def __init__(self, text: str) -> None:
            self.text = text

    def fake_get(url, *, headers=None, **kwargs):
        headers = headers or {}
        if "agent" in headers.get("User-Agent", "") and "text/html" not in headers.get("Accept", ""):
            return FakeResponse("# Docs\n\n[Alpha](/a)\n")
        return FakeResponse('<a href="/a">Alpha</a>')

    monkeypatch.setattr(requests, "get", fake_get)

    assert browserx.main(["links", URL]) == 0
    captured = capsys.readouterr()
    assert captured.out == "- Alpha: https://x.test/a\n"
    assert captured.err == ""


@pytest.mark.parametrize("fmt", ["markdown", "json"])
def test_links_notes_an_empty_result_on_stderr_only(fmt, monkeypatch, capsys):
    monkeypatch.setattr(browserx, "request_text", lambda *a, **k: "<p>No links here</p>")

    assert browserx.main(["links", URL, "--format", fmt]) == 0
    captured = capsys.readouterr()
    assert captured.err.startswith(f"note: no links found in the response from {URL}")
    assert captured.err.count("\n") == 1
    if fmt == "json":
        assert json.loads(captured.out) == []
    else:
        assert captured.out == ""
