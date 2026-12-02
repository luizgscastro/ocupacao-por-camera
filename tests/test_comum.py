"""Zonas, credencial e janela de coleta — sem camera, sem imagem de pessoa."""
from datetime import datetime

import numpy as np
import cv2

import comum as c

QUADRADO = [[0.1, 0.1], [0.5, 0.1], [0.5, 0.5], [0.1, 0.5]]


def test_dentro_e_fora():
    assert c.dentro(QUADRADO, 0.3, 0.3)
    assert not c.dentro(QUADRADO, 0.7, 0.3)
    assert not c.dentro(QUADRADO, 0.3, 0.9)


def test_prioridade_independe_da_ordem_do_desenho():
    """Zonas sobrepostas: vence a mais especifica, nao a primeira desenhada."""
    a = [{"tipo": "zona_morta", "pontos": QUADRADO}, {"tipo": "posto", "pontos": QUADRADO}]
    b = list(reversed(a))
    assert c.zona_de(a, 0.3, 0.3) == c.zona_de(b, 0.3, 0.3) == "posto"
    iso = a + [{"tipo": "isolamento", "pontos": QUADRADO}]
    assert c.zona_de(iso, 0.3, 0.3) == "isolamento"
    assert c.zona_de(a, 0.9, 0.9) == ""


def test_pe_e_o_centro_da_base():
    assert c.pe((100, 200, 50, 100), (1000, 1000)) == (0.125, 0.3)


def test_mascara_zera_so_a_zona_morta():
    m = c.mascara_zona(cv2, np, (100, 100, 3), [{"tipo": "zona_morta", "pontos": QUADRADO},
                                                 {"tipo": "posto", "pontos": [[0.6, 0.6], [0.9, 0.6], [0.9, 0.9]]}])
    assert m[30, 30] == 0 and m[80, 80] == 1
    assert c.mascara_zona(cv2, np, (100, 100, 3), [{"tipo": "posto", "pontos": QUADRADO}]) is None


def test_url_escapa_senha_com_arroba():
    cam = {"id": "x", "credencial": "CAM", "url": "rtsp://{login}:{senha}@192.0.2.1:554/s"}
    url = c.url_rtsp(cam, {"CAM_LOGIN": "op", "CAM_SENHA": "p@ss:w/d"})
    assert url == "rtsp://op:p%40ss%3Aw%2Fd@192.0.2.1:554/s"
    assert url.count("@") == 1


def test_iou():
    assert c.iou((0, 0, 10, 10), (0, 0, 10, 10)) == 1.0
    assert c.iou((0, 0, 10, 10), (20, 20, 5, 5)) == 0.0


def test_janela_armada_na_vespera_espera_o_dia_seguinte():
    ini, fim, atraso = c.calcular_janela(datetime(2026, 1, 10, 17, 0), "06:30", "13:00")
    assert ini == datetime(2026, 1, 11, 6, 30) and fim == datetime(2026, 1, 11, 13, 0) and atraso == 0


def test_janela_atrasada_comeca_hoje_e_mede_o_atraso():
    ini, fim, atraso = c.calcular_janela(datetime(2026, 1, 10, 7, 25), "06:30", "13:00")
    assert ini == datetime(2026, 1, 10, 7, 25) and fim == datetime(2026, 1, 10, 13, 0)
    assert round(atraso) == 55


def test_janela_que_cruza_meia_noite():
    ini, fim, _ = c.calcular_janela(datetime(2026, 1, 10, 21, 0), "22:00", "06:00")
    assert ini == datetime(2026, 1, 10, 22, 0) and fim == datetime(2026, 1, 11, 6, 0)


def test_movimento_separa_parado_congelado_e_mancha():
    base = np.random.default_rng(0).integers(90, 110, (120, 160, 3), dtype=np.uint8)
    ruido = [np.clip(base.astype(int) + np.random.default_rng(i).integers(-2, 3, base.shape), 0, 255)
             .astype(np.uint8) for i in range(6)]
    parado = c.movimento_detalhado(cv2, np, ruido)
    assert parado["n_manchas"] == 0 and parado["pares_identicos"] == 0
    congelado = c.movimento_detalhado(cv2, np, [base] * 6)
    assert congelado["pares_identicos"] == 5
    andando = []
    for i, f in enumerate(ruido):
        g = f.copy()
        # movimento continuo no mesmo lugar (quem trabalha na bancada): a mediana
        # dos pares so acusa o que muda na MAIORIA dos pares — por desenho
        g[40:90, 60:85] = 250 if i % 2 else 30
        andando.append(g)
    assert c.movimento_detalhado(cv2, np, andando)["n_manchas"] >= 1
