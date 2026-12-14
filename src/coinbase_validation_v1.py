"""Validasi batas penerbitan Coinbase V1."""

from src.coinbase_v1 import CoinbaseV1, MAX_UINT64
from src.subsidy_v1 import MAX_MONEY, block_subsidy


def validate_coinbase_v1(
    coinbase: CoinbaseV1,
    *,
    block_height: int,
    total_fees: int,
    current_money_supply: int,
    max_money: int = MAX_MONEY,
) -> int:
    """Validasi Coinbase dan kembalikan total output yang diterbitkan.

    current_money_supply adalah suplai yang sudah diterbitkan sebelum
    Coinbase blok ini. Total fees harus berasal dari transaksi biasa
    yang telah berhasil divalidasi, bukan dari input yang tidak tepercaya.
    """
    if type(block_height) is not int or block_height < 1:
        raise ValueError("Blok biasa harus memiliki height minimal 1")

    if type(total_fees) is not int or not 0 <= total_fees <= MAX_MONEY:
        raise ValueError("Total fee tidak valid")

    if type(max_money) is not int or not 0 < max_money <= MAX_MONEY:
        raise ValueError("Batas suplai tidak valid")

    if (
        type(current_money_supply) is not int
        or not 0 <= current_money_supply <= max_money
    ):
        raise ValueError("Suplai saat ini tidak valid")

    if not isinstance(coinbase, CoinbaseV1):
        raise ValueError("Objek Coinbase V1 diperlukan")

    coinbase.validate()

    if coinbase.block_height != block_height:
        raise ValueError("Height Coinbase tidak sama dengan height blok")

    total_output = 0
    for output in coinbase.outputs:
        total_output += output.amount
        if total_output > MAX_UINT64:
            raise ValueError("Total output Coinbase overflow uint64")

    allowed = block_subsidy(block_height) + total_fees

    if total_output > allowed:
        raise ValueError("Output Coinbase melebihi subsidi ditambah fee")

    # Fee berasal dari koin yang sudah ada, bukan penerbitan baru.
    # Coinbase yang menerima subsidi penuh + seluruh fee hanya
    # menambahkan subsidi ke suplai historis.
    new_issuance = max(0, total_output - total_fees)

    if current_money_supply + new_issuance > max_money:
        raise ValueError("Penerbitan melebihi batas suplai nominal")

    return total_output
