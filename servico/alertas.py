# Resultados da IA, guardados no PostgreSQL do NextBid, no esquema proprio "ia".
#   ia.lances_analisados - todos os lances que a IA analisou (pontuacao, tempos, instancia)
#   ia.alertas           - lances marcados como suspeitos, com o estado da revisao do administrador
#
# Antes ficavam numa base de dados SQLite dentro do contentor (um so no, sem replicacao). Agora:
#   - ficam replicados nos 3 nos do PostgreSQL e sobrevivem a um failover;
#   - as 2 instancias do servico partilham os mesmos resultados (qualquer uma serve o painel);
#   - o utilizador da IA so escreve aqui: as tabelas do NextBid continuam so de leitura.

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from bd import pool
from config import INSTANCIA

ESQUEMA = """
create table if not exists ia.lances_analisados (
    bid_id        integer primary key,
    evento_id     bigint,
    pontuacao     double precision not null,
    suspeito      boolean not null,
    atraso_ms     double precision,   -- desde o lance ser aceite ate a IA o classificar
    analise_ms    double precision,   -- so o calculo das features + modelo
    instancia     text,               -- que instancia do servico analisou o lance
    analisado_em  timestamptz not null default now()
);
create table if not exists ia.alertas (
    id            bigint generated always as identity primary key,
    bid_id        integer not null unique,
    leilao_id     integer,
    leilao        text,
    licitador_id  integer,
    licitador     text,
    valor         numeric(10,2),
    pontuacao     double precision,
    motivo        text,
    features      jsonb,
    origem        text,               -- 'modelo' ou 'rajada (retroativo)'
    estado        text not null default 'pendente'
                  check (estado in ('pendente', 'fraude', 'falso_alarme')),
    momento_lance timestamptz,
    criado_em     timestamptz not null default now(),
    revisto_em    timestamptz,
    revisto_por   integer             -- usr_id do administrador que reviu
);
create index if not exists idx_alertas_estado on ia.alertas (estado, id desc);
"""


def criar_esquema():
    # As 2 instancias arrancam ao mesmo tempo: o lock evita que criem as tabelas em simultaneo
    with pool.connection() as con, con.transaction():
        con.execute("select pg_advisory_xact_lock(hashtext('ia-fraude.esquema'))")
        con.execute(ESQUEMA)


def ja_analisado(con, bid_id):
    return con.execute("select 1 from ia.lances_analisados where bid_id = %s", (bid_id,)).fetchone() is not None


def guardar_analise(con, bid_id, evento_id, pontuacao, suspeito, atraso_ms, analise_ms):
    # on conflict: o RabbitMQ entrega "pelo menos uma vez"; um lance repetido nao duplica nada
    con.execute(
        """insert into ia.lances_analisados
               (bid_id, evento_id, pontuacao, suspeito, atraso_ms, analise_ms, instancia)
           values (%s, %s, %s, %s, %s, %s, %s)
           on conflict (bid_id) do nothing""",
        (bid_id, evento_id, pontuacao, suspeito, atraso_ms, analise_ms, INSTANCIA),
    )


def criar_alerta(con, info, pontuacao, motivo, features, origem="modelo"):
    con.execute(
        """insert into ia.alertas (bid_id, leilao_id, leilao, licitador_id, licitador, valor,
                                   pontuacao, motivo, features, origem, momento_lance)
           values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
           on conflict (bid_id) do nothing""",
        (info["bid_id"], info["leilao_id"], info["leilao"], info["licitador_id"], info["licitador"],
         info["valor"], pontuacao, motivo, Jsonb(features), origem, info["momento"]),
    )


def listar_alertas(estado=None, limite=200):
    sql = """select id, bid_id, leilao_id, leilao, licitador_id, licitador, valor::float as valor,
                    pontuacao, motivo, features, origem, estado, momento_lance, criado_em,
                    revisto_em, revisto_por
               from ia.alertas"""
    args = []
    if estado:
        sql += " where estado = %s"
        args.append(estado)
    sql += " order by id desc limit %s"
    args.append(limite)
    with pool.connection() as con, con.cursor(row_factory=dict_row) as cur:
        linhas = cur.execute(sql, args).fetchall()
    for r in linhas:
        for k in ("momento_lance", "criado_em", "revisto_em"):
            if r[k] is not None:
                r[k] = r[k].isoformat()
    return linhas


def mudar_estado(alerta_id, estado, admin_id):
    with pool.connection() as con:
        cur = con.execute(
            "update ia.alertas set estado = %s, revisto_em = now(), revisto_por = %s where id = %s",
            (estado, admin_id, alerta_id),
        )
        return cur.rowcount == 1


def resumo():
    with pool.connection() as con, con.cursor(row_factory=dict_row) as cur:
        a = cur.execute(
            """select count(*) as n, count(*) filter (where suspeito) as s,
                      avg(atraso_ms) as atraso, avg(analise_ms) as analise,
                      max(analisado_em) as ultimo, count(distinct instancia) as instancias
                 from ia.lances_analisados"""
        ).fetchone()
        estados = {r["estado"]: r["n"] for r in cur.execute(
            "select estado, count(*) as n from ia.alertas group by estado").fetchall()}
    fraude = estados.get("fraude", 0)
    falso = estados.get("falso_alarme", 0)
    return {
        "lances_analisados": a["n"],
        "lances_suspeitos": a["s"],
        "alertas": sum(estados.values()),
        "pendentes": estados.get("pendente", 0),
        "confirmados_fraude": fraude,
        "falsos_alarmes": falso,
        # precisao real, segundo a revisao dos administradores
        "precisao_revista": round(fraude / (fraude + falso), 3) if fraude + falso else None,
        "atraso_medio_ms": round(a["atraso"], 1) if a["atraso"] is not None else None,
        "analise_media_ms": round(a["analise"], 1) if a["analise"] is not None else None,
        "ultimo_lance_analisado": a["ultimo"].isoformat() if a["ultimo"] else None,
        "instancias": a["instancias"],
    }

