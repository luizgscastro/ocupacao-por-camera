"""gerar_tela_rotulagem.py — gera uma página HTML local para rotular os recortes do dia.

Uma tecla por decisão, a cena inteira ao lado do recorte, progresso salvo no
navegador a cada clique, e exportação de CSV com a procedência de cada rótulo.

Decisões embutidas (docs/METODO.md):
* **"não sei" é classe de primeira linha.** Forçar escolha em imagem ambígua gera
  chute, e o modelo aprende o chute. Recorte duvidoso fica fora do treino.
* **A cena aparece junto do recorte** — o recorte isolado muitas vezes não decide.
* **Procedência viaja com o rótulo** — câmera e hora permitem o split por câmera e dia.

A página é ARQUIVO LOCAL com imagem de pessoa: não publicar, não subir para nuvem.

Uso:
    python scripts/gerar_tela_rotulagem.py --dia 2026-01-15
    python scripts/gerar_tela_rotulagem.py --dia 2026-01-15 --classes trabalhando,parado,circulando
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
CLASSES_PADRAO = "trabalhando,parado,circulando"
CORES = ["#1b7f3b", "#c45a00", "#1f5fbf", "#7a3fb0", "#8a6d00", "#a3123a"]

PAGINA = """<!doctype html><html lang="pt-BR"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Rotulagem %(dia)s</title>
<style>
:root{--ink:#1d1d1f;--bg:#f4f4f2;--card:#fff;--rule:#c9c9c9;--muted:#5f5f5f}
*{box-sizing:border-box;margin:0;padding:0}
body{background:var(--bg);color:var(--ink);font:15px/1.45 Inter,system-ui,sans-serif;padding:16px}
h1{font-size:1.3rem}
.topo{display:flex;justify-content:space-between;gap:16px;flex-wrap:wrap;align-items:baseline}
.barra{height:6px;background:var(--rule);margin:10px 0 14px}.barra i{display:block;height:100%%;background:var(--ink);width:0}
.palco{display:grid;grid-template-columns:minmax(260px,340px) 1fr;gap:16px;align-items:start}
@media(max-width:760px){.palco{grid-template-columns:1fr}}
.card{background:var(--card);border:1px solid var(--rule);padding:12px}
img{width:100%%;display:block;background:#000}
#recorte{min-height:280px;object-fit:contain}
.meta{color:var(--muted);font-size:.9rem;margin-top:8px}
.botoes{display:flex;gap:8px;flex-wrap:wrap;margin-top:12px}
button{font:600 .95rem Inter,system-ui,sans-serif;padding:10px 12px;border:2px solid currentColor;background:#fff;cursor:pointer}
button.sel{color:#fff!important}
.nav{display:flex;gap:8px;margin-top:10px;flex-wrap:wrap}.nav button{color:var(--muted);border-width:1px}
.fita{display:flex;gap:3px;flex-wrap:wrap;margin-top:12px;max-height:90px;overflow:auto}
.fita i{width:11px;height:11px;background:var(--rule);cursor:pointer}.fita i.cur{outline:2px solid var(--ink)}
.aviso{border-left:4px solid var(--ink);background:#fff;padding:8px 12px;margin-top:12px;font-size:.9rem}
kbd{background:var(--ink);color:#fff;padding:0 5px;font-size:.8rem}
</style></head><body>
<div class="topo"><h1>Rotulagem — %(dia)s</h1><span id="prog"></span></div>
<div class="barra"><i id="pb"></i></div>
<div class="palco">
 <div class="card"><img id="recorte" alt="recorte da pessoa"><div class="meta" id="meta"></div>
  <div class="botoes" id="botoes"></div>
  <div class="nav"><button onclick="vai(-1)">← anterior</button><button onclick="vai(1)">próximo →</button>
   <button onclick="proxSem()">próximo sem rótulo</button><button onclick="baixar()">baixar CSV</button></div>
  <p class="meta">Teclas <kbd>1</kbd>…<kbd>%(n)s</kbd> julgam e avançam · <kbd>←</kbd><kbd>→</kbd> navegam · <kbd>S</kbd> baixa o CSV.</p></div>
 <div class="card"><b>Cena inteira — a pessoa é a nº <span id="pn"></span></b><img id="cena" alt="cena com pessoas numeradas" style="margin-top:8px">
  <div class="fita" id="fita"></div>
  <div class="aviso"><b>Na dúvida, "não sei".</b> Rótulo chutado é pior que rótulo faltando: o modelo aprende o chute e a métrica não acusa.</div></div>
</div>
<script>
const D = %(dados)s, C = %(classes)s, COR = %(cores)s, CHAVE = "rotulos-%(dia)s";
let i = 0, R = {}; try { R = JSON.parse(localStorage.getItem(CHAVE) || "{}"); } catch (e) {}
const salva = () => { try { localStorage.setItem(CHAVE, JSON.stringify(R)); } catch (e) {} };
document.getElementById("botoes").innerHTML = C.map((c, k) =>
  `<button data-v="${k+1}" style="color:${COR[k]}" onclick="marca(${k+1})">${k+1} · ${c.replace("_"," ")}</button>`).join("");
function pinta(){
  const d = D[i]; if (!d) return;
  recorte.src = d.rec; cena.src = d.cena; pn.textContent = d.pn;
  meta.innerHTML = `<b>${d.area}</b> · ${d.hora} · pessoa ${d.pn} de ${d.ncena} · conf ${d.conf}<br>${d.id}`;
  document.querySelectorAll("#botoes button").forEach(b => { const s = R[d.id] === +b.dataset.v;
    b.classList.toggle("sel", s); b.style.background = s ? COR[b.dataset.v-1] : "#fff"; });
  [...fita.children].forEach((c, k) => { c.style.background = R[D[k].id] ? COR[R[D[k].id]-1] : ""; c.className = k === i ? "cur" : ""; });
  const n = Object.keys(R).length;
  pb.style.width = (100 * n / D.length) + "%%";
  prog.textContent = `${n} de ${D.length} · ` + C.map((c, k) => `${Object.values(R).filter(v => v === k+1).length} ${c}`).join(" · ");
}
function marca(v){ R[D[i].id] = v; salva(); if (i < D.length - 1) i++; pinta(); }
function vai(d){ i = Math.max(0, Math.min(D.length - 1, i + d)); pinta(); }
function proxSem(){ let k = D.findIndex((d, j) => j > i && !R[d.id]); if (k < 0) k = D.findIndex(d => !R[d.id]); if (k >= 0) i = k; pinta(); }
function baixar(){
  const cab = ["id","ts","camera","area","pessoa_n","alt","conf","arquivo_recorte","rotulo"];
  const L = [cab.join(",")].concat(D.filter(d => R[d.id]).map(d =>
    [d.id, d.ts, d.camera, d.area, d.pn, d.alt, d.conf, d.rec.split("/").pop(), C[R[d.id]-1]].join(",")));
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([L.join("\\n")], {type: "text/csv"}));
  a.download = "rotulos-%(dia)s.csv"; a.click();
}
document.addEventListener("keydown", e => {
  if (/^[1-9]$/.test(e.key) && +e.key <= C.length) marca(+e.key);
  else if (e.key === "ArrowRight") vai(1); else if (e.key === "ArrowLeft") vai(-1);
  else if (e.key.toLowerCase() === "s") baixar();
});
D.forEach((d, k) => { const t = document.createElement("i"); t.onclick = () => { i = k; pinta(); }; fita.appendChild(t); });
proxSem();
</script></body></html>"""


def main() -> int:
    ap = argparse.ArgumentParser(description="Gera a tela local de rotulagem.")
    ap.add_argument("--dia", required=True, help="AAAA-MM-DD")
    ap.add_argument("--classes", default=CLASSES_PADRAO,
                    help="classes separadas por vírgula; 'nao_sei' é acrescentada sempre por último")
    args = ap.parse_args()
    classes = [x.strip() for x in args.classes.split(",") if x.strip() and x.strip() != "nao_sei"] + ["nao_sei"]
    if len(classes) > 9:
        sys.exit("no máximo 8 classes + nao_sei (uma tecla cada)")
    base = RAIZ / "dados" / "dataset"
    csv_path = base / "recortes" / f"procedencia-{args.dia}.csv"
    if not csv_path.exists():
        sys.exit(f"não achei {csv_path}")
    dados = []
    with csv_path.open(encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            if not r.get("arquivo_recorte"):
                continue   # linha só de posição, sem imagem
            dados.append({"id": r["id"], "ts": r["ts"], "hora": r["ts"][11:16], "camera": r["camera"],
                          "area": r["area"], "pn": r["pessoa_n"], "ncena": r["n_pessoas_cena"],
                          "conf": r["conf"], "alt": r["alt"],
                          "rec": f"recortes/{args.dia}/{r['arquivo_recorte']}",
                          "cena": f"bruto/{args.dia}/{r['arquivo_cena']}"})
    dados.sort(key=lambda d: (d["ts"], d["camera"], int(d["pn"])))
    destino = base / f"rotular-{args.dia}.html"
    destino.write_text(PAGINA % {
        "dia": args.dia, "n": len(classes), "dados": json.dumps(dados, ensure_ascii=False),
        "classes": json.dumps(classes, ensure_ascii=False),
        "cores": json.dumps(CORES[:len(classes) - 1] + ["#555555"])}, encoding="utf-8")
    print(f"Tela: {destino}\n{len(dados)} recortes · classes: {', '.join(classes)}")
    print("Ao terminar, salve o CSV baixado em dados/dataset/rotulos/rotulos-<dia>.csv")
    print("ARQUIVO LOCAL com imagem de pessoa — não publicar, não subir para nuvem.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
