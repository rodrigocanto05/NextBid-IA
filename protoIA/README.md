# protoIA - Deteção de lances fraudulentos (NextBid)

Protótipo inicial da componente de IA do NextBid. Usa um Isolation Forest
(Scikit-Learn) para detetar lances anómalos sem precisar de exemplos de fraude
rotulados.

## Ficheiros

- `gerar_dados.py` - gera lances sintéticos com 3 tipos de fraude (shill bidding, rajadas de bots, saltos de preço)
- `features.py` - calcula as features de cada lance
- `treinar.py` - treina o modelo, avalia-o e gera os gráficos
- `detetar.py` - classifica lances novos com o modelo treinado

## Como correr

```
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

python3 gerar_dados.py
python3 treinar.py
python3 detetar.py
```

Resultados: `dados/lances.csv`, `modelo/isolation_forest.joblib`, `graficos/`.
