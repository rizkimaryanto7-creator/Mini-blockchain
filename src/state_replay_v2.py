"""Rekonstruksi state UTXO dari chain V2 yang tervalidasi."""

from src.chain_v2 import ChainV2
from src.transaction_v2 import OutPoint
from src.utxo_v2 import UTXOSet
from src.genesis_config_v2 import GenesisConfig


def rebuild_utxo(
    chain: ChainV2,
    genesis_outputs,
    *,
    network_id: str,
    signature_verifier=None,
    address_from_public_key=None,
    max_money: int = 21_000_000 * 100_000_000,
    genesis_config: GenesisConfig | None = None,
    founder_address=None,
    founder_activation_height: int = 1,
):
    """Bangun ulang UTXO dari genesis outputs dan seluruh transaksi chain.

    genesis_outputs berisi iterable tuple:
        (OutPoint, amount, recipient_address)

    Tidak membuat reward atau supply secara otomatis.
    Mengembalikan UTXOSet baru; chain dan state pemanggil tidak diubah.
    """
    if not isinstance(chain, ChainV2):
        raise ValueError("chain harus berupa ChainV2")

    if not isinstance(network_id, str) or not network_id:
        raise ValueError("network_id wajib diisi")

    if signature_verifier is None:
        from src.crypto_v2 import NETWORK_IDS

        if network_id not in NETWORK_IDS:
            raise ValueError("Network ID tidak didukung crypto_v2")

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

    if type(max_money) is not int or max_money <= 0:
        raise ValueError("max_money harus berupa integer positif")

    # Validasi identitas genesis jika konfigurasi eksplisit diberikan.
    if genesis_config is not None:
        if not isinstance(genesis_config, GenesisConfig):
            raise ValueError("genesis_config harus berupa GenesisConfig")

        genesis_config.validate()

        if network_id != genesis_config.network_id:
            raise ValueError("Network ID tidak cocok dengan konfigurasi genesis")

        if chain.pow_limit_bits != genesis_config.pow_limit_bits:
            raise ValueError("pow_limit_bits tidak cocok dengan konfigurasi genesis")

        if chain.initial_bits != genesis_config.initial_bits:
            raise ValueError("initial_bits tidak cocok dengan konfigurasi genesis")

        if max_money != genesis_config.max_money:
            raise ValueError("max_money tidak cocok dengan konfigurasi genesis")

        if not chain.blocks:
            raise ValueError("Chain kosong tidak dapat diverifikasi terhadap genesis")

        genesis_block = chain.blocks[0]
        if (
            genesis_block.height != 0
            or genesis_block.header.timestamp != genesis_config.timestamp
            or genesis_block.header.bits != genesis_config.initial_bits
        ):
            raise ValueError("Header blok genesis tidak cocok dengan konfigurasi")

        if genesis_block.txids != [genesis_config.genesis_txid()]:
            raise ValueError("TXID blok genesis tidak cocok dengan konfigurasi")

        if genesis_block.transactions is not None:
            raise ValueError("Blok genesis konfigurasi tidak boleh berisi transaksi biasa")

        try:
            supplied_outputs = tuple(genesis_outputs)
        except TypeError as exc:
            raise ValueError("Genesis outputs harus berupa iterable") from exc

        if supplied_outputs != genesis_config.to_genesis_outputs():
            raise ValueError("Genesis outputs tidak cocok dengan konfigurasi")

        genesis_outputs = supplied_outputs

    # Validasi ulang struktur chain dan aturan konsensus.
    checked_chain = ChainV2(
        pow_limit_bits=chain.pow_limit_bits,
        initial_bits=chain.initial_bits,
    )

    for block in chain.blocks:
        checked_chain.add_block(
            block,
            max_timestamp=block.header.timestamp,
        )

    # Bangun state baru. Kegagalan tidak menyentuh state node aktif.
    utxos = UTXOSet(max_money=max_money)

    try:
        for item in genesis_outputs:
            if not isinstance(item, (tuple, list)) or len(item) != 3:
                raise ValueError(
                    "Genesis output harus berisi (OutPoint, amount, address)"
                )

            outpoint, amount, address = item

            if not isinstance(outpoint, OutPoint):
                raise ValueError("Genesis OutPoint tidak valid")

            utxos.add_genesis_output(
                outpoint,
                amount,
                address,
            )
    except (TypeError, ValueError) as exc:
        raise ValueError("Konfigurasi genesis UTXO tidak valid") from exc

    for block in checked_chain.blocks:
        # Output genesis sudah dimasukkan dari konfigurasi di atas.
        # Genesis adalah komitmen protokol, bukan transaksi biasa.
        if genesis_config is not None and block.height == 0:
            continue

        if block.transactions is None:
            raise ValueError(
                f"Transaksi blok height {block.height} tidak lengkap; "
                "rekonstruksi UTXO tidak dapat dilanjutkan"
            )

        if block.height == 0:
            # Kompatibilitas untuk replay lama tanpa genesis_config.
            utxos.apply_transactions_atomically(
                block.transactions,
                signature_verifier=signature_verifier,
                address_from_public_key=address_from_public_key,
                network_id=(
                    network_id if signature_verifier is None else None
                ),
            )
        else:
            if not block.transactions:
                raise ValueError(
                    "Blok non-genesis wajib memiliki Coinbase"
                )

            utxos.apply_block_atomically(
                coinbase=block.transactions[0],
                transactions=block.transactions[1:],
                block_height=block.height,
                expected_network_id=network_id,
                signature_verifier=signature_verifier,
                address_from_public_key=address_from_public_key,
                network_id=(
                    network_id if signature_verifier is None else None
                ),
                founder_address=founder_address,
                founder_activation_height=founder_activation_height,
            )

    return utxos
