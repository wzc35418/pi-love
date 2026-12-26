"""LLM 结构化抽取：schema 校验、非法输出、重试与低置信度降权。"""
import copy
import unittest

from pi_love_algo.config import DEFAULT_CONFIG
from pi_love_algo.extraction import (
    extract_with_retry,
    extraction_json_schema,
    validate_extraction,
)
from pi_love_algo.profile import gate_observations
from tests.helpers import load_fixture

PARTICIPANTS = ("lin", "zhou")
MESSAGE_IDS = ("msg_0105_1", "msg_0105_2", "msg_0105_3")


def valid_payload():
    return copy.deepcopy(load_fixture("extraction_2026-01-05.json"))


class TestExtractionSchema(unittest.TestCase):
    def test_schema_contains_required_constraints(self):
        schema = extraction_json_schema()
        self.assertEqual(schema["type"], "object")
        self.assertIn("observations", schema["required"])
        self.assertIn("conversation_state", schema["required"])
        props = schema["properties"]["observations"]["items"]["properties"]
        for name in (
            "subject_user_id",
            "dimension_key",
            "value",
            "confidence",
            "evidence_message_ids",
            "kind",
        ):
            self.assertIn(name, props)

    def test_valid_fixture_parses(self):
        outcome = validate_extraction(
            valid_payload(),
            participants=PARTICIPANTS,
            input_message_ids=MESSAGE_IDS,
        )
        self.assertTrue(outcome.ok, outcome.errors)
        self.assertEqual(outcome.errors, ())
        result = outcome.result
        self.assertIsNotNone(result)
        self.assertEqual(len(result.observations), 3)
        first = result.observations[0]
        self.assertEqual(first.subject_user_id, "lin")
        self.assertEqual(first.dimension_key, "values.family")
        self.assertAlmostEqual(first.value, 0.9)
        self.assertAlmostEqual(first.confidence, 0.82)
        self.assertEqual(first.evidence_message_ids, ("msg_0105_1", "msg_0105_2"))
        self.assertEqual(first.kind, "stated_value")
        self.assertAlmostEqual(result.conversation_state.engagement, 0.78)
        self.assertAlmostEqual(result.conversation_state.emotional_tone, 0.35)
        self.assertAlmostEqual(result.conversation_state.conflict_risk, 0.04)
        self.assertEqual(result.topics, ("最近在读的书", "周末的城市散步路线"))

    def test_valid_json_string_and_schema_version(self):
        import json

        outcome = validate_extraction(
            json.dumps(valid_payload()),
            participants=PARTICIPANTS,
            input_message_ids=MESSAGE_IDS,
        )
        self.assertTrue(outcome.ok)
        bad_version = valid_payload()
        bad_version["schema_version"] = "extraction.v99"
        outcome2 = validate_extraction(
            bad_version, participants=PARTICIPANTS, input_message_ids=MESSAGE_IDS
        )
        self.assertFalse(outcome2.ok)
        self.assertIn("unsupported_schema_version", " ".join(outcome2.errors))

    def test_invalid_json_rejected(self):
        outcome = validate_extraction(
            "{not json", participants=PARTICIPANTS, input_message_ids=MESSAGE_IDS
        )
        self.assertFalse(outcome.ok)
        self.assertTrue(any(e.startswith("invalid_json") for e in outcome.errors))

    def test_unknown_dimension_rejected(self):
        payload = valid_payload()
        payload["observations"][0]["dimension_key"] = "values.not_registered"
        outcome = validate_extraction(payload, participants=PARTICIPANTS, input_message_ids=MESSAGE_IDS)
        self.assertFalse(outcome.ok)
        self.assertTrue(any("unknown_dimension" in e for e in outcome.errors))

    def test_evidence_must_belong_to_input(self):
        bad = load_fixture("extraction_invalid_evidence.json")
        outcome = validate_extraction(bad, participants=PARTICIPANTS, input_message_ids=MESSAGE_IDS)
        self.assertFalse(outcome.ok)
        self.assertTrue(any("evidence_not_in_input" in e for e in outcome.errors))

    def test_value_and_confidence_ranges(self):
        payload = valid_payload()
        payload["observations"][0]["value"] = 1.4
        outcome = validate_extraction(payload, participants=PARTICIPANTS, input_message_ids=MESSAGE_IDS)
        self.assertFalse(outcome.ok)
        self.assertTrue(any("value_out_of_range" in e for e in outcome.errors))

        payload2 = valid_payload()
        payload2["observations"][0]["confidence"] = 1.2
        outcome2 = validate_extraction(payload2, participants=PARTICIPANTS, input_message_ids=MESSAGE_IDS)
        self.assertFalse(outcome2.ok)
        self.assertTrue(any("invalid_confidence" in e for e in outcome2.errors))

    def test_bipolar_dimension_range_and_normalization(self):
        payload = valid_payload()
        payload["observations"] = [
            {
                "subject_user_id": "lin",
                "dimension_key": "state.valence",
                "value": -0.5,
                "confidence": 0.8,
                "evidence_message_ids": ["msg_0105_1"],
                "kind": "state_signal",
            }
        ]
        outcome = validate_extraction(payload, participants=PARTICIPANTS, input_message_ids=MESSAGE_IDS)
        self.assertTrue(outcome.ok, outcome.errors)
        self.assertAlmostEqual(outcome.result.observations[0].value, 0.25)  # (-0.5 - (-1)) / 2
        self.assertAlmostEqual(outcome.result.observations[0].raw_value, -0.5)

        payload["observations"][0]["value"] = 1.5
        outcome2 = validate_extraction(payload, participants=PARTICIPANTS, input_message_ids=MESSAGE_IDS)
        self.assertFalse(outcome2.ok)

    def test_subject_and_kind_consistency(self):
        payload = valid_payload()
        payload["observations"][0]["subject_user_id"] = "stranger"
        outcome = validate_extraction(payload, participants=PARTICIPANTS, input_message_ids=MESSAGE_IDS)
        self.assertFalse(outcome.ok)
        self.assertTrue(any("subject_not_participant" in e for e in outcome.errors))

        payload2 = valid_payload()
        payload2["observations"][0]["kind"] = "trait_hint"  # 价值观维度必须是 stated_value
        outcome2 = validate_extraction(payload2, participants=PARTICIPANTS, input_message_ids=MESSAGE_IDS)
        self.assertFalse(outcome2.ok)
        self.assertTrue(any("kind_mismatch" in e for e in outcome2.errors))

    def test_conversation_state_required_and_bounded(self):
        payload = valid_payload()
        del payload["conversation_state"]
        outcome = validate_extraction(payload, participants=PARTICIPANTS, input_message_ids=MESSAGE_IDS)
        self.assertFalse(outcome.ok)
        self.assertIn("missing_conversation_state", outcome.errors)

        payload2 = valid_payload()
        payload2["conversation_state"]["engagement"] = 1.5
        outcome2 = validate_extraction(payload2, participants=PARTICIPANTS, input_message_ids=MESSAGE_IDS)
        self.assertFalse(outcome2.ok)
        self.assertTrue(any("invalid_engagement" in e for e in outcome2.errors))

    def test_too_many_observations_and_extra_fields(self):
        payload = valid_payload()
        payload["observations"] = [copy.deepcopy(payload["observations"][0]) for _ in range(25)]
        outcome = validate_extraction(payload, participants=PARTICIPANTS, input_message_ids=MESSAGE_IDS)
        self.assertFalse(outcome.ok)
        self.assertTrue(any("too_many_observations" in e for e in outcome.errors))

        payload2 = valid_payload()
        payload2["extra"] = "nope"
        outcome2 = validate_extraction(payload2, participants=PARTICIPANTS, input_message_ids=MESSAGE_IDS)
        self.assertFalse(outcome2.ok)
        self.assertTrue(any("unknown_top_level_field" in e for e in outcome2.errors))

    def test_custom_limits_from_config(self):
        cfg = DEFAULT_CONFIG.with_overrides(max_observations=2)
        outcome = validate_extraction(
            valid_payload(),
            participants=PARTICIPANTS,
            input_message_ids=MESSAGE_IDS,
            cfg=cfg,
        )
        self.assertFalse(outcome.ok)
        self.assertTrue(any("too_many_observations" in e for e in outcome.errors))

    def test_low_confidence_is_valid_schema_but_gated_later(self):
        payload = valid_payload()
        payload["observations"][0]["confidence"] = 0.55
        outcome = validate_extraction(payload, participants=PARTICIPANTS, input_message_ids=MESSAGE_IDS)
        self.assertTrue(outcome.ok)
        obs = outcome.result.observations[0]
        self.assertAlmostEqual(obs.confidence, 0.55)


