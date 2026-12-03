# Carrega o modelo treinado e classifica lances (mesma logica do avaliar_lance() do M2).
# Acrescenta um "motivo" em texto para o administrador perceber porque o lance foi marcado.

import joblib
import pandas as pd

from config import MODELO

FEATURES = [
    "seg_desde_meu_lance_anterior",
    "incremento_pct",
    "meus_lances_neste_leilao",
    "meus_leiloes_neste_vendedor",
    "idade_conta_dias",
]

modelo = joblib.load(MODELO)


def avaliar_lance(features):
    x = pd.DataFrame([features])[FEATURES]
    pontuacao = float(-modelo.score_samples(x)[0])
    suspeito = bool(modelo.predict(x)[0] == -1)
    return pontuacao, suspeito


def motivo(f):
    m = []
    if f["incremento_pct"] >= 100:
        m.append(f"subida de {f['incremento_pct']:.0f}% no preco")
    if f["seg_desde_meu_lance_anterior"] < 60 and f["meus_lances_neste_leilao"] > 1:
        m.append(f"lances seguidos ({f['seg_desde_meu_lance_anterior']:.0f}s desde o anterior)")
    if f["meus_leiloes_neste_vendedor"] >= 2:
        m.append(f"ja licitou em {f['meus_leiloes_neste_vendedor']} outros leiloes do mesmo vendedor")
    if f["idade_conta_dias"] < 7:
        m.append(f"conta com {f['idade_conta_dias']:.0f} dias")
    if f["incremento_pct"] < 3:
        m.append(f"incremento muito pequeno ({f['incremento_pct']:.1f}%)")
    return "; ".join(m) or "combinacao invulgar de valores"
