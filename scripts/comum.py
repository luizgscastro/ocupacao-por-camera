"""comum.py — peças compartilhadas pelos coletores: cadastro, credencial, zonas,
detector, captura com prazo e medida de movimento.

Tudo que aqui está foi escrito depois de um defeito medido em operação real
(câmeras IP de fábrica, DVR com saída RTSP, estação Windows sem GPU). O porquê
de cada decisão está no comentário ao lado — leia antes de "simplificar".
"""

from __future__ import annotations

import glob
import json
import os
import sys
import threading
import time
from datetime import datetime, time as dtime, timedelta
from pathlib import Path
from urllib.parse import quote

RAIZ = Path(__file__).resolve().parent.parent
CONFIG_CAMERAS = RAIZ / "config" / "cameras.json"
PASTA_ZONAS = RAIZ / "config" / "rois"
PASTA_MODELOS = RAIZ / "modelos"
LOGS = RAIZ / "dados" / "saida" / "logs"

# --- parâmetros do detector e da captura --------------------------------------
CONF = 0.45            # confiança mínima da caixa de pessoa
NMS = 0.45
IOU_DEDUP = 0.5        # o YOLO às vezes devolve duas caixas para a mesma pessoa
ENTRADA = 1024         # 608 perdia gente pequena no fundo de câmera aberta
BURST = 10             # quadros consecutivos; >= 4 para a mediana de pares ter amostra
ESPACADOS = 8          # quadros da janela de "parado"
INTERVALO_S = 1.2      # espaço entre quadros da janela
JANELA_S = ESPACADOS * INTERVALO_S
DESVIO_MINIMO = 6.0    # quadro quase liso = cinza de reconexão, não imagem
AQUECIMENTO = 8        # descarta os primeiros quadros após conectar (vêm corrompidos)
DIF_LIMIAR = 12        # diferença por pixel considerada movimento
PRAZO_CAPTURA = 60     # s — uma leitura chegou a bloquear 5.636 s com timeout do FFmpeg ligado

# Corte GEOMÉTRICO, não estatístico: nada menor que 0,03% do quadro (~25x25 px em
# 1080p) pode ser uma pessoa em movimento. Abaixo disso é chuvisco de compressão.
MIN_BLOB_FRAC = 0.0003

# Faixas de texto sobreposto (data/hora, nome da câmera) que o DVR desenha no
# quadro: o relógio muda todo segundo e vira "movimento" se não for mascarado.
# Ajuste para o seu DVR: (x0, y0, x1, y1) normalizados.
FAIXAS_OSD = [(0.00, 0.00, 0.45, 0.10), (0.55, 0.86, 1.00, 1.00)]

# Zonas se sobrepõem (um posto fica dentro de uma área maior, o isolamento é
# desenhado por cima). "A primeira da lista vence" faria a resposta depender da
# ordem do desenho. Vence o fato mais específico.
PRIORIDADE = ("isolamento", "posto", "zona_morta")


def log(msg: str) -> None:
    print(f"[{datetime.now():%H:%M:%S}] {msg}", flush=True)


# --- cadastro e credencial ----------------------------------------------------

def carregar_cameras(so_ativas: bool = True, grupo: str | None = None) -> list[dict]:
    """Lê `config/cameras.json`. O código não conhece IP nenhum: trocar câmera ou
    máquina é editar JSON, não Python.

    Falha alto se o cadastro não existe ou está vazio — coletar com lista vazia
    termina em segundos com um CSV só de cabeçalho, e um dia sem dado passa por
    dia sem gente.
    """
    if not CONFIG_CAMERAS.exists():
        sys.exit(f"ERRO: {CONFIG_CAMERAS.relative_to(RAIZ)} não encontrado. "
                 "Copie config/cameras.example.json e preencha.")
    dados = json.loads(CONFIG_CAMERAS.read_text(encoding="utf-8"))
    cams = [c for c in dados.get("cameras", [])
            if (c.get("ativo", True) or not so_ativas) and (grupo is None or c.get("grupo") == grupo)]
    if not cams and so_ativas:
        sys.exit(f"ERRO: nenhuma câmera ativa em {CONFIG_CAMERAS.relative_to(RAIZ)}.")
    return cams


def ler_env(arquivo: Path = RAIZ / ".env") -> dict[str, str]:
    """Lê o .env sem dependência externa. Variável de ambiente já definida vence."""
    vals: dict[str, str] = {}
    if arquivo.exists():
        for linha in arquivo.read_text(encoding="utf-8").splitlines():
            linha = linha.strip()
            if not linha or linha.startswith("#") or "=" not in linha:
                continue
            k, v = linha.split("=", 1)
            vals[k.strip()] = v.strip().strip('"').strip("'")
    vals.update({k: v for k, v in os.environ.items() if k.startswith("CAM_")})
    return vals