class TestRetry(unittest.TestCase):
    def test_retry_succeeds_on_second_attempt(self):
        calls = []

        def fake_llm(attempt: int):
            calls.append(attempt)
            if attempt == 1:
                return load_fixture("extraction_invalid_evidence.json")
            return valid_payload()

        outcome = extract_with_retry(
            fake_llm,
            participants=PARTICIPANTS,
            input_message_ids=MESSAGE_IDS,
        )
        self.assertTrue(outcome.ok)
        self.assertEqual(outcome.attempts, 2)
        self.assertEqual(calls, [1, 2])
        self.assertIsNotNone(outcome.result)
        self.assertIsNone(outcome.failed_reason)

    def test_failure_after_retries_writes_nothing(self):
        calls = []

        def always_bad(attempt: int):
            calls.append(attempt)
            return {"observations": "oops"}

        outcome = extract_with_retry(
            always_bad,
            participants=PARTICIPANTS,
            input_message_ids=MESSAGE_IDS,
        )
        self.assertFalse(outcome.ok)
        self.assertEqual(outcome.attempts, 2)
        self.assertIsNone(outcome.result)
        self.assertIn("extraction_failed_after_2_attempts", outcome.failed_reason)
        self.assertTrue(outcome.errors)
        self.assertEqual(calls, [1, 2])

    def test_call_exception_triggers_retry(self):
        calls = []

        def flaky(attempt: int):
            calls.append(attempt)
            if attempt == 1:
                raise TimeoutError("simulated timeout")
            return valid_payload()

        outcome = extract_with_retry(
            flaky,
            participants=PARTICIPANTS,
            input_message_ids=MESSAGE_IDS,
        )
        self.assertTrue(outcome.ok)
        self.assertEqual(outcome.attempts, 2)
        self.assertEqual(calls, [1, 2])


if __name__ == "__main__":
    unittest.main()
