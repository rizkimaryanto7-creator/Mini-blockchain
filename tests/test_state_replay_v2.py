import unittest

from src.chain_v2 import ChainV2
from src.consensus_v2 import TEST_POW_LIMIT_BITS
from src.state_replay_v2 import rebuild_utxo
from src.transaction_v2 import OutPoint
from src.utxo_v2 import UTXOSet


NETWORK_ID = "kopi-mainnet-1"


class StateReplayV2Tests(unittest.TestCase):
    def test_empty_chain_rebuilds_empty_utxo(self):
        chain = ChainV2(pow_limit_bits=TEST_POW_LIMIT_BITS)
        rebuilt = rebuild_utxo(
            chain,
            [],
            network_id=NETWORK_ID,
        )
        self.assertIsInstance(rebuilt, UTXOSet)
        self.assertEqual(len(rebuilt), 0)

    def test_invalid_genesis_does_not_change_existing_utxo(self):
        original = UTXOSet(max_money=1000)
        source = OutPoint("a" * 64, 0)
        original.add_genesis_output(source, 100, "owner")

        chain = ChainV2(pow_limit_bits=TEST_POW_LIMIT_BITS)

        with self.assertRaises(ValueError):
            rebuild_utxo(
                chain,
                [(source, 0, "owner")],
                network_id=NETWORK_ID,
            )

        self.assertEqual(len(original), 1)
        self.assertEqual(original.get(source).amount, 100)

    def test_rejects_invalid_chain_type(self):
        with self.assertRaises(ValueError):
            rebuild_utxo(
                object(),
                [],
                network_id=NETWORK_ID,
            )

    def test_rejects_empty_network_id(self):
        chain = ChainV2(pow_limit_bits=TEST_POW_LIMIT_BITS)

        with self.assertRaises(ValueError):
            rebuild_utxo(chain, [], network_id="")


if __name__ == "__main__":
    unittest.main()
