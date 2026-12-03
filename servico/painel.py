# Painel web da IA (porta 8090): alertas de fraude e revisao pelo administrador.
#   GET  /                     pagina com o resumo e a lista de alertas
#   GET  /api/resumo           numeros gerais (lances analisados, alertas, tempos)
#   GET  /api/alertas          lista de alertas (?estado=pendente|fraude|falso_alarme)
#   POST /api/alertas/<id>     muda o estado de um alerta {"estado": "fraude"}
#   GET  /api/saude            estado das ligacoes (RabbitMQ, BD)

from flask import Flask, jsonify, request

import alertas
from consumidor import estado

app = Flask(__name__)
ESTADOS = {"pendente", "fraude", "falso_alarme"}


@app.get("/api/resumo")
def api_resumo():
    return jsonify(alertas.resumo())


@app.get("/api/alertas")
def api_alertas():
    return jsonify(alertas.listar_alertas(request.args.get("estado")))


@app.post("/api/alertas/<int:alerta_id>")
def api_mudar(alerta_id):
    novo = (request.get_json(silent=True) or {}).get("estado")
    if novo not in ESTADOS:
        return jsonify({"erro": "estado invalido"}), 400
    if not alertas.mudar_estado(alerta_id, novo):
        return jsonify({"erro": "alerta nao existe"}), 404
    return jsonify({"ok": True})


@app.get("/api/saude")
def api_saude():
    ok = estado["rabbitmq"] == "ligado"
    return jsonify({"servico": "ia-fraude", **estado}), (200 if ok else 503)


PAGINA = """<!doctype html>
<html lang="pt"><head><meta charset="utf-8"><title>NextBid - IA de deteção de fraude</title>
<style>
 body{font-family:system-ui,sans-serif;margin:24px;background:#f6f6f4;color:#222}
 h1{font-size:22px;margin:0 0 4px} .sub{color:#666;margin-bottom:18px}
 .cards{display:flex;gap:12px;flex-wrap:wrap;margin-bottom:18px}
 .card{background:#fff;border:1px solid #ddd;border-radius:8px;padding:10px 14px;min-width:130px}
 .card b{display:block;font-size:22px} .card span{color:#666;font-size:13px}
 table{border-collapse:collapse;width:100%;background:#fff;font-size:14px}
 th,td{border-bottom:1px solid #e5e5e5;padding:7px 8px;text-align:left;vertical-align:top}
 th{background:#efefec} .pendente{color:#b26b00} .fraude{color:#c0392b;font-weight:600} .falso_alarme{color:#2a7a2a}
 button{margin-right:4px;cursor:pointer} .ok{color:#2a7a2a} .mal{color:#c0392b}
</style></head><body>
<h1>NextBid · Deteção de lances fraudulentos</h1>
<div class="sub">Serviço ia-fraude (Isolation Forest) · RabbitMQ: <span id="rmq">?</span> · PostgreSQL: <span id="pg">?</span></div>
<div class="cards" id="cards"></div>
<table><thead><tr><th>#</th><th>Lance</th><th>Leilão</th><th>Licitador</th><th>Valor</th><th>Pontuação</th>
<th>Motivo</th><th>Origem</th><th>Estado</th><th>Revisão</th></tr></thead><tbody id="linhas"></tbody></table>
<script>
const card=(v,t)=>`<div class="card"><b>${v??'-'}</b><span>${t}</span></div>`;
async function rever(id,estado){await fetch('/api/alertas/'+id,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({estado})});carregar();}
async function carregar(){
  const s=await (await fetch('/api/saude')).json();
  for(const k of ['rmq','pg']){const v=k=='rmq'?s.rabbitmq:s.bd;const e=document.getElementById(k);e.textContent=v;e.className=v=='ligado'?'ok':'mal';}
  const r=await (await fetch('/api/resumo')).json();
  document.getElementById('cards').innerHTML=card(r.lances_analisados,'lances analisados')+card(r.alertas,'alertas')+
    card(r.pendentes,'por rever')+card(r.confirmados_fraude,'fraude confirmada')+card(r.falsos_alarmes,'falsos alarmes')+
    card(r.precisao_revista==null?null:Math.round(r.precisao_revista*100)+'%','precisão (revista)')+
    card(r.atraso_medio_ms==null?null:r.atraso_medio_ms+' ms','atraso médio');
  const a=await (await fetch('/api/alertas')).json();
  document.getElementById('linhas').innerHTML=a.map(x=>`<tr><td>${x.id}</td><td>#${x.bid_id}</td><td>#${x.leilao_id} ${x.leilao}</td>
   <td>${x.licitador} (#${x.licitador_id})</td><td>${x.valor} €</td><td>${x.pontuacao.toFixed(3)}</td><td>${x.motivo}</td>
   <td>${x.origem}</td><td class="${x.estado}">${x.estado.replace('_',' ')}</td>
   <td><button onclick="rever(${x.id},'fraude')">Fraude</button><button onclick="rever(${x.id},'falso_alarme')">Falso alarme</button></td></tr>`).join('');
}
carregar();setInterval(carregar,3000);
</script></body></html>"""


@app.get("/")
def pagina():
    return PAGINA
