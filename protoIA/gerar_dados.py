# Gera lances sinteticos para treinar e testar o modelo.
# A maioria dos lances e normal; sao injetados 3 tipos de fraude:
#   shill  - conta associada ao vendedor que licita para subir o preco
#   rajada - bot que faz varios lances seguidos em poucos segundos
#   salto  - lance muito acima do preco atual, feito por conta nova
# A coluna "fraude" so e usada na avaliacao, nunca no treino.

import numpy as np
import pandas as pd

SEED = 42
N_LEILOES = 400
N_VENDEDORES = 60
N_LICITADORES = 300
N_SHILL = 10
N_BOTS = 8

rng = np.random.default_rng(SEED)
inicio = pd.Timestamp("2026-09-01")

idade_conta = {}
licitadores = [f"u{i}" for i in range(N_LICITADORES)]
for u in licitadores:
    idade_conta[u] = int(rng.integers(30, 1500))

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
    preco_base = round(float(rng.uniform(5, 500)), 2)
    abertura = inicio + pd.Timedelta(hours=float(rng.uniform(0, 60 * 24)))
    duracao = pd.Timedelta(days=float(rng.uniform(1, 7)))

    eventos = []  # (momento, licitador, tipo)

    # lances normais, mais frequentes perto do fim
    for _ in range(int(rng.poisson(8)) + 1):
        momento = abertura + duracao * float(rng.beta(2, 1))
        eventos.append((momento, rng.choice(licitadores), "normal"))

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
            inc = rng.uniform(0.02, 0.15)
        elif tipo == "shill":
            inc = rng.uniform(0.01, 0.03)
        elif tipo == "rajada":
            inc = rng.uniform(0.005, 0.02)
        else:
            inc = rng.uniform(2, 9)

        valor = round(preco * (1 + inc), 2)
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
df.to_csv("dados/lances.csv", index=False)

print(f"{len(df)} lances gerados em {N_LEILOES} leiloes -> dados/lances.csv")
print(df["tipo"].value_counts().to_string())
print(f"fraude: {df['fraude'].mean():.1%}")
