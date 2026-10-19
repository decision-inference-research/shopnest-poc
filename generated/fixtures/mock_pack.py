"""Load the published fixture pack without creating or modifying files."""

from pathlib import Path

from backend.common.contract_v1 import load_json


_JSON_PATH = Path(__file__).with_name("mock_pack.v1.json")
FIXTURE_PACK_V1 = load_json(_JSON_PATH)
