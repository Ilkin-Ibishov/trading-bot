import threading
import logging
from datetime import datetime
from backend.core.exceptions import RiskGuardFailure

logger = logging.getLogger("StrategyState")

class StrategyStateModule:
    """
    SSM - Manages the operational execution lock and the global Kill Switch.
    """
    _execution_lock = threading.Lock()
    _active_signal_id = None
    _lock_timestamp = 0.0
    
    # Global Kill Switch for Shadow Mode (AI executes theoretically, but TEM aborted)
    kill_switch_enabled = False # Meaning: AI execution disabled by default.
    
    # Track the canonical lifecycle state
    current_state = "IDLE"

    @classmethod
    def init_system_locks(cls):
        """Hard reset upon application boot."""
        if cls._execution_lock.locked():
            try:
                cls._execution_lock.release()
            except RuntimeError:
                pass
        cls._active_signal_id = None
        cls._lock_timestamp = 0.0
        cls.current_state = "IDLE"
        logger.info("[SYSTEM BOOT] Operational Lock Reset to IDLE.")
    
    @classmethod
    def acquire_lock(cls, signal_id: str):
        """
        Attempts to acquire the execution lock.
        If another cycle is running, checks for stale lock (45s).
        """
        import time
        now = time.time()
        
        # Override stale lock
        if cls._active_signal_id is not None and (now - cls._lock_timestamp) > 45.0:
            logger.critical(f"STALE LOCK DETECTED (>45s) for {cls._active_signal_id}. Forcing release.")
            cls.current_state = "IDLE"
            cls._active_signal_id = None
            if cls._execution_lock.locked():
                try:
                    cls._execution_lock.release()
                except RuntimeError:
                    pass

        if not cls._execution_lock.acquire(blocking=False):
            raise RiskGuardFailure(
                raw_reason="Execution Lock Active: Another trade cycle is currently running.",
                signal_id=signal_id
            )
        
        cls._active_signal_id = signal_id
        cls._lock_timestamp = now
        cls.transition_state("SUBMITTING", signal_id)
        logger.info(f"[LOCK ACQUIRED] Signal {signal_id}")

    @classmethod
    def release_lock(cls, signal_id: str):
        """Releases the lock and resets state to IDLE."""
        if cls._active_signal_id != signal_id:
            logger.critical(f"INCORRECT LOCK RELEASE: {signal_id} tried to unlock {cls._active_signal_id}. Forcing unlock.")
            
        cls.transition_state("CLOSED", signal_id) # Finalize
        cls._active_signal_id = None
        cls._lock_timestamp = 0.0
        cls.current_state = "IDLE"
        if cls._execution_lock.locked():
            try:
                cls._execution_lock.release()
            except RuntimeError:
                pass
        logger.info(f"[LOCK RELEASED] Signal {signal_id}")
            
    @classmethod
    def transition_state(cls, new_state: str, signal_id: str):
        """Log state transitions explicitly."""
        logger.info(f"[STATE TRANSITION] {cls.current_state} -> {new_state} | Signal: {signal_id}")
        cls.current_state = new_state
        
    @classmethod
    def is_kill_switch_active(cls) -> bool:
        """Returns True if the kill switch is enabled (Shadow Mode active)."""
        return cls.kill_switch_enabled

    @classmethod
    def toggle_kill_switch(cls, enabled: bool):
        cls.kill_switch_enabled = enabled
        logger.warning(f"Global Kill Switch set to: {'ENABLED (Shadow Mode)' if enabled else 'DISABLED (Live Execution)'}")
