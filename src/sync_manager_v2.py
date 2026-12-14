"""Orkestrasi sinkronisasi header dan blok P2P V2."""

from src.peer_protocol_v2 import MAX_HEIGHT, validate_chainwork


class SyncError(Exception):
    """Kesalahan sinkronisasi peer."""


class SyncManagerV2:
    def __init__(
        self,
        transport,
        *,
        network_id,
        peer_id,
        get_local_tip,
        get_header_at,
        accept_header,
        accept_block,
    ):
        if not isinstance(network_id, str) or not network_id:
            raise ValueError("network_id wajib diisi")
        if not isinstance(peer_id, str) or not peer_id:
            raise ValueError("peer_id wajib diisi")

        callbacks = (
            get_local_tip,
            get_header_at,
            accept_header,
            accept_block,
        )
        if not all(callable(callback) for callback in callbacks):
            raise TypeError("Semua callback wajib callable")

        self.transport = transport
        self.network_id = network_id
        self.peer_id = peer_id
        self.get_local_tip = get_local_tip
        self.get_header_at = get_header_at
        self.accept_header = accept_header
        self.accept_block = accept_block
        self._handshaken = False

    def _send(self, message):
        self.transport.send(message)

    def _receive(self, expected_type):
        message = self.transport.receive()
        if message.get("type") == "reject":
            raise SyncError(
                f"Peer menolak permintaan: {message['code']}"
            )
        if message.get("type") != expected_type:
            raise SyncError(
                f"Respons tidak sesuai: mengharapkan {expected_type}"
            )
        return message

    @staticmethod
    def _check_height(value):
        if type(value) is not int or not 0 <= value <= MAX_HEIGHT:
            raise SyncError("Height tidak valid")

    @staticmethod
    def _check_tip(tip):
        if not isinstance(tip, dict):
            raise SyncError("Tip lokal tidak valid")

        height = tip.get("height")
        block_hash = tip.get("block_hash")
        chainwork = tip.get("chainwork")

        SyncManagerV2._check_height(height)

        if (
            not isinstance(block_hash, str)
            or len(block_hash) != 64
            or any(c not in "0123456789abcdef" for c in block_hash)
        ):
            raise SyncError("Hash tip lokal tidak valid")

        try:
            work_value = validate_chainwork(chainwork)
        except ValueError as exc:
            raise SyncError("Chainwork lokal tidak valid") from exc

        return height, block_hash, work_value

    def handshake(self):
        """Tukar identitas jaringan sebelum sinkronisasi."""
        local_height, _, _ = self._check_tip(self.get_local_tip())

        self._send({
            "version": 1,
            "type": "hello",
            "peer_id": self.peer_id,
            "network_id": self.network_id,
            "height": local_height,
        })

        remote = self._receive("hello")

        if remote["network_id"] != self.network_id:
            raise SyncError("Network ID peer berbeda")
        if remote["peer_id"] == self.peer_id:
            raise SyncError("Peer ID tidak boleh sama")

        self._handshaken = True
        return remote

    def fetch_tip(self):
        if not self._handshaken:
            raise SyncError("Handshake harus dilakukan terlebih dahulu")

        self._send({"version": 1, "type": "get_tip"})
        tip = self._receive("tip")

        return {
            "height": tip["height"],
            "block_hash": tip["block_hash"],
            "chainwork": tip["chainwork"],
        }

    def sync_headers(self, *, count=200):
        """Ambil batch header dan periksa kesinambungan dasarnya."""
        if not self._handshaken:
            raise SyncError("Handshake harus dilakukan terlebih dahulu")
        if type(count) is not int or not 1 <= count <= 200:
            raise ValueError("count harus antara 1 dan 200")

        local_height, local_hash, _ = self._check_tip(
            self.get_local_tip()
        )
        if local_height == MAX_HEIGHT:
            return []

        start_height = local_height + 1
        self._send({
            "version": 1,
            "type": "get_headers",
            "start_height": start_height,
            "count": count,
        })

        response = self._receive("headers")
        items = response["items"]

        if len(items) > count:
            raise SyncError("Peer mengirim terlalu banyak header")

        expected_height = start_height
        expected_previous = local_hash

        for header in items:
            if header["height"] != expected_height:
                raise SyncError("Urutan height header tidak berurutan")
            if header["previous_hash"] != expected_previous:
                raise SyncError("Rantai header tidak tersambung")

            # Callback harus memverifikasi aturan header/konsensus
            # dan menyimpan header secara aman atau menolak header.
            self.accept_header(header)

            expected_height += 1
            expected_previous = header["block_hash"]

        return items

    def sync_blocks(self, headers):
        """Unduh blok sesuai header; callback wajib memvalidasi blok."""
        if not self._handshaken:
            raise SyncError("Handshake harus dilakukan terlebih dahulu")
        if not isinstance(headers, list):
            raise TypeError("headers harus berupa list")

        accepted = 0

        for header in headers:
            if not isinstance(header, dict):
                raise SyncError("Header tidak valid")

            block_hash = header.get("block_hash")
            if (
                not isinstance(block_hash, str)
                or len(block_hash) != 64
                or any(c not in "0123456789abcdef" for c in block_hash)
            ):
                raise SyncError("Hash blok tidak valid")

            self._send({
                "version": 1,
                "type": "get_block",
                "block_hash": block_hash,
            })

            response = self._receive("block")

            if response["block_hash"] != block_hash:
                raise SyncError("Hash blok respons tidak cocok")

            # Jangan percaya payload peer. Callback harus memeriksa
            # hash, PoW, transaksi, UTXO, dan aturan konsensus.
            self.accept_block(block_hash, response["payload"])
            accepted += 1

        return accepted
