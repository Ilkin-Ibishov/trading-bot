from backend.adapters.public_client import PublicExchangeClient
from backend.core.config import settings
from backend.modules.market_data.state import mds
from backend.modules.market_data.feature_engine import MarketFeatureEngine, MarketFeatures

class MarketDataModule:
    """
    MDM - Retrieves external market state context without risk execution.
    Only permitted to use the PublicExchangeClient. Handles feature derivation orchestration.
    """
    def __init__(self):
        self.public_client = PublicExchangeClient()
        self.feature_engine = MarketFeatureEngine()

    def initialize_market_state(self, symbol: str = None):
        """Fetches initial 60 candles to completely prime the MarketDataState."""
        target_symbol = symbol or settings.TRADE_SYMBOL
        try:
            klines = self.public_client.get_klines(target_symbol, limit=60)
            mds.populate_initial_klines(klines)
        except Exception as e:
            print(f"Failed to prime market data state: {e}")

    def get_current_price(self, symbol: str = None) -> float:
        """Fetch the latest price for the MVP static symbol."""
        target_symbol = symbol or settings.TRADE_SYMBOL
        return self.public_client.get_price(target_symbol)

    def get_features(self, symbol: str = None) -> MarketFeatures:
        """
        1. Fetches current spot price.
        2. Proactively checks if a new 1m candle has closed by fetching the *latest* single candle.
        3. Appends safely to `MarketDataState` if the timestamp advanced.
        4. Calculates returning MarketFeatures synchronously against the arrays.
        """
        target_symbol = symbol or settings.TRADE_SYMBOL
        live_price = self.get_current_price(target_symbol)
        
        # Check for new 1m candle rollover
        latest_kline_resp = self.public_client.get_klines(target_symbol, limit=1)
        if latest_kline_resp:
            latest_kline = latest_kline_resp[0]
            mds.attempt_append_candle(latest_kline)
            
        snapshot_array = mds.get_snapshot()
        return self.feature_engine.compute_features(snapshot_array, live_price)

    def get_market_snapshot(self, symbol: str = None) -> dict:
        """
        Gathers contextual market data intended for Layer 2: Market Snapshot Log.
        """
        target_symbol = symbol or settings.TRADE_SYMBOL
        price = self.get_current_price(target_symbol)
        
        return {
            "symbol": target_symbol,
            "price": price,
            # Placeholder for future expansion: Orderbook depth, funding rate
        }
