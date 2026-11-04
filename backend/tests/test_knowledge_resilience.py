"""Knowledge search is a bonus on a live call and must never be able to stall it.

Measured on a machine without Qdrant: a refused connection cost 4-7s per search and the first embedding
model load 34s, both on the call's event loop - the caller heard the greeting and then nothing.
"""
import threading
import time

import pytest

from app.services.knowledge import rag_service as rag


@pytest.fixture(autouse=True)
def fresh_state(monkeypatch):
    """Each test starts with no outage remembered, no model loaded and Qdrant 'configured'."""
    monkeypatch.setattr(rag, "_qdrant_down_until", 0.0)
    monkeypatch.setattr(rag, "_collection_ready", False)
    monkeypatch.setattr(rag, "_embedding_model", None)
    monkeypatch.setattr(rag, "_warmup_started", False)
    monkeypatch.setattr(rag, "_qdrant_client", None)


class Probe:
    """Stands in for socket.create_connection and counts how often it is asked."""

    def __init__(self, up: bool):
        self.up, self.calls = up, 0

    def __call__(self, address, timeout=None):
        self.calls += 1
        if not self.up:
            raise ConnectionRefusedError("refused")

        class _Conn:
            def __enter__(self_inner):
                return self_inner

            def __exit__(self_inner, *exc):
                return False

        return _Conn()


def _forbid_model_load(monkeypatch):
    def boom(*args, **kwargs):
        raise AssertionError("the embedding model must not be loaded on the request path")

    monkeypatch.setattr(rag, "TextEmbedding", boom)


def test_search_with_qdrant_down_answers_empty_immediately_and_never_loads_the_model(monkeypatch):
    probe = Probe(up=False)
    monkeypatch.setattr(rag.socket, "create_connection", probe)
    _forbid_model_load(monkeypatch)

    started = time.perf_counter()
    assert rag.search_knowledge("2BHK in Thane") == []
    assert time.perf_counter() - started < 0.5
    assert probe.calls == 1


def test_an_outage_is_remembered_so_later_turns_do_not_pay_for_it_again(monkeypatch):
    probe = Probe(up=False)
    monkeypatch.setattr(rag.socket, "create_connection", probe)

    for _ in range(5):
        assert rag.search_knowledge("villa in Mumbai") == []
    assert probe.calls == 1  # one probe for the whole outage window, not one per turn


def test_qdrant_is_tried_again_once_the_outage_window_has_passed(monkeypatch):
    probe = Probe(up=False)
    monkeypatch.setattr(rag.socket, "create_connection", probe)
    rag.search_knowledge("villa")
    monkeypatch.setattr(rag, "_qdrant_down_until", time.monotonic() - 1)  # the window is over
    rag.search_knowledge("villa")
    assert probe.calls == 2


def test_the_model_is_loaded_in_the_background_never_inside_the_search(monkeypatch):
    monkeypatch.setattr(rag.socket, "create_connection", Probe(up=True))
    loaded = threading.Event()
    loader_thread = []

    class SlowModel:
        def __init__(self, model_name):
            loader_thread.append(threading.current_thread())
            time.sleep(0.2)
            loaded.set()

    monkeypatch.setattr(rag, "TextEmbedding", SlowModel)

    started = time.perf_counter()
    assert rag.search_knowledge("2BHK") == []          # not ready yet: answers empty, does not wait
    assert time.perf_counter() - started < 0.15
    assert rag.search_knowledge("2BHK") == []          # still loading: still empty, no second loader
    assert loaded.wait(2)
    assert len(loader_thread) == 1 and loader_thread[0] is not threading.main_thread()
    assert rag.embedding_model_ready()


def test_a_search_works_normally_once_everything_is_ready(monkeypatch):
    monkeypatch.setattr(rag.socket, "create_connection", Probe(up=True))

    class Vector(list):
        def tolist(self):
            return list(self)

    class Model:
        def embed(self, texts):
            return [Vector([0.1] * rag.VECTOR_DIMENSION) for _ in texts]

    class Point:
        score = 0.9
        payload = {"text": "Sea Breeze, Navi Mumbai", "project_id": "p1"}

    class Client:
        def get_collections(self):
            class C:
                collections = [type("N", (), {"name": rag.COLLECTION_NAME})()]
            return C()

        def query_points(self, **kwargs):
            return type("R", (), {"points": [Point()]})()

    monkeypatch.setattr(rag, "_embedding_model", Model())
    monkeypatch.setattr(rag, "_qdrant_client", Client())

    results = rag.search_knowledge("sea view home")
    assert results == [{"text": "Sea Breeze, Navi Mumbai", "score": 0.9, "metadata": {"project_id": "p1"}}]


def test_a_search_that_fails_midway_switches_knowledge_off_for_a_while(monkeypatch):
    monkeypatch.setattr(rag.socket, "create_connection", Probe(up=True))

    class Model:
        def embed(self, texts):
            raise RuntimeError("model exploded")

    monkeypatch.setattr(rag, "_embedding_model", Model())
    monkeypatch.setattr(rag, "_collection_ready", True)
    assert rag.search_knowledge("villa") == []
    assert time.monotonic() < rag._qdrant_down_until  # the next turns skip it instead of failing again


def test_writes_are_skipped_not_blocked_while_qdrant_is_down(monkeypatch):
    monkeypatch.setattr(rag.socket, "create_connection", Probe(up=False))
    _forbid_model_load(monkeypatch)
    assert rag.upsert_knowledge_points([{"id": "u1", "text": "2BHK", "metadata": {}}]) == 0


def test_the_collection_check_runs_once_not_on_every_search(monkeypatch):
    calls = []

    class Client:
        def get_collections(self):
            calls.append(1)

            class C:
                collections = [type("N", (), {"name": rag.COLLECTION_NAME})()]
            return C()

    monkeypatch.setattr(rag, "_qdrant_client", Client())
    rag.ensure_collection()
    rag.ensure_collection()
    assert len(calls) == 1
