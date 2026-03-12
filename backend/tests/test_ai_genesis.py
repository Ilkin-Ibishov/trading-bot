"""
AI Genesis Test Suite
=====================
Tests for the PromptOutputParser and the markdown/JSON stripping logic
in LiveAIGenerator.generate_signal. All tests are deterministic — no
network calls, no LLM invocations.

These tests protect:
  - Divergence validity (decision must be canonical BUY/SELL/HOLD)
  - Semantic log truth (confidence must be integer percentage)
  - Prompt version stamping (every intent must carry correct version)
"""
import pytest
import json
from backend.modules.prompt_module.prompt_engine import PromptOutputParser, PromptParserFailure


# ================================================================== #
# GROUP 1 — Decision Normalization
# ================================================================== #

class TestDecisionNormalization:
    """
    Gemini sometimes returns lowercase 'buy', 'sell', 'hold'.
    The parser must either normalize or reject loudly.
    """

    def test_uppercase_buy_accepted(self):
        raw = json.dumps({"decision": "BUY", "confidence": 70, "reason": "RSI rising"})
        result = PromptOutputParser.parse_output(raw)
        assert result["decision"] == "BUY"

    def test_uppercase_sell_accepted(self):
        raw = json.dumps({"decision": "SELL", "confidence": 65, "reason": "EMA bearish"})
        result = PromptOutputParser.parse_output(raw)
        assert result["decision"] == "SELL"

    def test_uppercase_hold_accepted(self):
        raw = json.dumps({"decision": "HOLD", "confidence": 60, "reason": "Sideways"})
        result = PromptOutputParser.parse_output(raw)
        assert result["decision"] == "HOLD"

    def test_lowercase_decision_normalized(self):
        """Lowercase 'buy' must be normalized to 'BUY' via .upper()."""
        raw = json.dumps({"decision": "buy", "confidence": 70, "reason": "RSI rising"})
        result = PromptOutputParser.parse_output(raw)
        assert result["decision"] == "BUY"

    def test_lowercase_sell_normalized(self):
        raw = json.dumps({"decision": "sell", "confidence": 65, "reason": "EMA bearish"})
        result = PromptOutputParser.parse_output(raw)
        assert result["decision"] == "SELL"

    def test_lowercase_hold_normalized(self):
        raw = json.dumps({"decision": "hold", "confidence": 60, "reason": "Sideways"})
        result = PromptOutputParser.parse_output(raw)
        assert result["decision"] == "HOLD"

    def test_mixed_case_decision_normalized(self):
        raw = json.dumps({"decision": "Buy", "confidence": 70, "reason": "RSI rising"})
        result = PromptOutputParser.parse_output(raw)
        assert result["decision"] == "BUY"

    def test_unknown_decision_rejected(self):
        raw = json.dumps({"decision": "LONG", "confidence": 70, "reason": "test"})
        with pytest.raises(PromptParserFailure) as exc:
            PromptOutputParser.parse_output(raw)
        assert "Invalid decision enum" in str(exc.value)


# ================================================================== #
# GROUP 2 — Confidence Normalization
# ================================================================== #

class TestConfidenceNormalization:
    """
    Gemini may return confidence as a decimal (0.72) or as an integer (72).
    The parser must normalize decimals to percentage integers.
    """

    def test_integer_confidence_passthrough(self):
        raw = json.dumps({"decision": "BUY", "confidence": 72, "reason": "test"})
        result = PromptOutputParser.parse_output(raw)
        assert result["confidence"] == 72

    def test_decimal_confidence_normalized(self):
        """0.72 must be normalized to 72.0"""
        raw = json.dumps({"decision": "BUY", "confidence": 0.72, "reason": "test"})
        result = PromptOutputParser.parse_output(raw)
        assert result["confidence"] == 72.0

    def test_zero_point_one_normalized(self):
        """0.1 → 10.0"""
        raw = json.dumps({"decision": "HOLD", "confidence": 0.1, "reason": "test"})
        result = PromptOutputParser.parse_output(raw)
        assert result["confidence"] == 10.0

    def test_one_point_zero_stays_one(self):
        """Exactly 1.0 stays as 1.0 — strictly < 1.0 triggers normalization."""
        raw = json.dumps({"decision": "BUY", "confidence": 1.0, "reason": "test"})
        result = PromptOutputParser.parse_output(raw)
        assert result["confidence"] == 1.0

    def test_integer_one_stays_one(self):
        """Integer 1 stays as 1.0 — prevents the 1% → 100% inflation bug."""
        raw = json.dumps({"decision": "BUY", "confidence": 1, "reason": "test"})
        result = PromptOutputParser.parse_output(raw)
        assert result["confidence"] == 1.0

    def test_confidence_clamped_above_100(self):
        """Confidence > 100 must be clamped to 100."""
        raw = json.dumps({"decision": "BUY", "confidence": 150, "reason": "test"})
        result = PromptOutputParser.parse_output(raw)
        assert result["confidence"] == 100.0

    def test_negative_confidence_clamped(self):
        """Negative confidence must be clamped to 0."""
        raw = json.dumps({"decision": "HOLD", "confidence": -10, "reason": "test"})
        result = PromptOutputParser.parse_output(raw)
        assert result["confidence"] == 0.0

    def test_string_confidence_rejected(self):
        raw = json.dumps({"decision": "BUY", "confidence": "high", "reason": "test"})
        with pytest.raises(PromptParserFailure) as exc:
            PromptOutputParser.parse_output(raw)
        assert "Confidence must be a number" in str(exc.value)


