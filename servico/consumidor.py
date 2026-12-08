# Le os eventos bid.placed da fila ia-fraude e classifica cada lance.
# O ack so e enviado depois de guardar o resultado. Um lance repetido e ignorado.

import json
import logging
import random
import time
from datetime import datetime, timezone

import pika

import alertas
import bd
import detetor
from config import EXCHANGE, FILA, INSTANCIA, RABBITMQ_HOSTS, RABBITMQ_PASSWORD, RABBITMQ_USER

log = logging.getLogger("consumidor")
# o pika escreve um traceback por cada no que falha; os nossos avisos chegam
logging.getLogger("pika").setLevel(logging.CRITICAL)

estado = {"rabbitmq": "desligado", "no_rabbitmq": None, "bd": "a ligar", "erros": 0}


def analisar(evento):
    dados = evento["data"]
    bid_id = int(dados["bid_id"])

    # uma transacao por lance
    with bd.pool.connection() as con, con.transaction():
        estado["bd"] = "ligado"
        if alertas.ja_analisado(con, bid_id):
            return

        t0 = time.perf_counter()
        features, info = bd.features_do_lance(con, bid_id)
        if features is None:
            log.warning("lance %s nao encontrado na BD", bid_id)
            return

        pontuacao, suspeito = detetor.avaliar_lance(features)
        analise_ms = (time.perf_counter() - t0) * 1000

        # atraso desde o lance ser gravado
        momento = datetime.fromisoformat(info["momento"])
        atraso_ms = (datetime.now(timezone.utc) - momento).total_seconds() * 1000

        if suspeito:
            alertas.criar_alerta(con, info, pontuacao, detetor.motivo(features), features)
            log.info("ALERTA lance %s (%s, %.0f EUR) pontuacao %.3f", bid_id, info["licitador"], info["valor"], pontuacao)

            # se for uma rajada, os lances anteriores desse utilizador no ultimo minuto tambem passam a alerta
            if features["seg_desde_meu_lance_anterior"] < 60 and features["meus_lances_neste_leilao"] > 1:
                for ant_id, ant_valor, ant_momento in bd.lances_anteriores(
                    con, info["leilao_id"], info["licitador_id"], bid_id, momento
                ):
                    ant = dict(info, bid_id=ant_id, valor=float(ant_valor), momento=ant_momento.isoformat())
                    alertas.criar_alerta(con, ant, pontuacao, "inicio de uma rajada de lances", {}, "rajada (retroativo)")

        alertas.guardar_analise(con, bid_id, evento.get("id"), pontuacao, suspeito, atraso_ms, analise_ms)


def ao_receber(ch, method, props, body):
    try:
        evento = json.loads(body)
        if evento.get("type") == "bid.placed":
            analisar(evento)
        ch.basic_ack(method.delivery_tag)
    except (ValueError, KeyError) as e:
        # mensagem invalida: nao vale a pena tentar outra vez
        log.error("mensagem invalida: %s", e)
        estado["erros"] += 1
        ch.basic_ack(method.delivery_tag)
    except Exception as e:
        # BD em baixo ou failover: a mensagem volta para a fila
        log.error("erro a analisar (volta a fila): %s", e)
        estado["erros"] += 1
        estado["bd"] = "erro"
        time.sleep(2)
        ch.basic_nack(method.delivery_tag, requeue=True)


def ligar_rabbitmq(cred):
    # tenta os nos do cluster, a comecar num ao calhas (para as 2 instancias nao irem ao mesmo)
    i = random.randrange(len(RABBITMQ_HOSTS))
    ordem = RABBITMQ_HOSTS[i:] + RABBITMQ_HOSTS[:i]
    erros = []
    for host in ordem:
        params = pika.ConnectionParameters(
            host=host, credentials=cred, heartbeat=30, connection_attempts=1,
            socket_timeout=3, blocked_connection_timeout=30,
            client_properties={"connection_name": f"ia-fraude ({INSTANCIA})"},
        )
        try:
            return pika.BlockingConnection(params), host
        except Exception as e:
            erros.append(f"{host}: {e.__class__.__name__}")
    raise ConnectionError("; ".join(erros))


def correr():
    cred = pika.PlainCredentials(RABBITMQ_USER, RABBITMQ_PASSWORD)
    # abre a ligacao a BD e cria as tabelas (tenta ate conseguir)
    bd.abrir()
    while True:
        try:
            alertas.criar_esquema()
            estado["bd"] = "ligado"
            break
        except Exception as e:
            estado["bd"] = "erro"
            log.warning("PostgreSQL indisponivel no arranque (%s); nova tentativa em 5 s", e)
            time.sleep(5)

    while True:
        try:
            con, host = ligar_rabbitmq(cred)
            ch = con.channel()
            # mesma declaracao que a API do NextBid faz (idempotente)
            ch.exchange_declare(EXCHANGE, "topic", durable=True)
            ch.queue_declare(FILA, durable=True, arguments={"x-queue-type": "quorum"})
            ch.queue_bind(FILA, EXCHANGE, routing_key="bid.placed")
            ch.basic_qos(prefetch_count=10)
            ch.basic_consume(FILA, ao_receber)
            estado["rabbitmq"] = "ligado"
            estado["no_rabbitmq"] = host
            log.info("a consumir a fila %s (bid.placed) no no %s", FILA, host)
            ch.start_consuming()
        except Exception as e:
            perdida = estado["rabbitmq"] == "ligado"
            estado["rabbitmq"] = "desligado"
            if perdida:
                # perdeu a ligacao a um no: tenta logo os outros
                log.warning("ligacao ao RabbitMQ (%s) perdida (%s); a tentar outro no", estado["no_rabbitmq"], e)
                time.sleep(0.5)
            else:
                log.warning("RabbitMQ indisponivel (%s); nova tentativa em 5 s", e)
                time.sleep(5)
