"""Pengelola rantai linear V2 untuk pengembangan konsensus."""

from src.block_v2 import BlockV2
from src.consensus_v2 import (
    TEST_POW_LIMIT_BITS,
    validate_target,
)
from src.difficulty_v1 import expected_bits

ZERO_HASH = "00" * 32
MEDIAN_TIME_WINDOW = 11


class ChainV2:
    def __init__(
        self,
        pow_limit_bits: int = TEST_POW_LIMIT_BITS,
        initial_bits: int | None = None,
    ):
        validate_target(pow_limit_bits, pow_limit_bits)

        if initial_bits is None:
            initial_bits = pow_limit_bits

        validate_target(initial_bits, pow_limit_bits)

        self.pow_limit_bits = pow_limit_bits
        self.initial_bits = initial_bits
        self.blocks: list[BlockV2] = []

    def height(self) -> int:
        return len(self.blocks) - 1

    def tip(self) -> BlockV2 | None:
        return self.blocks[-1] if self.blocks else None

    def chainwork(self) -> int:
        from src.chainwork_v2 import block_work

        return sum(
            block_work(block.header.bits, self.pow_limit_bits)
            for block in self.blocks
        )

    def median_time_past(self) -> int | None:
        """Median timestamp dari maksimum 11 blok terakhir."""
        if not self.blocks:
            return None

        timestamps = sorted(
            block.header.timestamp
            for block in self.blocks[-MEDIAN_TIME_WINDOW:]
        )
        return timestamps[len(timestamps) // 2]

    def add_block(self, block: BlockV2, max_timestamp: int) -> bool:
        """Validasi aturan konsensus sebelum menambahkan blok."""
        if not isinstance(block, BlockV2):
            raise ValueError("Objek harus berupa BlockV2")

        previous = self.tip()
        expected_height_value = 0 if previous is None else previous.height + 1
        expected_hash = (
            ZERO_HASH if previous is None else previous.hash_hex()
        )

        block.validate(
            self.pow_limit_bits,
            expected_previous_hash=expected_hash,
            expected_height=expected_height_value,
            max_timestamp=max_timestamp,
        )

        required_bits = expected_bits(
            block.height,
            self.blocks,
            initial_bits=self.initial_bits,
            pow_limit_bits=self.pow_limit_bits,
        )
        if block.header.bits != required_bits:
            raise ValueError(
                "Difficulty bits tidak sesuai jadwal konsensus: "
                f"expected={required_bits:#010x}, "
                f"actual={block.header.bits:#010x}"
            )

        median = self.median_time_past()
        if median is not None and block.header.timestamp <= median:
            raise ValueError(
                "Timestamp harus lebih besar dari median-time-past"
            )

        self.blocks.append(block)
        return True