# ================================================================== #
# GROUP 3 — Markdown Wrapped JSON Stripping
# ================================================================== #

class TestMarkdownStripping:
    """
    Gemini frequently wraps JSON in markdown code fences.
    The stripping logic in generate_signal must handle all variants.
    """

    def _strip_and_parse(self, raw: str) -> dict:
        """Replicate the exact regex stripping logic from ai_genesis.py."""
        import re
        clean = raw.strip()
        clean = re.sub(r'^```(?:json)?\s*', '', clean)
        clean = re.sub(r'\s*```\s*$', '', clean)
        return PromptOutputParser.parse_output(clean.strip())

    def test_clean_json_passthrough(self):
        raw = '{"decision": "BUY", "confidence": 70, "reason": "test"}'
        result = self._strip_and_parse(raw)
        assert result["decision"] == "BUY"

    def test_json_fenced_stripped(self):
        raw = '```json\n{"decision": "BUY", "confidence": 70, "reason": "test"}\n```'
        result = self._strip_and_parse(raw)
        assert result["decision"] == "BUY"

    def test_plain_fence_stripped(self):
        """
        Plain ``` fences (without 'json' tag) must also be stripped.
        Fixed via regex-based stripping.
        """
        raw = '```\n{"decision": "BUY", "confidence": 70, "reason": "test"}\n```'
        result = self._strip_and_parse(raw)
        assert result["decision"] == "BUY"

    def test_json_fence_no_newline(self):
        raw = '```json{"decision": "SELL", "confidence": 65, "reason": "test"}```'
        result = self._strip_and_parse(raw)
        assert result["decision"] == "SELL"


# ================================================================== #
# GROUP 4 — JSON Extraction (Leading/Trailing Text)
# ================================================================== #

class TestJSONExtraction:
    """
    The parser uses find('{') / rfind('}') to extract the JSON object
    from surrounding text. Tests cover all edge cases.
    """

    def test_trailing_text_no_braces_extracted(self):
        """Trailing text without braces is stripped by find/rfind extraction."""
        raw = '{"decision": "BUY", "confidence": 70, "reason": "test"}\n\nThis is my reasoning.'
        result = PromptOutputParser.parse_output(raw)
        assert result["decision"] == "BUY"

    def test_leading_text_extracted(self):
        """Leading text before JSON is stripped by find extraction."""
        raw = 'Here is my analysis:\n{"decision": "SELL", "confidence": 65, "reason": "EMA bearish"}'
        result = PromptOutputParser.parse_output(raw)
        assert result["decision"] == "SELL"

    def test_leading_and_trailing_text_extracted(self):
        """Both leading and trailing text are stripped."""
        raw = 'Analysis:\n{"decision": "BUY", "confidence": 70, "reason": "RSI rising"}\nDone.'
        result = PromptOutputParser.parse_output(raw)
        assert result["decision"] == "BUY"
        assert result["confidence"] == 70

    def test_leading_whitespace_handled(self):
        raw = '   \n  {"decision": "BUY", "confidence": 70, "reason": "test"}  \n  '
        result = PromptOutputParser.parse_output(raw)
        assert result["decision"] == "BUY"

    def test_no_braces_at_all_fails(self):
        """Output with zero braces must fail with the guard."""
        raw = 'Buy with 70 percent confidence because RSI is rising.'
        with pytest.raises(PromptParserFailure) as exc:
            PromptOutputParser.parse_output(raw)
        assert "No JSON object found" in str(exc.value)

    def test_empty_string_fails(self):
        with pytest.raises(PromptParserFailure) as exc:
            PromptOutputParser.parse_output('')
        assert "No JSON object found" in str(exc.value)

    def test_only_opening_brace_fails(self):
        with pytest.raises(PromptParserFailure):
            PromptOutputParser.parse_output('{incomplete')

    def test_mixed_leading_trailing_internal_braces(self):
        """
        User-requested edge case: leading text + trailing text + internal
        brace inside the reason field. The find/rfind extraction must
        still land on the correct outer JSON boundaries.
        """
        raw = 'Analysis:\n{"decision":"BUY","confidence":70,"reason":"RSI {high} zone"}\nDone'
        result = PromptOutputParser.parse_output(raw)
        assert result["decision"] == "BUY"
        assert result["confidence"] == 70
        assert result["reason"] == "RSI {high} zone"


