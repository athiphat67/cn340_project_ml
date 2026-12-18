from src.live_fetcher.operations import server


def test_default_origins_are_port_7860(monkeypatch):
    monkeypatch.delenv("CN340_PUBLIC_PORT", raising=False)
    monkeypatch.delenv("PORT", raising=False)
    assert server.local_origins() == {"http://127.0.0.1:7860", "http://localhost:7860"}


def test_docker_host_port_is_the_browser_origin(monkeypatch):
    monkeypatch.setenv("PORT", "7860")
    monkeypatch.setenv("CN340_PUBLIC_PORT", "8080")
    origins = server.local_origins()
    assert origins == {"http://127.0.0.1:8080", "http://localhost:8080"}
    for other in ("http://localhost:7860", "http://evil.example:8080", "http://192.168.1.5:8080", ""):
        assert other not in origins


def test_dev_server_port_is_used_without_docker(monkeypatch):
    monkeypatch.delenv("CN340_PUBLIC_PORT", raising=False)
    monkeypatch.setenv("PORT", "7861")
    assert server.local_origins() == {"http://127.0.0.1:7861", "http://localhost:7861"}
