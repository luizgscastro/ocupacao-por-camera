"""resumir_ocupacao.py — resume o CSV do coletor em uma tabela câmera × hora.

Para cada câmera e hora: amostras recebidas, amostras esperadas (pelo ciclo),
cobertura, média de pessoas em posto, e % das amostras com área parada.

Cobertura vem ANTES de qualquer número: falta de dado não é ausência de pessoa.
Uma hora com 3 de 30 amostras não diz "ninguém trabalhou" — diz "não medimos".
Horas abaixo de --cobertura-min saem marcadas como SEM DADO, não como zero.

Uso:
    python scripts/resumir_ocupacao.py --dia 2026-01-15
    python scripts/resumir_ocupacao.py --dia 2026-01-15 --ciclo 120 --cobertura-min 0.6
Escreve: dados/saida/ocupacao-<dia>/resumo-<dia>.csv (só agregados, sem imagem)
"""

from __future__ import annotations

import argparse
import csv
import glob
import sys
from collections import defaultdict
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent


def resumir(linhas: list[dict], ciclo_s: int, cobertura_min: float) -> list[dict]:
    """Função pura: linhas do coletor -> uma linha por (câmera, hora)."""
    grupos: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for r in linhas:
        grupos[(r["camera"], r["ts"][11:13])].append(r)
    esperadas = 3600 / ciclo_s
    saida = []
    for (cam, hora), rs in sorted(grupos.items()):
        cob = min(1.0, len(rs) / esperadas)
        ok = cob >= cobertura_min
        posto = [int(r["n_posto"] or 0) for r in rs]
        parado = [r for r in rs if str(r.get("n_manchas_janela", "")) == "0"]
        saida.append({
            "camera": cam, "area": rs[0].get("area", cam), "hora": f"{hora}:00",
            "amostras": len(rs), "esperadas": round(esperadas), "cobertura": round(cob, 2),
            "situacao": "ok" if ok else "SEM DADO",
            "media_em_posto": round(sum(posto) / len(posto), 2) if ok else "",
            "pct_parado": round(100 * len(parado) / len(rs), 1) if ok else "",
        })
    return saida


def main() -> int:
    ap = argparse.ArgumentParser(description="Resume a coleta por câmera e hora.")
    ap.add_argument("--dia", required=True)
    ap.add_argument("--ciclo", type=int, default=120)
    ap.add_argument("--cobertura-min", type=float, default=0.6, dest="cobertura_min")
    args = ap.parse_args()
    pasta = RAIZ / "dados" / "saida" / f"ocupacao-{args.dia}"
    arquivos = sorted(glob.glob(str(pasta / "observacoes*.csv")))
    if not arquivos:
        sys.exit(f"sem coleta em {pasta}")
    linhas = [r for a in arquivos for r in csv.DictReader(open(a, encoding="utf-8"))]
    res = resumir(linhas, args.ciclo, args.cobertura_min)
    destino = pasta / f"resumo-{args.dia}.csv"
    with destino.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(res[0]))
        w.writeheader()
        w.writerows(res)
    sem = sum(r["situacao"] != "ok" for r in res)
    print(f"{len(res)} linhas câmera×hora · {sem} SEM DADO · {destino}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