# ================================================================== #
# GROUP 4b — Reason Type Validation
# ================================================================== #

class TestReasonTypeValidation:
    """Reason must be a string — non-strings must fail loudly."""

    def test_string_reason_accepted(self):
        raw = json.dumps({"decision": "BUY", "confidence": 70, "reason": "RSI rising"})
        result = PromptOutputParser.parse_output(raw)
        assert result["reason"] == "RSI rising"

    def test_null_reason_rejected(self):
        raw = json.dumps({"decision": "BUY", "confidence": 70, "reason": None})
        with pytest.raises(PromptParserFailure) as exc:
            PromptOutputParser.parse_output(raw)
        assert "Reason must be a string" in str(exc.value)

    def test_numeric_reason_rejected(self):
        raw = json.dumps({"decision": "BUY", "confidence": 70, "reason": 42})
        with pytest.raises(PromptParserFailure) as exc:
            PromptOutputParser.parse_output(raw)
        assert "Reason must be a string" in str(exc.value)

    def test_dict_reason_rejected(self):
        raw = json.dumps({"decision": "BUY", "confidence": 70, "reason": {"text": "test"}})
        with pytest.raises(PromptParserFailure) as exc:
            PromptOutputParser.parse_output(raw)
        assert "Reason must be a string" in str(exc.value)

    def test_bool_reason_rejected(self):
        raw = json.dumps({"decision": "BUY", "confidence": 70, "reason": True})
        with pytest.raises(PromptParserFailure) as exc:
            PromptOutputParser.parse_output(raw)
        assert "Reason must be a string" in str(exc.value)


# ================================================================== #
# GROUP 5 — Missing Required Keys
# ================================================================== #

class TestMissingRequiredKeys:
    """Missing required keys in AI output must fail loudly."""

    def test_missing_decision_key(self):
        raw = json.dumps({"confidence": 70, "reason": "test"})
        with pytest.raises(PromptParserFailure) as exc:
            PromptOutputParser.parse_output(raw)
        assert "missing required keys" in str(exc.value).lower()

    def test_missing_confidence_key(self):
        raw = json.dumps({"decision": "BUY", "reason": "test"})
        with pytest.raises(PromptParserFailure) as exc:
            PromptOutputParser.parse_output(raw)
        assert "missing required keys" in str(exc.value).lower()

    def test_missing_reason_key(self):
        raw = json.dumps({"decision": "BUY", "confidence": 70})
        with pytest.raises(PromptParserFailure) as exc:
            PromptOutputParser.parse_output(raw)
        assert "missing required keys" in str(exc.value).lower()

    def test_empty_json_object(self):
        raw = "{}"
        with pytest.raises(PromptParserFailure) as exc:
            PromptOutputParser.parse_output(raw)
        assert "missing required keys" in str(exc.value).lower()

    def test_completely_invalid_json(self):
        """No braces at all — guard catches it before json.loads."""
        raw = "This is not JSON at all."
        with pytest.raises(PromptParserFailure):
            PromptOutputParser.parse_output(raw)


# ================================================================== #
# GROUP 6 — Prompt Version Stamping
# ================================================================== #

class TestPromptVersionStamping:
    """prompt_version in the PromptTemplate must always propagate correctly."""

    def test_prompt_version_matches_template(self):
        """Verify the template version string is correctly set to prompt_v7."""
        from backend.modules.prompt_module.prompt_engine import PromptTemplate

        tpl = PromptTemplate(
            template_id="phase14_behavioral_validation",
            version="prompt_v7",
            template_string="test {price}"
        )
        assert tpl.version == "prompt_v7"

    def test_prompt_template_render_preserves_version(self):
        from backend.modules.prompt_module.prompt_engine import PromptTemplate

        tpl = PromptTemplate(
            template_id="test_id",
            version="prompt_v7",
            template_string="Price: {price}"
        )
        rendered = tpl.render({"price": 67000.0})
        assert rendered == "Price: 67000.0"
        assert tpl.version == "prompt_v7"

    def test_render_missing_key_raises(self):
        from backend.modules.prompt_module.prompt_engine import PromptTemplate

        tpl = PromptTemplate(
            template_id="test_id",
            version="v1",
            template_string="Price: {price} RSI: {rsi}"
        )
        with pytest.raises(PromptParserFailure) as exc:
            tpl.render({"price": 67000.0})  # missing 'rsi'
        assert "Missing context key" in str(exc.value)