def url_rtsp(cam: dict, env: dict[str, str] | None = None) -> str:
    """Monta a URL a partir do modelo do cadastro e da credencial do .env.

    `cam["credencial"]` é o prefixo das variáveis: "CAM" -> CAM_LOGIN / CAM_SENHA;
    "CAM_DVR2" -> CAM_DVR2_LOGIN / CAM_DVR2_SENHA. Cada DVR pode ter a sua.

    Login e senha entram ESCAPADOS. Senha com `@`, `:` ou `/` sem escape quebra a
    URL de um jeito que parece "câmera fora do ar" — e a mesma senha quebra
    máscara de log feita por regex sobre a URL (ver docs/LICOES.md, lição 1).
    """
    env = ler_env() if env is None else env
    pref = cam.get("credencial", "CAM")
    login, senha = env.get(f"{pref}_LOGIN", ""), env.get(f"{pref}_SENHA", "")
    if not login:
        sys.exit(f"ERRO: {pref}_LOGIN não definido no .env (câmera {cam['id']}).")
    return cam["url"].format(login=quote(login, safe=""), senha=quote(senha, safe=""))


# --- zonas ------------------------------------------------------------------------

def carregar_zonas() -> tuple[dict[str, list], str]:
    """Zonas do `zonas-*.json` mais recente, por id de câmera, e a versão (data).

    A versão vai em TODA linha de saída: se alguém redesenhar um posto, os números
    de antes e depois deixam de ser comparáveis — e o relatório continuaria saindo
    sem ninguém perceber.
    """
    achados = sorted(glob.glob(str(PASTA_ZONAS / "zonas-*.json")))
    achados = [a for a in achados if "exemplo" not in Path(a).name]
    if not achados:
        return {}, "sem-zonas"
    caminho = Path(achados[-1])
    dados = json.loads(caminho.read_text(encoding="utf-8"))
    versao = dados.get("vigencia_inicio") or caminho.stem.replace("zonas-", "")
    return {c["id"]: c.get("zonas", []) for c in dados.get("cameras", [])}, versao


def dentro(poli: list, x: float, y: float) -> bool:
    """Ponto em polígono normalizado 0–1, por cruzamento de raio."""
    n, res = len(poli), False
    for i in range(n):
        x0, y0 = poli[i]
        x1, y1 = poli[(i + 1) % n]
        if (y0 > y) != (y1 > y) and x < (x1 - x0) * (y - y0) / (y1 - y0 + 1e-12) + x0:
            res = not res
    return res


def zona_de(zonas: list, x: float, y: float) -> str:
    """Tipo da zona que contém o ponto, pela PRIORIDADE; '' se nenhuma.

    Quem chama passa o PÉ da pessoa (centro da base da caixa): a caixa inteira
    atravessa a fronteira da zona, o ponto de apoio não.
    """
    achadas = {z["tipo"] for z in zonas if dentro(z["pontos"], x, y)}
    for t in PRIORIDADE:
        if t in achadas:
            return t
    return ""


def mascara_zona(cv2, np, forma, zonas: list):
    """1 onde conta, 0 na zona morta — aplicada ANTES das componentes conexas,
    para que a mancha de quem só passa pelo corredor nem chegue a se formar."""
    mortas = [z for z in zonas if z["tipo"] == "zona_morta"]
    if not mortas:
        return None
    alt, larg = forma[:2]
    m = np.ones((alt, larg), np.uint8)
    for z in mortas:
        pts = np.array([[int(x * larg), int(y * alt)] for x, y in z["pontos"]], np.int32)
        cv2.fillPoly(m, [pts], 0)
    return m


# --- detector ---------------------------------------------------------------------

def carregar_detector(cv2):
    """YOLOv4 (COCO) via OpenCV DNN, CPU. Pré-treinado — não se treina detector."""
    cfg, pesos = PASTA_MODELOS / "yolov4.cfg", PASTA_MODELOS / "yolov4.weights"
    if not pesos.exists():
        sys.exit("ERRO: pesos do detector ausentes. Rode scripts/baixar_modelos.py")
    rede = cv2.dnn.readNetFromDarknet(str(cfg), str(pesos))
    rede.setPreferableBackend(cv2.dnn.DNN_BACKEND_OPENCV)
    rede.setPreferableTarget(cv2.dnn.DNN_TARGET_CPU)
    modelo = cv2.dnn_DetectionModel(rede)
    modelo.setInputParams(size=(ENTRADA, ENTRADA), scale=1 / 255, swapRB=True)
    return modelo


def iou(a, b) -> float:
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    x0, y0 = max(ax, bx), max(ay, by)
    x1, y1 = min(ax + aw, bx + bw), min(ay + ah, by + bh)
    inter = max(0, x1 - x0) * max(0, y1 - y0)
    return inter / float(aw * ah + bw * bh - inter) if inter else 0.0


