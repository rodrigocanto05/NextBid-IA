# Acesso ao PostgreSQL do NextBid.
#   - leitura das tabelas do NextBid (bid, product, users): so SELECT, e so as colunas que o
#     utilizador da IA (nextbid_ia, migracao 003 do NextBid) tem autorizacao para ler
#   - os resultados da IA ficam no esquema proprio "ia" (ver alertas.py), na mesma base de dados
#     replicada: sobrevivem a falha de uma instancia da IA e a um failover do PostgreSQL
#
# Calcula as 5 features de um lance a partir das tabelas bid, product e users,
# usando apenas os lances anteriores a esse lance (igual ao modelo/features.py).

import psycopg
from psycopg.conninfo import make_conninfo
from psycopg_pool import ConnectionPool

from config import DB_HOSTS, DB_NAME, DB_USER, DB_PASSWORD
from features import PRIMEIRO_LANCE_SEG

# Varios hosts: o libpq tenta um a um e fica com o principal (read-write), por isso continua a
# funcionar depois de um failover do PostgreSQL. O pool verifica cada ligacao antes de a usar
# (check) e substitui as que morreram com o antigo principal.
pool = ConnectionPool(
    make_conninfo(host=DB_HOSTS, dbname=DB_NAME, user=DB_USER, password=DB_PASSWORD,
                  target_session_attrs="read-write", connect_timeout=3,
                  application_name="ia-fraude"),
    kwargs={"autocommit": True},
    min_size=1, max_size=6, open=False,
    check=ConnectionPool.check_connection,
    reconnect_timeout=3600,
)


def abrir():
    pool.open(wait=False)


SQL_LANCE = """
select b.bid_id, b.bid_prd_id, b.bid_usr_id, b.bid_amount, b.bid_created_at,
       p.prd_name, p.prd_usr_id as vendedor_id, p.prd_start_price, p.prd_created_at,
       u.usr_name, u.usr_created_at,
       -- ultimo lance do mesmo utilizador neste leilao, antes deste
       (select max(b2.bid_created_at) from bid b2
         where b2.bid_prd_id = b.bid_prd_id and b2.bid_usr_id = b.bid_usr_id
           and b2.bid_id < b.bid_id) as meu_lance_anterior,
       -- preco do leilao antes deste lance
       (select max(b3.bid_amount) from bid b3
         where b3.bid_prd_id = b.bid_prd_id and b3.bid_id < b.bid_id) as preco_antes,
       -- lances meus neste leilao (contando com este)
       (select count(*) from bid b4
         where b4.bid_prd_id = b.bid_prd_id and b4.bid_usr_id = b.bid_usr_id
           and b4.bid_id <= b.bid_id) as meus_lances_neste_leilao,
       -- outros leiloes do mesmo vendedor onde ja licitei antes deste lance
       (select count(distinct b5.bid_prd_id) from bid b5 join product p5 on p5.prd_id = b5.bid_prd_id
         where b5.bid_usr_id = b.bid_usr_id and p5.prd_usr_id = p.prd_usr_id
           and b5.bid_prd_id <> b.bid_prd_id and b5.bid_id < b.bid_id) as meus_leiloes_neste_vendedor
  from bid b
  join product p on p.prd_id = b.bid_prd_id
  join users u on u.usr_id = b.bid_usr_id
 where b.bid_id = %s
"""

# lances anteriores do mesmo utilizador no mesmo leilao (para marcar o inicio de uma rajada)
SQL_ANTERIORES = """
select bid_id, bid_amount, bid_created_at from bid
 where bid_prd_id = %s and bid_usr_id = %s and bid_id < %s
   and bid_created_at > %s - interval '1 minute'
 order by bid_id desc
"""


def features_do_lance(con, bid_id):
    with con.cursor(row_factory=psycopg.rows.dict_row) as cur:
        cur.execute(SQL_LANCE, (bid_id,))
        r = cur.fetchone()
    if r is None:
        return None, None

    momento = r["bid_created_at"]
    anterior = r["meu_lance_anterior"]
    preco_antes = float(r["preco_antes"] or r["prd_start_price"])
    valor = float(r["bid_amount"])

    features = {
        # primeiro lance deste utilizador neste leilao: valor fixo (ver modelo/features.py)
        "seg_desde_meu_lance_anterior": (
            max(0.0, (momento - anterior).total_seconds()) if anterior else PRIMEIRO_LANCE_SEG
        ),
        "incremento_pct": (valor - preco_antes) / preco_antes * 100,
        "meus_lances_neste_leilao": int(r["meus_lances_neste_leilao"]),
        "meus_leiloes_neste_vendedor": int(r["meus_leiloes_neste_vendedor"]),
        "idade_conta_dias": max(0.0, (momento - r["usr_created_at"]).total_seconds() / 86400),
    }
    info = {
        "bid_id": r["bid_id"], "leilao_id": r["bid_prd_id"], "leilao": r["prd_name"],
        "licitador_id": r["bid_usr_id"], "licitador": r["usr_name"],
        "vendedor_id": r["vendedor_id"], "valor": valor, "momento": momento.isoformat(),
    }
    return features, info


def lances_anteriores(con, leilao_id, licitador_id, bid_id, momento):
    with con.cursor() as cur:
        cur.execute(SQL_ANTERIORES, (leilao_id, licitador_id, bid_id, momento))
        return cur.fetchall()
