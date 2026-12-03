# Painel web da IA: alertas de fraude e revisao pelo administrador.
#
# Abre-se pelo Nginx do NextBid, em HTTPS: https://localhost:8080/ia/ (ou 8081). O servico nao
# publica nenhuma porta no computador; so os Nginx lhe chegam, pela rede interna do Docker.
#
# So administradores do NextBid: a pagina usa o token da sessao do site (mesma origem) e cada
# pedido a /api/* e validado aqui como na API do NextBid (assinatura do JWT, versao do token,
# logout e papel 'admin').
#
#   GET  /                     pagina com o resumo e a lista de alertas
#   GET  /api/resumo           numeros gerais (lances analisados, alertas, tempos)       [admin]
#   GET  /api/alertas          lista de alertas (?estado=pendente|fraude|falso_alarme)   [admin]
#   POST /api/alertas/<id>     muda o estado de um alerta {"estado": "fraude"}           [admin]
#   GET  /api/saude            estado das ligacoes (RabbitMQ, BD), sem dados             [publico]

from functools import wraps

import jwt
from flask import Flask, g, jsonify, request

import alertas
from bd import pool
from config import INSTANCIA, JWT_SECRET
from consumidor import estado

app = Flask(__name__)
ESTADOS = {"pendente", "fraude", "falso_alarme"}


def _erro(codigo, mensagem):
    return jsonify({"erro": mensagem}), codigo


def so_admin(f):
    @wraps(f)
    def verificar(*args, **kwargs):
        # sem segredo, qualquer pessoa podia assinar um token: nesse caso o painel fica fechado
        if len(JWT_SECRET) < 32:
            return _erro(503, "JWT_SECRET em falta no .env da IA (tem de ser o mesmo do NextBid).")
        cab = request.headers.get("Authorization", "")
        if not cab.lower().startswith("bearer "):
            return _erro(401, "Inicia sessao no NextBid com uma conta de administrador.")
        try:
            p = jwt.decode(cab[7:].strip(), JWT_SECRET, algorithms=["HS256"])
        except jwt.PyJWTError:
            return _erro(401, "Sessao invalida ou expirada. Inicia sessao novamente.")
        # um "desafio" do login com 2FA (typ) nao e uma sessao
        if p.get("typ"):
            return _erro(401, "Sessao invalida.")

        with pool.connection() as con:
            r = con.execute(
                """select u.usr_role, u.usr_token_version,
                          exists (select 1 from revoked_token t where t.rvk_jti = %s) as revogado
                     from users u where u.usr_id = %s""",
                (str(p.get("jti") or ""), int(p.get("sub") or 0)),
            ).fetchone()
        if r is None or r[2] or r[1] != p.get("tv"):
            return _erro(401, "Sessao invalida ou terminada. Inicia sessao novamente.")
        if r[0] != "admin":
            return _erro(403, "O painel da IA e so para administradores.")
        g.admin_id = int(p["sub"])
        return f(*args, **kwargs)

    return verificar


@app.get("/api/resumo")
@so_admin
def api_resumo():
    return jsonify(alertas.resumo())


@app.get("/api/alertas")
@so_admin
def api_alertas():
    filtro = request.args.get("estado")
    if filtro and filtro not in ESTADOS:
        return _erro(400, "estado invalido")
    return jsonify(alertas.listar_alertas(filtro))


@app.post("/api/alertas/<int:alerta_id>")
@so_admin
def api_mudar(alerta_id):
    novo = (request.get_json(silent=True) or {}).get("estado")
    if novo not in ESTADOS:
        return _erro(400, "estado invalido")
    if not alertas.mudar_estado(alerta_id, novo, g.admin_id):
        return _erro(404, "alerta nao existe")
    return jsonify({"ok": True})


@app.get("/api/saude")
def api_saude():
    ok = estado["rabbitmq"] == "ligado"
    return jsonify({"servico": "ia-fraude", "instancia": INSTANCIA, **estado}), (200 if ok else 503)


