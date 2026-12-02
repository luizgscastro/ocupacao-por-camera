"""baixar_modelos.py — baixa (ou confere) os pesos dos modelos pré-treinados, com hash.

Uso:      python scripts/baixar_modelos.py
          python scripts/baixar_modelos.py --verificar
Escreve:  modelos/yolov4.cfg, yolov4.weights (detector de pessoa, ~246 MB)
          modelos/mobilenetv2-7.onnx (extrator de características, ~14 MB)
Idempotente: arquivo presente com hash correto não é baixado de novo.

Por que hash
------------
Pesos não vão para o git (pesados e de terceiros). Quem clona recebe o código
sem o modelo. O SHA-256 abaixo é o dos arquivos que produziram os números
documentados em docs/RESULTADOS.md. Hash diferente = modelo diferente = número
diferente sem aviso — por isso o script recusa em vez de "seguir mesmo assim".

Proxy corporativo é honrado pelas variáveis HTTPS_PROXY/HTTP_PROXY. Sem
internet: copie os arquivos para modelos/ e rode --verificar.

Procedência e licença
---------------------
* YOLOv4 — Bochkovskiy et al., repositório AlexeyAB/darknet (licença permissiva).
  Escolhido também por isso: YOLOv8/Ultralytics é AGPL-3.0.
* MobileNetV2 — ONNX Model Zoo (Apache-2.0).
"""

from __future__ import annotations

import argparse
import hashlib
import shutil
import sys
import tempfile
import urllib.request
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
DESTINO = RAIZ / "modelos"

# (arquivo, url, sha256, tamanho aproximado em MB)
MODELOS = [
    ("yolov4.cfg",
     "https://raw.githubusercontent.com/AlexeyAB/darknet/master/cfg/yolov4.cfg",
     "a6d0f8e5c62cc8378384f75a8159b95fa2964d4162e33351b00ac82e0fc46a34", 0.01),
    ("yolov4.weights",
     "https://github.com/AlexeyAB/darknet/releases/download/darknet_yolo_v3_optimal/yolov4.weights",
     "e8a4f6c62188738d86dc6898d82724ec0964d0eb9d2ae0f0a9d53d65d108d562", 246),
    ("mobilenetv2-7.onnx",
     "https://github.com/onnx/models/raw/main/validated/vision/classification/mobilenet/model/mobilenetv2-7.onnx",
     "c1c513582d56afceff8516c73804e484c81c6a830712ab6d682253f4a3cd042f", 14),
]


def sha256_de(caminho: Path) -> str:
    h = hashlib.sha256()
    with caminho.open("rb") as f:
        for bloco in iter(lambda: f.read(1 << 20), b""):
            h.update(bloco)
    return h.hexdigest()


def estado(nome: str, esperado: str) -> str:
    """'ok', 'ausente' ou 'hash-errado'."""
    p = DESTINO / nome
    if not p.exists():
        return "ausente"
    return "ok" if sha256_de(p) == esperado else "hash-errado"


def baixar(nome: str, url: str, esperado: str) -> bool:
    """Baixa para temporário, confere o hash e só então move — nunca deixa
    arquivo parcial ou errado no lugar do bom."""
    DESTINO.mkdir(parents=True, exist_ok=True)
    print(f"  baixando {nome} ...", flush=True)
    with tempfile.NamedTemporaryFile(dir=DESTINO, delete=False, suffix=".parcial") as tmp:
        caminho_tmp = Path(tmp.name)
    try:
        with urllib.request.urlopen(url, timeout=60) as resp, caminho_tmp.open("wb") as f:
            shutil.copyfileobj(resp, f, length=1 << 20)
        obtido = sha256_de(caminho_tmp)
        if obtido != esperado:
            caminho_tmp.unlink(missing_ok=True)
            print(f"  FALHA: {nome} veio com hash {obtido[:16]}..., esperado {esperado[:16]}... — não instalado.")
            return False
        caminho_tmp.replace(DESTINO / nome)
        print(f"  ok: {nome} ({(DESTINO / nome).stat().st_size / 1e6:.1f} MB, hash confere)")
        return True
    except Exception as e:  # noqa: BLE001 — o motivo vai para a tela
        caminho_tmp.unlink(missing_ok=True)
        print(f"  FALHA ao baixar {nome}: {e!r}")
        return False


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--verificar", action="store_true", help="só confere o que está em disco")
    args = ap.parse_args()
    print(f"\nMODELOS em {DESTINO.relative_to(RAIZ)}\n")
    falhas = 0
    for nome, url, esperado, _mb in MODELOS:
        e = estado(nome, esperado)
        if e == "ok":
            print(f"  ok: {nome} (hash confere)")
            continue
        if args.verificar:
            print(f"  FALHA: {nome} {e}")
            falhas += 1
            continue
        if not baixar(nome, url, esperado):
            falhas += 1
    if falhas:
        print(f"\n{falhas} arquivo(s) com problema.")
        return 1
    print("\nTodos os pesos presentes e conferidos.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
