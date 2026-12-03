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

import json
import logging
import time
from datetime import datetime, timezone

import pika

import alertas
import bd
import detetor
from config import EXCHANGE, FILA, RABBITMQ_HOST, RABBITMQ_PASSWORD, RABBITMQ_USER

log = logging.getLogger("consumidor")

estado = {"rabbitmq": "desligado", "bd": "a ligar", "erros": 0}
_con_bd = None


def ligacao_bd():
    global _con_bd
    if _con_bd is None or _con_bd.closed:
        _con_bd = bd.ligar()
        estado["bd"] = "ligado"
    return _con_bd


def analisar(evento):
    dados = evento["data"]
    bid_id = int(dados["bid_id"])
    if alertas.ja_analisado(bid_id):
        return

    t0 = time.perf_counter()
    con = ligacao_bd()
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
        alertas.criar_alerta(info, pontuacao, detetor.motivo(features), features)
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
                alertas.criar_alerta(ant, pontuacao, "inicio de uma rajada de lances", {}, "rajada (retroativo)")

    alertas.guardar_analise(bid_id, evento.get("id"), pontuacao, suspeito, atraso_ms, analise_ms)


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
        global _con_bd
        _con_bd = None
        time.sleep(2)
        ch.basic_nack(method.delivery_tag, requeue=True)


def correr():
    cred = pika.PlainCredentials(RABBITMQ_USER, RABBITMQ_PASSWORD)
    params = pika.ConnectionParameters(
        host=RABBITMQ_HOST, credentials=cred, heartbeat=30,
        client_properties={"connection_name": "ia-fraude"},
    )
    # liga logo a BD no arranque, para o painel mostrar o estado real
    try:
        ligacao_bd()
    except Exception as e:
        estado["bd"] = "erro"
        log.warning("PostgreSQL indisponivel no arranque (%s)", e)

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
