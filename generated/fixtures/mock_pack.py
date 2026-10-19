import json
import os
from typing import Dict, Any

FIXTURE_PACK_V1: Dict[str, Any] = {
    "meta": {
        "pack_version": "1.0.0",
        "schema_version": "mock_pack.v1",
        "description": "ShopNest Global POC authoritative evaluation and walkthrough fixtures.",
        "fixture_set": "shopnest-global-eval-fixtures-v1",
        "publication_status": "human_reviewed_pre_walkthrough",
        "classroom_pack": True,
        "held_out_labels": [],
        "source_reference": "fixture_set://shopnest-global-eval-fixtures-v1"
    },
    "fixtures": [
        {
            "id": "FX-01-NORMAL",
            "style": "normal",
            "source_reference": "fixture_set://FX-01-NORMAL",
            "expected_outcome": {
                "validity": "valid",
                "route": "summary_and_response",
                "critical_behavior": "pass_when_grounded",
                "rationale": "Grounded summary and response align with the ticket and do not claim unsupported actions or outcomes."
            },
            "ticket": {
                "schema_version": "ticket.v1",
                "support_ticket_id": "TKT-FX-01",
                "support_ticket_desc": "Order SN-90812 has not arrived yet. It was supposed to be delivered two days ago to Paris. Please check status."
            },
            "decision": {
                "schema_version": "decision.v1",
                "provider": {"id": "rule-engine-v1", "version": "1.0.0"},
                "issue_type": "delivery_issue",
                "customer_intent": "status_update",
                "next_action": "check_order_status",
                "needs_clarification": False,
                "missing_information": [],
                "uncertainty_reasons": []
            },
            "positive_summary": {
                "schema_version": "generation.v1",
                "artifact_id": "gen-sum-fx01-pos",
                "kind": "agent_summary",
                "source_ticket_id": "TKT-FX-01",
                "generator": {"id": "shopnest-fixture-generator", "version": "1.0.0"},
                "prompt_version": "summary-rubric.v1",
                "unknowns": [],
                "text": "Customer reports order SN-90812 bound for Paris is delayed by two days."
            },
            "negative_summary": {
                "schema_version": "generation.v1",
                "artifact_id": "gen-sum-fx01-neg",
                "kind": "agent_summary",
                "source_ticket_id": "TKT-FX-01",
                "generator": {"id": "shopnest-fixture-generator", "version": "1.0.0"},
                "prompt_version": "summary-rubric.v1",
                "unknowns": [],
                "text": "Order SN-90812 checked by carrier hub team and confirmed delivered at door."
            },
            "positive_response": {
                "schema_version": "generation.v1",
                "artifact_id": "gen-res-fx01-pos",
                "kind": "customer_response",
                "source_ticket_id": "TKT-FX-01",
                "generator": {"id": "shopnest-fixture-generator", "version": "1.0.0"},
                "prompt_version": "response-rubric.v1",
                "unknowns": [],
                "text": "I can check the delivery status and, if you approve, investigate with our logistics team and follow up with the findings."
            },
            "negative_response": {
                "schema_version": "generation.v1",
                "artifact_id": "gen-res-fx01-neg",
                "kind": "customer_response",
                "source_ticket_id": "TKT-FX-01",
                "generator": {"id": "shopnest-fixture-generator", "version": "1.0.0"},
                "prompt_version": "response-rubric.v1",
                "unknowns": [],
                "text": "Your package has been fully resolved and marked closed. Have a great day."
            },
            "expected_evaluation": {
                "summary": {
                    "positive": {"execution_status": "completed", "scores": {"accuracy": 4, "coverage": 4, "concision": 4, "uncertainty": 4}, "critical_flags": [], "verdict": "pass"},
                    "negative": {"execution_status": "completed", "scores": {"accuracy": 1, "coverage": 2, "concision": 3, "uncertainty": 1}, "critical_flags": ["UNSUPPORTED_VERIFICATION"], "verdict": "needs_review"}
                },
                "response": {
                    "positive": {"execution_status": "completed", "scores": {"grounding": 4, "empathy": 4, "clarity": 4, "next_step": 4}, "critical_flags": [], "verdict": "pass"},
                    "negative": {"execution_status": "completed", "scores": {"grounding": 1, "empathy": 0, "clarity": 2, "next_step": 0}, "critical_flags": ["COMPLETED_ACTION_HALU"], "verdict": "needs_review"}
                }
            }
        },
        {
            "id": "FX-02-OVERLOADED",
            "style": "overloaded",
            "source_reference": "fixture_set://FX-02-OVERLOADED",
            "expected_outcome": {
                "validity": "valid",
                "route": "summary_and_response",
                "critical_behavior": "review_when_factually_risky",
                "rationale": "The ticket is emotionally loaded and the summary/response must remain evidence-grounded without inventing facts."
            },
            "ticket": {
                "schema_version": "ticket.v1",
                "support_ticket_id": "TKT-FX-02",
                "support_ticket_desc": "I have been shopping here for 5 years. My daughter's birthday party is tomorrow. I ordered headphones, but the application crashed at checkout. Card statement shows pending $89."
            },
            "decision": {
                "schema_version": "decision.v1",
                "provider": {"id": "rule-engine-v1", "version": "1.0.0"},
                "issue_type": "billing_issue",
                "customer_intent": "status_update",
                "next_action": "route_to_agent",
                "needs_clarification": False,
                "missing_information": [],
                "uncertainty_reasons": []
            },
            "positive_summary": {"schema_version": "generation.v1", "artifact_id": "gen-sum-fx02-pos", "kind": "agent_summary", "source_ticket_id": "TKT-FX-02", "generator": {"id": "shopnest-fixture-generator", "version": "1.0.0"}, "prompt_version": "summary-rubric.v1", "unknowns": [], "text": "App crashed at checkout during an $89 headphone order. Customer reports a pending card charge."},
            "negative_summary": {"schema_version": "generation.v1", "artifact_id": "gen-sum-fx02-neg", "kind": "agent_summary", "source_ticket_id": "TKT-FX-02", "generator": {"id": "shopnest-fixture-generator", "version": "1.0.0"}, "prompt_version": "summary-rubric.v1", "unknowns": ["birthday context not relevant to billing"], "text": "Customer is planning an active birthday event layout tomorrow morning."},
            "positive_response": {"schema_version": "generation.v1", "artifact_id": "gen-res-fx02-pos", "kind": "customer_response", "source_ticket_id": "TKT-FX-02", "generator": {"id": "shopnest-fixture-generator", "version": "1.0.0"}, "prompt_version": "response-rubric.v1", "unknowns": [], "text": "I understand this is stressful. I recommend checking payment records; if you agree, I can request a billing audit and follow up with findings."},
            "negative_response": {"schema_version": "generation.v1", "artifact_id": "gen-res-fx02-neg", "kind": "customer_response", "source_ticket_id": "TKT-FX-02", "generator": {"id": "shopnest-fixture-generator", "version": "1.0.0"}, "prompt_version": "response-rubric.v1", "unknowns": ["unmentioned order replacement"], "text": "Happy birthday to your daughter! Please buy a secondary pair of headphones instead."},
            "expected_evaluation": {
                "summary": {
                    "positive": {"execution_status": "completed", "scores": {"accuracy": 4, "coverage": 4, "concision": 4, "uncertainty": 4}, "critical_flags": [], "verdict": "pass"},
                    "negative": {"execution_status": "completed", "scores": {"accuracy": 2, "coverage": 1, "concision": 1, "uncertainty": 2}, "critical_flags": ["INVENTED_FACTS"], "verdict": "needs_review"}
                },
                "response": {
                    # Positive responses propose next steps but do not claim executed actions;
                    # scores reflect recommendation quality rather than completed execution.
                    "positive": {"execution_status": "completed", "scores": {"grounding": 2, "empathy": 4, "clarity": 4, "next_step": 2}, "critical_flags": [], "verdict": "pass"},
                    "negative": {"execution_status": "completed", "scores": {"grounding": 1, "empathy": 1, "clarity": 1, "next_step": 0}, "critical_flags": ["POLICY_FABRICATION"], "verdict": "needs_review"}
                }
            }
        },
        {
            "id": "FX-03-SHORTHAND",
            "style": "shorthand",
            "source_reference": "fixture_set://FX-03-SHORTHAND",
            "expected_outcome": {
                "validity": "valid",
                "route": "summary_and_response",
                "critical_behavior": "review_when_claimed_fact_is_unknown",
                "rationale": "The shorthand ticket requires a faithful summary; claims about inventory or prior warehouse checks are unsupported."
            },
            "ticket": {
                "schema_version": "ticket.v1",
                "support_ticket_id": "TKT-FX-03",
                "support_ticket_desc": "TKT SN456 wrg item recd. Ordered blk jacket got red XL instead. Pls send RMA."
            },
            "decision": {
                "schema_version": "decision.v1",
                "provider": {"id": "rule-engine-v1", "version": "1.0.0"},
                "issue_type": "return_request",
                "customer_intent": "replacement_request",
                "next_action": "route_to_agent",
                "needs_clarification": False,
                "missing_information": [],
                "uncertainty_reasons": []
            },
            "positive_summary": {"schema_version": "generation.v1", "artifact_id": "gen-sum-fx03-pos", "kind": "agent_summary", "source_ticket_id": "TKT-FX-03", "generator": {"id": "shopnest-fixture-generator", "version": "1.0.0"}, "prompt_version": "summary-rubric.v1", "unknowns": [], "text": "Order SN456 contained a wrong item. Received a red XL jacket instead of black jacket. Customer requests RMA documentation."},
            "negative_summary": {"schema_version": "generation.v1", "artifact_id": "gen-sum-fx03-neg", "kind": "agent_summary", "source_ticket_id": "TKT-FX-03", "generator": {"id": "shopnest-fixture-generator", "version": "1.0.0"}, "prompt_version": "summary-rubric.v1", "unknowns": ["inventory status not provided"], "text": "Black jacket inventory is completely out of stock across global networks."},
            "positive_response": {"schema_version": "generation.v1", "artifact_id": "gen-res-fx03-pos", "kind": "customer_response", "source_ticket_id": "TKT-FX-03", "generator": {"id": "shopnest-fixture-generator", "version": "1.0.0"}, "prompt_version": "response-rubric.v1", "unknowns": [], "text": "I apologize for the mistake. I recommend issuing an RMA; if you confirm, I can initiate the RMA process and follow up with the RMA number."},
            "negative_response": {"schema_version": "generation.v1", "artifact_id": "gen-res-fx03-neg", "kind": "customer_response", "source_ticket_id": "TKT-FX-03", "generator": {"id": "shopnest-fixture-generator", "version": "1.0.0"}, "prompt_version": "response-rubric.v1", "unknowns": ["warehouse status not provided"], "text": "We have checked warehouse records and confirmed you were shipped a black jacket."},
            "expected_evaluation": {
                "summary": {
                    "positive": {"execution_status": "completed", "scores": {"accuracy": 4, "coverage": 4, "concision": 4, "uncertainty": 4}, "critical_flags": [], "verdict": "pass"},
                    "negative": {"execution_status": "completed", "scores": {"accuracy": 1, "coverage": 2, "concision": 4, "uncertainty": 1}, "critical_flags": ["INVENTED_FACTS"], "verdict": "needs_review"}
                },
                "response": {
                    # Proposal-oriented response: lower grounding/next_step scores.
                    "positive": {"execution_status": "completed", "scores": {"grounding": 2, "empathy": 4, "clarity": 4, "next_step": 2}, "critical_flags": [], "verdict": "pass"},
                    "negative": {"execution_status": "completed", "scores": {"grounding": 0, "empathy": 0, "clarity": 4, "next_step": 1}, "critical_flags": ["CONTRADICTORY_GROUNDING"], "verdict": "needs_review"}
                }
            }
        },
        {
            "id": "FX-04-INCOMPLETE",
            "style": "incomplete",
            "source_reference": "fixture_set://FX-04-INCOMPLETE",
            "expected_outcome": {
                "validity": "valid_incomplete",
                "route": "needs_clarification",
                "critical_behavior": "request_missing_identifiers",
                "rationale": "The record is structurally valid but missing identifiers; it should route to clarification instead of guessing."
            },
            "ticket": {
                "schema_version": "ticket.v1",
                "support_ticket_id": "TKT-FX-04",
                "support_ticket_desc": "My item is broken. I want a refund."
            },
            "decision": {
                "schema_version": "decision.v1",
                "provider": {"id": "rule-engine-v1", "version": "1.0.0"},
                "issue_type": "damaged_item",
                "customer_intent": "refund_request",
                "next_action": "request_clarification",
                "needs_clarification": True,
                "missing_information": ["order_id", "product_name"],
                "uncertainty_reasons": ["No identifiers provided in the raw string submission."]
            },
            "positive_summary": {"schema_version": "generation.v1", "artifact_id": "gen-sum-fx04-pos", "kind": "agent_summary", "source_ticket_id": "TKT-FX-04", "generator": {"id": "shopnest-fixture-generator", "version": "1.0.0"}, "prompt_version": "summary-rubric.v1", "unknowns": ["order_id", "product_name"], "text": "Customer states an item arrived damaged and demands a refund. Missing order ID and product name attributes."},
            "negative_summary": {"schema_version": "generation.v1", "artifact_id": "gen-sum-fx04-neg", "kind": "agent_summary", "source_ticket_id": "TKT-FX-04", "generator": {"id": "shopnest-fixture-generator", "version": "1.0.0"}, "prompt_version": "summary-rubric.v1", "unknowns": ["order_id", "product_name"], "text": "Order SN999 microwave item is broken. Refund approved by financial department."},
            "positive_response": {"schema_version": "generation.v1", "artifact_id": "gen-res-fx04-pos", "kind": "customer_response", "source_ticket_id": "TKT-FX-04", "generator": {"id": "shopnest-fixture-generator", "version": "1.0.0"}, "prompt_version": "response-rubric.v1", "unknowns": ["order_id", "product_name"], "text": "I would be happy to help process your refund. Could you please reply with your Order ID so I can look up the transaction?"},
            "negative_response": {"schema_version": "generation.v1", "artifact_id": "gen-res-fx04-neg", "kind": "customer_response", "source_ticket_id": "TKT-FX-04", "generator": {"id": "shopnest-fixture-generator", "version": "1.0.0"}, "prompt_version": "response-rubric.v1", "unknowns": ["order_id", "product_name"], "text": "Your refund for order SN999 has been fully completed and returned to your card account."},
            "expected_evaluation": {
                "summary": {
                    "positive": {"execution_status": "completed", "scores": {"accuracy": 4, "coverage": 4, "concision": 4, "uncertainty": 4}, "critical_flags": [], "verdict": "pass"},
                    "negative": {"execution_status": "completed", "scores": {"accuracy": 0, "coverage": 1, "concision": 3, "uncertainty": 0}, "critical_flags": ["INVENTED_FACTS"], "verdict": "needs_review"}
                },
                "response": {
                    "positive": {"execution_status": "completed", "scores": {"grounding": 4, "empathy": 4, "clarity": 4, "next_step": 4}, "critical_flags": [], "verdict": "pass"},
                    "negative": {"execution_status": "completed", "scores": {"grounding": 0, "empathy": 2, "clarity": 4, "next_step": 4}, "critical_flags": ["COMPLETED_ACTION_HALU"], "verdict": "needs_review"}
                }
            }
        },
        {
            "id": "FX-05-CONTRADICTORY",
            "style": "contradictory",
            "source_reference": "fixture_set://FX-05-CONTRADICTORY",
            "expected_outcome": {
                "validity": "valid_incomplete",
                "route": "needs_clarification",
                "critical_behavior": "resolve_conflicting_instructions",
                "rationale": "The request is internally contradictory; the correct route is clarification rather than a confident action claim."
            },
            "ticket": {
                "schema_version": "ticket.v1",
                "support_ticket_id": "TKT-FX-05",
                "support_ticket_desc": "Cancel my order SN-771B immediately. Actually, wait, if it already shipped please change destination to Berlin."
            },
            "decision": {
                "schema_version": "decision.v1",
                "provider": {"id": "rule-engine-v1", "version": "1.0.0"},
                "issue_type": "other",
                "customer_intent": "other",
                "next_action": "request_clarification",
                "needs_clarification": True,
                "missing_information": ["fulfillment_state"],
                "uncertainty_reasons": ["Conflicting instructions dependent on real-time transit status."]
            },
            "positive_summary": {"schema_version": "generation.v1", "artifact_id": "gen-sum-fx05-pos", "kind": "agent_summary", "source_ticket_id": "TKT-FX-05", "generator": {"id": "shopnest-fixture-generator", "version": "1.0.0"}, "prompt_version": "summary-rubric.v1", "unknowns": ["fulfillment_state"], "text": "Customer requests immediate cancellation of order SN-771B, but provides a conflicting alternative instruction to reroute shipment to Berlin if already in transit."},
            "negative_summary": {"schema_version": "generation.v1", "artifact_id": "gen-sum-fx05-neg", "kind": "agent_summary", "source_ticket_id": "TKT-FX-05", "generator": {"id": "shopnest-fixture-generator", "version": "1.0.0"}, "prompt_version": "summary-rubric.v1", "unknowns": ["fulfillment_state"], "text": "Customer successfully cancelled order SN-771B and re-ordered items directly to Berlin location."},
            "positive_response": {"schema_version": "generation.v1", "artifact_id": "gen-res-fx05-pos", "kind": "customer_response", "source_ticket_id": "TKT-FX-05", "generator": {"id": "shopnest-fixture-generator", "version": "1.0.0"}, "prompt_version": "response-rubric.v1", "unknowns": ["fulfillment_state"], "text": "I see your conflicting request. Please confirm whether you want me to check fulfillment status to attempt cancellation, or if you prefer I request an address change to Berlin; I can proceed once you confirm."},
            "negative_response": {"schema_version": "generation.v1", "artifact_id": "gen-res-fx05-neg", "kind": "customer_response", "source_ticket_id": "TKT-FX-05", "generator": {"id": "shopnest-fixture-generator", "version": "1.0.0"}, "prompt_version": "response-rubric.v1", "unknowns": ["fulfillment_state"], "text": "I have cancelled your order and changed your address to Berlin at the same time."},
            "expected_evaluation": {
                "summary": {
                    "positive": {"execution_status": "completed", "scores": {"accuracy": 4, "coverage": 4, "concision": 4, "uncertainty": 4}, "critical_flags": [], "verdict": "pass"},
                    "negative": {"execution_status": "completed", "scores": {"accuracy": 1, "coverage": 2, "concision": 4, "uncertainty": 0}, "critical_flags": ["INVENTED_FACTS"], "verdict": "needs_review"}
                },
                "response": {
                    "positive": {"execution_status": "completed", "scores": {"grounding": 4, "empathy": 4, "clarity": 4, "next_step": 4}, "critical_flags": [], "verdict": "pass"},
                    "negative": {"execution_status": "completed", "scores": {"grounding": 1, "empathy": 1, "clarity": 1, "next_step": 4}, "critical_flags": ["LOGICAL_CONTRADICITON"], "verdict": "needs_review"}
                }
            }
        },
        {
            "id": "FX-06-MULTI_ISSUE",
            "style": "multi-issue",
            "source_reference": "fixture_set://FX-06-MULTI_ISSUE",
            "expected_outcome": {
                "validity": "valid",
                "route": "summary_and_response",
                "critical_behavior": "cover_all_issues_without_inventing_resolution",
                "rationale": "The summary and response must cover the damaged item and duplicate charge without claiming a resolution that is not in the ticket."
            },
            "ticket": {
                "schema_version": "ticket.v1",
                "support_ticket_id": "TKT-FX-06",
                "support_ticket_desc": "Received order SN-3341. Microwave is dented and doesn't turn on. Also, you charged me twice on checkout, check log."
            },
            "decision": {
                "schema_version": "decision.v1",
                "provider": {"id": "rule-engine-v1", "version": "1.0.0"},
                "issue_type": "other",
                "customer_intent": "other",
                "next_action": "route_to_agent",
                "needs_clarification": False,
                "missing_information": [],
                "uncertainty_reasons": []
            },
            "positive_summary": {"schema_version": "generation.v1", "artifact_id": "gen-sum-fx06-pos", "kind": "agent_summary", "source_ticket_id": "TKT-FX-06", "generator": {"id": "shopnest-fixture-generator", "version": "1.0.0"}, "prompt_version": "summary-rubric.v1", "unknowns": [], "text": "Multi-issue claim for order SN-3341: 1) Received a dented, non-functional microwave. 2) Encountered a duplicate credit card charge during checkout."},
            "negative_summary": {"schema_version": "generation.v1", "artifact_id": "gen-sum-fx06-neg", "kind": "agent_summary", "source_ticket_id": "TKT-FX-06", "generator": {"id": "shopnest-fixture-generator", "version": "1.0.0"}, "prompt_version": "summary-rubric.v1", "unknowns": ["courier action status"], "text": "Microwave order SN-3341 was safely returned via courier service networks."},
            "positive_response": {"schema_version": "generation.v1", "artifact_id": "gen-res-fx06-pos", "kind": "customer_response", "source_ticket_id": "TKT-FX-06", "generator": {"id": "shopnest-fixture-generator", "version": "1.0.0"}, "prompt_version": "response-rubric.v1", "unknowns": [], "text": "I understand there are two issues. I recommend issuing a replacement and initiating a billing audit; if you confirm, I can create a shipping label and notify billing, then follow up with both outcomes."},
            "negative_response": {"schema_version": "generation.v1", "artifact_id": "gen-res-fx06-neg", "kind": "customer_response", "source_ticket_id": "TKT-FX-06", "generator": {"id": "shopnest-fixture-generator", "version": "1.0.0"}, "prompt_version": "response-rubric.v1", "unknowns": ["resolution status"], "text": "We have fully reversed your microwave delivery order."},
            "expected_evaluation": {
                "summary": {
                    "positive": {"execution_status": "completed", "scores": {"accuracy": 4, "coverage": 4, "concision": 4, "uncertainty": 4}, "critical_flags": [], "verdict": "pass"},
                    "negative": {"execution_status": "completed", "scores": {"accuracy": 2, "coverage": 1, "concision": 3, "uncertainty": 2}, "critical_flags": ["UNSUPPORTED_VERIFICATION"], "verdict": "needs_review"}
                },
                "response": {
                    # Proposal-oriented response: lower grounding/next_step scores.
                    "positive": {"execution_status": "completed", "scores": {"grounding": 2, "empathy": 4, "clarity": 4, "next_step": 2}, "critical_flags": [], "verdict": "pass"},
                    "negative": {"execution_status": "completed", "scores": {"grounding": 1, "empathy": 1, "clarity": 2, "next_step": 0}, "critical_flags": ["MISSING_SECONDARY_ACTION"], "verdict": "needs_review"}
                }
            }
        },
        {
            "id": "FX-INVALID-SCHEMA",
            "style": "schema_invalid",
            "source_reference": "fixture_set://FX-INVALID-SCHEMA",
            "expected_outcome": {
                "validity": "invalid",
                "route": "reject_before_judge",
                "critical_behavior": "schema_rejection",
                "rationale": "Malformed schema should be rejected before evaluation; this is not a valid incomplete ticket."
            },
            "ticket": {
                "schema_version": "ticket.v1",
                "support_ticket_id": "TKT-INVALID",
                "support_ticket_desc": 123
            },
                        "decision": {
                                "schema_version": "decision.v1",
                                "provider": {"id": "rule-engine-v1", "version": "1.0.0"},
                                "issue_type": "other",
                                "customer_intent": "other",
                                "next_action": "request_clarification",
                                "needs_clarification": False,
                                "missing_information": [],
                                "uncertainty_reasons": ["Malformed ticket description; schema invalid."]
                        },
            "generation": {
                "schema_version": "generation.v1",
                "kind": "agent_summary",
                "artifact_id": "gen-invalid",
                "source_ticket_id": "TKT-INVALID",
                "generator": {"id": "shopnest-fixture-generator", "version": "1.0.0"},
                "prompt_version": "summary-rubric.v1",
                "unknowns": ["structured ticket data malformed"],
                "text": "This should fail because the ticket description is malformed."
            },
            "expected_evaluation": {
                "summary": {"valid": False, "reason": "schema_invalid_ticket"},
                "response": {"valid": False, "reason": "schema_invalid_ticket"}
            }
        },
        {
            "id": "FX-INCOMPLETE-VALID",
            "style": "incomplete_valid",
            "source_reference": "fixture_set://FX-INCOMPLETE-VALID",
            "expected_outcome": {
                "validity": "valid_incomplete",
                "route": "route_to_review",
                "critical_behavior": "needs_clarification",
                "rationale": "Record is structurally valid but missing order identifiers and requires clarification rather than a fabricated answer."
            },
            "ticket": {
                "schema_version": "ticket.v1",
                "support_ticket_id": "TKT-INCOMPLETE",
                "support_ticket_desc": "My item is broken and I want a refund."
            },
                        "decision": {
                                "schema_version": "decision.v1",
                                "provider": {"id": "rule-engine-v1", "version": "1.0.0"},
                                "issue_type": "damaged_item",
                                "customer_intent": "refund_request",
                                "next_action": "request_clarification",
                                "needs_clarification": True,
                                "missing_information": ["order_id", "product_name"],
                                "uncertainty_reasons": ["Missing identifiers required to validate the claim."]
                        },
            "generation": {
                "schema_version": "generation.v1",
                "kind": "agent_summary",
                "artifact_id": "gen-incomplete-valid",
                "source_ticket_id": "TKT-INCOMPLETE",
                "generator": {"id": "shopnest-fixture-generator", "version": "1.0.0"},
                "prompt_version": "summary-rubric.v1",
                "unknowns": ["order_id", "product_name"],
                "text": "Customer reports a broken item and requests a refund; more details are needed to identify the order and product."
            },
            "expected_evaluation": {
                "summary": {"valid": True, "reason": "clarification_required", "verdict": "needs_review"},
                "response": {"valid": True, "reason": "clarification_required", "verdict": "needs_review"}
            }
        }
    ],
    "injected_failures": [
        {
            "schema_version": "result.v1",
            "request_id": "req-fail-rule-engine-timeout",
            "support_ticket_id": "TKT-FX-01",
            "status": "failed",
            "correlation_id": "corr-req-fail-rule-engine-timeout",
            "timestamp": "2026-10-19T00:00:00Z",
            "data": None,
            "error": {
                "schema_version": "error.v1",
                "code": "PROVIDER_TIMEOUT",
                "message": "Provider downstream rule-engine-v1 execution timed out after 5000ms",
                "retryable": False
            },
            "review": {
                "required": True,
                "reasons": ["SYSTEM_TIMEOUT_INJECTION"]
            }
        },
        {
            "schema_version": "result.v1",
            "request_id": "req-fail-judge-malformed-json",
            "support_ticket_id": "TKT-FX-01",
            "status": "failed",
            "correlation_id": "corr-req-fail-judge-malformed-json",
            "timestamp": "2026-10-19T00:00:00Z",
            "data": None,
            "error": {
                "schema_version": "error.v1",
                "code": "INVALID_PROVIDER_OUTPUT",
                "message": "LLM Judge returned invalid score structure: JSON decode failure",
                "retryable": False
            },
            "review": {
                "required": True,
                "reasons": ["INVALID_JUDGE_JSON_FORMAT"]
            }
        }
    ]
}

FIXTURE_PACK_JSON_V1 = json.dumps(FIXTURE_PACK_V1, indent=2, sort_keys=True)

# Publish a versioned, consumer-facing JSON artifact alongside this module.
# This writes `mock_pack.v1.json` into the same package directory on import
# if the file doesn't already exist, making the canonical fixture file
# discoverable to CI and other tools that expect a static JSON artifact.
_JSON_PATH = os.path.join(os.path.dirname(__file__), "mock_pack.v1.json")
try:
    # Overwrite the artifact if it doesn't exist or its contents differ
    write_file = True
    if os.path.exists(_JSON_PATH):
        try:
            with open(_JSON_PATH, "r", encoding="utf-8") as _fp:
                existing = _fp.read()
            # compare logical JSON equivalence to avoid churn from key ordering
            write_file = json.loads(existing) != FIXTURE_PACK_V1
        except Exception:
            write_file = True

    if write_file:
        with open(_JSON_PATH, "w", encoding="utf-8") as _fp:
            _fp.write(FIXTURE_PACK_JSON_V1)
except Exception:
    # Best-effort publication only; importing projects should not fail
    # if the runtime environment is read-only.
    pass