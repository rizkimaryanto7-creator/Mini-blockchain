"""Pemilihan rantai berdasarkan total chainwork untuk prototipe V2."""

from src.chain_v2 import ChainV2


def validate_candidate(chain: ChainV2) -> ChainV2:
    """Bangun ulang dan validasi kandidat sebelum dibandingkan."""
    if not isinstance(chain, ChainV2):
        raise ValueError("Kandidat harus berupa ChainV2")

    if not chain.blocks:
        raise ValueError("Kandidat rantai tidak boleh kosong")

    checked = ChainV2(
        pow_limit_bits=chain.pow_limit_bits,
        initial_bits=chain.initial_bits,
    )

    for block in chain.blocks:
        checked.add_block(
            block,
            max_timestamp=block.header.timestamp,
        )

    return checked


def select_best_chain(chains: list[ChainV2]) -> ChainV2:
    """Pilih rantai valid dengan chainwork terbesar.

    Jika chainwork sama, pilih tip hash terkecil secara leksikografis.
    Aturan tie-break ini adalah aturan lokal prototipe.
    """
    if not isinstance(chains, list) or not chains:
        raise ValueError("Daftar kandidat rantai tidak boleh kosong")

    validated = [validate_candidate(chain) for chain in chains]

    parameters = {
        (chain.pow_limit_bits, chain.initial_bits)
        for chain in validated
    }
    if len(parameters) != 1:
        raise ValueError(
            "Kandidat memakai parameter konsensus yang berbeda"
        )

    return min(
        validated,
        key=lambda chain: (
            -chain.chainwork(),
            chain.tip().hash_hex(),
        ),
    )
