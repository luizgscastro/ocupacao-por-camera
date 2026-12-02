"""gerar_editor_zonas.py — gera um editor HTML local para desenhar as zonas de cada câmera.

Por que zonas mudam o resultado
-------------------------------
Sem zona, toda pessoa detectada entra na conta. Dois erros aparecem logo:
* **zona morta** — corredor é passagem; quem está ali vai ou volta. Contar infla
  exatamente o número que o gestor vai olhar;
* **isolamento** — área bloqueada (fita zebrada); presença ali é exceção.
Uma regra geométrica resolve de graça o que o classificador teria de aprender
pela imagem — e ele aprenderia pelo fundo da câmera, o atalho errado.

Vigência é obrigatória: o JSON exportado nasce com data. Redesenhar um polígono
torna os números de antes e depois incomparáveis — a data diz qual desenho valeu.
Coordenadas normalizadas (0–1) sobrevivem a troca de resolução.

Uso:
    python scripts/capturar_referencia.py
    python scripts/gerar_editor_zonas.py
    # abrir config/rois/editor-zonas.html, desenhar, baixar o JSON
    # salvar como config/rois/zonas-AAAA-MM-DD.json
"""

from __future__ import annotations

import argparse
import base64
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import comum as c  # noqa: E402

REF = c.PASTA_ZONAS / "referencia"

TIPOS = [
    {"id": "posto", "rotulo": "Posto de trabalho", "cor": "#1b7f3b",
     "ajuda": "Onde se produz. Pessoa aqui conta como ocupação."},
    {"id": "zona_morta", "rotulo": "Zona morta", "cor": "#8c8c8c",
     "ajuda": "Passagem, corredor. Pessoa e movimento aqui NÃO contam."},
    {"id": "isolamento", "rotulo": "Isolamento", "cor": "#c45a00",
     "ajuda": "Área bloqueada. Presença aqui é exceção, registrada à parte."},
]

