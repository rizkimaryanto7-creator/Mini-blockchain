"""Persiapan reorg V2 dengan batas max_money yang dapat dikonfigurasi."""

from src.chain_v2 import ChainV2
from src.fork_choice_v2 import select_best_chain
from src.state_replay_v2_new import rebuild_utxo


def prepare_reorganization(
    candidate_chains,
    genesis_outputs,
    *,
    network_id: str,
    signature_verifier=None,
    address_from_public_key=None,
    max_money: int = 21_000_000 * 100_000_000,
    genesis_config=None,
    founder_address=None,
    founder_activation_height: int = 1,
):
    """Pilih chainwork tertinggi dan bangun UTXO tanpa mengubah state aktif."""
    if not isinstance(candidate_chains, list) or not candidate_chains:
        raise ValueError(
            "Kandidat rantai wajib berupa list yang tidak kosong"
        )

    if any(not isinstance(chain, ChainV2) for chain in candidate_chains):
        raise ValueError("Semua kandidat harus berupa ChainV2")

    winner = select_best_chain(candidate_chains)

    rebuilt_utxo = rebuild_utxo(
        winner,
        genesis_outputs,
        network_id=network_id,
        signature_verifier=signature_verifier,
        address_from_public_key=address_from_public_key,
        max_money=max_money,
        genesis_config=genesis_config,
        founder_address=founder_address,
        founder_activation_height=founder_activation_height,
    )

    return winner, rebuilt_utxo