def detectar_pessoas(modelo, quadro) -> list[tuple[list[int], float]]:
    """Caixas de pessoa (classe 0 do COCO), deduplicadas por IoU, maior confiança primeiro."""
    cls, cfs, cxs = modelo.detect(quadro, CONF, NMS)
    brutas = [(list(map(int, c)), float(s)) for i, s, c in zip(cls, cfs, cxs) if int(i) == 0]
    pessoas: list[tuple[list[int], float]] = []
    for c, s in sorted(brutas, key=lambda t: -t[1]):
        if all(iou(c, p[0]) < IOU_DEDUP for p in pessoas):
            pessoas.append((c, s))
    return pessoas


def pe(caixa, forma) -> tuple[float, float]:
    """Ponto de apoio normalizado: centro da base da caixa."""
    x, y, w, h = caixa
    alt, larg = forma[:2]
    return (x + w / 2) / larg, (y + h) / alt


# --- captura -----------------------------------------------------------------------

def preparar_ffmpeg() -> None:
    """RTSP por TCP: por UDP, rede de fábrica perde pacote e o quadro sai rasgado."""
    os.environ["OPENCV_FFMPEG_CAPTURE_OPTIONS"] = "rtsp_transport;tcp|timeout;5000000"
    os.environ.setdefault("OPENCV_FFMPEG_LOGLEVEL", "-8")


def capturar(cv2, url: str) -> tuple[list, list]:
    """Abre o stream e devolve (burst_rápido, conjunto_espaçado).

    RODA EM THREAD — pode travar sem retorno; quem chama impõe o prazo.

    O burst rápido (quadros consecutivos, ~0,5 s) mede movimento instantâneo. Nesse
    intervalo quem solda ou mede parece imóvel; por isso existe o conjunto espaçado,
    que cobre ~JANELA_S segundos e sustenta "a área ficou parada". Lê-se o stream
    continuamente guardando 1 quadro a cada INTERVALO_S: dormir e reler devolveria
    quadro da FILA do decodificador, não o atual (medido: 14 quadros na fila após 2 s).
    """
    cap = cv2.VideoCapture(url, cv2.CAP_FFMPEG)
    if not cap.isOpened():
        cap.release()
        return [], []
    try:
        for _ in range(AQUECIMENTO):
            cap.read()
        rapidos = []
        t0 = time.perf_counter()
        while len(rapidos) < BURST and time.perf_counter() - t0 < 15:
            ok, fr = cap.read()
            if ok and fr is not None and float(fr.std()) >= DESVIO_MINIMO:
                rapidos.append(fr)
        if len(rapidos) < 4:
            return rapidos, []
        espacados = [rapidos[-1]]
        ultimo = t0 = time.perf_counter()
        while len(espacados) < ESPACADOS and time.perf_counter() - t0 < JANELA_S + 6:
            ok, fr = cap.read()
            if not ok or fr is None:
                continue
            agora = time.perf_counter()
            if agora - ultimo >= INTERVALO_S and float(fr.std()) >= DESVIO_MINIMO:
                espacados.append(fr)
                ultimo = agora
        return rapidos, espacados
    finally:
        cap.release()


def capturar_com_prazo(cv2, url: str, prazo: float = PRAZO_CAPTURA) -> tuple[tuple[list, list], str]:
    """Envelopa `capturar` num prazo. Estourou, abandona a thread e segue.

    Não existe jeito de matar, do Python, uma leitura bloqueada dentro do FFmpeg —
    e o `timeout` do FFmpeg não cobre todos os casos. A thread é daemon: fica
    pendurada, mas não impede o ciclo de continuar nem o processo de sair.
    Devolve (quadros, motivo_da_falha).
    """
    caixa: dict = {}

    def alvo():
        try:
            caixa["frames"] = capturar(cv2, url)
        except Exception as e:  # noqa: BLE001 — o motivo vai para o log, não some
            caixa["erro"] = repr(e)

    t = threading.Thread(target=alvo, daemon=True)
    t.start()
    t.join(prazo)
    if t.is_alive():
        return ([], []), "travou"
    if "erro" in caixa:
        return ([], []), caixa["erro"]
    return caixa.get("frames", ([], [])), ""


# --- movimento ---------------------------------------------------------------------

def mascarar_osd(m):
    alt, larg = m.shape[:2]
    for x0, y0, x1, y1 in FAIXAS_OSD:
        m[int(alt * y0):int(alt * y1), int(larg * x0):int(larg * x1)] = 0
    return m


