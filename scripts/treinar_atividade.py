"""treinar_atividade.py — treina o classificador de atividade e mede num dia inteiro
(validação ou holdout), com critério escrito ANTES e que pode REPROVAR.

Arquitetura (estágio 2 de docs/METODO.md): extrator de características congelado
(MobileNetV2 ImageNet, via OpenCV DNN, CPU) + regressão logística. Modelo fixo —
nada é ajustado olhando a avaliação.

Uso:
    python scripts/treinar_atividade.py --treino 2026-01-13,2026-01-14 --avaliar 2026-01-15
    python scripts/treinar_atividade.py --treino 2026-01-13,2026-01-14,2026-01-15 --avaliar 2026-01-16 --holdout

Lê:      config/criterio-atividade.json (classes, limiares, mínimos, folga) — congelado antes de rotular
         dados/dataset/rotulos/rotulos-<dia>.csv  e  dados/dataset/recortes/<dia>/
Escreve: docs/verificacao/atividade-<dia>[-holdout].json e .md (só números, sem imagem)
         cache de vetores em dados/dataset/vetores/<dia>.npz

Regras impostas pelo próprio script:
- Split por DIA inteiro; o dia avaliado não pode estar no treino.
- `nao_sei` fica fora do treino e da métrica. Classe com menos de `min_treino`
  exemplos não é treinada e sai como "sem evidência" — nunca como zero.
- Métrica por classe E por câmera; média global não decide nada.
- Baselines no conjunto avaliado: classe majoritária e "só a câmera de origem".
  O modelo precisa superar o só-câmera por `folga_baseline` pontos de macro-F1.
- Classe com menos de `min_holdout` exemplos na câmera -> INVÁLIDO (não "aprovado").
- Erro da métrica de negócio: pessoas na(s) classe(s) produtiva(s) por câmera e hora.
- --holdout roda UMA vez: se a evidência já existe, recusa.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
EXTRATOR = RAIZ / "modelos" / "mobilenetv2-7.onnx"
VETORES = RAIZ / "dados" / "dataset" / "vetores"
CRITERIO = RAIZ / "config" / "criterio-atividade.json"
ENTRADA = 224
MEDIA = (0.485, 0.456, 0.406)
DESVIO = (0.229, 0.224, 0.225)


def log(m: str) -> None:
    print(f"[{datetime.now():%H:%M:%S}] {m}", flush=True)


def carregar_criterio(caminho: Path = CRITERIO) -> dict:
    if not caminho.exists():
        sys.exit(f"sem critério: copie config/criterio-atividade.example.json para {caminho.name} "
                 "e preencha ANTES de rotular.")
    cr = json.loads(caminho.read_text(encoding="utf-8"))
    for k in ("classes", "limiares", "min_treino", "min_holdout", "folga_baseline", "classes_produtivas"):
        if k not in cr:
            sys.exit(f"critério sem a chave '{k}'")
    return cr


def veredito_camera(f1_por_cls: dict, macro: float, baseline_cam: float, classes: list[str],
                    limiares: dict, min_holdout: int, folga: float, holdout: bool) -> tuple[str, list[str]]:
    """Decide APROVADA / REPROVADA / INVALIDO para uma câmera. Função pura (testada)."""
    veredito, motivos = "APROVADA", []
    for cl in classes:
        n = f1_por_cls[cl]["n"]
        if n == 0:
            continue
        if holdout and n < min_holdout:
            veredito = "INVALIDO"
            motivos.append(f"{cl}: {n} < {min_holdout} exemplos")
            continue
        if f1_por_cls[cl]["f1"] < limiares[cl]:
            if veredito != "INVALIDO":
                veredito = "REPROVADA"
            motivos.append(f"{cl}: F1 {f1_por_cls[cl]['f1']:.2f} < {limiares[cl]:.2f}")
    if veredito == "APROVADA" and macro < baseline_cam + folga:
        veredito = "REPROVADA"
        motivos.append(f"macro-F1 {macro:.1f} não supera só-câmera {baseline_cam:.1f} + {folga:.0f}")
    return veredito, motivos


def carregar_rotulos(dia: str) -> list[dict]:
    p = RAIZ / "dados" / "dataset" / "rotulos" / f"rotulos-{dia}.csv"
    if not p.exists():
        sys.exit(f"sem rótulos para {dia}: {p}")
    out = []
    for r in csv.DictReader(open(p, encoding="utf-8-sig")):
        img = RAIZ / "dados" / "dataset" / "recortes" / dia / r["arquivo_recorte"]
        if img.exists():
            r["dia"], r["img"] = dia, img
            r["alt_i"] = int(r["alt"]) if r.get("alt") else 0
            out.append(r)
    return out


def vetorizar(cv2, np, rede, dados: list[dict], dia: str) -> list:
    """Extrator congelado; cache por dia (o vetor de um recorte não muda)."""
    VETORES.mkdir(parents=True, exist_ok=True)
    cache = VETORES / f"{dia}.npz"
    feitos: dict = {}
    if cache.exists():
        z = np.load(cache, allow_pickle=False)
        feitos = {k: z[k] for k in z.files}
    novos, vets = 0, []
    media, desvio = np.array(MEDIA, np.float32), np.array(DESVIO, np.float32)
    for d in dados:
        k = d["id"]
        if k not in feitos:
            img = cv2.imread(str(d["img"]))
            if img is None:
                vets.append(None)
                continue
            img = cv2.cvtColor(cv2.resize(img, (ENTRADA, ENTRADA)), cv2.COLOR_BGR2RGB).astype(np.float32) / 255.0
            rede.setInput(((img - media) / desvio).transpose(2, 0, 1)[None, ...])
            feitos[k] = rede.forward().flatten().astype(np.float32)
            novos += 1
        vets.append(feitos[k])
    if novos:
        np.savez_compressed(cache, **feitos)
        log(f"  {dia}: {novos} vetores novos")
    return vets


def main() -> int:
    ap = argparse.ArgumentParser(description="Treina e mede o classificador de atividade.")
    ap.add_argument("--treino", required=True, help="dias de treino AAAA-MM-DD separados por vírgula")
    ap.add_argument("--avaliar", required=True, help="dia inteiro de avaliação")
    ap.add_argument("--holdout", action="store_true", help="medição oficial: roda UMA vez")
    args = ap.parse_args()

    import cv2
    import numpy as np
    from sklearn.linear_model import LogisticRegression
    from sklearn.metrics import confusion_matrix, f1_score, precision_recall_fscore_support

    cr = carregar_criterio()
    CLASSES, LIM = cr["classes"], cr["limiares"]
    dias_tr = [d.strip() for d in args.treino.split(",")]
    if args.avaliar in dias_tr:
        sys.exit("o dia avaliado não pode estar no treino")
    tag = f"atividade-{args.avaliar}" + ("-holdout" if args.holdout else "")
    saida = RAIZ / "docs" / "verificacao" / f"{tag}.json"
    if args.holdout and saida.exists():
        sys.exit(f"HOLDOUT já medido: {saida}. Não se mede duas vezes.")

    def f1s(y, p, cls):
        pr, rc, f, n = precision_recall_fscore_support(y, p, labels=cls, zero_division=0)
        return {c: {"precision": float(pr[i]), "recall": float(rc[i]), "f1": float(f[i]), "n": int(n[i])}
                for i, c in enumerate(cls)}

    def macro(y, p, cls):
        return 100 * f1_score(y, p, average="macro", labels=cls, zero_division=0)

    tr = [d for dia in dias_tr for d in carregar_rotulos(dia) if d["rotulo"] in CLASSES]
    av = [d for d in carregar_rotulos(args.avaliar) if d["rotulo"] in CLASSES]
    cont = Counter(d["rotulo"] for d in tr)
    cls_ok = [c for c in CLASSES if cont[c] >= cr["min_treino"]]
    sem_ev = {c: cont[c] for c in CLASSES if c not in cls_ok}
    log(f"treino {dias_tr}: {len(tr)} rótulos úteis {dict(cont)} · sem evidência: {sem_ev or '-'}")
    if len(cls_ok) < 2:
        sys.exit("menos de duas classes com exemplos suficientes no treino — nada a medir")
    tr = [d for d in tr if d["rotulo"] in cls_ok]
    av = [d for d in av if d["rotulo"] in cls_ok]
    if len(av) < 20 or len(tr) < 50:
        sys.exit("dados insuficientes para medir")

    rede = cv2.dnn.readNetFromONNX(str(EXTRATOR))
    Xtr, tr_ord = [], []
    for dia in dias_tr:
        sub = [d for d in tr if d["dia"] == dia]
        Xtr += vetorizar(cv2, np, rede, sub, dia)
        tr_ord += sub
    Xav = vetorizar(cv2, np, rede, av, args.avaliar)
    ok = [i for i, v in enumerate(Xtr) if v is not None]
    Xtr, tr_ord = np.stack([Xtr[i] for i in ok]), [tr_ord[i] for i in ok]
    ok = [i for i, v in enumerate(Xav) if v is not None]
    Xav, av = np.stack([Xav[i] for i in ok]), [av[i] for i in ok]
    ytr = np.array([d["rotulo"] for d in tr_ord])
    yav = np.array([d["rotulo"] for d in av])

    modelo = LogisticRegression(max_iter=3000, C=1.0, class_weight="balanced").fit(Xtr, ytr)
    pred = modelo.predict(Xav)

    maj = Counter(yav).most_common(1)[0][0]
    f1_maj = macro(yav, [maj] * len(yav), cls_ok)
    regra = {a: Counter(d["rotulo"] for d in av if d["camera"] == a).most_common(1)[0][0]
             for a in {d["camera"] for d in av}}
    f1_cam = macro(yav, [regra[d["camera"]] for d in av], cls_ok)
    f1_mod = macro(yav, pred, cls_ok)
    global_cls = f1s(yav, pred, cls_ok)
    matriz = confusion_matrix(yav, pred, labels=cls_ok).tolist()

    por_cam = {}
    for cam in sorted(regra):
        idx = [i for i, d in enumerate(av) if d["camera"] == cam]
        cls = f1s(yav[idx], pred[idx], cls_ok)
        b = macro(yav[idx], [regra[cam]] * len(idx), cls_ok)
        m = macro(yav[idx], pred[idx], cls_ok)
        v, mot = veredito_camera(cls, m, b, cls_ok, LIM, cr["min_holdout"], cr["folga_baseline"], args.holdout)
        por_cam[cam] = {"n": len(idx), "macro_f1": m, "baseline_camera": b, "classes": cls,
                        "veredito": v, "motivos": mot}

    faixas = {}
    for nome, lo, hi in (("< 100 px", 0, 100), ("100-150 px", 100, 150), (">= 150 px", 150, 10 ** 6)):
        idx = [i for i, d in enumerate(av) if lo <= d["alt_i"] < hi]
        if idx:
            faixas[nome] = {"n": len(idx), "macro_f1": macro(yav[idx], pred[idx], cls_ok)}

    prod = set(cr["classes_produtivas"])
    real, est = Counter(), Counter()
    for d, p in zip(av, pred):
        k = (d["camera"], d["ts"][11:13])
        real[k] += d["rotulo"] in prod
        est[k] += p in prod
    chaves = set(real) | set(est)
    mae = float(np.mean([abs(real[k] - est[k]) for k in chaves])) if chaves else 0.0

    resumo = {"data": datetime.now().isoformat(timespec="seconds"),
              "tipo": "holdout" if args.holdout else "validacao", "treino": dias_tr, "avaliacao": args.avaliar,
              "criterio": cr, "n_treino": int(len(ytr)), "n_avaliacao": int(len(yav)),
              "classes_treinadas": cls_ok, "classes_sem_evidencia": sem_ev,
              "baseline_majoritaria_macro_f1": f1_maj, "baseline_camera_macro_f1": f1_cam,
              "modelo_macro_f1": f1_mod, "por_classe": global_cls,
              "matriz_confusao": {"classes": cls_ok, "linhas_verdade": matriz},
              "por_camera": por_cam, "por_faixa_tamanho": faixas,
              "negocio_produtivos_por_camera_hora": {"mae": mae, "n_celulas": len(chaves)}}
    saida.parent.mkdir(parents=True, exist_ok=True)
    saida.write_text(json.dumps(resumo, ensure_ascii=False, indent=1), encoding="utf-8")

    L = [f"# Classificador de atividade — {'HOLDOUT' if args.holdout else 'validação'} em {args.avaliar}\n",
         f"Treino {', '.join(dias_tr)} ({len(ytr)}) · avaliação {args.avaliar} ({len(yav)}).\n",
         "| | macro-F1 |\n|---|---|",
         f"| classe majoritária | {f1_maj:.1f}% |\n| só a câmera de origem | {f1_cam:.1f}% |",
         f"| **modelo** | **{f1_mod:.1f}%** |\n| exigido | {f1_cam + cr['folga_baseline']:.1f}% |\n",
         "| classe | n | precision | recall | F1 | limiar |\n|---|---|---|---|---|---|"]
    L += [f"| {c} | {g['n']} | {g['precision']:.2f} | {g['recall']:.2f} | **{g['f1']:.2f}** | {LIM[c]:.2f} |"
          for c, g in global_cls.items()]
    L += ["\nMatriz de confusão (linha = verdade):\n", "| | " + " | ".join(cls_ok) + " |",
          "|---|" + "---|" * len(cls_ok)]
    L += [f"| **{c}** | " + " | ".join(map(str, lin)) + " |" for c, lin in zip(cls_ok, matriz)]
    L += ["\n| câmera | n | macro-F1 | só-câmera | veredito | motivos |\n|---|---|---|---|---|---|"]
    L += [f"| {a} | {v['n']} | {v['macro_f1']:.1f} | {v['baseline_camera']:.1f} | **{v['veredito']}** | "
          f"{'; '.join(v['motivos'])} |" for a, v in por_cam.items()]
    L += [f"\nErro da métrica de negócio (produtivos por câmera×hora): MAE **{mae:.2f}** em {len(chaves)} células.",
          "\nEstimativa de modelo; qualquer uso sobre pessoas exige revisão humana."]
    saida.with_suffix(".md").write_text("\n".join(L) + "\n", encoding="utf-8")

    print(f"\nmacro-F1 modelo {f1_mod:.1f}% · só-câmera {f1_cam:.1f}% · majoritária {f1_maj:.1f}%")
    for a, v in por_cam.items():
        print(f"  {a:<12} n={v['n']:<4} macro-F1 {v['macro_f1']:5.1f}  {v['veredito']}")
    print(f"evidência: {saida} e .md")
    return 0


if __name__ == "__main__":
    sys.exit(main())
