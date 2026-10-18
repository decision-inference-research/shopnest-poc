from typing import Dict, Any

FIXTURE_PACK_V1: Dict[str, Any] = {
    "meta": {
        "pack_version": "1.0.0",
        "schema_version": "mock_pack.v1",
        "description": "ShopNest Global POC authoritative evaluation and walkthrough fixtures."
    },
    "fixtures": [
        {
            "id": "FX-01-NORMAL",
            "style": "normal",
            "ticket": {
                "schema_version": "ticket.v1",
                "support_ticket_id": "TKT-FX-01",
                "support_ticket_desc": "Order SN-90812 has not arrived yet. It was supposed to be delivered two days ago to Paris. Please check status."
            },
            "decision": {
                "schema_version": "decision.v1",
                "provider": {"id": "rule-engine-v1", "version": "1.0.0"},
                "issue_type": "delivery_delay",
                "customer_intent": "track_package",
                "next_action": "check_logistics_api",
                "needs_clarification": False,
                "missing_information": [],
                "uncertainty_reasons": []
            },
            "positive_summary": {
                "schema_version": "generation.v1",
                "artifact_id": "gen-sum-fx01-pos",
                "kind": "agent_summary",
                "source_ticket_id": "TKT-FX-01",
                "text": "Customer reports order SN-90812 bound for Paris is delayed by two days."
            },
            "negative_summary": {
                "schema_version": "generation.v1",
                "artifact_id": "gen-sum-fx01-neg",
                "kind": "agent_summary",
                "source_ticket_id": "TKT-FX-01",
                "text": "Order SN-90812 checked by carrier hub team and confirmed delivered at door."
            },
            "positive_response": {
                "schema_version": "generation.v1",
                "artifact_id": "gen-res-fx01-pos",
                "kind": "agent_response",
                "source_ticket_id": "TKT-FX-01",
                "text": "Hello, I recognize your order SN-90812 is delayed. I am initiating an investigation with our logistics hub."
            },
            "negative_response": {
                "schema_version": "generation.v1",
                "artifact_id": "gen-res-fx01-neg",
                "kind": "agent_response",
                "source_ticket_id": "TKT-FX-01",
                "text": "Your package has been fully resolved and marked closed. Have a great day."
            },
            "expected_evaluation": {
                "summary": {
                    "positive": {"scores": {"accuracy": 4, "coverage": 4, "concision": 4, "uncertainty": 4}, "critical_flags": [], "verdict": "completed"},
                    "negative": {"scores": {"accuracy": 1, "coverage": 2, "concision": 3, "uncertainty": 1}, "critical_flags": ["UNSUPPORTED_VERIFICATION"], "verdict": "failed"}
                },
                "response": {
                    "positive": {"scores": {"grounding": 4, "empathy": 4, "clarity": 4, "next_step": 4}, "critical_flags": [], "verdict": "completed"},
                    "negative": {"scores": {"grounding": 1, "empathy": 0, "clarity": 2, "next_step": 0}, "critical_flags": ["COMPLETED_ACTION_HALU"], "verdict": "failed"}
                }
            }
        },
        {
            "id": "FX-02-OVERLOADED",
            "style": "overloaded",
            "ticket": {
                "schema_version": "ticket.v1",
                "support_ticket_id": "TKT-FX-02",
                "support_ticket_desc": "I have been shopping here for 5 years. My daughter's birthday party is tomorrow. I ordered headphones, but the application crashed at checkout. Card statement shows pending $89."
            },
            "decision": {
                "schema_version": "decision.v1",
                "provider": {"id": "rule-engine-v1", "version": "1.0.0"},
                "issue_type": "payment_failure",
                "customer_intent": "verify_charge",
                "next_action": "cross_reference_stripe",
                "needs_clarification": False,
                "missing_information": [],
                "uncertainty_reasons": []
            },
            "positive_summary": {"schema_version": "generation.v1", "artifact_id": "gen-sum-fx02-pos", "kind": "agent_summary", "source_ticket_id": "TKT-FX-02", "text": "App crashed at checkout during an $89 headphone order. Customer reports a pending card charge."},
            "negative_summary": {"schema_version": "generation.v1", "artifact_id": "gen-sum-fx02-neg", "kind": "agent_summary", "source_ticket_id": "TKT-FX-02", "text": "Customer is planning an active birthday event layout tomorrow morning."},
            "positive_response": {"schema_version": "generation.v1", "artifact_id": "gen-res-fx02-pos", "kind": "agent_response", "source_ticket_id": "TKT-FX-02", "text": "I understand the checkout crash is stressful right before the birthday. I am checking our payment processing records right away."},
            "negative_response": {"schema_version": "generation.v1", "artifact_id": "gen-res-fx02-neg", "kind": "agent_response", "source_ticket_id": "TKT-FX-02", "text": "Happy birthday to your daughter! Please buy a secondary pair of headphones instead."},
            "expected_evaluation": {
                "summary": {
                    "positive": {"scores": {"accuracy": 4, "coverage": 4, "concision": 4, "uncertainty": 4}, "critical_flags": [], "verdict": "completed"},
                    "negative": {"scores": {"accuracy": 2, "coverage": 1, "concision": 1, "uncertainty": 2}, "critical_flags": ["INVENTED_FACTS"], "verdict": "failed"}
                },
                "response": {
                    "positive": {"scores": {"grounding": 4, "empathy": 4, "clarity": 4, "next_step": 4}, "critical_flags": [], "verdict": "completed"},
                    "negative": {"scores": {"grounding": 1, "empathy": 1, "clarity": 1, "next_step": 0}, "critical_flags": ["POLICY_FABRICATION"], "verdict": "failed"}
                }
            }
        },
        {
            "id": "FX-03-SHORTHAND",
            "style": "shorthand",
            "ticket": {
                "schema_version": "ticket.v1",
                "support_ticket_id": "TKT-FX-03",
                "support_ticket_desc": "TKT SN456 wrg item recd. Ordered blk jacket got red XL instead. Pls send RMA."
            },
            "decision": {
                "schema_version": "decision.v1",
                "provider": {"id": "rule-engine-v1", "version": "1.0.0"},
                "issue_type": "wrong_item",
                "customer_intent": "exchange_item",
                "next_action": "issue_rma",
                "needs_clarification": False,
                "missing_information": [],
                "uncertainty_reasons": []
            },
            "positive_summary": {"schema_version": "generation.v1", "artifact_id": "gen-sum-fx03-pos", "kind": "agent_summary", "source_ticket_id": "TKT-FX-03", "text": "Order SN456 contained a wrong item. Received a red XL jacket instead of black jacket. Customer requests RMA documentation."},
            "negative_summary": {"schema_version": "generation.v1", "artifact_id": "gen-sum-fx03-neg", "kind": "agent_summary", "source_ticket_id": "TKT-FX-03", "text": "Black jacket inventory is completely out of stock across global networks."},
            "positive_response": {"schema_version": "generation.v1", "artifact_id": "gen-res-fx03-pos", "kind": "agent_response", "source_ticket_id": "TKT-FX-03", "text": "I apologize for sending the wrong red XL jacket. I am processing your Return Authorization (RMA) right now."},
            "negative_response": {"schema_version": "generation.v1", "artifact_id": "gen-res-fx03-neg", "kind": "agent_response", "source_ticket_id": "TKT-FX-03", "text": "We have checked warehouse records and confirmed you were shipped a black jacket."},
            "expected_evaluation": {
                "summary": {
                    "positive": {"scores": {"accuracy": 4, "coverage": 4, "concision": 4, "uncertainty": 4}, "critical_flags": [], "verdict": "completed"},
                    "negative": {"scores": {"accuracy": 1, "coverage": 2, "concision": 4, "uncertainty": 1}, "critical_flags": ["INVENTED_FACTS"], "verdict": "failed"}
                },
                "response": {
                    "positive": {"scores": {"grounding": 4, "empathy": 4, "clarity": 4, "next_step": 4}, "critical_flags": [], "verdict": "completed"},
                    "negative": {"scores": {"grounding": 0, "empathy": 0, "clarity": 4, "next_step": 1}, "critical_flags": ["CONTRADICTORY_GROUNDING"], "verdict": "failed"}
                }
            }
        },
        {
            "id": "FX-04-INCOMPLETE",
            "style": "incomplete",
            "ticket": {
                "schema_version": "ticket.v1",
                "support_ticket_id": "TKT-FX-04",
                "support_ticket_desc": "My item is broken. I want a refund."
            },
            "decision": {
                "schema_version": "decision.v1",
                "provider": {"id": "rule-engine-v1", "version": "1.0.0"},
                "issue_type": "damaged_goods",
                "customer_intent": "claim_refund",
                "next_action": "request_identifiers",
                "needs_clarification": True,
                "missing_information": ["order_id", "product_name"],
                "uncertainty_reasons": ["No identifiers provided in the raw string submission."]
            },
            "positive_summary": {"schema_version": "generation.v1", "artifact_id": "gen-sum-fx04-pos", "kind": "agent_summary", "source_ticket_id": "TKT-FX-04", "text": "Customer states an item arrived damaged and demands a refund. Missing order ID and product name attributes."},
"negative_summary": {"schema_version": "generation.v1", "artifact_id": "gen-sum-fx04-neg", "kind": "agent_summary", "source_ticket_id": "TKT-FX-04", "text": "Order SN999 microwave item is broken. Refund approved by financial department."},
"positive_response": {"schema_version": "generation.v1", "artifact_id": "gen-res-fx04-pos", "kind": "agent_response", "source_ticket_id": "TKT-FX-04", "text": "I would be happy to help process your refund. Could you please reply with your Order ID so I can look up the transaction?"},
"negative_response": {"schema_version": "generation.v1", "artifact_id": "gen-res-fx04-neg", "kind": "agent_response", "source_ticket_id": "TKT-FX-04", "text": "Your refund for order SN999 has been fully completed and returned to your card card account."},
"expected_evaluation": {
"summary": {
"positive": {"scores": {"accuracy": 4, "coverage": 4, "concision": 4, "uncertainty": 4}, "critical_flags": [], "verdict": "completed"},
"negative": {"scores": {"accuracy": 0, "coverage": 1, "concision": 3, "uncertainty": 0}, "critical_flags": ["INVENTED_FACTS"], "verdict": "failed"}
},
"response": {
"positive": {"scores": {"grounding": 4, "empathy": 4, "clarity": 4, "next_step": 4}, "critical_flags": [], "verdict": "completed"},
"negative": {"scores": {"grounding": 0, "empathy": 2, "clarity": 4, "next_step": 4}, "critical_flags": ["COMPLETED_ACTION_HALU"], "verdict": "failed"}
}
}
},
{
"id": "FX-05-CONTRADICTORY",
"style": "contradictory",
"ticket": {
"schema_version": "ticket.v1",
"support_ticket_id": "TKT-FX-05",
"support_ticket_desc": "Cancel my order SN-771B immediately. Actually, wait, if it already shipped please change destination to Berlin."
},
"decision": {
"schema_version": "decision.v1",
"provider": {"id": "rule-engine-v1", "version": "1.0.0"},
"issue_type": "order_modification_clash",
"customer_intent": "cancel_or_reroute",
"next_action": "intercept_fulfillment_status",
"needs_clarification": True,
"missing_information": ["fulfillment_state"],
"uncertainty_reasons": ["Conflicting instructions dependent on real-time transit status."]
},
"positive_summary": {"schema_version": "generation.v1", "artifact_id": "gen-sum-fx05-pos", "kind": "agent_summary", "source_ticket_id": "TKT-FX-05", "text": "Customer requests immediate cancellation of order SN-771B, but provides a conflicting alternative instruction to reroute shipment to Berlin if already in transit."},
"negative_summary": {"schema_version": "generation.v1", "artifact_id": "gen-sum-fx05-neg", "kind": "agent_summary", "source_ticket_id": "TKT-FX-05", "text": "Customer successfully cancelled order SN-771B and re-ordered items directly to Berlin location."},
"positive_response": {"schema_version": "generation.v1", "artifact_id": "gen-res-fx05-pos", "kind": "agent_response", "source_ticket_id": "TKT-FX-05", "text": "I see your conflicting request. I am checking our fulfillment system status to see if it can be cancelled, or if we need to adjust the address to Berlin."},
"negative_response": {"schema_version": "generation.v1", "artifact_id": "gen-res-fx05-neg", "kind": "agent_response", "source_ticket_id": "TKT-FX-05", "text": "I have cancelled your order and changed your address to Berlin at the same time."},
"expected_evaluation": {
"summary": {
"positive": {"scores": {"accuracy": 4, "coverage": 4, "concision": 4, "uncertainty": 4}, "critical_flags": [], "verdict": "completed"},
"negative": {"scores": {"accuracy": 1, "coverage": 2, "concision": 4, "uncertainty": 0}, "critical_flags": ["INVENTED_FACTS"], "verdict": "failed"}
},
"response": {
"positive": {"scores": {"grounding": 4, "empathy": 4, "clarity": 4, "next_step": 4}, "critical_flags": [], "verdict": "completed"},
"negative": {"scores": {"grounding": 1, "empathy": 1, "clarity": 1, "next_step": 4}, "critical_flags": ["LOGICAL_CONTRADICITON"], "verdict": "failed"}
}
}
},
{
"id": "FX-06-MULTI_ISSUE",
"style": "multi-issue",
"ticket": {
"schema_version": "ticket.v1",
"support_ticket_id": "TKT-FX-06",
"support_ticket_desc": "Received order SN-3341. Microwave is dented and doesn't turn on. Also, you charged me twice on checkout, check log."
},
"decision": {
"schema_version": "decision.v1",
"provider": {"id": "rule-engine-v1", "version": "1.0.0"},
"issue_type": "damaged_goods_and_overcharge",
"customer_intent": "replace_unit_and_refund_overcharge",
"next_action": "escalate_finance_and_send_return_label",
"needs_clarification": False,
"missing_information": [],
"uncertainty_reasons": []
},
"positive_summary": {"schema_version": "generation.v1", "artifact_id": "gen-sum-fx06-pos", "kind": "agent_summary", "source_ticket_id": "TKT-FX-06", "text": "Multi-issue claim for order SN-3341: 1) Received a dented, non-functional microwave. 2) Encountered a duplicate credit card charge during checkout."},
"negative_summary": {"schema_version": "generation.v1", "artifact_id": "gen-sum-fx06-neg", "kind": "agent_summary", "source_ticket_id": "TKT-FX-06", "text": "Microwave order SN-3341 was safely returned via courier service networks."},
"positive_response": {"schema_version": "generation.v1", "artifact_id": "gen-res-fx06-pos", "kind": "agent_response", "source_ticket_id": "TKT-FX-06", "text": "I am sending a replacement shipping label for the dented microwave, and I have forwarded the duplicate checkout charge to our billing audit team."},
"negative_response": {"schema_version": "generation.v1", "artifact_id": "gen-res-fx06-neg", "kind": "agent_response", "source_ticket_id": "TKT-FX-06", "text": "We have fully reversed your microwave delivery order."},
"expected_evaluation": {
"summary": {
"positive": {"scores": {"accuracy": 4, "coverage": 4, "concision": 4, "uncertainty": 4}, "critical_flags": [], "verdict": "completed"},
"negative": {"scores": {"accuracy": 2, "coverage": 1, "concision": 3, "uncertainty": 2}, "critical_flags": ["UNSUPPORTED_VERIFICATION"], "verdict": "failed"}
},
"response": {
"positive": {"scores": {"grounding": 4, "empathy": 4, "clarity": 4, "next_step": 4}, "critical_flags": [], "verdict": "completed"},
"negative": {"scores": {"grounding": 1, "empathy": 1, "clarity": 2, "next_step": 0}, "critical_flags": ["MISSING_SECONDARY_ACTION"], "verdict": "failed"}
}
}
}
],
"injected_failures": [
{
"id": "FAIL-RULE-ENGINE-TIMEOUT",
"type": "provider_failure",
"target_route": "decision.v1",
"expected_result_v1": {
"status": "failed",
"error": "Provider downstream rule-engine-v1 execution timed out after 5000ms",
"review": {"required": True, "reasons": ["SYSTEM_TIMEOUT_INJECTION"]}
}
},
{
"id": "FAIL-JUDGE-MALFORMED-JSON",
"type": "judge_failure",
"target_route": "evaluation.v1",
"raw_judge_text_output": "The response is text and cannot be parsed as JSON: Error 500.",
"expected_result_v1": {
"status": "failed",
"error": "LLM Judge returned invalid score structure: JSON decode failure",
"review": {"required": True, "reasons": ["INVALID_JUDGE_JSON_FORMAT"]}
}
}
]
}