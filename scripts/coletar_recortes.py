"""coletar_recortes.py — junta recortes de pessoa, com procedência, para rotular.

Não rotula, não treina, não decide. Só junta material para o estágio 2
(classificador de atividade). Cada rodada, por câmera, grava:

* o **quadro inteiro** com as pessoas numeradas — o contexto que permite julgar.
  Pessoa parada ao lado de uma peça pode estar medindo ou esperando; a cena diz;
* um **recorte por pessoa**, com margem — o que o classificador vai consumir;
* uma linha de CSV com **procedência completa** (câmera, data, hora, turno,
  caixa, confiança). Sem procedência não se separa treino e teste por câmera e
  por dia, e o modelo decora em vez de aprender (docs/METODO.md).

Recorte de pessoa é dado pessoal: fica em dados/dataset/ (fora do git) e não
vai para nuvem nem serviço de anotação.

Uso:
    python scripts/coletar_recortes.py --fim 17:00 --intervalo 10
    python scripts/coletar_recortes.py --inicio 07:00 --fim 16:00 --cameras cam01,cam02
"""

from __future__ import annotations

import argparse
import csv
import signal
import sys
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import comum as c  # noqa: E402
import trava_instancia  # noqa: E402

MARGEM = 0.18      # margem ao redor da caixa, para dar contexto
MIN_LARG = 34      # px — menor que isto não dá para julgar a olho
MIN_ALT = 70


def main() -> int:
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    ap = argparse.ArgumentParser(description="Coleta recortes de pessoa para rotulagem.")
    ap.add_argument("--inicio", default="", help="HH:MM — vazio começa já")
    ap.add_argument("--fim", required=True, help="HH:MM")
    ap.add_argument("--cameras", default="", help="ids do cadastro separados por vírgula")
    ap.add_argument("--intervalo", type=int, default=10, help="minutos entre rodadas")
    ap.add_argument("--recorte-cada", type=int, default=1, dest="recorte_cada",
                    help="salva IMAGEM a cada N rodadas; a posição de cada pessoa vai ao CSV em toda rodada. "
                         "Imagem custa julgamento humano, não disco.")
    args = ap.parse_args()

    ok, motivo = trava_instancia.tomar("recortes", c.LOGS)
    if not ok:
        c.log(f"RECUSADO: {motivo}")
        return 1

    cams = c.carregar_cameras()
    if args.cameras:
        quer = {x.strip() for x in args.cameras.split(",")}
        cams = [k for k in cams if k["id"] in quer]
    if not cams:
        sys.exit("ERRO: nenhuma câmera selecionada")

    inicio_dt, fim_dt, atraso = c.calcular_janela(datetime.now(), args.inicio, args.fim)
    if atraso:
        c.log(f"ATENÇÃO: começando {atraso:.0f} min atrasado")
    liberar = c.manter_acordado()
    while datetime.now() < inicio_dt:
        time.sleep(min(60, max(1, (inicio_dt - datetime.now()).total_seconds())))

    c.preparar_ffmpeg()
    import cv2
    import numpy as np

    env = c.ler_env()
    urls = {k["id"]: c.url_rtsp(k, env) for k in cams}
    modelo = c.carregar_detector(cv2)

    dia = f"{inicio_dt:%Y-%m-%d}"
    base = c.RAIZ / "dados" / "dataset"
    d_cena, d_rec = base / "bruto" / dia, base / "recortes" / dia
    d_cena.mkdir(parents=True, exist_ok=True)
    d_rec.mkdir(parents=True, exist_ok=True)
    csv_path = base / "recortes" / f"procedencia-{dia}.csv"
    novo = not csv_path.exists()
    f = csv_path.open("a", newline="", encoding="utf-8", buffering=1)
    w = csv.DictWriter(f, fieldnames=[
        "id", "ts", "turno", "camera", "area", "pessoa_n", "conf", "x", "y", "larg", "alt",
        "n_pessoas_cena", "manchas_janela", "arquivo_recorte", "arquivo_cena", "rotulo"])
    if novo:
        w.writeheader()

    rodada = total = 0
    while datetime.now() < fim_dt:
        rodada += 1
        t0 = time.perf_counter()
        grava_img = (rodada - 1) % max(1, args.recorte_cada) == 0
        for cam in cams:
            if datetime.now() >= fim_dt:
                break
            cid, area = cam["id"], cam.get("area", cam["id"])
            (frames, espacados), motivo = c.capturar_com_prazo(cv2, urls[cid])
            if motivo or len(frames) < 4:
                c.log(f"{cid}: sem quadro útil ({motivo or len(frames)})")
                continue
            j = c.movimento_detalhado(cv2, np, espacados) if len(espacados) >= 4 else None
            cena = frames[-1]
            pessoas = c.detectar_pessoas(modelo, cena)
            agora = datetime.now()
            marca = f"{agora:%H%M%S}"
            nome_cena = f"{cid}_{marca}_cena.jpg" if grava_img else ""
            anot = cena.copy()
            alt_c, larg_c = cena.shape[:2]
            salvos = 0
            for idx, ((x, y, wd, ht), conf) in enumerate(pessoas, start=1):
                dx, dy = int(wd * MARGEM), int(ht * MARGEM)
                x0, y0 = max(0, x - dx), max(0, y - dy)
                x1, y1 = min(larg_c, x + wd + dx), min(alt_c, y + ht + dy)
                # numera na cena mesmo se o recorte for pequeno: quem rotula precisa
                # ver que havia alguém ali, ainda que não dê para julgar
                cv2.rectangle(anot, (x, y), (x + wd, y + ht), (0, 0, 255), 2)
                cv2.putText(anot, str(idx), (x, max(14, y - 6)), cv2.FONT_HERSHEY_SIMPLEX,
                            0.7, (0, 0, 255), 2, cv2.LINE_AA)
                nome_rec = ""
                if grava_img and (x1 - x0) >= MIN_LARG and (y1 - y0) >= MIN_ALT:
                    nome_rec = f"{cid}_{marca}_p{idx:02d}.jpg"
                    cv2.imwrite(str(d_rec / nome_rec), cena[y0:y1, x0:x1], [cv2.IMWRITE_JPEG_QUALITY, 92])
                    salvos += 1
                    total += 1
                w.writerow({
                    "id": f"{dia}_{cid}_{marca}_p{idx:02d}", "ts": agora.isoformat(timespec="seconds"),
                    "turno": c.turno(agora.time()), "camera": cid, "area": area, "pessoa_n": idx,
                    "conf": round(conf, 3), "x": x, "y": y, "larg": wd, "alt": ht,
                    "n_pessoas_cena": len(pessoas), "manchas_janela": j["n_manchas"] if j else "",
                    "arquivo_recorte": nome_rec, "arquivo_cena": nome_cena, "rotulo": ""})
            if grava_img:
                cv2.imwrite(str(d_cena / nome_cena), anot, [cv2.IMWRITE_JPEG_QUALITY, 88])
            c.log(f"{cid}: {len(pessoas)}p, {salvos} recortes")
        espera = args.intervalo * 60 - (time.perf_counter() - t0)
        if espera > 0 and datetime.now() < fim_dt:
            time.sleep(espera)

    f.close()
    trava_instancia.soltar("recortes", c.LOGS)
    liberar()
    c.log(f"encerrado — {rodada} rodadas, {total} recortes · CSV {csv_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
