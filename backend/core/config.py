import os
from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field

class Settings(BaseSettings):
    # Binance Futures Testnet Configuration
    BINANCE_TESTNET_BASE_URL: str = Field("https://testnet.binancefuture.com", description="Binance Futures testnet public URL")
    
    # Secrets confined here and tightly passed to ESM
    BINANCE_API_KEY: str = Field(..., description="API Key for Signed Client")
    BINANCE_API_SECRET: str = Field(..., description="Secret Key for HMAC Signature")

    # MVP Hard Freeze Parameters
    TRADE_SYMBOL: str = "BTCUSDT"
    FIXED_LEVERAGE: int = 2

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore"
    )

settings = Settings()