def movimento_detalhado(cv2, np, frames, mascara_z=None) -> dict:
    """Mede movimento por quantidade e por FORMA, e checa se o vídeo é real.

    * **Mediana das diferenças entre pares consecutivos**, não max−min: um quadro
      corrompido (link HEVC corrompia ~37% das amostras) afeta 2 pares de N−1 e a
      mediana rejeita. Com max−min o movimento saía 4,3x inflado.
    * **Abertura morfológica + componentes conexas**: chuvisco de compressão vira
      muitos pontos minúsculos; pessoa vira uma mancha grande. `n_manchas == 0`
      significa que nada do tamanho de uma pessoa se moveu.
    * **`pares_identicos`** separa PARADO de CONGELADO. Vídeo real, mesmo de cena
      estática, tem ruído de sensor; par idêntico bit a bit é decodificador
      repetindo quadro. Amostra assim é falha de captura, não medição.
    """
    cinzas = np.stack([cv2.cvtColor(f, cv2.COLOR_BGR2GRAY) for f in frames]).astype(np.int16)
    difs = np.abs(np.diff(cinzas, axis=0))
    pares_identicos = int((difs.max(axis=(1, 2)) == 0).sum())
    med = np.median(difs, axis=0).astype(np.uint8)
    mascara = (mascarar_osd(med) > DIF_LIMIAR).astype(np.uint8)
    if mascara_z is not None:
        mascara = mascara * mascara_z
    frac = float(mascara.mean())
    mascara = cv2.morphologyEx(mascara, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    n, _, stats, _ = cv2.connectedComponentsWithStats(mascara, connectivity=8)
    total = float(mascara.size)
    areas = stats[1:, cv2.CC_STAT_AREA] if n > 1 else np.zeros(0)
    maior = float(areas.max()) / total if areas.size else 0.0
    n_manchas = int((areas >= MIN_BLOB_FRAC * total).sum()) if areas.size else 0
    return {"frac": frac, "maior": maior, "n_manchas": n_manchas,
            "pares_identicos": pares_identicos, "dif_media": float(difs.mean()),
            "n_pares": int(difs.shape[0])}


# --- operação em estação Windows ----------------------------------------------------

def manter_acordado():
    """Impede a estação de suspender enquanto o processo vive. Devolve como liberar.

    Medido: uma coleta de tarde ficou 159 de 280 minutos suspensa porque ninguém
    mexia na máquina. Não aparece como erro — some tempo, e o dataset fica
    enviesado para as horas em que havia alguém por perto. É um pedido do
    processo (o mesmo que um player de vídeo faz), não muda a política de energia
    e não exige administrador.
    """
    if sys.platform != "win32":
        return lambda: None
    import ctypes
    ES_CONTINUOUS, ES_SYSTEM_REQUIRED, ES_AWAYMODE_REQUIRED = 0x80000000, 0x1, 0x40
    k = ctypes.windll.kernel32
    for sinal in (ES_CONTINUOUS | ES_SYSTEM_REQUIRED | ES_AWAYMODE_REQUIRED,
                  ES_CONTINUOUS | ES_SYSTEM_REQUIRED):
        if k.SetThreadExecutionState(sinal) != 0:
            return lambda: k.SetThreadExecutionState(ES_CONTINUOUS)
    log("AVISO: não consegui impedir a suspensão — a coleta pode ter buracos")
    return lambda: None


def calcular_janela(agora: datetime, inicio: str, fim: str) -> tuple[datetime, datetime, float]:
    """(início, fim, minutos de atraso) absolutos a partir de 'HH:MM'.

    Dois modos de falha opostos, os dois aconteceram:
    1. Comparar só hora do dia quebra "armar na véspera": às 17h com início 06:30
       o laço encerra sem coletar, em silêncio.
    2. Jogar todo início já passado para amanhã quebra "começar atrasado": rodar
       07:25 com início 06:30 agendava para o dia seguinte e perdia o dia de hoje.
    Regra: se o FIM de hoje ainda está no futuro, é hoje — começa já e reporta o
    atraso. Só quando a janela inteira fechou é que vai para o dia seguinte.
    """
    h, m = map(int, fim.split(":"))
    atraso = 0.0
    if inicio:
        hi, mi = map(int, inicio.split(":"))
        ini = datetime.combine(agora.date(), dtime(hi, mi))
        fim_prev = datetime.combine(ini.date(), dtime(h, m))
        if fim_prev <= ini:
            fim_prev += timedelta(days=1)
        if agora >= fim_prev:
            ini += timedelta(days=1)
        elif agora > ini:
            atraso = (agora - ini).total_seconds() / 60
            ini = agora
    else:
        ini = agora
    fim_dt = datetime.combine(ini.date(), dtime(h, m))
    if fim_dt <= ini:
        fim_dt += timedelta(days=1)       # janela que cruza a meia-noite
    return ini, fim_dt, atraso


def turno(t: dtime) -> str:
    if dtime(6, 0) <= t < dtime(14, 0):
        return "manha"
    if dtime(14, 0) <= t < dtime(22, 0):
        return "tarde"
    return "noite"
