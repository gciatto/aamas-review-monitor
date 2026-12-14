import pytest


@pytest.fixture(autouse=True)
def no_openreview(monkeypatch):
    """Tests never reach OpenReview: no real logins, downloads or emails."""
    import openreview  # type: ignore[import-untyped]

    def refuse(*args, **kwargs):
        raise AssertionError("tests must use a fake client")

    monkeypatch.setattr(openreview.api, "OpenReviewClient", refuse)


@pytest.fixture(autouse=True)
def no_embeddings_endpoint(monkeypatch):
    """Tests never reach an embedding endpoint, not even a local one: FakeEndpoint stands in."""
    import requests

    def refuse(*args, **kwargs):
        raise AssertionError("tests must use FakeEndpoint")

    monkeypatch.setattr(requests.Session, "post", refuse)


@pytest.fixture(autouse=True)
def private_data(tmp_path_factory, monkeypatch):
    """Tests never touch the real data folder (snapshots, papers, token, history)."""
    from aamas_review_monitor import core

    data = tmp_path_factory.mktemp("data")
    monkeypatch.setattr(core, "DIR_DATA", data)
    monkeypatch.setattr(core, "DIR_SNAPSHOTS", data / "snapshots")
    monkeypatch.setattr(core, "DIR_PAPERS", data / "papers")
    monkeypatch.setattr(core, "FILE_TOKEN", data / "token")
    monkeypatch.setattr(core, "FILE_HISTORY", data / "history.jsonl")
    monkeypatch.setattr(core, "FILE_IGNORED", data / "ignored.json")
    monkeypatch.setattr(core, "DIR_RUBRICS", data / "rubrics")
    monkeypatch.setattr(core, "FILE_REVIEW_RUBRIC", data / "review-rubric.yaml")
    monkeypatch.setattr(core, "DIR_EMBEDDINGS", data / "cache" / "embeddings")
    monkeypatch.setattr(core, "FILE_AREAS_VIEW", data / "areas-view.json")
    monkeypatch.setattr(core, "FILE_LABELS", data / "labels.json")
    monkeypatch.setattr(core, "FILE_PREFERENCES", data / "preferences.json")
    monkeypatch.setattr(core, "FILE_NOTES", data / "notes.json")
    monkeypatch.setattr(core, "DIR_PANGRAM", data / "pangram")
