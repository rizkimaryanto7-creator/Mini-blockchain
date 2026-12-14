"""API snapshot konsisten untuk pembaca NodeV2 yang mengikuti lock node."""

from dataclasses import dataclass

from src.node_v2 import NodeV2
from src.transaction_v2 import OutPoint
from src.utxo_v2 import UTXOEntry


@dataclass(frozen=True)
class NodeSnapshotV2:
    """Salinan state node untuk dibaca tanpa memodifikasi state aktif."""

    chain_blocks: tuple
    utxo_entries: dict
    max_money: int
    network_id: str

    @property
    def height(self) -> int:
        return len(self.chain_blocks) - 1

    @property
    def tip_hash(self) -> str:
        if not self.chain_blocks:
            raise ValueError("Chain kosong")
        return self.chain_blocks[-1].hash_hex()

    def get_utxo(self, outpoint: OutPoint) -> UTXOEntry | None:
        if not isinstance(outpoint, OutPoint):
            raise ValueError("OutPoint tidak valid")
        outpoint.validate()
        return self.utxo_entries.get(outpoint)


def read_node_snapshot(node: NodeV2) -> NodeSnapshotV2:
    """Ambil salinan chain dan UTXO saat kedua lock node sedang dipegang."""
    if not isinstance(node, NodeV2):
        raise ValueError("node harus berupa NodeV2")

    with node._lock:
        with node.utxo_set._lock:
            return NodeSnapshotV2(
                chain_blocks=tuple(node.chain.blocks),
                utxo_entries=dict(node.utxo_set._entries),
                max_money=node.utxo_set.max_money,
                network_id=node.network_id,
            )
