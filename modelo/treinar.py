# Treino e avaliacao do Isolation Forest.
# Divisao temporal: 70% dos lances mais antigos para treino, 30% para teste.
# O modelo nao usa a coluna "fraude"; ela so serve para medir os resultados.

import os

import joblib
import matplotlib.pyplot as plt
import pandas as pd
from sklearn.ensemble import IsolationForest
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import FunctionTransformer
from sklearn.metrics import (confusion_matrix, precision_score, recall_score,
                             roc_auc_score)

from features import FEATURES, calcular_features, escala_log

# percentagem de lances que geram alerta (decisao de negocio)
TAXA_ALERTAS = 0.10

df = pd.read_csv("dados/lances.csv", parse_dates=["momento", "abertura"])
df = calcular_features(df)

corte = int(len(df) * 0.7)
treino = df.iloc[:corte]
teste = df.iloc[corte:].copy()

# M3: o tempo entre lances passa por log antes do modelo (ver escala_log em features.py)
modelo = make_pipeline(
    FunctionTransformer(escala_log),
    IsolationForest(n_estimators=200, contamination=TAXA_ALERTAS, random_state=42),
)
modelo.fit(treino[FEATURES])

# score_samples devolve valores mais baixos para anomalias, por isso troca-se o sinal
teste["pontuacao"] = -modelo.score_samples(teste[FEATURES])
teste["suspeito"] = (modelo.predict(teste[FEATURES]) == -1).astype(int)

os.makedirs("modelo", exist_ok=True)
joblib.dump(modelo, "modelo/isolation_forest.joblib")

# avaliacao
real, prev = teste["fraude"], teste["suspeito"]
vn, fp, fn, vp = confusion_matrix(real, prev).ravel()

print(f"treino: {len(treino)} lances | teste: {len(teste)} lances\n")
print(f"precisao: {precision_score(real, prev):.1%}")
print(f"recall:   {recall_score(real, prev):.1%}")
print(f"roc-auc:  {roc_auc_score(real, teste['pontuacao']):.3f}")
print(f"\nfraudes detetadas: {vp} | nao detetadas: {fn} | falsos alarmes: {fp}")
print("\ndetecao por tipo:")
for tipo in ["shill", "rajada", "salto"]:
    t = teste[teste["tipo"] == tipo]
    print(f"  {tipo}: {t['suspeito'].sum()}/{len(t)}")

# graficos
os.makedirs("graficos", exist_ok=True)

fig, ax = plt.subplots(figsize=(5, 4))
mc = [[vn, fp], [fn, vp]]
ax.imshow(mc, cmap="Blues")
for i in range(2):
    for j in range(2):
        ax.text(j, i, mc[i][j], ha="center", va="center",
                color="white" if mc[i][j] > 500 else "black", fontsize=14)
ax.set_xticks([0, 1], ["Normal", "Suspeito"])
ax.set_yticks([0, 1], ["Normal", "Fraude"])
ax.set_xlabel("Previsão")
ax.set_ylabel("Real")
ax.set_title("Matriz de confusão")
fig.tight_layout()
fig.savefig("graficos/matriz_confusao.png", dpi=150)

fig, ax = plt.subplots(figsize=(7, 4))
ax.hist([teste.loc[real == 0, "pontuacao"], teste.loc[real == 1, "pontuacao"]],
        bins=40, stacked=True, color=["#2a78d6", "#eb6834"],
        label=["Normal", "Fraude"], edgecolor="white")
ax.axvline(-modelo[-1].offset_, color="black", linestyle="--", label="Limiar")
ax.set_xlabel("Pontuação de anomalia")
ax.set_ylabel("Lances")
ax.set_title("Distribuição das pontuações")
ax.legend()
fig.tight_layout()
fig.savefig("graficos/pontuacoes.png", dpi=150)

print("\nmodelo guardado em modelo/ e graficos em graficos/")
