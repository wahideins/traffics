"""Tes pembaca .env (murni Python)."""
import tempfile
import unittest
from pathlib import Path

from config.env import env_bool, env_int, env_list, load_env, parse_env


class ParseTests(unittest.TestCase):
    def test_format_dasar(self):
        text = '# komentar\n\nA=1\nexport B = dua\nC="ada spasi # bukan komentar"\nD=\'x\'\nE=nilai # komentar akhir\nF=a=b=c\nrusak tanpa sama\n'
        self.assertEqual(parse_env(text), {"A": "1", "B": "dua", "C": "ada spasi # bukan komentar", "D": "x", "E": "nilai", "F": "a=b=c"})

    def test_sandi_dengan_karakter_khusus_dalam_kutip(self):
        self.assertEqual(parse_env('P="p@ss#w0rd$!"')["P"], "p@ss#w0rd$!")

    def test_bom_dan_baris_windows(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / ".env"
            p.write_bytes("\ufeffA=1\r\nB=2\r\n".encode("utf-8"))
            env = {}
            load_env(p, env)
            self.assertEqual(env, {"A": "1", "B": "2"})


class LoadTests(unittest.TestCase):
    def test_tidak_menimpa_lingkungan_sistem(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / ".env"
            p.write_text("A=dari-berkas\nB=baru\n")
            env = {"A": "dari-sistem"}
            self.assertEqual(load_env(p, env), {"B": "baru"})
            self.assertEqual(env, {"A": "dari-sistem", "B": "baru"})

    def test_berkas_tidak_ada(self):
        self.assertEqual(load_env("/tidak/ada/.env", {}), {})


class HelperTests(unittest.TestCase):
    def test_tipe(self):
        env = {"T": "1", "F": "off", "N": "7", "X": "abc", "L": "a, b,,c"}
        self.assertTrue(env_bool("T", environ=env))
        self.assertFalse(env_bool("F", True, environ=env))
        self.assertTrue(env_bool("TIDAK_ADA", True, environ=env))
        self.assertEqual(env_int("N", 1, environ=env), 7)
        self.assertEqual(env_int("X", 5, environ=env), 5)
        self.assertEqual(env_list("L", environ=env), ["a", "b", "c"])


if __name__ == "__main__":
    unittest.main()