# Os enderecos da pagina sao relativos (api/...), porque ela e servida em /ia/ pelo Nginx.
# Todo o texto que vem da base de dados passa por esc() antes de entrar no HTML: nomes de leiloes
# e de utilizadores sao escritos por qualquer pessoa e nao podem injetar codigo no painel.
PAGINA = """<!doctype html>
<html lang="pt"><head><meta charset="utf-8"><title>NextBid - IA de deteção de fraude</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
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
 #aviso{display:none;background:#fff;border:1px solid #e0b4b4;border-radius:8px;padding:14px 16px;margin-bottom:18px}
</style></head><body>
<h1>NextBid · Deteção de lances fraudulentos</h1>
<div class="sub">Serviço ia-fraude (Isolation Forest) · RabbitMQ: <span id="rmq">?</span> · PostgreSQL: <span id="pg">?</span>
 · instância que respondeu: <span id="inst">?</span></div>
<div id="aviso"></div>
<div id="conteudo">
<div class="cards" id="cards"></div>
<table><thead><tr><th>#</th><th>Lance</th><th>Leilão</th><th>Licitador</th><th>Valor</th><th>Pontuação</th>
<th>Motivo</th><th>Origem</th><th>Estado</th><th>Revisão</th></tr></thead><tbody id="linhas"></tbody></table>
</div>
<script>
const LOGIN='/frontend/html/auth/Login.html';
const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const card=(v,t)=>`<div class="card"><b>${esc(v??'-')}</b><span>${esc(t)}</span></div>`;
let parado=false;

function token(){try{return localStorage.getItem('token');}catch(e){return null;}}

function aviso(msg){
  parado=true;
  document.getElementById('conteudo').style.display='none';
  const a=document.getElementById('aviso');
  a.style.display='block';
  a.innerHTML=esc(msg)+' <a href="'+LOGIN+'">Iniciar sessão</a>';
}

async function api(url,opcoes={}){
  const t=token();
  if(!t){aviso('O painel da IA é só para administradores. Inicia sessão no NextBid com uma conta de administrador.');throw new Error('sem sessao');}
  opcoes.headers=Object.assign({'Authorization':'Bearer '+t},opcoes.headers||{});
  const r=await fetch(url,opcoes);
  if(r.status===401||r.status===403){const d=await r.json().catch(()=>({}));aviso(d.erro||'Sem permissão.');throw new Error('sem permissao');}
  if(!r.ok)throw new Error('HTTP '+r.status);
  return r.json();
}

async function rever(id,estado){
  await api('api/alertas/'+Number(id),{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({estado})});
  carregar();
}

async function carregar(){
  if(parado)return;
  try{
    const s=await (await fetch('api/saude')).json();
    for(const k of ['rmq','pg']){const v=k=='rmq'?s.rabbitmq:s.bd;const e=document.getElementById(k);e.textContent=v;e.className=v=='ligado'?'ok':'mal';}
    document.getElementById('inst').textContent=s.instancia||'?';
  }catch(e){}
  try{
    const r=await api('api/resumo');
    document.getElementById('cards').innerHTML=card(r.lances_analisados,'lances analisados')+card(r.alertas,'alertas')+
      card(r.pendentes,'por rever')+card(r.confirmados_fraude,'fraude confirmada')+card(r.falsos_alarmes,'falsos alarmes')+
      card(r.precisao_revista==null?null:Math.round(r.precisao_revista*100)+'%','precisão (revista)')+
      card(r.atraso_medio_ms==null?null:r.atraso_medio_ms+' ms','atraso médio')+
      card(r.instancias,'instâncias da IA');
    const a=await api('api/alertas');
    document.getElementById('linhas').innerHTML=a.map(x=>`<tr><td>${esc(x.id)}</td><td>#${esc(x.bid_id)}</td>
     <td>#${esc(x.leilao_id)} ${esc(x.leilao)}</td><td>${esc(x.licitador)} (#${esc(x.licitador_id)})</td>
     <td>${esc(x.valor)} €</td><td>${esc(Number(x.pontuacao).toFixed(3))}</td><td>${esc(x.motivo)}</td>
     <td>${esc(x.origem)}</td><td class="${esc(x.estado)}">${esc(String(x.estado).replace('_',' '))}</td>
     <td><button onclick="rever(${Number(x.id)},'fraude')">Fraude</button><button onclick="rever(${Number(x.id)},'falso_alarme')">Falso alarme</button></td></tr>`).join('');
  }catch(e){}
}
carregar();setInterval(carregar,3000);
</script></body></html>"""


@app.get("/")
def pagina():
    return PAGINA
