import json
import tempfile
import unittest
from pathlib import Path

from src.chain_v2 import ChainV2, ZERO_HASH
from src.consensus_v2 import BlockHeader, TEST_POW_LIMIT_BITS, merkle_root
from src.block_v2 import BlockV2
from src.storage_v2 import load_chain, save_chain


def make_block(height, previous_hash, timestamp):
    txids = ["12" * 32]
    header = BlockHeader(
        version=1,
        previous_hash=previous_hash,
        merkle_root_hash=merkle_root(txids),
        timestamp=timestamp,
        bits=TEST_POW_LIMIT_BITS,
        nonce=0,
    )
    if not header.mine(TEST_POW_LIMIT_BITS, max_nonce=100):
        raise RuntimeError("Nonce valid tidak ditemukan dalam tes")
    return BlockV2(height=height, header=header, txids=txids)


def make_chain():
    chain = ChainV2()
    for height in range(12):
        previous = chain.tip()
        previous_hash = ZERO_HASH if previous is None else previous.hash_hex()
        block = make_block(height, previous_hash, 100 + height)
        chain.add_block(block, max_timestamp=1000)
    return chain


class StorageTimestampRecoveryTests(unittest.TestCase):
    def test_recovery_rejects_last_block_at_median_time_past(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "chain.json"
            save_chain(make_chain(), path)

            payload = json.loads(path.read_text(encoding="utf-8"))
            previous_records = payload["blocks"][:-1]
            last_record = payload["blocks"][-1]

            # MTP untuk 11 blok sebelumnya: timestamp 100 sampai 110,
            # sehingga mediannya 105.
            median = sorted(
                record["timestamp"] for record in previous_records[-11:]
            )[len(previous_records[-11:]) // 2]

            # Ubah timestamp blok terakhir menjadi median, lalu tambang
            # ulang supaya tes benar-benar menguji MTP, bukan PoW rusak.
            last_record["timestamp"] = median
            header = BlockHeader(
                version=last_record["version"],
                previous_hash=last_record["previous_hash"],
                merkle_root_hash=last_record["merkle_root_hash"],
                timestamp=median,
                bits=last_record["bits"],
                nonce=0,
            )
            if not header.mine(TEST_POW_LIMIT_BITS, max_nonce=100):
                self.fail("Nonce valid tidak ditemukan untuk blok uji")
            last_record["nonce"] = header.nonce

            path.write_text(
                json.dumps(payload),
                encoding="utf-8",
            )

            with self.assertRaisesRegex(ValueError, "Ditemukan blok yang tidak valid"):
                load_chain(path)


if __name__ == "__main__":
    unittest.main()