PAGINA = """<!doctype html><html lang="pt-BR"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Editor de zonas</title>
<style>
:root{--ink:#1d1d1f;--bg:#f4f4f2;--card:#fff;--rule:#c9c9c9;--muted:#5f5f5f}
*{box-sizing:border-box;margin:0;padding:0}
body{background:var(--bg);color:var(--ink);font:15px/1.45 Inter,system-ui,sans-serif;padding:16px}
h1{font-size:1.3rem}h2{font-size:.95rem;margin-bottom:8px;color:var(--muted);text-transform:uppercase;letter-spacing:.05em}
.linha{display:flex;gap:10px;align-items:center;flex-wrap:wrap;margin:12px 0}
select,input,button{font:inherit;padding:7px 10px;border:1px solid var(--rule);background:#fff}
button{font-weight:600;border:2px solid var(--ink);cursor:pointer}button:disabled{opacity:.4}
.palco{display:grid;grid-template-columns:1fr 320px;gap:14px;align-items:start}
@media(max-width:860px){.palco{grid-template-columns:1fr}}
.card{background:var(--card);border:1px solid var(--rule);padding:12px}
canvas{width:100%;display:block;cursor:crosshair;background:#000}
.tipo{display:flex;gap:8px;padding:8px;border:1px solid var(--rule);margin-bottom:6px;cursor:pointer}
.tipo.sel{border:2px solid var(--ink)}.tipo s{width:14px;height:14px;flex:0 0 14px;margin-top:3px}
.tipo span{display:block;font-size:.85rem;color:var(--muted)}
ul{list-style:none}li{display:flex;justify-content:space-between;gap:8px;padding:6px 0;border-bottom:1px solid #eee}
.dica{font-size:.87rem;color:var(--muted);margin-top:8px}kbd{background:var(--ink);color:#fff;padding:0 5px}
</style></head><body>
<h1>Editor de zonas</h1>
<div class="linha"><select id="cam" onchange="trocaCam()"></select>
 <button onclick="fechar()" id="bf" disabled>Fechar polígono</button>
 <button onclick="desfazer()" id="bd" disabled>Desfazer ponto</button>
 <button onclick="exportar()">Baixar JSON</button>
 <label>carregar JSON <input type="file" accept=".json" onchange="importar(this)"></label></div>
<div class="palco"><div class="card"><canvas id="cv"></canvas>
 <p class="dica">Clique em cada canto. Com 3+ pontos, <kbd>Enter</kbd> fecha · <kbd>Esc</kbd> cancela · <kbd>Ctrl+Z</kbd> desfaz.</p></div>
 <div><div class="card"><h2>Tipo da próxima zona</h2><div id="tipos"></div>
  <input id="nome" placeholder="Nome (ex.: bancada 3)" style="width:100%;margin-top:6px"></div>
 <div class="card" style="margin-top:12px"><h2>Zonas desta câmera</h2><ul id="lista"></ul></div></div></div>
<script>
const CAMS = @@CAMS@@, TIPOS = @@TIPOS@@, CHAVE = "zonas-v1";
let Z = {}; try { Z = JSON.parse(localStorage.getItem(CHAVE) || "{}"); } catch (e) {}
let cam = CAMS[0].id, tipo = TIPOS[0].id, pts = [], img = new Image();
const cv = document.getElementById("cv"), cx = cv.getContext("2d");
const salva = () => { try { localStorage.setItem(CHAVE, JSON.stringify(Z)); } catch (e) {} };
const cor = t => (TIPOS.find(x => x.id === t) || {}).cor || "#000";
function desenha(){
  if (!img.naturalWidth) return;
  cv.width = img.naturalWidth; cv.height = img.naturalHeight; cx.drawImage(img, 0, 0);
  for (const z of (Z[cam] || [])) traca(z.pontos, cor(z.tipo), z.nome, true);
  if (pts.length) traca(pts, cor(tipo), "", false);
}
function traca(p, c, rot, fechado){
  cx.lineWidth = 3; cx.strokeStyle = c; cx.fillStyle = c + "44"; cx.beginPath();
  p.forEach((q, i) => { const x = q[0]*cv.width, y = q[1]*cv.height; i ? cx.lineTo(x, y) : cx.moveTo(x, y); });
  if (fechado) { cx.closePath(); cx.fill(); } cx.stroke(); cx.fillStyle = c;
  p.forEach(q => cx.fillRect(q[0]*cv.width - 5, q[1]*cv.height - 5, 10, 10));
  if (rot) { const x = p[0][0]*cv.width, y = p[0][1]*cv.height; cx.font = "bold 26px system-ui";
    cx.fillStyle = "#000"; cx.fillRect(x, y - 32, cx.measureText(rot).width + 16, 34);
    cx.fillStyle = "#fff"; cx.fillText(rot, x + 8, y - 8); }
}
cv.addEventListener("click", e => { const r = cv.getBoundingClientRect();
  pts.push([(e.clientX - r.left)/r.width, (e.clientY - r.top)/r.height]); botoes(); desenha(); });
function botoes(){ bf.disabled = pts.length < 3; bd.disabled = !pts.length; }
function desfazer(){ pts.pop(); botoes(); desenha(); }
function fechar(){
  if (pts.length < 3) return;
  const n = nome.value.trim() || (TIPOS.find(t => t.id === tipo).rotulo + " " + ((Z[cam]||[]).length + 1));
  (Z[cam] = Z[cam] || []).push({tipo, nome: n, pontos: pts}); pts = []; nome.value = "";
  salva(); botoes(); desenha(); lista();
}
function apaga(i){ Z[cam].splice(i, 1); salva(); desenha(); lista(); }
function lista(){ const zs = Z[cam] || [];
  document.getElementById("lista").innerHTML = zs.length ? zs.map((z, i) =>
    `<li><span><b style="color:${cor(z.tipo)}">●</b> ${z.nome} · ${z.tipo}</span><button onclick="apaga(${i})">apagar</button></li>`).join("")
    : "<li>Nenhuma zona ainda.</li>"; }
function trocaCam(){ cam = document.getElementById("cam").value; pts = [];
  img = new Image(); img.onload = desenha; img.src = CAMS.find(x => x.id === cam).img; botoes(); lista(); }
function importar(inp){ const f = inp.files[0]; if (!f) return; const r = new FileReader();
  r.onload = () => { try { const d = JSON.parse(r.result);
    for (const c of (d.cameras || [])) if (c.id && Array.isArray(c.zonas)) Z[c.id] = c.zonas;
    salva(); desenha(); lista(); } catch (e) { alert("JSON inválido: " + e); } inp.value = ""; };
  r.readAsText(f); }
function exportar(){
  const s = {versao: 1, vigencia_inicio: new Date().toISOString().slice(0, 10),
    observacao: "coordenadas normalizadas 0-1 sobre o quadro de referência",
    cameras: CAMS.map(c => ({id: c.id, area: c.area, zonas: Z[c.id] || []}))};
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([JSON.stringify(s, null, 2)], {type: "application/json"}));
  a.download = "zonas-" + s.vigencia_inicio + ".json"; a.click();
}
document.addEventListener("keydown", e => { if (e.target.tagName === "INPUT") return;
  if (e.key === "Enter") fechar(); else if (e.key === "Escape") { pts = []; botoes(); desenha(); }
  else if (e.ctrlKey && e.key === "z") desfazer(); });
document.getElementById("cam").innerHTML = CAMS.map(c => `<option value="${c.id}">${c.area}</option>`).join("");
document.getElementById("tipos").innerHTML = TIPOS.map(t =>
  `<div class="tipo${t.id === tipo ? " sel" : ""}" data-t="${t.id}"><s style="background:${t.cor}"></s><div><b>${t.rotulo}</b><span>${t.ajuda}</span></div></div>`).join("");
document.querySelectorAll(".tipo").forEach(el => el.onclick = () => { tipo = el.dataset.t;
  document.querySelectorAll(".tipo").forEach(x => x.classList.toggle("sel", x === el)); desenha(); });
trocaCam();
</script></body></html>"""


def main() -> int:
    argparse.ArgumentParser(description="Gera o editor de zonas.").parse_args()
    cams = []
    for cam in c.carregar_cameras(so_ativas=False):
        p = REF / f"{cam['id']}.jpg"
        if not p.exists():
            print(f"  aviso: sem referência para {cam['id']} — rode scripts/capturar_referencia.py")
            continue
        cams.append({"id": cam["id"], "area": cam.get("area", cam["id"]),
                     "img": "data:image/jpeg;base64," + base64.b64encode(p.read_bytes()).decode()})
    if not cams:
        sys.exit("nenhuma câmera com quadro de referência")
    destino = c.PASTA_ZONAS / "editor-zonas.html"
    destino.write_text(PAGINA.replace("@@CAMS@@", json.dumps(cams, ensure_ascii=False))
                       .replace("@@TIPOS@@", json.dumps(TIPOS, ensure_ascii=False)), encoding="utf-8")
    print(f"Editor: {destino} ({len(cams)} câmeras). Contém os quadros de referência — não versionar.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
