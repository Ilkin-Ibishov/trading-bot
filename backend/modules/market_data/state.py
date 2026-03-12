from collections import deque
import threading
from typing import Optional

class MarketDataState:
    """
    Singleton Storage Engine for Hybrid Rolling Klines.
    Thread-safe container explicitly isolated from Execution Locks (SSM).
    """
    _instance = None
    _lock = threading.Lock()

    def __new__(cls):
        with cls._lock:
            if cls._instance is None:
                cls._instance = super(MarketDataState, cls).__new__(cls)
                cls._instance._initialize()
            return cls._instance

    def _initialize(self):
        self.state_lock = threading.Lock()
        
        # We store up to 60 candles to ensure mathematically stable 50-EMA and 14-RSI
        self.klines = deque(maxlen=60)
        
        # Explicit tracker for the exact open_time of the most recent finalized candle
        self.last_open_time: Optional[int] = None

    def populate_initial_klines(self, klines_list: list[dict]):
        """
        Called forcefully on startup by MDM. Flushes existing and sets base history.
        Expected kline dict format: {"open_time": int, "close_time": int, "open": float, "high": float, "low": float, "close": float, "volume": float}
        """
        with self.state_lock:
            self.klines.clear()
            for k in klines_list:
                self.klines.append(k)
            
            if self.klines:
                self.last_open_time = self.klines[-1]["open_time"]

    def attempt_append_candle(self, new_candle: dict) -> bool:
        """
        Appends the new candle ONLY if its open_time strictly exceeds the stored last_open_time
        AND the candle is fully closed (is_closed=True).
        Returns True if appended, False if ignored (stale, duplicate, or unclosed).
        Raises KeyError if caller omits is_closed — malformed dicts must fail loudly.
        """
        with self.state_lock:
            # Enforce closed-candle invariant. Unclosed candles must never enter the deque.
            # Hard key access: omitting is_closed in the caller is a programming error, not a runtime edge case.
            if not new_candle["is_closed"]:
                return False

            # If empty array somehow, force accept (closed candle already verified above)
            if self.last_open_time is None:
                self.klines.append(new_candle)
                self.last_open_time = new_candle["open_time"]
                return True

            if new_candle["open_time"] > self.last_open_time:
                self.klines.append(new_candle)
                self.last_open_time = new_candle["open_time"]
                return True

            return False

    def get_snapshot(self) -> list[dict]:
        """
        Returns a thread-safe copy of the current 60-candle array for the Math Engine.
        """
        with self.state_lock:
            return list(self.klines)

# Make singleton accessible directly
mds = MarketDataState()
