# Calculo das features de cada lance.
# So usa informacao disponivel no momento do lance (lances anteriores),
# para poder ser reutilizado mais tarde no NextBid.

import numpy as np
import pandas as pd

FEATURES = [
    "seg_desde_meu_lance_anterior",  # rajadas
    "incremento_pct",                # saltos e incrementos minimos
    "meus_lances_neste_leilao",      # rajadas
    "meus_leiloes_neste_vendedor",   # shill bidding (M3: leiloes diferentes, nao lances)
    "idade_conta_dias",              # contas novas
]


# M3 (v2.1): no primeiro lance de um utilizador num leilao nao ha "lance anterior". Antes usavamos o
# tempo desde a abertura do leilao, mas num leilao acabado de criar isso dava poucos segundos e o
# lance parecia uma rajada. Agora o primeiro lance leva sempre este valor fixo (1 dia).
PRIMEIRO_LANCE_SEG = 86400


def escala_log(x):
    # M3: o tempo entre lances vai de 1 segundo a varios dias. Com a escala original, os cortes
    # aleatorios do Isolation Forest quase nunca caem entre 0 e 60 s e as rajadas passavam.
    # Em escala logaritmica 5 s, 1 min, 1 h e 1 dia ficam igualmente espacados.
    x = x.copy()
    x["seg_desde_meu_lance_anterior"] = np.log1p(x["seg_desde_meu_lance_anterior"])
    return x


def calcular_features(df):
    df = df.sort_values("momento").reset_index(drop=True)

    # tempo desde o ultimo lance do mesmo utilizador no mesmo leilao (primeiro lance: valor fixo)
    df["seg_desde_meu_lance_anterior"] = (
        df.groupby(["id_leilao", "licitador"])["momento"].diff()
        .dt.total_seconds().fillna(PRIMEIRO_LANCE_SEG)
    )
    df["incremento_pct"] = (df["valor"] - df["preco_antes"]) / df["preco_antes"] * 100
    df["meus_lances_neste_leilao"] = df.groupby(["id_leilao", "licitador"]).cumcount() + 1
    # M3: em quantos OUTROS leiloes deste vendedor ja licitei. Antes contavamos lances, mas numa
    # guerra de licitacao um utilizador normal faz varios lances no mesmo leilao e parecia shill.
    primeiro = ~df.duplicated(["licitador", "id_leilao"])
    df["meus_leiloes_neste_vendedor"] = (
        primeiro.groupby([df["licitador"], df["vendedor"]]).cumsum() - 1
    ).clip(lower=0)
    return df


if __name__ == "__main__":
    df = pd.read_csv("dados/lances.csv", parse_dates=["momento", "abertura"])
    df = calcular_features(df)
    print(df.groupby("tipo")[FEATURES].median().round(1).T.to_string())
