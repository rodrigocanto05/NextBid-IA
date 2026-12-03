# Calculo das features de cada lance.
# So usa informacao disponivel no momento do lance (lances anteriores),
# para poder ser reutilizado mais tarde no NextBid.

import pandas as pd

FEATURES = [
    "seg_desde_meu_lance_anterior",  # rajadas
    "incremento_pct",                # saltos e incrementos minimos
    "meus_lances_neste_leilao",      # rajadas
    "meus_lances_neste_vendedor",    # shill bidding
    "idade_conta_dias",              # contas novas
]


def calcular_features(df):
    df = df.sort_values("momento").reset_index(drop=True)
    desde_abertura = (df["momento"] - df["abertura"]).dt.total_seconds()

    # tempo desde o ultimo lance do mesmo utilizador no mesmo leilao
    # (se for o primeiro, conta desde a abertura)
    df["seg_desde_meu_lance_anterior"] = (
        df.groupby(["id_leilao", "licitador"])["momento"].diff()
        .dt.total_seconds().fillna(desde_abertura)
    )
    df["incremento_pct"] = (df["valor"] - df["preco_antes"]) / df["preco_antes"] * 100
    df["meus_lances_neste_leilao"] = df.groupby(["id_leilao", "licitador"]).cumcount() + 1
    df["meus_lances_neste_vendedor"] = df.groupby(["licitador", "vendedor"]).cumcount()
    return df


if __name__ == "__main__":
    df = pd.read_csv("dados/lances.csv", parse_dates=["momento", "abertura"])
    df = calcular_features(df)
    print(df.groupby("tipo")[FEATURES].median().round(1).T.to_string())
