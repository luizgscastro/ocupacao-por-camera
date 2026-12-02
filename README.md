# Ocupação por câmera

Ferramentas em Python + OpenCV para medir **ocupação e movimento por área** a partir de câmeras IP já instaladas numa fábrica (DVR com saída RTSP), sem identificar ninguém. E o registro honesto de uma tentativa de ir além disso — **classificar a atividade de cada pessoa** — que foi medida e reprovada.

Roda em CPU, numa estação Windows comum, sem GPU e sem serviço de nuvem.

## O que funciona e o que não funcionou

| Pergunta | Resultado |
|---|---|
| Quantas pessoas há em cada área, quantas em posto de trabalho, e quanto tempo a área ficou sem movimento? | **Funciona.** Piloto com ~1.500 amostras por dia, usado em relatório diário. |
| Esta pessoa está trabalhando, parada ou circulando? | **Reprovado** duas vezes, com critério escrito antes: macro-F1 62,2% contra piso de 68,1%; depois 49,9% no holdout. |
| Quantas horas de solda houve em cada posto (pelo clarão do arco)? | **Reprovado:** 26% de precisão em 100 detecções conferidas à mão. |

Os números, as causas e o que eles dizem sobre câmeras de vigilância estão em [docs/RESULTADOS.md](docs/RESULTADOS.md). Se você tem a mesma ideia, leia esse arquivo antes de rotular a primeira imagem — ele economiza semanas.

## Como funciona

```
RTSP do DVR ──► burst de quadros ──► movimento robusto (mediana de pares + manchas)
                       │
                       └──► detector de pessoa pré-treinado (YOLOv4, OpenCV DNN)
                                 └──► pé da pessoa dentro de qual zona? (posto / zona morta / isolamento)
                                           └──► CSV: contagem por câmera e ciclo ──► resumo câmera × hora

Estágio 2 (experimental, reprovado nas câmeras testadas):
recorte de cada pessoa ──► rotulagem humana ──► MobileNetV2 congelado + regressão logística
                                               └──► holdout por câmera e dia, critério que reprova
```

O método completo — arquitetura em dois estágios, regras de rotulagem, split sem vazamento, baselines e limiares — está em [docs/METODO.md](docs/METODO.md).

## Começo rápido

```powershell
py -3 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe scripts\baixar_modelos.py          # pesos com SHA-256 conferido

copy config\cameras.example.json config\cameras.json        # cadastre suas câmeras
copy .env.example .env                                      # login/senha do DVR, fora do git

.venv\Scripts\python.exe scripts\capturar_referencia.py     # um quadro por câmera (área vazia)
.venv\Scripts\python.exe scripts\gerar_editor_zonas.py      # desenhe as zonas no navegador
#   salve o JSON baixado como config\rois\zonas-AAAA-MM-DD.json

.venv\Scripts\python.exe scripts\observar.py --fim 17:00 --sem-snapshot
.venv\Scripts\python.exe scripts\resumir_ocupacao.py --dia AAAA-MM-DD
```

Testes (sem câmera, sem imagem de pessoa): `.venv\Scripts\python.exe -m pytest`

## Scripts

| Script | Faz |
|---|---|
| `comum.py` | cadastro, credencial, zonas, detector, captura com prazo, medida de movimento |
| `observar.py` | coletor de ocupação e movimento por área |
| `resumir_ocupacao.py` | câmera × hora, com cobertura — hora sem dado sai como **SEM DADO**, não como zero |
| `capturar_referencia.py` / `gerar_editor_zonas.py` | quadro de referência e editor HTML de polígonos |
| `coletar_recortes.py` | recortes de pessoa com procedência, para rotular |
| `gerar_tela_rotulagem.py` | tela local de rotulagem por teclado, com classe "não sei" |
| `treinar_atividade.py` | treino e avaliação por dia inteiro, com veredito por câmera |
| `baixar_modelos.py` | baixa e confere os pesos |
| `trava_instancia.py` | impede duas coletas escrevendo o mesmo CSV |

## Privacidade

Imagem de câmera com pessoa é **dado pessoal** (LGPD no Brasil, GDPR na Europa). O projeto foi desenhado para contar por área, nunca para identificar: não há reconhecimento facial nem rastreamento entre amostras, e a saída é agregada. Antes de usar num local de trabalho, leia [docs/PRIVACIDADE.md](docs/PRIVACIDADE.md) — avaliação prévia, aviso aos trabalhadores e a regra de nunca usar a contagem como única base para avaliar alguém.

## Lições de operação

Coleta contínua numa estação que não é servidor quebra de jeitos silenciosos: quadro corrompido, leitura que trava por hora e meia, estação que suspende, duas instâncias no mesmo CSV, processo que morre com a sessão que o lançou. Cada um custou dados reais. Estão em [docs/LICOES.md](docs/LICOES.md).

## Estado

Projeto de referência, sem manutenção ativa. Testado com Python 3.14, OpenCV 4.13, Windows 11, DVR com RTSP no padrão `/Streaming/Channels/<canal>01`.
