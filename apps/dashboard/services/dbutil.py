"""Pembantu koneksi basis data untuk thread latar (pembaca stream, deteksi, perekam).

Thread-thread itu hidup berhari-hari dan tidak melewati siklus permintaan Django, jadi koneksi MySQL
bisa kedaluwarsa ("server has gone away"). Tiap operasi memeriksa koneksi dulu dan mengulang sekali bila putus.
"""
import functools


def db_op(func):
    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        from django.db import OperationalError, close_old_connections, connection

        close_old_connections()
        try:
            return func(*args, **kwargs)
        except OperationalError:
            connection.close()  # paksa sambung ulang
            return func(*args, **kwargs)

    return wrapper
