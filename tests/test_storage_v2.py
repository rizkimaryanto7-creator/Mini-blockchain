import json
import tempfile
import unittest
from pathlib import Path

from src.block_v2 import BlockV2
from src.chain_v2 import ChainV2, ZERO_HASH
from src.consensus_v2 import (
    BlockHeader,
    TEST_POW_LIMIT_BITS,
    merkle_root,
)
from src.storage_v2 import save_chain, load_chain
from src.transaction_v2 import TransactionV2, TxInput, TxOutput, OutPoint


def make_test_chain():
    chain = ChainV2()
    txids = ["12" * 32]

    header = BlockHeader(
        version=1,
        previous_hash=ZERO_HASH,
        merkle_root_hash=merkle_root(txids),
        timestamp=100,
        bits=TEST_POW_LIMIT_BITS,
        nonce=0,
    )

    if not header.mine(TEST_POW_LIMIT_BITS, max_nonce=1000):
        raise RuntimeError("Nonce valid tidak ditemukan")

    chain.add_block(
        BlockV2(height=0, header=header, txids=txids),
        max_timestamp=100,
    )
    return chain


class StorageV2Tests(unittest.TestCase):
    def test_round_trip(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "chain-v2.json"
            original = make_test_chain()

            save_chain(original, path)
            loaded = load_chain(path)

            self.assertEqual(len(loaded.blocks), 1)
            self.assertEqual(
                loaded.tip().hash_hex(),
                original.tip().hash_hex(),
            )
            self.assertEqual(loaded.chainwork(), original.chainwork())

    def test_save_uses_format_v3(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "chain-v2.json"
            save_chain(make_test_chain(), path)
            payload = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(payload["format_version"], 3)
            self.assertEqual(payload["initial_bits"], make_test_chain().initial_bits)
            self.assertIn("transactions", payload["blocks"][0])

    def test_round_trip_preserves_initial_bits(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "custom-difficulty.json"
            original = ChainV2(
                pow_limit_bits=TEST_POW_LIMIT_BITS,
                initial_bits=0x2070FFFF,
            )
            save_chain(original, path)
            loaded = load_chain(path)
            self.assertEqual(loaded.initial_bits, original.initial_bits)
            self.assertEqual(loaded.pow_limit_bits, original.pow_limit_bits)

    def test_loads_previous_format_v2(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "previous-v2.json"
            save_chain(make_test_chain(), path)
            payload = json.loads(path.read_text(encoding="utf-8"))
            payload["format_version"] = 2
            payload.pop("initial_bits")
            path.write_text(json.dumps(payload), encoding="utf-8")
            loaded = load_chain(path)
            self.assertEqual(len(loaded.blocks), 1)
            self.assertEqual(
                loaded.initial_bits, loaded.pow_limit_bits
            )

    def test_loads_legacy_format_v1(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "legacy.json"
            chain = make_test_chain()
            block = chain.blocks[0]

            payload = {
                "format_version": 1,
                "pow_limit_bits": chain.pow_limit_bits,
                "blocks": [{
                    "height": block.height,
                    "version": block.header.version,
                    "previous_hash": block.header.previous_hash,
                    "merkle_root_hash": block.header.merkle_root,
                    "timestamp": block.header.timestamp,
                    "bits": block.header.bits,
                    "nonce": block.header.nonce,
                    "txids": block.txids,
                }],
            }
            path.write_text(json.dumps(payload), encoding="utf-8")
            loaded = load_chain(path)

            self.assertEqual(len(loaded.blocks), 1)
            self.assertIsNone(loaded.blocks[0].transactions)

    def test_round_trip_preserves_full_transactions(self):
        tx = TransactionV2(
            inputs=[
                TxInput(
                    OutPoint("a" * 64, 0),
                    public_key_hex="aa",
                    signature_hex="bb",
                )
            ],
            outputs=[TxOutput(50, "recipient-address")],
        )
        txid = tx.txid()
        txids = [txid]

        header = BlockHeader(
            version=1,
            previous_hash=ZERO_HASH,
            merkle_root_hash=merkle_root(txids),
            timestamp=100,
            bits=TEST_POW_LIMIT_BITS,
            nonce=0,
        )
        self.assertTrue(
            header.mine(TEST_POW_LIMIT_BITS, max_nonce=1000)
        )

        chain = ChainV2()
        chain.add_block(
            BlockV2(
                height=0,
                header=header,
                txids=txids,
                transactions=(tx,),
            ),
            max_timestamp=100,
        )

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "chain-with-tx.json"
            save_chain(chain, path)
            loaded = load_chain(path)

        restored = loaded.blocks[0].transactions
        self.assertIsNotNone(restored)
        self.assertEqual(len(restored), 1)
        self.assertEqual(restored[0].txid(), txid)
        self.assertEqual(restored[0].to_dict(), tx.to_dict())

    def test_rejects_tampered_persisted_transaction(self):
        tx = TransactionV2(
            inputs=[
                TxInput(
                    OutPoint("a" * 64, 0),
                    public_key_hex="aa",
                    signature_hex="bb",
                )
            ],
            outputs=[TxOutput(50, "recipient-address")],
        )
        txids = [tx.txid()]

        header = BlockHeader(
            version=1,
            previous_hash=ZERO_HASH,
            merkle_root_hash=merkle_root(txids),
            timestamp=100,
            bits=TEST_POW_LIMIT_BITS,
            nonce=0,
        )
        self.assertTrue(
            header.mine(TEST_POW_LIMIT_BITS, max_nonce=1000)
        )

        chain = ChainV2()
        chain.add_block(
            BlockV2(
                height=0,
                header=header,
                txids=txids,
                transactions=(tx,),
            ),
            max_timestamp=100,
        )

        with tempfile.TemporaryDirectory() as directory:
            file_path = Path(directory) / "tampered-chain.json"
            save_chain(chain, file_path)

            data = json.loads(file_path.read_text(encoding="utf-8"))
            data["blocks"][0]["transactions"][0]["outputs"][0]["amount"] = 51
            file_path.write_text(
                json.dumps(data),
                encoding="utf-8",
            )

            with self.assertRaises(ValueError):
                load_chain(file_path)

    def test_rejects_malformed_persisted_transaction(self):
        tx = TransactionV2(
            inputs=[
                TxInput(
                    OutPoint("a" * 64, 0),
                    public_key_hex="aa",
                    signature_hex="bb",
                )
            ],
            outputs=[TxOutput(50, "recipient-address")],
        )
        txids = [tx.txid()]

        header = BlockHeader(
            version=1,
            previous_hash=ZERO_HASH,
            merkle_root_hash=merkle_root(txids),
            timestamp=100,
            bits=TEST_POW_LIMIT_BITS,
            nonce=0,
        )
        self.assertTrue(
            header.mine(TEST_POW_LIMIT_BITS, max_nonce=1000)
        )

        chain = ChainV2()
        chain.add_block(
            BlockV2(
                height=0,
                header=header,
                txids=txids,
                transactions=(tx,),
            ),
            max_timestamp=100,
        )

        with tempfile.TemporaryDirectory() as directory:
            file_path = Path(directory) / "malformed-chain.json"
            save_chain(chain, file_path)

            data = json.loads(file_path.read_text(encoding="utf-8"))
            del data["blocks"][0]["transactions"][0]["outputs"][0][
                "recipient_address"
            ]
            file_path.write_text(
                json.dumps(data),
                encoding="utf-8",
            )

            with self.assertRaises(ValueError):
                load_chain(file_path)

    def test_rejects_corrupted_json(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "broken.json"
            path.write_text("{broken", encoding="utf-8")

            with self.assertRaises(ValueError):
                load_chain(path)

    def test_rejects_unsupported_format(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "wrong-version.json"
            path.write_text(
                json.dumps({
                    "format_version": 999,
                    "pow_limit_bits": TEST_POW_LIMIT_BITS,
                    "blocks": [],
                }),
                encoding="utf-8",
            )

            with self.assertRaises(ValueError):
                load_chain(path)

    def test_rejects_tampered_block(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "tampered.json"
            save_chain(make_test_chain(), path)

            payload = json.loads(path.read_text(encoding="utf-8"))
            payload["blocks"][0]["height"] = 7
            path.write_text(json.dumps(payload), encoding="utf-8")

            with self.assertRaises(ValueError):
                load_chain(path)


    def test_rejects_invalid_pow_limit_on_empty_chain(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "invalid-chain.json"
            path.write_text(
                json.dumps({
                    "format_version": 1,
                    "pow_limit_bits": 0,
                    "blocks": [],
                }),
                encoding="utf-8",
            )

            with self.assertRaises(ValueError):
                load_chain(path)


if __name__ == "__main__":
    unittest.main()
