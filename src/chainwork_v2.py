"""Perhitungan PoW work untuk konsensus V2."""

from src.consensus_v2 import validate_target

TWO_256 = 1 << 256


def block_work(bits: int, pow_limit_bits: int) -> int:
    """Hitung work sebuah blok berdasarkan target PoW."""
    target = validate_target(bits, pow_limit_bits)
    return TWO_256 // (target + 1)


def cumulative_chainwork(
    bits_list: list[int],
    pow_limit_bits: int,
) -> int:
    """Jumlahkan work semua blok dalam sebuah rantai."""
    if not isinstance(bits_list, list):
        raise ValueError("bits_list harus berupa list")

    total = 0
    for bits in bits_list:
        total += block_work(bits, pow_limit_bits)

    return total
