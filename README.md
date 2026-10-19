# shopnest-poc
CUS-690 class implementation: n8n workflows, decision providers, LLM integration, and evaluation

HQ27 supplies the shared v1 contract, original 30-ticket baseline, and an offline
five-operation component harness. It is independent of the WS1 implementation.

Use **uv** for Python dependencies and commands. From a checkout with Python
3.12 and uv 0.12.5 or a compatible version:

```powershell
uv run --locked --extra dev pytest -q -p no:cacheprovider
```

The first run installs locked dependencies; tests need no credentials, provider
calls, n8n, or another running application. After dependencies are cached, add
`--offline` to `uv run` to prohibit package downloads too.

Run the explicitly labelled mock host with:

```powershell
uv run --locked uvicorn backend.app:create_mock_app --factory --host 127.0.0.1 --port 8000
```

See [HQ27 contracts, ownership, verification, and consumer coordination](docs/hq01.md).
