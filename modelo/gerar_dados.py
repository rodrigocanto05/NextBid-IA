# Gera lances sinteticos para treinar e testar o modelo.
# A maioria dos lances e normal; sao injetados 3 tipos de fraude:
#   shill  - conta associada ao vendedor que licita para subir o preco
#   rajada - bot que faz varios lances seguidos em poucos segundos
#   salto  - lance muito acima do preco atual, feito por conta nova
# A coluna "fraude" so e usada na avaliacao, nunca no treino.
#
# Versao 2 (Milestone 3): ajustada a realidade do NextBid
#   - contas normais mais recentes (plataforma nova): 85% entre 7 e 120 dias, 15% com menos de 7
#   - lances em euros inteiros, como na API (o lance tem de subir pelo menos 1 euro)
#   - comunidade mais pequena (80 licitadores, 30 vendedores), por isso e normal o mesmo
#     licitador aparecer em varios leiloes do mesmo vendedor
#   - "guerras de licitacao": metade dos lances normais vem de quem ja licitou no leilao
#   v2.1 (depois dos testes no NextBid):
#   - precos de 5 EUR a 15 000 EUR (antes so ate 500), porque ha leiloes caros (carros, casas)
#   - 30% dos lances normais sobem o minimo (+1 EUR a +1%), como fazem muitos utilizadores reais

import os

import numpy as np
import pandas as pd

SEED = 42
N_LEILOES = 400
N_VENDEDORES = 30
N_LICITADORES = 80
N_SHILL = 5
N_BOTS = 8

rng = np.random.default_rng(SEED)
inicio = pd.Timestamp("2026-09-01")

idade_conta = {}
licitadores = [f"u{i}" for i in range(N_LICITADORES)]
for u in licitadores:
    if rng.random() < 0.85:
        idade_conta[u] = int(rng.integers(7, 121))
    else:
        idade_conta[u] = int(rng.integers(0, 7))

vendedores = [f"v{i}" for i in range(N_VENDEDORES)]

conta_shill = {}
for v in rng.choice(vendedores, N_SHILL, replace=False):
    conta_shill[v] = f"shill_{v}"
    idade_conta[f"shill_{v}"] = int(rng.integers(1, 20))

bots = [f"bot{i}" for i in range(N_BOTS)]
for b in bots:
    idade_conta[b] = int(rng.integers(1, 60))

linhas = []
for leilao in range(N_LEILOES):
    vendedor = rng.choice(vendedores)
    r = rng.random()
    if r < 0.70:
        preco_base = int(rng.integers(5, 501))
    elif r < 0.95:
        preco_base = int(rng.integers(500, 3001))
    else:
        preco_base = int(rng.integers(3000, 15001))
    abertura = inicio + pd.Timedelta(hours=float(rng.uniform(0, 60 * 24)))
    duracao = pd.Timedelta(days=float(rng.uniform(1, 7)))

    eventos = []  # (momento, licitador, tipo)

    # lances normais, mais frequentes perto do fim
    participantes = []
    for _ in range(int(rng.poisson(8)) + 1):
        momento = abertura + duracao * float(rng.beta(2, 1))
        if participantes and rng.random() < 0.5:
            licitador = rng.choice(participantes)
        else:
            licitador = rng.choice(licitadores)
            participantes.append(licitador)
        eventos.append((momento, licitador, "normal"))

    if vendedor in conta_shill and rng.random() < 0.6:
        for _ in range(int(rng.integers(2, 6))):
            momento = abertura + duracao * float(rng.uniform(0.1, 0.9))
            eventos.append((momento, conta_shill[vendedor], "shill"))

    if rng.random() < 0.08:
        bot = rng.choice(bots)
        momento = abertura + duracao * float(rng.uniform(0.5, 0.99))
        for _ in range(int(rng.integers(4, 9))):
            momento += pd.Timedelta(seconds=float(rng.uniform(1, 8)))
            eventos.append((momento, bot, "rajada"))

    if rng.random() < 0.04:
        conta = f"novo{leilao}"
        idade_conta[conta] = int(rng.integers(0, 5))
        momento = abertura + duracao * float(rng.uniform(0.2, 0.9))
        eventos.append((momento, conta, "salto"))

    eventos.sort(key=lambda e: e[0])
    preco = preco_base

    for momento, licitador, tipo in eventos:
        if tipo == "normal":
            # 30% sobem o minimo, os outros entre 2% e 15%
            inc = rng.uniform(0, 0.01) if rng.random() < 0.3 else rng.uniform(0.02, 0.15)
        elif tipo == "shill":
            inc = rng.uniform(0.01, 0.03)
        elif tipo == "rajada":
            inc = rng.uniform(0.005, 0.02)
        else:
            inc = rng.uniform(2, 9)

        valor = max(preco + 1, int(round(preco * (1 + inc))))
        linhas.append({
            "id_lance": len(linhas),
            "id_leilao": leilao,
            "vendedor": vendedor,
            "licitador": licitador,
            "momento": momento.round("s"),
            "abertura": abertura.round("s"),
            "valor": valor,
            "preco_antes": preco,
            "idade_conta_dias": idade_conta[licitador],
            "fraude": int(tipo != "normal"),
            "tipo": tipo,
        })
        preco = valor

df = pd.DataFrame(linhas)
os.makedirs("dados", exist_ok=True)
df.to_csv("dados/lances.csv", index=False)

print(f"{len(df)} lances gerados em {N_LEILOES} leiloes -> dados/lances.csv")
print(df["tipo"].value_counts().to_string())
print(f"fraude: {df['fraude'].mean():.1%}")
