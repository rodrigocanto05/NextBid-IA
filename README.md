# NextBid-IA: deteção de lances fraudulentos no NextBid

Componente de Inteligência Artificial do projeto PBL NextBid (Grupo 2, Engenharia Informática, 2026/27).
O código do NextBid está em https://github.com/rodrigocanto05/NextBid-SistemasDistribuidos

- `protoIA/`: protótipo do Milestone 2 (scripts isolados, sem ligação ao NextBid)
- o resto do repositório: serviço `ia-fraude` do Milestone 3, integrado com o NextBid

## ia-fraude

Componente de IA do NextBid (Milestone 3). Serviço separado do projeto principal: recebe os lances
pelo RabbitMQ, calcula as features com `SELECT` à base de dados do NextBid e guarda os resultados
no **esquema próprio `ia`** do mesmo PostgreSQL (replicado nos 3 nós).

```
NextBid (API) ──bid.placed──► RabbitMQ (cluster de 3 nós): exchange nextbid.events
                                  ├── fila notifications ──► worker1, worker2        (NextBid)
                                  └── fila ia-fraude     ──► ia-fraude ×2            (este serviço)
                                                               ├─ features: SELECT ao PostgreSQL
                                                               ├─ Isolation Forest
                                                               └─ alertas: esquema "ia" do PostgreSQL
Browser (admin) ──HTTPS──► Nginx do NextBid: /ia/ ──► painel do ia-fraude
```

### Segurança e tolerância a faltas
- **Painel só para administradores, em HTTPS.** Abre-se em https://localhost:8080/ia/ (ou 8081),
  através dos Nginx do NextBid. O serviço não publica nenhuma porta no computador. Cada pedido aos
  dados do painel é validado como na API do NextBid: assinatura do token, versão do token, logout
  e papel `admin`. Um utilizador normal recebe 403.
- **Privilégio mínimo na base de dados.** A IA usa o utilizador `nextbid_ia` (migração `003` do
  NextBid): só pode ler as colunas de que precisa (não vê passwords, emails, saldos nem o segredo
  do 2FA) e só pode escrever no esquema `ia`.
- **Texto escapado no painel.** Nomes de leilões e de utilizadores são escritos por qualquer pessoa;
  o painel escapa-os antes de os mostrar, para não ser possível injetar código (XSS).
- **2 instâncias.** As duas consomem a mesma fila; o RabbitMQ reparte os lances entre elas. Se uma
  falhar, a outra continua e recebe os lances que a primeira não chegou a confirmar.
- **Cluster RabbitMQ.** A IA conhece os 3 nós (`rabbitmq1`, `rabbitmq2`, `rabbitmq3`). Se o nó a que
  está ligada cair, liga-se logo a outro. A fila `ia-fraude` é uma quorum queue com cópia nos 3 nós,
  por isso os lances à espera não se perdem.
- **Resultados replicados.** Os alertas ficam no PostgreSQL do NextBid (esquema `ia`), por isso
  sobrevivem à falha de uma instância da IA e a um failover da base de dados. Cada lance é
  analisado numa transação e um lance repetido não gera alertas duplicados.

## Pastas

- `modelo/`: gerar dados sintéticos (v2), features e treino. O modelo é treinado quando a imagem Docker é construída.
- `servico/`: o serviço que corre no Docker.
  - `consumidor.py`: RabbitMQ
  - `bd.py`: ligação ao PostgreSQL e features em SQL
  - `detetor.py`: modelo
  - `alertas.py`: resultados no esquema `ia` do PostgreSQL
  - `painel.py`: página web e API (só administradores)
- `testes/simular_fraude.py`: faz lances a sério pela API do NextBid (cenários normal, rajada, salto e shill).

## Como correr

O mais simples: na pasta do NextBid, `bash arrancar.sh`. Se esta pasta se chamar `NextBid-IA` e estiver
ao lado da do NextBid, o script cria o `.env` da IA com os mesmos valores e arranca-a. À mão:

1. Arrancar o NextBid como sempre, na pasta do NextBid (versão com a migração `003_ia_fraude`):
   ```
   docker compose up -d
   ```
   Base de dados do NextBid criada antes dessa migração: aplicá-la no nó principal
   (normalmente o `pg-primary`):
   ```
   docker compose exec -T pg-primary bash /scripts/migrate.sh
   ```
2. Nesta pasta, criar o `.env` com os mesmos valores do `.env` do NextBid
   (`IA_DB_PASSWORD`, `RABBITMQ_PASSWORD` e `JWT_SECRET`):
   ```
   cp .env.example .env
   ```
3. Arrancar a IA:
   ```
   docker compose up -d --build
   ```
4. Iniciar sessão no NextBid com uma conta de administrador (ex.: `rodrigocanto@hotmail.com`, com a
   password `ADMIN_PASSWORD` do `.env` do NextBid) e abrir **https://localhost:8080/ia/**.

Para ver os registos: `docker compose logs -f ia-fraude`.

## Testes

Nesta pasta, com o NextBid e a IA a correr:

```
python3 testes/simular_fraude.py normal
python3 testes/simular_fraude.py rajada
python3 testes/simular_fraude.py salto
python3 testes/simular_fraude.py shill
```

**Teste de falha (uma instância):**
1. `docker compose ps` e parar uma das duas: `docker stop nextbid-ia-ia-fraude-1`
2. Fazer lances (no site ou com `simular_fraude.py`): a outra instância continua a analisá-los.
3. `docker start nextbid-ia-ia-fraude-1`

**Teste de falha (um nó do RabbitMQ):**
1. Ver no painel a que nó a IA está ligada (ex.: "RabbitMQ: ligado (rabbitmq2)").
2. Na pasta do NextBid: `docker compose kill rabbitmq2`
3. O painel passa a mostrar outro nó e os lances continuam a ser analisados.
4. `docker compose start rabbitmq2`

**Teste de falha (IA toda desligada):**
1. `docker compose stop`
2. Fazer lances no site.
3. `docker compose start`

Os lances feitos com a IA desligada ficam na fila `ia-fraude` e são analisados quando ela volta.
Dá para ver a fila na página /estado do NextBid ou em http://localhost:15672.
