"""Deterministic coinbase transaction primitive for KOPI V2."""

from dataclasses import dataclass
import hashlib
import json

from src.crypto_v2 import NETWORK_IDS, bech32_decode


MAX_MONEY = 21_000_000 * 100_000_000
COINBASE_DOMAIN = b"KOPI-COINBASE-V2\x00"


@dataclass(frozen=True)
class CoinbaseV2:
    """Block reward record; consensus integration is handled separately."""

    network_id: str
    height: int
    miner_address: str
    subsidy: int
    fees: int = 0
    founder_address: str | None = None

    def validate(self, *, max_money: int = MAX_MONEY) -> None:
        if self.network_id not in NETWORK_IDS:
            raise ValueError("invalid coinbase network_id")

        if type(self.height) is not int or self.height < 1:
            raise ValueError("coinbase height must be an integer >= 1")

        if (
            not isinstance(self.miner_address, str)
            or not self.miner_address
            or len(self.miner_address) > 128
            or not self.miner_address.isprintable()
        ):
            raise ValueError("invalid coinbase miner address")

        if self.founder_address is not None:
            if (
                not isinstance(self.founder_address, str)
                or not self.founder_address
                or len(self.founder_address) > 90
            ):
                raise ValueError("invalid coinbase founder address")
            expected_hrp = (
                "kopi" if self.network_id == "kopi-mainnet-1" else "tkopi"
            )
            try:
                bech32_decode(self.founder_address, expected_hrp=expected_hrp)
            except ValueError as exc:
                raise ValueError("invalid coinbase founder address") from exc

        for name, value in (
            ("subsidy", self.subsidy),
            ("fees", self.fees),
            ("max_money", max_money),
        ):
            if type(value) is not int or value < 0:
                raise ValueError(f"{name} must be a non-negative integer")

        if max_money <= 0 or self.subsidy > max_money:
            raise ValueError("coinbase subsidy exceeds money limit")

        if self.fees > max_money:
            raise ValueError("coinbase fees exceed money limit")

        if self.subsidy + self.fees > max_money:
            raise ValueError("coinbase payout exceeds money limit")

    @property
    def payout(self) -> int:
        self.validate()
        return self.subsidy + self.fees

    def to_dict(self) -> dict:
        self.validate()
        result = {
            "type": "coinbase",
            "network_id": self.network_id,
            "height": self.height,
            "miner_address": self.miner_address,
            "subsidy": self.subsidy,
            "fees": self.fees,
        }
        if self.founder_address is not None:
            result["founder_address"] = self.founder_address
        return result

    def serialize(self) -> bytes:
        return json.dumps(
            self.to_dict(),
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=True,
        ).encode("ascii")

    def txid(self) -> str:
        digest = hashlib.sha256(
            COINBASE_DOMAIN + self.serialize()
        ).digest()
        return hashlib.sha256(digest).hexdigest()
