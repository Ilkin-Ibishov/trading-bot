import hmac
import hashlib
from unittest import mock
from backend.modules.exchange_signature.esm import ExchangeSignatureModule
from backend.core.config import settings

def test_signature_deterministic_generation():
    """
    Proves that for a given set of parameters, timestamp, and secret,
    the generated HMAC SHA256 signature is exactly the expected hash.
    This protects against silent regression in the canonical signer.
    """
    
    # Setup deterministic mock environment
    mock_secret = "test_secret_123"
    mock_timestamp = 1714567890000
    settings.BINANCE_API_SECRET = mock_secret
    
    params = {
        "symbol": "BTCUSDT",
        "side": "BUY",
        "type": "MARKET",
        "quantity": 1.5,
        "newClientOrderId": "SIGNAL-123"
    }
    
    with mock.patch.object(ExchangeSignatureModule, '_get_timestamp', return_value=mock_timestamp):
        signed_payload = ExchangeSignatureModule.generate_signed_payload(params)
        
    # Verify injected fields
    assert signed_payload["timestamp"] == mock_timestamp
    assert signed_payload["recvWindow"] == 5000
    
    # Calculate baseline mathematically independent of the module
    # The module uses: f"{k}={v}" joined by & in the order of the dict.
    # Python 3.7+ preserves dic order.
    # We reconstruct the exact query string to prove equivalence. 
    expected_order = [
         ("symbol", "BTCUSDT"),
         ("side", "BUY"),
         ("type", "MARKET"),
         ("quantity", 1.5),
         ("newClientOrderId", "SIGNAL-123"),
         ("timestamp", mock_timestamp),
         ("recvWindow", 5000)
    ]
    query_string = "&".join([f"{k}={v}" for k, v in expected_order])
    
    expected_hash = hmac.new(
        mock_secret.encode('utf-8'),
        query_string.encode('utf-8'),
        hashlib.sha256
    ).hexdigest()
    
    # Assert deterministic equality
    assert signed_payload["signature"] == expected_hash, "Deterministic HMAC signature generation failed!"
    print("✓ test_signature_deterministic_generation passed.")

def test_empty_signature_generation():
    mock_secret = "test_secret_123"
    mock_timestamp = 1714567890000
    settings.BINANCE_API_SECRET = mock_secret
    
    with mock.patch.object(ExchangeSignatureModule, '_get_timestamp', return_value=mock_timestamp):
        signed_payload = ExchangeSignatureModule.generate_signed_payload()
        
    query_string = f"timestamp={mock_timestamp}&recvWindow=5000"
    
    expected_hash = hmac.new(
        mock_secret.encode('utf-8'),
        query_string.encode('utf-8'),
        hashlib.sha256
    ).hexdigest()
    
    assert signed_payload["signature"] == expected_hash, "Empty dict HMAC generation failed!"
    print("✓ test_empty_signature_generation passed.")
