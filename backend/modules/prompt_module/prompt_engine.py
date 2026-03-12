import json
from datetime import datetime
from backend.core.exceptions import PromptParserFailure

class PromptTemplate:
    """Explicitly stored text templates."""
    def __init__(self, template_id: str, version: str, template_string: str):
        self.template_id = template_id
        self.version = version
        self.template_string = template_string

    def render(self, context: dict) -> str:
        try:
            return self.template_string.format(**context)
        except KeyError as e:
            raise PromptParserFailure(f"Missing context key for template: {str(e)}")

class PromptInputBuilder:
    """Converts structured market data into prompt interpolation context."""
    @staticmethod
    def build_context(price: float, regime: str, baseline_decision: str, 
                      confidence_context: str, recent_movement: str) -> dict:
        return {
            "price": price,
            "regime": regime,
            "baseline_decision": baseline_decision,
            "confidence_context": confidence_context,
            "recent_movement": recent_movement
        }

class PromptOutputParser:
    """Enforces strict schema parsing on expected AI output."""
    @staticmethod
    def parse_output(raw_output: str) -> dict:
        try:
            # SafeGuard 1: Extract first JSON object from surrounding text
            # Handles leading text ("Here is my analysis:\n{...}")
            # and trailing text ("{...}\nI hope this helps.")
            start = raw_output.find('{')
            end = raw_output.rfind('}')
            if start == -1 or end == -1 or end <= start:
                raise PromptParserFailure(
                    f"No JSON object found in output. Raw: {raw_output}"
                )
            raw_output = raw_output[start:end+1]

            # We expect a strict JSON object from the AI.
            parsed = json.loads(raw_output)
            
            # Validate strict schema
            required_keys = {"decision", "confidence", "reason"}
            if not required_keys.issubset(parsed.keys()):
                missing = required_keys - set(parsed.keys())
                raise PromptParserFailure(f"AI Output missing required keys: {missing}")
            
            # Normalize decision casing (Gemini may return "buy", "Buy", etc.)
            parsed["decision"] = str(parsed["decision"]).upper()
            
            if parsed["decision"] not in ["BUY", "SELL", "HOLD"]:
                raise PromptParserFailure(f"Invalid decision enum: {parsed['decision']}")
                
            if not isinstance(parsed["confidence"], (int, float)):
                raise PromptParserFailure("Confidence must be a number.")
            
            # SafeGuard 2: Reason must be a string — fail loudly, do not coerce
            if not isinstance(parsed["reason"], str):
                raise PromptParserFailure(
                    f"Reason must be a string, got {type(parsed['reason']).__name__}: {parsed['reason']}"
                )
                
            # Normalize decimal probabilities to percentages
            # Strictly < 1.0 (not <=) to prevent integer 1 being inflated to 100
            conf = float(parsed["confidence"])
            if 0 < conf < 1.0:
                conf *= 100.0
                
            # SafeGuard 4: Re-clamp confidence strictly into numeric bounds
            parsed["confidence"] = max(0.0, min(100.0, conf))
                
            return parsed
        except json.JSONDecodeError as e:
            raise PromptParserFailure(f"AI Output was not valid JSON. Raw: {raw_output}. Error: {str(e)}")
