"""capturar_referencia.py — grava um quadro de referência por câmera, para desenhar as zonas.

Capture fora do horário de trabalho (área vazia): o quadro fica embutido no
editor de zonas, e quadro com pessoa é dado pessoal.

Uso:      python scripts/capturar_referencia.py
Escreve:  config/rois/referencia/<id>.jpg   (fora do git)
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import comum as c  # noqa: E402

DESTINO = c.PASTA_ZONAS / "referencia"


def main() -> int:
    c.preparar_ffmpeg()
    import cv2

    DESTINO.mkdir(parents=True, exist_ok=True)
    env = c.ler_env()
    falhas = 0
    for cam in c.carregar_cameras():
        (frames, _), motivo = c.capturar_com_prazo(cv2, c.url_rtsp(cam, env), prazo=45)
        if not frames:
            falhas += 1
            c.log(f"{cam['id']}: FALHOU ({motivo or 'sem quadro'})")
            continue
        cv2.imwrite(str(DESTINO / f"{cam['id']}.jpg"), frames[-1], [cv2.IMWRITE_JPEG_QUALITY, 85])
        c.log(f"{cam['id']}: ok ({frames[-1].shape[1]}x{frames[-1].shape[0]})")
    return 1 if falhas else 0


if __name__ == "__main__":
    sys.exit(main())
