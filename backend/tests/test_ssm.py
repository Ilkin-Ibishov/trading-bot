import pytest
from backend.modules.strategy_state.ssm import StrategyStateModule
from backend.core.exceptions import RiskGuardFailure

@pytest.fixture(autouse=True)
def reset_ssm():
    StrategyStateModule.current_state = "IDLE"
    StrategyStateModule._active_signal_id = None
    StrategyStateModule._lock_timestamp = 0.0
    if StrategyStateModule._execution_lock.locked():
        try:
            StrategyStateModule._execution_lock.release()
        except RuntimeError:
            pass

def test_initial_state():
    assert StrategyStateModule.current_state == "IDLE"
    assert StrategyStateModule.is_kill_switch_active() == False

def test_acquire_and_release_lock():
    StrategyStateModule._state = "IDLE"
    
    # Acquire lock
    StrategyStateModule.acquire_lock("test-req-1")
    assert StrategyStateModule.current_state == "SUBMITTING"
    
    # State transition inside lock
    StrategyStateModule.transition_state("OPEN", "test-req-1")
    assert StrategyStateModule.current_state == "OPEN"
    
    # Release lock
    StrategyStateModule.release_lock("test-req-1")
    assert StrategyStateModule.current_state == "IDLE"

def test_duplicate_lock_rejection():
    StrategyStateModule._state = "IDLE"
    
    StrategyStateModule.acquire_lock("test-req-1")
    
    # Attempting to acquire lock while active should raise RiskGuardFailure
    with pytest.raises(RiskGuardFailure) as exc:
        StrategyStateModule.acquire_lock("test-req-2")
        
    assert "Execution Lock Active" in str(exc.value)
    
    StrategyStateModule.release_lock("test-req-1")

def test_stale_lock_override():
    StrategyStateModule._state = "IDLE"
    
    StrategyStateModule.acquire_lock("test-req-1")
    
    # Simulate a stale lock by updating timestamp backward
    import time
    StrategyStateModule._lock_timestamp = time.time() - 50.0
    
    # The lock should be considered stale and allow acquisition by new request
    StrategyStateModule.acquire_lock("test-req-after-stale")
    assert StrategyStateModule.current_state == "SUBMITTING"
    
    StrategyStateModule.release_lock("test-req-after-stale")

def test_forced_unlock_on_incorrect_release():
    StrategyStateModule._state = "IDLE"
    
    StrategyStateModule.acquire_lock("test-req-1")
    
    # Release with wrong signal_id should still force unlock safely in the finally block mentality
    StrategyStateModule.release_lock("test-wrong-id")
    
    assert StrategyStateModule.current_state == "IDLE"

def test_kill_switch_toggle():
    StrategyStateModule.toggle_kill_switch(True)
    assert StrategyStateModule.is_kill_switch_active() == True
    
    StrategyStateModule.toggle_kill_switch(False)
    assert StrategyStateModule.is_kill_switch_active() == False
    
    # reset for other tests
    StrategyStateModule.toggle_kill_switch(True)
