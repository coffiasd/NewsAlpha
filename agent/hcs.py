"""HCS audit trail: create a topic and submit one TRADE_EXECUTED message.

The SDK is imported lazily so the rest of the project does not require it until
HCS is actually used.

Environment:
  HEDERA_ACCOUNT_ID / ACCOUNT_ID / OPERATOR_ID
  HEDERA_PRIVATE_KEY / PRIVATE_KEY / OPERATOR_KEY
  HEDERA_NETWORK=testnet
  HCS_TOPIC_ID=0.0.xxxxx
  HCS_MIRROR_URL=https://testnet.mirrornode.hedera.com
  HEDERA_MIRROR_URL=https://mainnet-public.mirrornode.hedera.com  # on-chain provider
"""

from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from typing import Any, Dict, Optional, Protocol

from pydantic import BaseModel, ConfigDict, Field

from .errors import AgentError
from .schemas import Decision, ExecutionResult
from .signals import VaultTradeSignal


def _env_first(*names: str) -> Optional[str]:
    for name in names:
        value = os.getenv(name)
        if value is not None and value.strip():
            return value.strip()
    return None


def _env_str(name: str, default: str) -> str:
    value = os.getenv(name)
    return value.strip() if value is not None and value.strip() else default


@dataclass(frozen=True)
class HcsConfig:
    account_id: Optional[str]
    private_key: Optional[str]
    network: str = "testnet"
    key_type: str = "ecdsa"
    topic_id: Optional[str] = None
    mirror_url: str = "https://testnet.mirrornode.hedera.com"
    hashscan_base: str = "https://hashscan.io"

    @classmethod
    def from_env(cls) -> "HcsConfig":
        try:
            from dotenv import load_dotenv

            load_dotenv()
        except ImportError:
            pass
        network = _env_str("HEDERA_NETWORK", "testnet").lower()
        default_mirror = (
            "https://testnet.mirrornode.hedera.com"
            if network == "testnet"
            else "https://mainnet-public.mirrornode.hedera.com"
        )
        mirror = _env_str(
            "HCS_MIRROR_URL",
            _env_str("HEDERA_MIRROR_URL", default_mirror),
        ).rstrip("/")
        return cls(
            account_id=_env_first("HEDERA_ACCOUNT_ID", "ACCOUNT_ID", "OPERATOR_ID"),
            private_key=_env_first(
                "HEDERA_PRIVATE_KEY", "PRIVATE_KEY", "OPERATOR_KEY"
            ),
            network=network,
            key_type=_env_str("HEDERA_KEY_TYPE", "ecdsa").lower(),
            topic_id=_env_first("HCS_TOPIC_ID", "TOPIC_ID"),
            mirror_url=mirror,
            hashscan_base=_env_str("HASHSCAN_BASE", "https://hashscan.io").rstrip("/"),
        )

    def require_credentials(self) -> None:
        placeholder = (
            not self.account_id
            or not self.private_key
            or self.private_key.strip() in {"0x...", "0x", "..."}
            or self.account_id.strip().endswith("xxxxx")
        )
        if placeholder:
            raise AgentError(
                "hcs_credentials_missing",
                "Set real HEDERA_ACCOUNT_ID and HEDERA_PRIVATE_KEY values in .env",
            )

    def require_topic(self) -> str:
        if not self.topic_id:
            raise AgentError(
                "hcs_topic_missing",
                "Set HCS_TOPIC_ID or run `python -m agent.hcs_cli create-topic`",
            )
        return self.topic_id


class HcsReceipt(BaseModel):
    model_config = ConfigDict(extra="forbid")

    topic_id: str
    sequence_number: Optional[int] = None
    transaction_id: Optional[str] = None
    status: int = 22
    message_bytes: Optional[int] = None
    hashscan_url: Optional[str] = None
    mirror_url: Optional[str] = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class HcsBackend(Protocol):
    def create_topic(self, memo: str) -> HcsReceipt:  # pragma: no cover
        ...

    def submit(self, topic_id: str, message: str) -> HcsReceipt:  # pragma: no cover
        ...


