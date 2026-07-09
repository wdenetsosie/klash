import base64
from pathlib import Path

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from klash.config import Config
from klash.kalshi_client import KalshiClient


def _make_client(tmp_path: Path) -> tuple[KalshiClient, rsa.RSAPublicKey]:
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    key_path = tmp_path / "test_key.pem"
    key_path.write_bytes(
        private_key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.NoEncryption(),
        )
    )
    config = Config(
        kalshi_env="demo",
        kalshi_key_id="test-key-id",
        kalshi_private_key_path=key_path,
        anthropic_api_key="test-anthropic-key",
        db_path=Path(":memory:"),
    )
    return KalshiClient(config), private_key.public_key()


def test_sign_produces_verifiable_pss_signature(tmp_path):
    client, public_key = _make_client(tmp_path)

    timestamp_ms = "1700000000000"
    method = "GET"
    path = "/trade-api/v2/portfolio/balance"

    signature_b64 = client.sign(timestamp_ms, method, path)
    signature = base64.b64decode(signature_b64)

    expected_message = f"{timestamp_ms}{method}{path}".encode("utf-8")

    # Raises InvalidSignature if the message construction or padding is wrong.
    public_key.verify(
        signature,
        expected_message,
        padding.PSS(
            mgf=padding.MGF1(hashes.SHA256()),
            salt_length=hashes.SHA256().digest_size,
        ),
        hashes.SHA256(),
    )


def test_sign_uppercases_method(tmp_path):
    client, public_key = _make_client(tmp_path)

    timestamp_ms = "1700000000000"
    path = "/trade-api/v2/markets"

    signature_b64 = client.sign(timestamp_ms, "get", path)
    signature = base64.b64decode(signature_b64)

    expected_message = f"{timestamp_ms}GET{path}".encode("utf-8")

    public_key.verify(
        signature,
        expected_message,
        padding.PSS(
            mgf=padding.MGF1(hashes.SHA256()),
            salt_length=hashes.SHA256().digest_size,
        ),
        hashes.SHA256(),
    )
