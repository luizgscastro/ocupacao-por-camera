"""O criterio tem de conseguir REPROVAR — e nao pode aprovar por media."""
import resumir_ocupacao as r
import treinar_atividade as t

LIM = {"trabalhando": 0.80, "parado": 0.70}
CLS = ["trabalhando", "parado"]


def f(t1, n1, p1, n2):
    return {"trabalhando": {"f1": t1, "n": n1}, "parado": {"f1": p1, "n": n2}}


def test_aprova_quando_todas_as_classes_passam_e_supera_o_baseline():
    v, _ = t.veredito_camera(f(0.9, 60, 0.8, 60), 85, 60, CLS, LIM, 50, 10, True)
    assert v == "APROVADA"


def test_uma_classe_abaixo_do_limiar_reprova_mesmo_com_media_alta():
    v, mot = t.veredito_camera(f(0.99, 60, 0.6, 60), 80, 50, CLS, LIM, 50, 10, True)
    assert v == "REPROVADA" and "parado" in mot[0]


def test_nao_superar_o_so_camera_reprova():
    v, _ = t.veredito_camera(f(0.9, 60, 0.8, 60), 65, 60, CLS, LIM, 50, 10, True)
    assert v == "REPROVADA"


def test_pouco_exemplo_no_holdout_e_invalido_nao_aprovado():
    v, _ = t.veredito_camera(f(0.95, 20, 0.95, 60), 95, 40, CLS, LIM, 50, 10, True)
    assert v == "INVALIDO"


def test_resumo_marca_sem_dado_em_vez_de_zero():
    linhas = [{"camera": "cam01", "area": "A", "ts": f"2026-01-10T08:{m:02d}:00",
               "n_posto": "2", "n_manchas_janela": "1"} for m in range(0, 60, 2)]
    linhas += [{"camera": "cam01", "area": "A", "ts": "2026-01-10T09:10:00",
                "n_posto": "0", "n_manchas_janela": "0"}]
    res = {x["hora"]: x for x in r.resumir(linhas, 120, 0.6)}
    assert res["08:00"]["situacao"] == "ok" and res["08:00"]["media_em_posto"] == 2.0
    assert res["09:00"]["situacao"] == "SEM DADO" and res["09:00"]["media_em_posto"] == ""
