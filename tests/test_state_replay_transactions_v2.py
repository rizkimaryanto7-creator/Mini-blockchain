import unittest

from src.chain_v2 import ChainV2
from src.consensus_v2 import TEST_POW_LIMIT_BITS
from src.state_replay_v2 import rebuild_utxo
from src.transaction_v2 import OutPoint
from src.utxo_v2 import UTXOSet


NETWORK_ID = "kopi-mainnet-1"


class StateReplayTransactionTests(unittest.TestCase):
    def test_replay_preserves_genesis_output_when_chain_is_empty(self):
        chain = ChainV2(pow_limit_bits=TEST_POW_LIMIT_BITS)
        genesis_outpoint = OutPoint("ab" * 32, 0)

        rebuilt = rebuild_utxo(
            chain,
            [(genesis_outpoint, 500, "alice")],
            network_id=NETWORK_ID,
        )

        self.assertEqual(len(rebuilt), 1)
        entry = rebuilt.get(genesis_outpoint)
        self.assertIsNotNone(entry)
        self.assertEqual(entry.amount, 500)
        self.assertEqual(entry.recipient_address, "alice")

    def test_duplicate_genesis_outpoint_is_rejected(self):
        chain = ChainV2(pow_limit_bits=TEST_POW_LIMIT_BITS)
        outpoint = OutPoint("cd" * 32, 0)

        with self.assertRaises(ValueError):
            rebuild_utxo(
                chain,
                [
                    (outpoint, 100, "alice"),
                    (outpoint, 200, "bob"),
                ],
                network_id=NETWORK_ID,
            )

    def test_replay_does_not_mutate_genesis_input_list(self):
        chain = ChainV2(pow_limit_bits=TEST_POW_LIMIT_BITS)
        outpoint = OutPoint("ef" * 32, 1)
        genesis_outputs = [(outpoint, 250, "carol")]
        original = list(genesis_outputs)

        rebuild_utxo(
            chain,
            genesis_outputs,
            network_id=NETWORK_ID,
        )

        self.assertEqual(genesis_outputs, original)


if __name__ == "__main__":
    unittest.main()
