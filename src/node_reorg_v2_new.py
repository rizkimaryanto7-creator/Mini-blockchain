"""Integrasi reorg terpisah untuk NodeV2.

Modul pengembangan. Semua kandidat dan UTXO hasil replay
disiapkan sebelum state aktif diganti.
"""

from src.chain_reorg_manager_v2b_new import prepare_reorganization
from src.chain_v2 import ChainV2
from src.node_v2 import NodeV2
from src.utxo_v2 import UTXOSet


def reorganize_node(
    node: NodeV2,
    candidate_chains: list[ChainV2],
    genesis_outputs,
    *,
    max_money: int | None = None,
    genesis_config=None,
):
    """Pilih chain terbaik, replay UTXO, lalu pasang hasilnya ke node.

    Mengembalikan (winner, rebuilt_utxo).
    Jika persiapan gagal, state aktif node tidak diubah.
    """
    if not isinstance(node, NodeV2):
        raise ValueError("node harus berupa NodeV2")

    with node._lock:
        with node.utxo_set._lock:
            active_chain = node.chain
            active_utxo = node.utxo_set

            if max_money is None:
                max_money = active_utxo.max_money

            if type(max_money) is not int or max_money <= 0:
                raise ValueError("max_money harus berupa integer positif")

            winner, rebuilt_utxo = prepare_reorganization(
                candidate_chains,
                genesis_outputs,
                network_id=node.network_id,
                signature_verifier=node.signature_verifier,
                address_from_public_key=node.address_from_public_key,
                max_money=max_money,
                genesis_config=genesis_config,
                founder_address=node.founder_address,
                founder_activation_height=node.founder_activation_height,
            )

            # Jangan memasang rantai dengan parameter konsensus berbeda.
            if (
                winner.pow_limit_bits != active_chain.pow_limit_bits
                or winner.initial_bits != active_chain.initial_bits
            ):
                raise ValueError(
                    "Parameter konsensus chain pemenang tidak cocok"
                )

            # Pertahankan objek ChainV2 dan UTXOSet agar referensi eksternal
            # yang sudah memegang kedua objek tersebut tetap melihat state baru.
            active_chain.blocks = winner.blocks.copy()
            active_utxo._entries = rebuilt_utxo._entries.copy()
            active_utxo.max_money = rebuilt_utxo.max_money
            active_utxo.issued_supply = rebuilt_utxo.issued_supply

        # Revalidasi seluruh transaksi pending terhadap UTXO rantai baru.
        # Lock node masih aktif; remove_for_block mengatur lock mempool sendiri.
        node.mempool.remove_for_block(())

        return active_chain, active_utxo