class HederaHcsBackend:
    """Real Hedera testnet/mainnet HCS backend."""

    def __init__(self, config: HcsConfig) -> None:
        config.require_credentials()
        self.config = config
        try:
            from hiero_sdk_python import (  # type: ignore
                AccountId,
                Client,
                Network,
                PrivateKey,
            )
        except ImportError as exc:  # pragma: no cover - optional dependency
            raise AgentError(
                "hcs_sdk_missing",
                "Install hiero-sdk-python: pip install hiero-sdk-python",
            ) from exc

        self._sdk = __import__("hiero_sdk_python")
        self._patch_ecdsa_transaction_signing()
        self._client = Client(Network(network=config.network))
        self._client.set_operator(
            AccountId.from_string(config.account_id),
            self._load_private_key(config),
        )

    _SECP256K1_N = (
        0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141
    )

    @staticmethod
    def _keccak256(data: bytes) -> bytes:
        try:
            from Crypto.Hash import keccak  # type: ignore

            return keccak.new(digest_bits=256, data=data).digest()
        except ImportError:
            pass
        try:
            from eth_hash.auto import keccak  # type: ignore

            return keccak(data)
        except ImportError as exc:  # pragma: no cover - optional dependency
            raise AgentError(
                "hcs_keccak_missing",
                "Install pycryptodome (or eth-hash) for Hedera ECDSA signing",
            ) from exc

    @classmethod
    def _hedera_ecdsa_signature(cls, private_key, body_bytes: bytes) -> bytes:
        """Hedera ECDSA signs keccak256(bodyBytes) and sends compact r||s.

        This mirrors hiero-sdk-js: the 64-byte (r, s) pair, low-S normalized,
        with the 33-byte compressed public key as pubKeyPrefix.
        """

        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.asymmetric import ec, utils

        digest = cls._keccak256(body_bytes)
        der = private_key._private_key.sign(
            digest, ec.ECDSA(utils.Prehashed(hashes.SHA256()))
        )
        r, s = utils.decode_dss_signature(der)
        if s > cls._SECP256K1_N // 2:
            s = cls._SECP256K1_N - s
        return r.to_bytes(32, "big") + s.to_bytes(32, "big")

    @classmethod
    def _patch_ecdsa_transaction_signing(cls) -> None:
        """hiero-sdk-python 0.1.0 always signs as ed25519 with SHA-256.

        Hedera ECDSA accounts need the ECDSA_secp256k1 SignaturePair field and
        a keccak256 + compact r||s signature. Patch Transaction.sign once.
        """

        from hiero_sdk_python.hapi.services import basic_types_pb2
        from hiero_sdk_python.transaction.transaction import Transaction

        if getattr(Transaction, "_newsalpha_ecdsa_patched", False):
            return

        def _sign(self, private_key):
            if self.transaction_body_bytes is None:
                self.transaction_body_bytes = (
                    self.build_transaction_body().SerializeToString()
                )
            public_key_bytes = private_key.public_key().to_bytes_raw()
            sig_pair = basic_types_pb2.SignaturePair(
                pubKeyPrefix=public_key_bytes
            )
            if getattr(private_key, "is_ecdsa", lambda: False)():
                sig_pair.ECDSA_secp256k1 = cls._hedera_ecdsa_signature(
                    private_key, self.transaction_body_bytes
                )
            else:
                sig_pair.ed25519 = private_key.sign(
                    self.transaction_body_bytes
                )

            self.signature_map.sigPair.append(sig_pair)
            return self

        Transaction._newsalpha_original_sign = Transaction.sign
        Transaction.sign = _sign
        Transaction._newsalpha_ecdsa_patched = True

    @staticmethod
    def _load_private_key(config: "HcsConfig"):
        """Hiero's from_string() defaults 32-byte keys to Ed25519.

        Hedera ECDSA accounts need an explicit secp256k1 key object.
        """

        if config.key_type == "ecdsa":
            raw = (config.private_key or "").removeprefix("0x")
            if len(raw) == 64:
                try:
                    from cryptography.hazmat.backends import default_backend
                    from cryptography.hazmat.primitives.asymmetric import ec

                    private = ec.derive_private_key(
                        int(raw, 16), ec.SECP256K1(), default_backend()
                    )
                    return __import__("hiero_sdk_python").PrivateKey(private)
                except Exception:
                    pass
        return __import__("hiero_sdk_python").PrivateKey.from_string(
            config.private_key
        )

    def _topic_url(self, topic_id: str) -> str:
        return f"{self.config.hashscan_base}/{self.config.network}/topic/{topic_id}"

    def _mirror_topic_url(self, topic_id: str) -> str:
        return f"{self.config.mirror_url}/api/v1/topics/{topic_id}/messages"

    def create_topic(self, memo: str) -> HcsReceipt:
        tx = self._sdk.TopicCreateTransaction().set_memo(memo)
        # The SDK default (0.1 HBAR) is below the testnet topic-create fee.
        # This is a max fee; the network charges the actual fee.
        tx.transaction_fee = int(
            os.getenv("HCS_TOPIC_CREATE_FEE_TINYBARS", "200000000")
        )
        receipt = tx.execute(self._client)
        status = int(receipt.to_proto().status)
        if status != 22 or receipt.topicId is None:
            raise AgentError("hcs_topic_create_failed", f"status={status}")
        topic_id = str(receipt.topicId)
        return HcsReceipt(
            topic_id=topic_id,
            transaction_id=str(getattr(tx, "transaction_id", "") or "") or None,
            status=status,
            hashscan_url=self._topic_url(topic_id),
            mirror_url=self._mirror_topic_url(topic_id),
        )

    def submit(self, topic_id: str, message: str) -> HcsReceipt:
        size = len(message.encode("utf-8"))
        if size > 1024:
            raise AgentError(
                "hcs_message_too_large",
                f"message is {size} bytes; HCS limit is 1024 bytes",
            )
        tx = (
            self._sdk.TopicMessageSubmitTransaction()
            .set_topic_id(self._sdk.TopicId.from_string(topic_id))
            .set_message(message)
        )
        tx.transaction_fee = int(
            os.getenv("HCS_SUBMIT_FEE_TINYBARS", "100000000")
        )
        receipt = tx.execute(self._client)
        status = int(receipt.to_proto().status)
        if status != 22:
            raise AgentError("hcs_submit_failed", f"status={status}")
        sequence = getattr(receipt.to_proto(), "topicSequenceNumber", None)
        return HcsReceipt(
            topic_id=topic_id,
            sequence_number=int(sequence) if sequence is not None else None,
            transaction_id=str(getattr(tx, "transaction_id", "") or "") or None,
            status=status,
            message_bytes=size,
            hashscan_url=self._topic_url(topic_id),
            mirror_url=self._mirror_topic_url(topic_id),
        )

    def close(self) -> None:
        self._client.close()


