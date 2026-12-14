"""Lapisan integrasi node V2 untuk chain dan UTXO.

Modul pengembangan: belum merupakan node mainnet siap produksi.
"""

from threading import RLock

from src.block_v2 import BlockV2
from src.chain_v2 import ChainV2
from src.utxo_v2 import UTXOSet
from src.mempool_v2 import MempoolV2


class NodeV2:
    """Mengelola penerimaan blok dengan commit chain dan UTXO bersama."""

    def __init__(
        self,
        chain: ChainV2,
        utxo_set: UTXOSet,
        *,
        network_id: str,
        signature_verifier=None,
        address_from_public_key=None,
        founder_address=None,
        founder_activation_height=1,
    ):
        if not isinstance(chain, ChainV2):
            raise ValueError("chain harus berupa ChainV2")

        if not isinstance(utxo_set, UTXOSet):
            raise ValueError("utxo_set harus berupa UTXOSet")

        if not isinstance(network_id, str) or not network_id:
            raise ValueError("network_id wajib diisi")

        if type(founder_activation_height) is not int or founder_activation_height < 1:
            raise ValueError("founder_activation_height harus integer >= 1")
        if founder_address is not None and (
            not isinstance(founder_address, str) or not founder_address
        ):
            raise ValueError("founder_address harus berupa string non-kosong")

        if (signature_verifier is None) != (
            address_from_public_key is None
        ):
            raise ValueError(
                "Kedua callback tanda tangan harus diberikan bersama"
            )

        if signature_verifier is not None:
            if not callable(signature_verifier):
                raise ValueError("signature_verifier harus callable")
            if not callable(address_from_public_key):
                raise ValueError(
                    "address_from_public_key harus callable"
                )

        self.chain = chain
        self.utxo_set = utxo_set
        self.network_id = network_id
        self.signature_verifier = signature_verifier
        self.address_from_public_key = address_from_public_key
        self.founder_address = founder_address
        self.founder_activation_height = founder_activation_height
        self._lock = RLock()
        self.mempool = MempoolV2(self)

    def accept_block(
        self,
        block: BlockV2,
        *,
        max_timestamp: int,
    ) -> int:
        """Validasi blok dan transaksi; commit kedua state hanya jika lolos.

        Mengembalikan total fee transaksi blok.
        Menolak blok tanpa transaksi lengkap.
        Tidak menangani coinbase atau penerbitan reward.
        """
        if not isinstance(block, BlockV2):
            raise ValueError("block harus berupa BlockV2")

        if type(max_timestamp) is not int or not 0 <= max_timestamp <= 0xFFFFFFFF:
            raise ValueError("max_timestamp harus berupa uint32")

        if block.transactions is None:
            raise ValueError(
                "Blok harus membawa transaksi lengkap"
            )

        with self._lock:
            # Buat kandidat rantai terisolasi.
            candidate_chain = ChainV2(
                pow_limit_bits=self.chain.pow_limit_bits,
                initial_bits=self.chain.initial_bits,
            )
            candidate_chain.blocks = self.chain.blocks.copy()

            # Validasi konsensus pada kandidat, bukan state aktif.
            candidate_chain.add_block(
                block,
                max_timestamp=max_timestamp,
            )

            # Salin UTXO beserta suplai historis.
            with self.utxo_set._lock:
                working_utxo = UTXOSet(
                    max_money=self.utxo_set.max_money
                )
                working_utxo._entries = self.utxo_set._entries.copy()
                working_utxo.issued_supply = self.utxo_set.issued_supply

            # Genesis mempertahankan jalur kompatibilitas lama.
            # Blok non-genesis memakai aturan Coinbase konsensus V2.
            if block.height == 0:
                total_fees = working_utxo.apply_transactions_atomically(
                    block.transactions,
                    signature_verifier=self.signature_verifier,
                    address_from_public_key=self.address_from_public_key,
                    network_id=(
                        self.network_id
                        if self.signature_verifier is None
                        else None
                    ),
                )
            else:
                if not block.transactions:
                    raise ValueError(
                        "Blok non-genesis wajib memiliki Coinbase"
                    )

                total_fees = working_utxo.apply_block_atomically(
                    coinbase=block.transactions[0],
                    transactions=block.transactions[1:],
                    block_height=block.height,
                    expected_network_id=self.network_id,
                    signature_verifier=self.signature_verifier,
                    address_from_public_key=self.address_from_public_key,
                    network_id=(
                        self.network_id
                        if self.signature_verifier is None
                        else None
                    ),
                    founder_address=self.founder_address,
                    founder_activation_height=self.founder_activation_height,
                )

            # Commit hanya setelah validasi chain dan UTXO berhasil.
            with self.utxo_set._lock:
                self.chain.blocks = candidate_chain.blocks
                self.utxo_set._entries = working_utxo._entries
                self.utxo_set.issued_supply = working_utxo.issued_supply

            confirmed_transactions = (
                block.transactions[1:]
                if block.height > 0
                else block.transactions
            )
            self.mempool.remove_for_block(confirmed_transactions)

            return total_fees
