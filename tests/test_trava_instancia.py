"""A trava de instancia unica e o que impede duas coletas no mesmo CSV (ciclo
medido cai pela metade, todo minuto do relatorio sai errado)."""

from __future__ import annotations

import os
from pathlib import Path

import trava_instancia as t


def test_tomar_e_soltar(tmp_path: Path):
    ok, motivo = t.tomar("teste", tmp_path)
    assert ok and motivo == ""
    assert (tmp_path / ".teste.lock").read_text().strip() == str(os.getpid())
    t.soltar("teste", tmp_path)
    assert not (tmp_path / ".teste.lock").exists()


def test_processo_vivo_e_recusado(tmp_path: Path):
    t.tomar("teste", tmp_path)
    ok, motivo = t.tomar("teste", tmp_path)
    assert not ok and str(os.getpid()) in motivo
    t.soltar("teste", tmp_path)


def test_restolho_de_processo_morto_e_assumido(tmp_path: Path):
    """Trava deixada por travamento nao pode bloquear o dia inteiro."""
    (tmp_path / ".teste.lock").write_text("999999999\n", encoding="utf-8")
    ok, motivo = t.tomar("teste", tmp_path)
    assert ok and "restolho" in motivo
    t.soltar("teste", tmp_path)


def test_trava_corrompida_e_assumida(tmp_path: Path):
    (tmp_path / ".teste.lock").write_text("lixo", encoding="utf-8")
    ok, _ = t.tomar("teste", tmp_path)
    assert ok
    t.soltar("teste", tmp_path)


def test_soltar_nao_apaga_trava_alheia(tmp_path: Path):
    (tmp_path / ".teste.lock").write_text("424242\n", encoding="utf-8")
    t.soltar("teste", tmp_path)
    assert (tmp_path / ".teste.lock").exists()
