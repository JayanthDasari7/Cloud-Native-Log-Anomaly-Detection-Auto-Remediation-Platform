from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from app import database
from app.main import create_app


def test_console_and_api(client):
    assert "Workload console" in client.get("/").text
    for url in ("/static/console.js", "/static/style.css", "/docs", "/openapi.json"):
        assert client.get(url).status_code == 200
    assert client.get("/health").json() == {"status": "alive"}
    assert client.get("/ready").json() == {"status": "ready", "completed": 0}


def test_counter_persists_across_restarts(credentials):
    for expected in (1, 2):
        with TestClient(create_app()) as c:
            assert c.get("/work").json()["completed"] == expected


def test_concurrent_increments(client):
    with ThreadPoolExecutor(max_workers=5) as pool:
        results = list(
            pool.map(lambda _: client.get("/work").json()["completed"], range(20))
        )
    assert sorted(results) == list(range(1, 21))


def test_database_outage(client, monkeypatch):
    def offline(engine):
        raise OperationalError("private data", None, Exception())

    monkeypatch.setattr(database, "read_count", offline)
    monkeypatch.setattr(database, "do_work", offline)
    for route in ("/ready", "/work"):
        response = client.get(route)
        assert response.status_code == 503
        assert "private data" not in response.text
    assert client.get("/health").status_code == 200
    assert client.get("/status").json()["recent"][-1]["status"] == 503
