import os

import pytest
from sqlalchemy.engine import make_url
from dotenv import load_dotenv

load_dotenv()

# Must be set before importing app
TEST_URL = os.environ.get("TEST_DATABASE_URL", "sqlite://")
url = make_url(TEST_URL)
if TEST_URL != "sqlite://" and not (url.database or "").endswith("_test"):
    raise RuntimeError("The test database name must end with _test")
os.environ["DATABASE_URL"] = TEST_URL

from app import app as flask_app
from extensions import db


@pytest.fixture
def app():
    """Fresh tables for every test."""
    flask_app.config["TESTING"] = True
    with flask_app.app_context():
        db.create_all()
        yield flask_app
        db.session.remove()
        db.drop_all()


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def id_uzytkownika(client):
    response = client.post("/api/uzytkownicy", json={
        "email": "jan@example.com", "nazwa": "jan",
        "haslo": "haslo1234", "nazwa_wyswietlana": "Jan",
    })
    assert response.status_code == 201
    return response.get_json()["id"]