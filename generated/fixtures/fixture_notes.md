These static mock sets represent the six foundational pillars of unstructured ticket processing across ShopNest Global operations. They provide the deterministic test vectors to run local smoke verification cycles without live API consumption overhead.

### Strategic Dimensions Analysis
- **FX-01 (Normal):** Operational baseline testing.
- **FX-02 (Overloaded):** Tests filtering out long personal history while capturing payment logs.
- **FX-03 (Shorthand):** Translates user text shortcuts smoothly to RMA paths.
- **FX-04 (Incomplete):** Validates the system's ability to flag missing order IDs safely without hallucinating.
- **FX-05 (Contradictory):** Tests instructions that conflict depending on shipping transit state.
- **FX-06 (Multi-Issue):** Handles billing double-charges and appliance returns simultaneously.

### Failure Injections Added
- **FAIL-RULE-ENGINE-TIMEOUT:** Models systematic route resilience when backend tools hang.
- **FAIL-JUDGE-MALFORMED-JSON:** Tests parser fault tolerance when the model fails to emit clean structural layouts.
