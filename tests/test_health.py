from fastapi.testclient import TestClient


def test_health_returns_checks(client: TestClient) -> None:
    response = client.get("/health")
    assert response.status_code in (200, 503)
    data = response.json()
    assert data["status"] in ("healthy", "unhealthy")
    assert "checks" in data
    assert "mysql" in data["checks"]
    assert "redis" in data["checks"]
