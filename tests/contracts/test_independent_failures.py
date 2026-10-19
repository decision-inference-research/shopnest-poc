"""Independent branches and aggregate precedence must survive combined faults."""
import asyncio

import httpx

from backend.contract_app import create_mock_app
from backend.common.contract_runner import run_pack
from backend.common.contract_v1 import FIXTURES, OPERATIONS, load_json


def test_refusal_does_not_stop_independent_response_timeout():
    pack = load_json(FIXTURES / "scenarios/independent-failures.json")
    async def run():
        calls = []
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=create_mock_app()), base_url="http://test.invalid") as client:
            async def send(operation, request):
                calls.append(operation)
                return await client.post(OPERATIONS[operation]["path"], json=request,
                                         headers={"X-Mock-Scenario": "independent-failures"})
            actual = await run_pack(pack["input"], send)
        assert calls == ["decisions", "summaries", "customer-responses"]
        assert actual["stage_statuses"] == {
            "decision": "completed", "agent_summary": "refused", "customer_response": "failed",
            "summary_evaluation": "skipped", "response_evaluation": "skipped",
        }
        assert actual["final"]["status"] == "failed"
        assert actual["final"]["error"]["code"] == "PROVIDER_TIMEOUT"
        assert actual["http_status"] == 504
        assert actual["final"]["review"]["reasons"] == [
            "agent_summary:PROVIDER_REFUSED", "customer_response:PROVIDER_TIMEOUT",
        ]
        assert actual["records"]["summary_evaluation"] is None
        assert actual["records"]["response_evaluation"] is None
    asyncio.run(run())
