"""Runner lokal awal Kopi Chain V2; belum membuka server P2P."""
import argparse
import time
from pathlib import Path

from src.block_v2 import BlockV2
from src.chain_v2 import ChainV2, ZERO_HASH
from src.consensus_v2 import (
    BlockHeader,
    TEST_POW_LIMIT_BITS,
    merkle_root,
)
from src.storage_v2 import load_chain, save_chain


def create_initial_block(chain: ChainV2, timestamp: int) -> BlockV2:
    """Buat blok struktural untuk pengujian penyimpanan lokal."""
    if chain.blocks:
        raise ValueError("Chain sudah memiliki blok")

    # Penanda TXID khusus runner lokal, bukan transaksi pembayaran.
    txids = ["00" * 32]
    header = BlockHeader(
        version=1,
        previous_hash=ZERO_HASH,
        merkle_root_hash=merkle_root(txids),
        timestamp=timestamp,
        bits=chain.initial_bits,
        nonce=0,
    )

    if not header.mine(chain.pow_limit_bits):
        raise RuntimeError("Mining blok awal gagal")

    block = BlockV2(height=0, header=header, txids=txids)
    chain.add_block(block, max_timestamp=timestamp)
    return block


def main():
    parser = argparse.ArgumentParser(
        description="Runner lokal awal Kopi Chain V2"
    )
    parser.add_argument(
        "--data-dir",
        default="data/kopi-testnet-v2",
        help="Direktori data node",
    )
    parser.add_argument(
        "--network",
        default="kopi-testnet-1",
        choices=("kopi-testnet-1",),
        help="Jaringan yang diizinkan untuk runner awal",
    )
    args = parser.parse_args()

    data_dir = Path(args.data_dir)
    data_dir.mkdir(parents=True, exist_ok=True)
    chain_path = data_dir / "chain-v2.json"

    if chain_path.exists():
        chain = load_chain(chain_path)
        print("Chain dimuat dari:", chain_path)
    else:
        chain = ChainV2(
            pow_limit_bits=TEST_POW_LIMIT_BITS,
            initial_bits=TEST_POW_LIMIT_BITS,
        )
        create_initial_block(chain, int(time.time()))
        save_chain(chain, chain_path)
        print("Chain lokal awal dibuat:", chain_path)

    # Uji penyimpanan dan pemuatan ulang tanpa mengubah chain aktif.
    reloaded = load_chain(chain_path)
    if not reloaded.blocks:
        raise RuntimeError("Chain hasil pemuatan kosong")
    if reloaded.tip().hash_hex() != chain.tip().hash_hex():
        raise RuntimeError("Hash tip berubah setelah pemuatan ulang")

    print("Network:", args.network)
    print("Height:", reloaded.height())
    print("Tip hash:", reloaded.tip().hash_hex())
    print("Chainwork:", reloaded.chainwork())
    print("Restart check: PASS")
    print("Catatan: ini belum node P2P dan belum genesis UTXO resmi.")


if __name__ == "__main__":
    main()
