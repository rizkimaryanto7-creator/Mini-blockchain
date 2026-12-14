"""CPU miner V2 untuk KOPI Chain."""

import time

from src.block_v2 import BlockV2, MAX_BLOCK_SIZE, MAX_BLOCK_TRANSACTIONS
from src.chain_v2 import ChainV2
from src.coinbase_v2 import CoinbaseV2
from src.consensus_v2 import BlockHeader, merkle_root
from src.difficulty_v1 import expected_bits
from src.subsidy_v1 import block_subsidy
from src.transaction_v2 import TransactionV2
from src.utxo_v2 import UTXOSet


class CPUMinerV2:
    """Menambang satu blok dan menyerahkannya ke NodeV2."""

    def __init__(
        self,
        node,
        miner_address: str,
        *,
        server=None,
        max_transactions: int = MAX_BLOCK_TRANSACTIONS - 1,
    ):
        if not isinstance(node.chain, ChainV2):
            raise ValueError("Node tidak menggunakan ChainV2")

        if not isinstance(miner_address, str) or not miner_address:
            raise ValueError("Alamat miner tidak valid")

        if (
            type(max_transactions) is not int
            or not 0 <= max_transactions < MAX_BLOCK_TRANSACTIONS
        ):
            raise ValueError("Batas transaksi miner tidak valid")

        if server is not None and getattr(server, "node", None) is not node:
            raise ValueError("Server harus terhubung ke node yang sama")

        self.node = node
        self.miner_address = miner_address
        self.server = server
        self.max_transactions = max_transactions

    def _snapshot(self):
        """Ambil snapshot chain, UTXO, dan mempool secara konsisten."""
        with self.node._lock:
            chain = ChainV2(
                pow_limit_bits=self.node.chain.pow_limit_bits,
                initial_bits=self.node.chain.initial_bits,
            )
            chain.blocks = self.node.chain.blocks.copy()

            with self.node.utxo_set._lock:
                source = self.node.utxo_set
                working = UTXOSet(max_money=source.max_money)
                working._entries = source._entries.copy()
                working.issued_supply = source.issued_supply

            pending = self.node.mempool.transactions()

        return chain, working, pending

    def mine_once(self, *, max_nonce=0xFFFFFFFF) -> BlockV2:
        """Menambang dan menerima satu blok. Tidak menjalankan loop kontinu."""
        chain, working_utxo, pending = self._snapshot()

        if chain.height() < 0 or chain.tip() is None:
            raise RuntimeError("Genesis belum tersedia; mining dimulai dari height 1")

        height = chain.height() + 1
        previous_hash = chain.tip().hash_hex()

        now = min(int(time.time()), 0xFFFFFFFF)
        median = chain.median_time_past()

        if median is not None and now <= median:
            raise RuntimeError(
                "Waktu lokal belum melewati median-time-past; mining ditunda"
            )

        timestamp = now

        bits = expected_bits(
            height,
            chain.blocks,
            initial_bits=chain.initial_bits,
            pow_limit_bits=chain.pow_limit_bits,
        )

        crypto_options = {
            "signature_verifier": self.node.signature_verifier,
            "address_from_public_key": self.node.address_from_public_key,
            "network_id": (
                self.node.network_id
                if self.node.signature_verifier is None
                else None
            ),
        }

        selected = []
        selected_fees = []
        selected_size = 0

        # Validasi dan simulasi transaksi pada UTXO sementara.
        for tx in pending:
            if len(selected) >= self.max_transactions:
                break

            if not isinstance(tx, TransactionV2):
                continue

            try:
                tx_size = len(tx.serialize())
                if selected_size + tx_size > MAX_BLOCK_SIZE:
                    continue

                fee = working_utxo.apply_transaction(
                    tx,
                    block_height=height,
                    **crypto_options,
                )

                selected.append(tx)
                selected_fees.append(fee)
                selected_size += tx_size

            except (ValueError, TypeError, KeyError):
                # Transaksi tidak valid untuk kandidat blok ini.
                continue

        total_fees = sum(selected_fees)
        subsidy = block_subsidy(height)

        founder_address = None
        if (
            self.node.founder_address is not None
            and height >= self.node.founder_activation_height
        ):
            founder_address = self.node.founder_address

        # Pastikan ukuran Coinbase + transaksi tidak melewati batas blok.
        while True:
            coinbase = CoinbaseV2(
                network_id=self.node.network_id,
                height=height,
                miner_address=self.miner_address,
                subsidy=subsidy,
                fees=total_fees,
                founder_address=founder_address,
            )

            total_size = len(coinbase.serialize()) + selected_size

            if total_size <= MAX_BLOCK_SIZE:
                break

            if not selected:
                raise RuntimeError("Ukuran Coinbase melewati batas ukuran blok")

            selected.pop()
            removed = selected_fees.pop()
            total_fees -= removed

            # Hitung ulang ukuran transaksi yang masih dipilih.
            selected_size = sum(len(tx.serialize()) for tx in selected)

        transactions = (coinbase, *selected)
        txids = [tx.txid() for tx in transactions]

        header = BlockHeader(
            version=1,
            previous_hash=previous_hash,
            merkle_root_hash=merkle_root(txids),
            timestamp=timestamp,
            bits=bits,
            nonce=0,
        )

        if not header.mine(
            chain.pow_limit_bits,
            max_nonce=max_nonce,
        ):
            raise RuntimeError("Nonce habis; blok belum berhasil ditambang")

        block = BlockV2(
            height=height,
            header=header,
            txids=txids,
            transactions=transactions,
        )

        accepted_at = max(timestamp, min(int(time.time()), 0xFFFFFFFF))

        # Commit hanya melalui validasi resmi NodeV2.
        actual_fees = self.node.accept_block(
            block,
            max_timestamp=accepted_at,
        )

        if actual_fees != total_fees:
            raise RuntimeError("Fee hasil validasi berbeda dari simulasi miner")

        # Relay setelah blok berhasil masuk ke chain lokal.
        if self.server is not None:
            self.server.broadcast_block(block.hash_hex())

        return block
