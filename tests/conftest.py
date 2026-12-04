import pytest
import app as taskflow


@pytest.fixture
def flask_app(tmp_path, monkeypatch):
    """
    Give every test its own temporary database.
    This protects the real TaskFlow database.
    """

    test_database = tmp_path / "taskflow_test.db"

    monkeypatch.setattr(
        taskflow,
        "DATABASE",
        str(test_database)
    )

    taskflow.app.config.update(
        TESTING=True,
        SECRET_KEY="pytest-test-secret-key"
    )

    # Create the database tables for this test.
    taskflow.create_table()

    yield taskflow.app


@pytest.fixture
def client(flask_app):
    """Create a test browser for Flask routes."""

    return flask_app.test_client()