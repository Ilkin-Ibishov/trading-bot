import logging
from backend.core.exceptions import (
    TradingLaboratoryException,
    AIFailure,
    RiskGuardFailure,
    ExchangeTransportFailure,
    ExchangeBusinessFailure,
    VerificationFailure,
    LoggingFailure
)

# Set up basic logging (Phase 1 simplicity before DB TLM layer)
logging.basicConfig(level=logging.INFO, format='%(asctime)s | %(levelname)s | %(message)s')
logger = logging.getLogger("FailurePolicy")

class FailurePolicyManager:
    """
    Explicitly handles the failure semantics defined in the architecture.
    """
    
    @staticmethod
    def handle_failure(exception: Exception, signal_id: str = None) -> dict:
        """
        Parses exceptions to standard MVP dictionary failure logs.
        """
        if isinstance(exception, TradingLaboratoryException):
            sig = exception.signal_id or signal_id or "UNKNOWN"
            reason = exception.raw_reason
            
            if isinstance(exception, AIFailure):
                logger.error(f"[AI_FAILURE] | Signal: {sig} | Reason: {reason}")
                return {"status": "REJECTED", "category": "AIFailure", "reason": reason}
                
            elif isinstance(exception, RiskGuardFailure):
                logger.warning(f"[RISK_GUARD] | Signal: {sig} | Reason: {reason}")
                return {"status": "REJECTED", "category": "RiskGuardFailure", "reason": reason}
                
            elif isinstance(exception, ExchangeTransportFailure):
                # State becomes UNCERTAIN
                logger.critical(f"[TRANSPORT_FAILURE] -> UNCERTAIN STATE | Signal: {sig} | Reason: {reason}")
                return {"status": "UNCERTAIN_MANUAL_REVIEW_REQUIRED", "category": "ExchangeTransportFailure", "reason": reason}
                
            elif isinstance(exception, ExchangeBusinessFailure):
                logger.error(f"[BUSINESS_FAILURE] | Signal: {sig} | Code: {exception.binance_code} | Reason: {reason}")
                return {"status": "FAILED", "category": "ExchangeBusinessFailure", "reason": reason, "binance_code": exception.binance_code}
                
            elif isinstance(exception, VerificationFailure):
                # State becomes UNCERTAIN
                logger.critical(f"[VERIFICATION_FAILURE] -> UNCERTAIN STATE | Signal: {sig} | Reason: {reason}")
                return {"status": "UNCERTAIN_MANUAL_REVIEW_REQUIRED", "category": "VerificationFailure", "reason": reason}
                
            elif isinstance(exception, LoggingFailure):
                logger.critical(f"[LOGGING_FAILURE] | Signal: {sig} | Reason: {reason}")
                return {"status": "LOGGING_DROPPED", "category": "LoggingFailure", "reason": reason}

        # Catch-all for unhandled
        logger.error(f"[UNHANDLED EXCEPTION] | Signal: {signal_id} | Reason: {str(exception)}")
        return {"status": "FAILED", "category": "Unhandled", "reason": str(exception)}
