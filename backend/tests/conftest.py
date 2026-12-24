"""Tests never open a browser, spend a search, ask an outside service, or touch the real database."""

import pytest

from app.web.reputation import Vouch


@pytest.fixture(autouse=True)
def offline(monkeypatch, tmp_path):
    def no_browser(url):
        raise AssertionError(f"a test tried to open {url} in a real browser")

    def look_up(company, domain):
        """Outside sources know the fictional Nexora's real site and nothing else."""
        if domain == "nexora.example":
            return Vouch(independent=True, source="Wikidata", age_days=4000)
        return Vouch()

    monkeypatch.setattr("app.web.scraper._render", no_browser)
    monkeypatch.setattr("app.web.search.SERPAPI_API_KEY", "")
    monkeypatch.setattr("app.config.SCREENSHOT_READER", "model")  # the scripted model; tests/test_ocr.py reads for real
    monkeypatch.setattr("app.config.BOT_CHECK_BITS", 0)
    monkeypatch.setattr("app.web.reputation.look_up", look_up)
    monkeypatch.setattr("app.store.store._url", f"sqlite:///{(tmp_path / 'test.db').as_posix()}")
    monkeypatch.setattr("app.store.store._engine", None)
    yield
    from app.store import store

    store.close()
