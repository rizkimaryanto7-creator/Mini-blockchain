"""Difficulty retarget V1 berdasarkan PROTOCOL_V1.md."""

from src.consensus_v2 import (
    compact_to_target,
    target_to_compact,
    validate_target,
)

TARGET_TIMESPAN = 2016 * 120
RETARGET_INTERVAL = 2016
MIN_ELAPSED = TARGET_TIMESPAN // 4
MAX_ELAPSED = TARGET_TIMESPAN * 4


def calculate_retarget_bits(
    previous_blocks,
    *,
    pow_limit_bits: int,
) -> int:
    """Hitung target baru dari tepat 2016 blok sebelumnya."""
    if not isinstance(previous_blocks, (list, tuple)):
        raise ValueError("Riwayat blok harus berupa list atau tuple")

    if len(previous_blocks) != RETARGET_INTERVAL:
        raise ValueError("Retarget memerlukan tepat 2016 blok sebelumnya")

    pow_limit = compact_to_target(pow_limit_bits)

    first_block = previous_blocks[0]
    last_block = previous_blocks[-1]

    old_target = validate_target(
        last_block.header.bits,
        pow_limit_bits,
    )

    elapsed = (
        last_block.header.timestamp
        - first_block.header.timestamp
    )
    elapsed = max(MIN_ELAPSED, min(elapsed, MAX_ELAPSED))

    new_target = old_target * elapsed // TARGET_TIMESPAN
    new_target = min(new_target, pow_limit)

    new_bits = target_to_compact(new_target)
    decoded_target = validate_target(new_bits, pow_limit_bits)

    if decoded_target > new_target:
        raise ValueError("Encoding compact melampaui target hasil retarget")

    return new_bits


def expected_bits(
    height: int,
    previous_blocks,
    *,
    initial_bits: int,
    pow_limit_bits: int,
) -> int:
    """Target wajib untuk blok pada height tertentu."""
    if type(height) is not int or height < 0:
        raise ValueError("Height tidak valid")

    validate_target(initial_bits, pow_limit_bits)

    if height == 0 or height < RETARGET_INTERVAL:
        return initial_bits

    if len(previous_blocks) < height:
        raise ValueError("Riwayat blok belum mencakup height sebelumnya")

    if height % RETARGET_INTERVAL != 0:
        return previous_blocks[height - 1].header.bits

    window = previous_blocks[
        height - RETARGET_INTERVAL:height
    ]

    return calculate_retarget_bits(
        window,
        pow_limit_bits=pow_limit_bits,
    )