class HcsRecorder:
    """Builds the audit payloads and submits them in the correct order."""

    def __init__(self, config: HcsConfig, backend: Optional[HcsBackend] = None) -> None:
        self.config = config
        self.backend = backend or HederaHcsBackend(config)

    @classmethod
    def from_env(cls) -> "HcsRecorder":
        return cls(HcsConfig.from_env())

    def create_topic(self, memo: str = "NewsAlpha audit trail") -> HcsReceipt:
        receipt = self.backend.create_topic(memo)
        self.config = replace(self.config, topic_id=receipt.topic_id)
        return receipt

    def record_trade(
        self,
        decision: Decision,
        execution: ExecutionResult,
        *,
        signal: Optional[VaultTradeSignal] = None,
        amount_out_units: Optional[int] = None,
        tx_id: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> HcsReceipt:
        """Write one audit message after the executor has run.

        The decision and its execution result go into a single HCS message so
        the topic contains exactly one entry per executed trade.
        """

        topic_id = self.config.require_topic()
        payload: Dict[str, Any] = decision.to_hcs_payload()
        payload["schema"] = "newsalpha.trade.v1"
        payload["event"] = "TRADE_EXECUTED"
        payload["execution"] = {
            "status": execution.status,
            "tx_id": tx_id or execution.tx_id,
            "amount_out_units": amount_out_units,
            "message": execution.message,
        }
        if metadata:
            payload["mapping"] = metadata
        if signal is not None:
            payload["signal"] = {
                "decision_hash": signal.decision_hash,
                "amount_in_units": signal.amount_in_units,
                "min_amount_out_units": signal.min_amount_out_units,
                "deadline": signal.deadline,
            }
        message = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        return self.backend.submit(topic_id, message)

    def record_rejection(
        self,
        decision: Decision,
        reason: str,
        *,
        code: str = "RISK_REJECTED",
    ) -> HcsReceipt:
        topic_id = self.config.require_topic()
        payload = {
            "schema": "newsalpha.rejection.v1",
            "event": "RISK_REJECTED",
            "code": code,
            "decision_id": decision.decision_id,
            "asset": decision.asset,
            "action": decision.action.value,
            "reason": reason,
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        message = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        return self.backend.submit(topic_id, message)

    def record_result(
        self,
        result: Any,
        *,
        signal: Optional[VaultTradeSignal] = None,
        amount_out_units: Optional[int] = None,
        tx_id: Optional[str] = None,
    ) -> Dict[str, HcsReceipt]:
        if result.execution is None:
            return {}
        return {
            "trade": self.record_trade(
                result.decision,
                result.execution,
                signal=signal,
                amount_out_units=amount_out_units,
                tx_id=tx_id,
            )
        }

    def message_hash(self, payload: Dict[str, Any]) -> str:
        message = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        return "0x" + hashlib.sha256(message.encode("utf-8")).hexdigest()

    def close(self) -> None:
        close = getattr(self.backend, "close", None)
        if callable(close):
            close()
