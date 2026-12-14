import socket
import threading
import time

import pytest

from src.peer_transport_v2 import PeerTransport


def test_receive_has_total_deadline_for_slow_frame():
    client, server = socket.socketpair()
    transport = PeerTransport(client, timeout=0.25)
    sender_done = threading.Event()

    def slow_sender():
        try:
            # Header menyatakan panjang pesan get_tip yang valid.
            # Kirim byte satu per satu dengan jeda yang masih
            # lebih pendek daripada timeout socket per operasi.
            payload = b'{"version":1,"type":"get_tip"}'
            frame = len(payload).to_bytes(4, "big") + payload
            for byte in frame:
                if sender_done.is_set():
                    break
                try:
                    server.sendall(bytes([byte]))
                except OSError:
                    break
                time.sleep(0.12)
        finally:
            sender_done.set()

    worker = threading.Thread(target=slow_sender, daemon=True)
    worker.start()

    started = time.monotonic()
    try:
        with pytest.raises(socket.timeout):
            transport.receive()

        elapsed = time.monotonic() - started

        # Beri toleransi untuk penjadwalan Android/Termux.
        assert elapsed < 0.8, (
            f"Deadline frame terlalu lama: {elapsed:.3f} detik"
        )
    finally:
        sender_done.set()
        transport.close()
        server.close()
        worker.join(timeout=1.0)
