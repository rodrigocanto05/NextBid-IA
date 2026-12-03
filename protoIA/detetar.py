# Usa o modelo treinado para classificar lances novos.
# A funcao avaliar_lance() e a que sera chamada pelo NextBid
# quando a IA for integrada (ex: consumidor da fila de lances no RabbitMQ).

import joblib
import pandas as pd

from features import FEATURES

modelo = joblib.load("modelo/isolation_forest.joblib")


def avaliar_lance(lance):
    x = pd.DataFrame([lance])[FEATURES]
    pontuacao = float(-modelo.score_samples(x)[0])
    suspeito = bool(modelo.predict(x)[0] == -1)
    return pontuacao, suspeito


if __name__ == "__main__":
    exemplos = {
        "lance normal": {
            "seg_desde_meu_lance_anterior": 200000, "incremento_pct": 8,
            "meus_lances_neste_leilao": 1, "meus_lances_neste_vendedor": 0,
            "idade_conta_dias": 700,
        },
        "shill bidding": {
            "seg_desde_meu_lance_anterior": 40000, "incremento_pct": 1.5,
            "meus_lances_neste_leilao": 3, "meus_lances_neste_vendedor": 12,
            "idade_conta_dias": 4,
        },
        "rajada (4o lance)": {
            "seg_desde_meu_lance_anterior": 3, "incremento_pct": 1,
            "meus_lances_neste_leilao": 4, "meus_lances_neste_vendedor": 3,
            "idade_conta_dias": 30,
        },
        "salto absurdo": {
            "seg_desde_meu_lance_anterior": 150000, "incremento_pct": 600,
            "meus_lances_neste_leilao": 1, "meus_lances_neste_vendedor": 0,
            "idade_conta_dias": 1,
        },
    }

    for nome, lance in exemplos.items():
        pontuacao, suspeito = avaliar_lance(lance)
        estado = "SUSPEITO" if suspeito else "normal"
        print(f"{nome:20s} pontuacao={pontuacao:.3f}  -> {estado}")
