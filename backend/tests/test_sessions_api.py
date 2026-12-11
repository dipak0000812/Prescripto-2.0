import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import clear_settings_cache
from app.db.database import Base, get_db_session
from app.main import app


@pytest.fixture()
def client(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("DATABASE_URL", "sqlite+pysqlite:///:memory:")
    monkeypatch.setenv("ENABLE_OLLAMA", "false")
    clear_settings_cache()

    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    testing_session_factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    def override_get_db():
        session = testing_session_factory()
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    app.dependency_overrides[get_db_session] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
    clear_settings_cache()


def test_create_session_returns_greeting(client: TestClient) -> None:
    response = client.post("/sessions")
    assert response.status_code == 200
    payload = response.json()
    assert payload["session_id"]
    assert payload["state"] == "GREETING"
    assert "Zenkai" in payload["greeting"]
    cookie_name = f"zenkai_session_{payload['session_id']}"
    capability = client.cookies.get(cookie_name)
    assert capability
    assert capability not in response.text
    set_cookie = response.headers["set-cookie"].lower()
    assert "httponly" in set_cookie
    assert "samesite=lax" in set_cookie


def test_send_message_advances_state(client: TestClient) -> None:
    session = client.post("/sessions").json()
    response = client.post(
        f"/sessions/{session['session_id']}/messages",
        json={"content": "Yes, you may store my information."},
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["state"] != "GREETING"
    assert payload["intake"]["consent"]["consent_to_store_information"] is True


def test_get_session_returns_messages(client: TestClient) -> None:
    session = client.post("/sessions").json()
    client.post(
        f"/sessions/{session['session_id']}/messages",
        json={"content": "My father needs help at home."},
    )
    response = client.get(f"/sessions/{session['session_id']}")
    assert response.status_code == 200
    payload = response.json()
    assert len(payload["messages"]) >= 2
    assert payload["completion_percent"] >= 0


def test_session_data_is_not_available_without_its_capability_cookie(
    client: TestClient,
) -> None:
    session = client.post("/sessions").json()
    session_id = session["session_id"]
    client.cookies.clear()

    response = client.get(f"/sessions/{session_id}")

    assert response.status_code == 404
    assert response.json()["detail"] == "Session not found or access denied"


def test_capability_cookie_is_scoped_to_its_session(client: TestClient) -> None:
    first_session = client.post("/sessions").json()
    second_session = client.post("/sessions").json()
    client.cookies.delete(f"zenkai_session_{first_session['session_id']}")

    first_response = client.get(f"/sessions/{first_session['session_id']}")

    assert first_response.status_code == 404
    assert first_response.json()["detail"] == "Session not found or access denied"
    assert client.get(f"/sessions/{second_session['session_id']}").status_code == 200
