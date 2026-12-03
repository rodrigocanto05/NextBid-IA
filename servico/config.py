# Configuracao do servico, lida de variaveis de ambiente (docker-compose.yml / .env)
import os

DB_HOSTS = os.getenv("DB_HOSTS", "pg-primary,pg-replica1,pg-replica2")
DB_NAME = os.getenv("DB_NAME", "nextbid")
DB_USER = os.getenv("DB_USER", "nextbid")
DB_PASSWORD = os.getenv("DB_PASSWORD", "")

RABBITMQ_HOST = os.getenv("RABBITMQ_HOST", "rabbitmq")
RABBITMQ_USER = os.getenv("RABBITMQ_USER", "nextbid")
RABBITMQ_PASSWORD = os.getenv("RABBITMQ_PASSWORD", "")

# exchange do NextBid (ja existe) e fila propria da IA
EXCHANGE = "nextbid.events"
FILA = os.getenv("FILA", "ia-fraude")

MODELO = os.getenv("MODELO", "/app/modelo/modelo/isolation_forest.joblib")
ALERTAS_DB = os.getenv("ALERTAS_DB", "/dados/alertas.db")
PORTA = int(os.getenv("PORTA", "8090"))
