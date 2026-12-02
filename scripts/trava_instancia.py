"""Impede duas coletas do mesmo tipo gravando o MESMO arquivo.

O estrago que isto evita, e por que ele e silencioso
----------------------------------------------------
Duas instancias do mesmo coletor escrevem no mesmo CSV. Nao ha erro: as linhas
se intercalam e o arquivo continua valido. Mas o relatorio mede o ciclo nos
PROPRIOS dados — mediana dos intervalos entre amostras da mesma area — e com o
dobro de linhas esse intervalo cai pela metade. Cada amostra passa a representar
metade do tempo que representa, e todo minuto do relatorio sai errado.

Medido em piloto: intervalos de 72 s onde o ciclo e 120 s. Sem chave duplicada,
sem erro na tela, sem nada que denunciasse. Uma manha inteira de coleta foi descartada.

Por que a trava mora aqui, e nao no .cmd
-----------------------------------------
Tentativa anterior usou arquivo de trava dentro do `.cmd`. Nao segurou, e o
diagnostico consumiu mais tempo que o conserto: lancador, tarefa agendada,
instancia enfileirada pelo Windows e edicao do .cmd durante a execucao sao
quatro caminhos diferentes para o mesmo processo subir duas vezes.

Em Python a trava protege TODOS eles de uma vez — tarefa agendada, duplo clique,
linha de comando, sessao de agente — porque esta no unico ponto por onde todos
passam. E da para testar.

Como funciona
-------------
Grava o PID num arquivo ao lado do CSV. Quem chega depois le o PID e pergunta ao
sistema se aquele processo ainda existe:

    processo vivo  -> recusa e sai, dizendo qual PID esta segurando
    processo morto -> a trava e restolho de um travamento; assume e segue

Checar o PID e o que separa "ja esta rodando" de "travou ontem e deixou lixo".
Trava por data sozinha bloquearia o dia inteiro depois de uma queda.
"""

from __future__ import annotations

import os
from pathlib import Path


def _vivo(pid: int) -> bool:
    """O processo existe? Em Windows, sem depender de pacote externo."""
    if pid <= 0:
        return False
    try:
        import ctypes
        PROCESS_QUERY_LIMITED = 0x1000
        h = ctypes.windll.kernel32.OpenProcess(PROCESS_QUERY_LIMITED, False, pid)
        if not h:
            return False
        saida = ctypes.c_ulong()
        ok = ctypes.windll.kernel32.GetExitCodeProcess(h, ctypes.byref(saida))
        ctypes.windll.kernel32.CloseHandle(h)
        # 259 = STILL_ACTIVE. Handle aberto com codigo diferente disso e um
        # processo ja encerrado cujo registro ainda nao sumiu.
        return bool(ok) and saida.value == 259
    except (AttributeError, OSError):
        try:
            os.kill(pid, 0)          # caminho POSIX, para nao travar em outro SO
            return True
        except (OSError, ProcessLookupError):
            return False


def tomar(nome: str, pasta: Path) -> tuple[bool, str]:
    """Tenta assumir a trava `nome`. Devolve (conseguiu, explicacao)."""
    pasta.mkdir(parents=True, exist_ok=True)
    arq = pasta / f".{nome}.lock"
    if arq.exists():
        try:
            pid = int(arq.read_text(encoding="utf-8").split()[0])
        except (ValueError, IndexError, OSError):
            pid = -1
        if _vivo(pid):
            return False, f"ja ha uma coleta '{nome}' rodando (PID {pid})"
        arq.unlink(missing_ok=True)
        motivo = f"trava anterior era restolho do PID {pid}, assumindo"
    else:
        motivo = ""
    arq.write_text(f"{os.getpid()}\n", encoding="utf-8")
    return True, motivo


def soltar(nome: str, pasta: Path) -> None:
    """Libera a trava, mas SO se ela for nossa — nunca a de outro processo."""
    arq = pasta / f".{nome}.lock"
    try:
        if arq.exists() and int(arq.read_text(encoding="utf-8").split()[0]) == os.getpid():
            arq.unlink(missing_ok=True)
    except (ValueError, IndexError, OSError):
        pass
