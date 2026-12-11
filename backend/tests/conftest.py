import os
from uuid import uuid4

# App startup must never connect to or create tables in the development DB.
os.environ["DATABASE_URL"] = "sqlite://"
os.environ["SIMULATED_LATENCY_MS"] = "0"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402
from sqlalchemy.engine import make_url  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

from app.db import Base, get_db  # noqa: E402
from app.main import app  # noqa: E402
from app.seed import seed  # noqa: E402


@pytest.fixture
def database_sessions():
    url = os.getenv("TEST_DATABASE_URL")
    admin = None
    schema = None
    if url:
        parsed = make_url(url)
        if parsed.drivername != "postgresql+psycopg" or not (parsed.database or "").endswith("_test"):
            raise ValueError("TEST_DATABASE_URL must use postgresql+psycopg and a database ending in _test")
        # A fresh private schema per test isolates data and resets seeded IDs.
        schema = "test_" + uuid4().hex
        admin = create_engine(url)
        with admin.begin() as connection:
            connection.execute(text(f'CREATE SCHEMA "{schema}"'))
        engine = create_engine(url, connect_args={"options": f"-csearch_path={schema}"})
    else:
        engine = create_engine(
            "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
        )
    try:
        Base.metadata.create_all(bind=engine)
        sessions = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
        with sessions() as db:
            seed(db)
        yield sessions
    finally:
        engine.dispose()
        if admin is not None:
            with admin.begin() as connection:
                connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
            admin.dispose()


@pytest.fixture
def db(database_sessions):
    with database_sessions() as session:
        yield session


@pytest.fixture
def client(database_sessions):
    def override_get_db():
        with database_sessions() as db:
            yield db

    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.clear()
