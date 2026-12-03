# Guarda os resultados da IA numa base de dados SQLite propria (nao mexe na BD do NextBid).
#   lances_analisados - todos os lances que a IA analisou (pontuacao, tempos)
#   alertas           - lances marcados como suspeitos, com o estado da revisao do administrador

import json
import sqlite3
import threading
from datetime import datetime, timezone

from config import ALERTAS_DB

_lock = threading.Lock()
_con = sqlite3.connect(ALERTAS_DB, check_same_thread=False)
_con.row_factory = sqlite3.Row
_con.execute("pragma journal_mode=wal")
_con.executescript("""
create table if not exists lances_analisados (
    bid_id        integer primary key,
    evento_id     integer,
    pontuacao     real,
    suspeito      integer,
    atraso_ms     real,      -- desde o lance ser aceite ate a IA o classificar
    analise_ms    real,      -- so o calculo das features + modelo
    analisado_em  text
);
create table if not exists alertas (
    id            integer primary key autoincrement,
    bid_id        integer unique,
    leilao_id     integer,
    leilao        text,
    licitador_id  integer,
    licitador     text,
    valor         real,
    pontuacao     real,
    motivo        text,
    features      text,
    origem        text,      -- 'modelo' ou 'rajada (retroativo)'
    estado        text default 'pendente',   -- pendente / fraude / falso_alarme
    momento_lance text,
    criado_em     text,
    revisto_em    text
);
""")


def agora():
    return datetime.now(timezone.utc).isoformat()


def ja_analisado(bid_id):
    with _lock:
        return _con.execute("select 1 from lances_analisados where bid_id = ?", (bid_id,)).fetchone() is not None


def guardar_analise(bid_id, evento_id, pontuacao, suspeito, atraso_ms, analise_ms):
    with _lock, _con:
        _con.execute(
            "insert or ignore into lances_analisados values (?, ?, ?, ?, ?, ?, ?)",
            (bid_id, evento_id, pontuacao, int(suspeito), atraso_ms, analise_ms, agora()),
        )


def criar_alerta(info, pontuacao, motivo, features, origem="modelo"):
    with _lock, _con:
        _con.execute(
            """insert or ignore into alertas (bid_id, leilao_id, leilao, licitador_id, licitador, valor,
                   pontuacao, motivo, features, origem, momento_lance, criado_em)
               values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (info["bid_id"], info["leilao_id"], info["leilao"], info["licitador_id"], info["licitador"],
             info["valor"], pontuacao, motivo, json.dumps(features), origem, info["momento"], agora()),
        )


def listar_alertas(estado=None, limite=200):
    sql = "select * from alertas"
    args = ()
    if estado:
        sql += " where estado = ?"
        args = (estado,)
    sql += " order by id desc limit ?"
    with _lock:
        return [dict(r) for r in _con.execute(sql, args + (limite,))]


def mudar_estado(alerta_id, estado):
    with _lock, _con:
        cur = _con.execute("update alertas set estado = ?, revisto_em = ? where id = ?", (estado, agora(), alerta_id))
        return cur.rowcount == 1


def resumo():
    with _lock:
        a = _con.execute("""select count(*) n, sum(suspeito) s, avg(atraso_ms) atraso, avg(analise_ms) analise,
                                   max(analisado_em) ultimo from lances_analisados""").fetchone()
        estados = dict(_con.execute("select estado, count(*) from alertas group by estado").fetchall())
    fraude = estados.get("fraude", 0)
    falso = estados.get("falso_alarme", 0)
    return {
        "lances_analisados": a["n"],
        "lances_suspeitos": a["s"] or 0,
        "alertas": sum(estados.values()),
        "pendentes": estados.get("pendente", 0),
        "confirmados_fraude": fraude,
        "falsos_alarmes": falso,
        # precisao real, segundo a revisao dos administradores
        "precisao_revista": round(fraude / (fraude + falso), 3) if fraude + falso else None,
        "atraso_medio_ms": round(a["atraso"], 1) if a["atraso"] is not None else None,
        "analise_media_ms": round(a["analise"], 1) if a["analise"] is not None else None,
        "ultimo_lance_analisado": a["ultimo"],
    }
