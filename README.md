# NextBid-IA: deteção de lances fraudulentos no NextBid

Componente de Inteligência Artificial do projeto PBL NextBid (Grupo 2, Engenharia Informática, 2026/27).
O código do NextBid está em https://github.com/rodrigocanto05/NextBid-SistemasDistribuidos

- `protoIA/`: protótipo do Milestone 2 (scripts isolados, sem ligação ao NextBid)
- o resto do repositório: serviço `ia-fraude` do Milestone 3, integrado com o NextBid

## ia-fraude

Componente de IA do NextBid (Milestone 3). Serviço separado do projeto principal: **não altera
nenhum ficheiro do NextBid**. Recebe os lances pelo RabbitMQ, lê a base de dados só com `SELECT`
e guarda os alertas numa base de dados própria (SQLite).

```
NextBid (API) ──bid.placed──► RabbitMQ: exchange nextbid.events
                                  ├── fila notifications ──► worker1, worker2   (NextBid)
                                  └── fila ia-fraude     ──► ia-fraude          (este serviço)
                                                               ├─ features: SELECT ao PostgreSQL
                                                               ├─ Isolation Forest
                                                               └─ alertas (SQLite) ──► painel :8090
```

## Pastas

- `modelo/`: gerar dados sintéticos (v2), features e treino. O modelo é treinado quando a imagem Docker é construída.
- `servico/`: o serviço que corre no Docker.
  - `consumidor.py`: RabbitMQ
  - `bd.py`: features em SQL
  - `detetor.py`: modelo
  - `alertas.py`: SQLite
  - `painel.py`: página web e API
- `testes/simular_fraude.py`: faz lances a sério pela API do NextBid (cenários normal, rajada, salto e shill).

## Como correr

1. Arrancar o NextBid como sempre, na pasta do NextBid:
   ```
   docker compose up -d
   ```
2. Nesta pasta, criar o `.env` com as mesmas passwords do `.env` do NextBid:
   ```
   cp .env.example .env
   ```
3. Arrancar a IA:
   ```
   docker compose up -d --build
   ```
4. Abrir o painel da IA em **http://localhost:8090**. O site do NextBid continua em https://localhost:8080.

Para ver os registos: `docker compose logs -f ia-fraude`.

## Testes

Nesta pasta, com o NextBid e a IA a correr:

```
python3 testes/simular_fraude.py normal
python3 testes/simular_fraude.py rajada
python3 testes/simular_fraude.py salto
python3 testes/simular_fraude.py shill
```

**Teste de falha:**
1. `docker compose stop ia-fraude`
2. Fazer lances no site.
3. `docker compose start ia-fraude`

Os lances feitos com a IA desligada ficam na fila `ia-fraude` e são analisados quando ela volta. Dá para ver a fila na página /estado do NextBid ou em http://localhost:15672.
