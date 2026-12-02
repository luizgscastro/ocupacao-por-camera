"""observar.py — coletor de ocupação e movimento por área (estágio que FUNCIONOU).

A cada ciclo, para cada câmera ativa do cadastro: lê um burst de quadros, mede
movimento robusto, conta pessoas com detector pré-treinado e classifica cada
pessoa pela zona onde está o pé (posto, zona morta, isolamento, fora de zona).
Grava uma linha de CSV por câmera e ciclo. Nada de identidade: não há
rastreamento de pessoa entre amostras, e a saída é contagem por área.

Uso:
    python scripts/observar.py --fim 17:00
    python scripts/observar.py --inicio 06:30 --fim 16:48 --ciclo 120
    python scripts/observar.py --fim 17:00 --cameras cam01,cam02 --sem-snapshot

Escreve: dados/saida/ocupacao-<dia>/observacoes[-<sufixo>].csv
         (+ quadro anotado em JPG, salvo se --sem-snapshot: contém pessoa)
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

CICLO_S = 120


def main() -> int:
    # Ctrl+C ignorado de propósito: num console compartilhado com outra ferramenta
    # (agente, IDE) chegou CTRL_C que não veio do operador e matou a coleta duas
    # vezes. Parar é por encerrar o processo; a trava protege contra duplicata.
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    ap = argparse.ArgumentParser(description="Coleta ocupação e movimento por área.")
    ap.add_argument("--fim", default="17:00", help="HH:MM")
    ap.add_argument("--inicio", default="", help="HH:MM — aguarda até lá; vazio começa já")
    ap.add_argument("--cameras", default="", help="ids do cadastro separados por vírgula (padrão: todas ativas)")
    ap.add_argument("--ciclo", type=int, default=CICLO_S,
                    help="segundos entre amostras da MESMA área — teto de precisão de qualquer horário medido")
    ap.add_argument("--sem-snapshot", action="store_true", dest="sem_snapshot",
                    help="não grava JPG anotado (recomendado em produção: imagem de pessoa é dado pessoal)")
    args = ap.parse_args()

    cams = c.carregar_cameras()
    if args.cameras:
        quer = {x.strip() for x in args.cameras.split(",") if x.strip()}
        cams = [k for k in cams if k["id"] in quer]
        if not cams:
            sys.exit(f"ERRO: nenhuma câmera ativa entre {sorted(quer)}")
    sufixo = ("-" + "_".join(k["id"] for k in cams)) if args.cameras else ""

    inicio_dt, fim_dt, atraso = c.calcular_janela(datetime.now(), args.inicio, args.fim)
    if atraso:
        c.log(f"ATENÇÃO: começando {atraso:.0f} min ATRASADO — esse trecho da janela não foi observado.")

    # Trava ANTES de qualquer import pesado: com a trava depois do modelo, a
    # instância recusada gastava ~23 s carregando o YOLO e, nesse intervalo, duas
    # instâncias coexistiam escrevendo no mesmo CSV.
    ok, motivo = trava_instancia.tomar("ocupacao" + sufixo, c.LOGS)
    if not ok:
        c.log(f"RECUSADO: {motivo}")
        return 1
    if motivo:
        c.log(motivo)

    liberar = c.manter_acordado()
    c.log(f"coleta: {inicio_dt:%d/%m %H:%M} → {fim_dt:%d/%m %H:%M} · ciclo {args.ciclo}s · {len(cams)} câmeras")
    while datetime.now() < inicio_dt:
        falta = (inicio_dt - datetime.now()).total_seconds()
        c.log(f"aguardando {inicio_dt:%d/%m %H:%M} — faltam {falta / 60:.0f} min")
        time.sleep(min(60, max(1, falta)))

    c.preparar_ffmpeg()
    import cv2
    import numpy as np

    env = c.ler_env()
    urls = {k["id"]: c.url_rtsp(k, env) for k in cams}
    modelo = c.carregar_detector(cv2)
    zonas, versao = c.carregar_zonas()
    if not zonas:
        c.log("AVISO: nenhuma zona desenhada — corredor de passagem entra na conta e infla a ocupação.")

    pasta = c.RAIZ / "dados" / "saida" / f"ocupacao-{inicio_dt:%Y-%m-%d}"
    pasta.mkdir(parents=True, exist_ok=True)
    # Um CSV por processo: dois processos no mesmo arquivo partiram uma linha ao
    # meio quando a estação suspendeu durante a escrita.
    csv_path = pasta / f"observacoes{sufixo}.csv"
    novo = not csv_path.exists()
    f = csv_path.open("a", newline="", encoding="utf-8", buffering=1)
    w = csv.DictWriter(f, fieldnames=[
        "ts", "camera", "area", "n_pessoas", "n_posto", "n_zona_morta", "n_isolamento",
        "n_fora_de_zona", "movimento_cru", "maior_mancha", "n_manchas",
        "mov_janela", "n_manchas_janela", "janela_s", "pares_identicos", "n_frames",
        "snapshot", "zonas_versao"])
    if novo:
        w.writeheader()

    cache_mascara: dict = {}
    ciclo = abandonadas = falhas = congeladas = 0
    while datetime.now() < fim_dt:
        ciclo += 1
        t_ciclo = time.perf_counter()
        for cam in cams:
            if datetime.now() >= fim_dt:
                break
            cid, area = cam["id"], cam.get("area", cam["id"])
            (frames, espacados), motivo = c.capturar_com_prazo(cv2, urls[cid])
            if motivo == "travou":
                abandonadas += 1
                c.log(f"{cid}: TRAVOU — thread abandonada após {c.PRAZO_CAPTURA}s (total {abandonadas})")
                continue
            if motivo or len(frames) < 4:
                falhas += 1
                c.log(f"{cid}: sem quadro útil ({motivo or len(frames)})")
                continue

            zs = zonas.get(cid, [])
            chave = (cid, frames[0].shape[:2])
            if chave not in cache_mascara:
                cache_mascara[chave] = c.mascara_zona(cv2, np, frames[0].shape, zs)
            mz = cache_mascara[chave]

            m = c.movimento_detalhado(cv2, np, frames, mz)
            if m["pares_identicos"] > 0:
                congeladas += 1
                c.log(f"{cid}: CONGELADA — {m['pares_identicos']}/{m['n_pares']} pares idênticos; descartada")
                continue
            if len(espacados) < 4:
                falhas += 1
                c.log(f"{cid}: janela incompleta ({len(espacados)} quadros)")
                continue
            j = c.movimento_detalhado(cv2, np, espacados, mz)

            base = frames[-1]
            pessoas = c.detectar_pessoas(modelo, base)
            zp = [c.zona_de(zs, *c.pe(cx, base.shape)) for cx, _ in pessoas] if zs else [""] * len(pessoas)

            nome = ""
            if not args.sem_snapshot and pessoas:
                esc = 960 / base.shape[1]
                anot = cv2.resize(base, (960, int(base.shape[0] * esc)))
                for (x, y, wd, ht), _ in pessoas:
                    x, y, wd, ht = [int(v * esc) for v in (x, y, wd, ht)]
                    cv2.rectangle(anot, (x, y), (x + wd, y + ht), (0, 0, 255), 2)
                nome = f"{cid}_{datetime.now():%H%M%S}.jpg"
                cv2.imwrite(str(pasta / nome), anot, [cv2.IMWRITE_JPEG_QUALITY, 80])

            w.writerow({
                "ts": datetime.now().isoformat(timespec="seconds"), "camera": cid, "area": area,
                "n_pessoas": len(pessoas), "n_posto": zp.count("posto"),
                "n_zona_morta": zp.count("zona_morta"), "n_isolamento": zp.count("isolamento"),
                # Pessoa fora de toda zona não é zero nem posto: é sinal de que falta
                # polígono ali. Sem esta coluna a lacuna some na soma.
                "n_fora_de_zona": zp.count("") if zs else "",
                "movimento_cru": round(m["frac"], 5), "maior_mancha": round(m["maior"], 5),
                "n_manchas": m["n_manchas"], "mov_janela": round(j["frac"], 5),
                "n_manchas_janela": j["n_manchas"], "janela_s": round(c.JANELA_S, 1),
                "pares_identicos": m["pares_identicos"], "n_frames": len(frames),
                "snapshot": nome, "zonas_versao": versao})
            parado = f" PARADO({c.JANELA_S:.0f}s)" if j["n_manchas"] == 0 else ""
            c.log(f"{cid} {area}: {len(pessoas)}p ({zp.count('posto')} em posto) "
                  f"manchas {m['n_manchas']}/{j['n_manchas']}{parado}")
            del frames, espacados, base

        espera = args.ciclo - (time.perf_counter() - t_ciclo)
        if espera > 0 and datetime.now() < fim_dt:
            time.sleep(espera)

    f.close()
    trava_instancia.soltar("ocupacao" + sufixo, c.LOGS)
    liberar()
    c.log(f"encerrado — {ciclo} ciclos, {abandonadas} travadas, {congeladas} congeladas, {falhas} falhas")
    c.log(f"CSV: {csv_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
