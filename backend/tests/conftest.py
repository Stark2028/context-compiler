import pytest


@pytest.fixture(autouse=True)
def allow_test_client_host(monkeypatch):
    monkeypatch.setenv("CC_ALLOWED_HOSTS", "testserver,localhost,127.0.0.1")
