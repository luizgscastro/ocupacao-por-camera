"""Hash errado = modelo diferente = numero diferente sem aviso."""
import hashlib
from pathlib import Path

import baixar_modelos as b


def test_sha256_de(tmp_path: Path):
    p = tmp_path / "x.bin"
    p.write_bytes(b"abc" * 1000)
    assert b.sha256_de(p) == hashlib.sha256(b"abc" * 1000).hexdigest()


def test_estado_ausente_ok_e_hash_errado(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(b, "DESTINO", tmp_path)
    assert b.estado("m.weights", "00") == "ausente"
    (tmp_path / "m.weights").write_bytes(b"abc")
    assert b.estado("m.weights", hashlib.sha256(b"abc").hexdigest()) == "ok"
    assert b.estado("m.weights", "00") == "hash-errado"


def test_tabela_de_modelos_tem_hash_completo():
    for nome, url, sha, _ in b.MODELOS:
        assert url.startswith("https://")
        assert len(sha) == 64 and int(sha, 16) >= 0, nome
