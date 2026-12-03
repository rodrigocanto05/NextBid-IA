# Consumidor do RabbitMQ: recebe os eventos bid.placed que a API do NextBid ja publica
# na exchange nextbid.events e classifica cada lance.
#
# A IA tem a sua propria fila (ia-fraude) ligada a exchange. O RabbitMQ entrega uma copia de
# cada evento a cada fila ligada, por isso a fila dos workers do NextBid nao e afetada.
#
# Garantias:
#   - ack manual so depois de guardar o resultado: se o servico morrer a meio, o lance
#     volta a ser entregue
#   - fila duravel: com a IA desligada os eventos ficam a espera e sao analisados quando voltar
#   - idempotencia: um lance ja analisado e ignorado (o RabbitMQ entrega "pelo menos uma vez")
#   - 2 instancias do servico consomem a mesma fila (o RabbitMQ reparte os lances entre elas):
#     se uma falhar, a outra continua e recebe os lances que a primeira nao confirmou

import json
import logging
import time
from datetime import datetime, timezone

import pika

import alertas
import bd
import detetor
from config import EXCHANGE, FILA, INSTANCIA, RABBITMQ_HOST, RABBITMQ_PASSWORD, RABBITMQ_USER

log = logging.getLogger("consumidor")

estado = {"rabbitmq": "desligado", "bd": "a ligar", "erros": 0}


def analisar(evento):
    dados = evento["data"]
    bid_id = int(dados["bid_id"])

    # Uma transacao por lance: os alertas e o registo da analise ficam gravados juntos, ou nada
    # fica (e a mensagem volta a fila).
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

        # atraso total: desde o lance ser gravado no NextBid ate estar classificado
        momento = datetime.fromisoformat(info["momento"])
        atraso_ms = (datetime.now(timezone.utc) - momento).total_seconds() * 1000

        if suspeito:
            alertas.criar_alerta(con, info, pontuacao, detetor.motivo(features), features)
            log.info("ALERTA lance %s (%s, %.0f EUR) pontuacao %.3f", bid_id, info["licitador"], info["valor"], pontuacao)

            # M3: o inicio de uma rajada parece um lance normal. Quando um lance e marcado por estar
            # muito perto do anterior, os lances anteriores desse utilizador no mesmo leilao
            # (ultimo minuto) tambem passam a alerta. Era 5 minutos, mas nos testes apanhou um lance
            # normal feito 84 s antes da rajada.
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
        # BD em baixo, failover, etc.: devolve a mensagem a fila e tenta mais tarde
        log.error("erro a analisar (volta a fila): %s", e)
        estado["erros"] += 1
        estado["bd"] = "erro"
        time.sleep(2)
        ch.basic_nack(method.delivery_tag, requeue=True)


def correr():
    cred = pika.PlainCredentials(RABBITMQ_USER, RABBITMQ_PASSWORD)
    params = pika.ConnectionParameters(
        host=RABBITMQ_HOST, credentials=cred, heartbeat=30,
        client_properties={"connection_name": f"ia-fraude ({INSTANCIA})"},
    )
    # BD no arranque: abre o pool e cria as tabelas do esquema "ia" (se ainda nao existirem).
    # Se o PostgreSQL ainda nao estiver pronto, tenta de novo ate conseguir.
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
            con = pika.BlockingConnection(params)
            ch = con.channel()
            # mesma declaracao que a API do NextBid faz (idempotente)
            ch.exchange_declare(EXCHANGE, "topic", durable=True)
            ch.queue_declare(FILA, durable=True, arguments={"x-queue-type": "quorum"})
            ch.queue_bind(FILA, EXCHANGE, routing_key="bid.placed")
            ch.basic_qos(prefetch_count=10)
            ch.basic_consume(FILA, ao_receber)
            estado["rabbitmq"] = "ligado"
            log.info("a consumir a fila %s (bid.placed)", FILA)
            ch.start_consuming()
        except Exception as e:
            estado["rabbitmq"] = "desligado"
            log.warning("RabbitMQ indisponivel (%s); nova tentativa em 5 s", e)
            time.sleep(5)
