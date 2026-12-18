"""How the workbench reaches its database: docker exec locally, TCP psql in compose."""

import pytest

from src.live_fetcher.operations import local_data, workbench


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for name in ("CN340_WORKBENCH_PG_DSN", "CN340_LOCAL_DB_HOSTS", "CN340_LOCAL_SUPABASE_URL",
                 "CN340_LOCAL_JWT_SECRET"):
        monkeypatch.delenv(name, raising=False)


def test_default_uses_docker_exec_into_the_local_container():
    command = workbench._psql_command()
    assert command[:4] == ["docker", "exec", "-i", workbench._DB]
    assert "ON_ERROR_STOP=1" in command


def test_dsn_uses_tcp_psql_for_a_declared_compose_service(monkeypatch):
    monkeypatch.setenv("CN340_LOCAL_DB_HOSTS", "db,rest")
    monkeypatch.setenv("CN340_LOCAL_SUPABASE_URL", "http://rest:3000")
    monkeypatch.setenv("CN340_WORKBENCH_PG_DSN", "postgresql://postgres@db:5432/postgres")
    assert workbench._psql_command()[:2] == ["psql", "postgresql://postgres@db:5432/postgres"]


@pytest.mark.parametrize("dsn", [
    "postgresql://postgres@db.project.supabase.co:5432/postgres",  # hosted
    "postgresql://postgres@db:5432/postgres",                       # service not declared
    "host=127.0.0.1 dbname=postgres",                               # keyword form is not checked
])
def test_non_local_or_unparsed_dsn_is_refused(monkeypatch, dsn):
    monkeypatch.setenv("CN340_WORKBENCH_PG_DSN", dsn)
    with pytest.raises(RuntimeError):
        workbench._psql_command()


def test_hosted_rest_url_is_refused_even_with_local_dsn(monkeypatch):
    monkeypatch.setenv("CN340_LOCAL_SUPABASE_URL", "https://project.supabase.co")
    monkeypatch.setenv("CN340_WORKBENCH_PG_DSN", "postgresql://postgres@127.0.0.1:55439/postgres")
    with pytest.raises(RuntimeError, match="approved local database"):
        workbench._psql_command()


def test_local_storage_uses_env_secret_without_docker(monkeypatch):
    monkeypatch.setenv("CN340_LOCAL_DB_HOSTS", "rest")
    monkeypatch.setenv("CN340_LOCAL_SUPABASE_URL", "http://rest:3000")
    monkeypatch.setenv("CN340_LOCAL_JWT_SECRET", "test-secret-not-real")
    monkeypatch.setattr(local_data, "docker", lambda *_: pytest.fail("docker must not be called"))
    store = local_data.local_storage()
    assert store.base_url.startswith("http://rest:3000")
