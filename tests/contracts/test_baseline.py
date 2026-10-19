"""Shared HQ01 checks; fixture scores are illustrative mocks, never live grades."""

from pathlib import Path
import json

from fastapi.testclient import TestClient

from backend.contract_app import create_app, create_mock_app


ROOT = Path(__file__).resolve().parents[2]


def test_shared_host_exposes_five_offline_operations():
    client = TestClient(create_mock_app())
    operations = json.loads((ROOT / "contracts/v1/operations.json").read_text())
    for name, operation in operations.items():
        request = json.loads((ROOT / f"fixtures/contracts/v1/operations/{name}/request.json").read_text())
        expected = json.loads((ROOT / f"fixtures/contracts/v1/operations/{name}/result.json").read_text())
        response = client.post(operation["path"], json=request)
        assert response.status_code == 200
        assert response.json() == expected
