"""Kompatibilitas untuk pemanggil replay UTXO versi baru.

Implementasi utama dan validasi dipusatkan di state_replay_v2.
"""
from src.state_replay_v2 import rebuild_utxo

__all__ = ["rebuild_utxo"]
