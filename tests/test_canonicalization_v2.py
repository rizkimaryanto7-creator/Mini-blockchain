import unittest

from src.transaction_v2 import OutPoint, TxInput, TxOutput, TransactionV2
from src.peer_protocol_v2 import decode_message
from src.strict_json_v2 import strict_json_loads
from src.wire_format_v2 import transaction_from_wire, decode_block

TXID = "a" * 64


def sample_tx():
    return TransactionV2(
        inputs=[TxInput(OutPoint(TXID, 0))],
        outputs=[TxOutput(1000, "receiver")],
    )


class CanonicalHexTests(unittest.TestCase):
    def test_reject_uppercase_public_key_hex(self):
        tx = sample_tx()
        tx.inputs[0].public_key_hex = "AABB"
        with self.assertRaises(ValueError):
            tx.validate_structure()

    def test_reject_uppercase_signature_hex(self):
        tx = sample_tx()
        tx.inputs[0].signature_hex = "AABB"
        with self.assertRaises(ValueError):
            tx.validate_structure()

    def test_accept_lowercase_hex(self):
        tx = sample_tx()
        tx.inputs[0].public_key_hex = "aabb"
        tx.inputs[0].signature_hex = "ccdd"
        tx.validate_structure()

    def test_wire_parser_rejects_uppercase_signature(self):
        wire = sample_tx().to_dict(include_signatures=True)
        wire["inputs"][0]["signature_hex"] = "AABB"
        with self.assertRaises(ValueError):
            transaction_from_wire(wire)


class StrictJsonTests(unittest.TestCase):
    def test_reject_duplicate_json_keys(self):
        with self.assertRaises(ValueError):
            strict_json_loads('{"nonce":1,"nonce":2}')

    def test_reject_nan_and_infinity(self):
        for token in ("NaN", "Infinity", "-Infinity"):
            with self.subTest(token=token):
                with self.assertRaises(ValueError):
                    strict_json_loads('{"value":' + token + '}')

    def test_peer_decoder_rejects_duplicate_keys(self):
        raw = b'{"version":1,"type":"ping","nonce":1,"nonce":2}'
        with self.assertRaises(ValueError):
            decode_message(raw)

    def test_peer_decoder_rejects_nonstandard_constant(self):
        raw = b'{"version":1,"type":"ping","nonce":NaN}'
        with self.assertRaises(ValueError):
            decode_message(raw)

    def test_block_decoder_rejects_duplicate_json_keys(self):
        raw = b'{"height":0,"height":1,"header":{},"txids":[],"transactions":[]}'
        with self.assertRaises(ValueError):
            decode_block(raw)

    def test_block_decoder_rejects_nonstandard_constant(self):
        raw = b'{"height":NaN,"header":{},"txids":[],"transactions":[]}'
        with self.assertRaises(ValueError):
            decode_block(raw)


if __name__ == "__main__":
    unittest.main()
