"""Aturan subsidi blok Mini-blockchain Protocol V1."""

INITIAL_SUBSIDY = 50 * 100_000_000
HALVING_INTERVAL = 210_000
COINBASE_MATURITY = 100
MAX_MONEY = 21_000_000 * 100_000_000


def block_subsidy(height: int) -> int:
    """Kembalikan subsidi blok dalam unit terkecil, tanpa floating-point.

    Genesis (height 0) tidak menghasilkan subsidi.
    Untuk height >= 1, jadwal mengikuti PROTOCOL_V1.md:
        halving_count = (height - 1) // 210000
        subsidy = 5000000000 // (2 ** halving_count)
    """
    if type(height) is not int or height < 0:
        raise ValueError("height harus berupa integer nonnegatif")

    if height == 0:
        return 0

    halvings = (height - 1) // HALVING_INTERVAL

    # Subsidi awal adalah 5 miliar unit.
    # Setelah 33 kali halving, hasil pembulatan integer sudah nol.
    if halvings >= 33:
        return 0

    return INITIAL_SUBSIDY // (1 << halvings)
