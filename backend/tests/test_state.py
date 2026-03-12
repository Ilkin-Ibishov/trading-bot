import pytest
from backend.modules.market_data.state import MarketDataState


@pytest.fixture(autouse=True)
def fresh_state():
    """Reset the MarketDataState singleton between each test."""
    state = MarketDataState()
    state.klines.clear()
    state.last_open_time = None
    yield state


def _make_candle(open_time: int, is_closed: bool) -> dict:
    return {
        "open_time": open_time,
        "open": 1.0,
        "high": 1.1,
        "low": 0.9,
        "close": 1.0,
        "volume": 100.0,
        "close_time": open_time + 59999,
        "is_closed": is_closed,
    }


# --- Happy path ---

def test_closed_candle_is_accepted(fresh_state):
    """A fully-closed candle with advancing open_time must be accepted."""
    candle = _make_candle(open_time=1_000_000, is_closed=True)
    result = fresh_state.attempt_append_candle(candle)
    assert result is True
    assert len(fresh_state.klines) == 1
    assert fresh_state.last_open_time == 1_000_000


# --- Rejection path ---

def test_unclosed_candle_is_rejected(fresh_state):
    """A live unclosed candle must be rejected even if open_time advances."""
    # Seed state with a real closed candle first
    seed = _make_candle(open_time=1_000_000, is_closed=True)
    fresh_state.attempt_append_candle(seed)

    live = _make_candle(open_time=1_060_000, is_closed=False)
    result = fresh_state.attempt_append_candle(live)

    assert result is False
    assert len(fresh_state.klines) == 1  # Deque unchanged
    assert fresh_state.last_open_time == 1_000_000  # Timestamp unchanged


def test_unclosed_candle_rejected_on_empty_state(fresh_state):
    """Unclosed candle must be rejected even when the deque is empty."""
    live = _make_candle(open_time=1_000_000, is_closed=False)
    result = fresh_state.attempt_append_candle(live)
    assert result is False
    assert len(fresh_state.klines) == 0


# --- Malformed dict / loud failure ---

def test_missing_is_closed_raises_key_error(fresh_state):
    """
    Callers that omit is_closed entirely must raise KeyError immediately.
    This is a programming error, not a runtime edge case — fail loudly.
    """
    malformed = {
        "open_time": 1_000_000,
        "open": 1.0,
        "high": 1.1,
        "low": 0.9,
        "close": 1.0,
        "volume": 100.0,
        "close_time": 1_059_999,
        # is_closed deliberately omitted
    }
    with pytest.raises(KeyError):
        fresh_state.attempt_append_candle(malformed)


# --- Stale / duplicate ---

def test_stale_candle_is_ignored(fresh_state):
    """A closed candle with same or lower open_time as last must be ignored."""
    candle_a = _make_candle(open_time=1_000_000, is_closed=True)
    fresh_state.attempt_append_candle(candle_a)

    candle_b = _make_candle(open_time=1_000_000, is_closed=True)  # same timestamp
    result = fresh_state.attempt_append_candle(candle_b)

    assert result is False
    assert len(fresh_state.klines) == 1
