from datetime import datetime

class TradingLaboratoryException(Exception):
    """Base exception for all domain errors."""
    def __init__(self, raw_reason: str, signal_id: str = None):
        self.raw_reason = raw_reason
        self.signal_id = signal_id
        self.timestamp = datetime.utcnow()
        super().__init__(raw_reason)

class AIFailure(TradingLaboratoryException):
    """Category 1: Prompt timeout, malformed JSON output, missing confidence score."""
    category = "AI_FAILURE"

class RiskGuardFailure(TradingLaboratoryException):
    """Category 2: Duplicate position intent, quantity out of bounds, locked by SSM mutex."""
    category = "RISK_GUARD_FAILURE"

class ExchangeTransportFailure(TradingLaboratoryException):
    """Category 3: DNS failure, connection timeout, HTTP drop. State becomes UNCERTAIN."""
    category = "EXCHANGE_TRANSPORT_FAILURE"
    is_uncertain = True

class ExchangeBusinessFailure(TradingLaboratoryException):
    """Category 4: Binance returns HTTP 400. Execution failed cleanly."""
    category = "EXCHANGE_BUSINESS_FAILURE"
    def __init__(self, raw_reason: str, status_code: int, binance_code: int = None, signal_id: str = None):
        super().__init__(raw_reason, signal_id)
        self.status_code = status_code
        self.binance_code = binance_code

class VerificationFailure(TradingLaboratoryException):
    """Category 5: API order accepted, but position size did not update. State becomes UNCERTAIN."""
    category = "VERIFICATION_FAILURE"
    is_uncertain = True

class LoggingFailure(TradingLaboratoryException):
    """Category 6: Database connection drops. Must trigger extreme visible alert."""
    category = "LOGGING_FAILURE"

class PromptParserFailure(TradingLaboratoryException):
    """Category 7: Prompt-Output Mismatch. AI output cannot be rigidly parsed."""
    category = "PROMPT_PARSER_FAILURE"
