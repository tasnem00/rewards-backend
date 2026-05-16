import hashlib
import hmac
import os

SECRET_KEY: str = os.getenv("POSTBACK_SECRET", "my-super-secret-key-change-in-prod")

def build_signature(params: dict, secret: str = SECRET_KEY) -> str:
    sorted_pairs = "&".join(
        f"{k}={v}" for k, v in sorted(params.items()) if k != "sig"
    )
    return hmac.new(
        secret.encode(), sorted_pairs.encode(), hashlib.sha256
    ).hexdigest()

def verify_signature(params: dict, received_sig: str, secret: str = SECRET_KEY) -> bool:
    expected = build_signature(params, secret)
    return hmac.compare_digest(expected, received_sig.lower())
