"""Persiapan chain reorganization V2 tanpa mengubah state aktif.

Modul ini hanya menyiapkan kandidat rantai dan UTXO hasil replay.
Pemanggil tetap bertanggung jawab atas commit atomik state aktif.
"""

from src.chain_v2 import ChainV2
from src.fork_choice_v2 import select_best_chain
from src.state_replay_v2 import rebuild_utxo


def prepare_reorganization(
    candidate_chains,
    genesis_outputs,
    *,
    network_id,
    signature_verifier=None,
    address_from_public_key=None,
    founder_address=None,
    founder_activation_height: int = 1,
):
    """Validasi kandidat, pilih chainwork terbesar, lalu replay UTXO.

    Mengembalikan pasangan (winning_chain, rebuilt_utxo).
    Tidak mengubah rantai maupun UTXO milik NodeV2.
    """
    if not isinstance(candidate_chains, list) or not candidate_chains:
        raise ValueError("Kandidat rantai wajib berupa list yang tidak kosong")

    if any(not isinstance(chain, ChainV2) for chain in candidate_chains):
        raise ValueError("Semua kandidat harus berupa ChainV2")

    winner = select_best_chain(candidate_chains)

    rebuilt_utxo = rebuild_utxo(
        winner,
        genesis_outputs,
        network_id=network_id,
        signature_verifier=signature_verifier,
        address_from_public_key=address_from_public_key,
        founder_address=founder_address,
        founder_activation_height=founder_activation_height,
    )

    return winner, rebuilt_utxo
