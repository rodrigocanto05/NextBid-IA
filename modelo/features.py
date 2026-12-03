# Features de cada lance (so com os lances anteriores).

import numpy as np
import pandas as pd

FEATURES = [
    "seg_desde_meu_lance_anterior",  # rajadas
    "incremento_pct",                # saltos e incrementos minimos
    "meus_lances_neste_leilao",      # rajadas
    "meus_leiloes_neste_vendedor",   # shill bidding
    "idade_conta_dias",              # contas novas
]


# primeiro lance num leilao: nao ha lance anterior, fica 1 dia
PRIMEIRO_LANCE_SEG = 86400


def escala_log(x):
    # escala log no tempo entre lances (senao as rajadas de poucos segundos passavam)
    x = x.copy()
    x["seg_desde_meu_lance_anterior"] = np.log1p(x["seg_desde_meu_lance_anterior"])
    return x


def calcular_features(df):
    df = df.sort_values("momento").reset_index(drop=True)

    # tempo desde o meu ultimo lance neste leilao
    df["seg_desde_meu_lance_anterior"] = (
        df.groupby(["id_leilao", "licitador"])["momento"].diff()
        .dt.total_seconds().fillna(PRIMEIRO_LANCE_SEG)
    )
    df["incremento_pct"] = (df["valor"] - df["preco_antes"]) / df["preco_antes"] * 100
    df["meus_lances_neste_leilao"] = df.groupby(["id_leilao", "licitador"]).cumcount() + 1
    # em quantos outros leiloes deste vendedor ja licitei
    primeiro = ~df.duplicated(["licitador", "id_leilao"])
    df["meus_leiloes_neste_vendedor"] = (
        primeiro.groupby([df["licitador"], df["vendedor"]]).cumsum() - 1
    ).clip(lower=0)
    return df


if __name__ == "__main__":
    df = pd.read_csv("dados/lances.csv", parse_dates=["momento", "abertura"])
    df = calcular_features(df)
    print(df.groupby("tipo")[FEATURES].median().round(1).T.to_string())
