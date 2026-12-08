# Configuracao (variaveis de ambiente)
import os
import socket

DB_HOSTS = os.getenv("DB_HOSTS", "pg-primary,pg-replica1,pg-replica2")
DB_NAME = os.getenv("DB_NAME", "nextbid")
# utilizador da IA (so leitura nas tabelas do NextBid)
DB_USER = os.getenv("DB_USER", "nextbid_ia")
DB_PASSWORD = os.getenv("DB_PASSWORD", "")

# nos do cluster RabbitMQ do NextBid (se um cair, a IA liga-se a outro)
RABBITMQ_HOSTS = [h.strip() for h in os.getenv("RABBITMQ_HOSTS", os.getenv("RABBITMQ_HOST", "rabbitmq1,rabbitmq2,rabbitmq3")).split(",") if h.strip()]
RABBITMQ_USER = os.getenv("RABBITMQ_USER", "nextbid")
RABBITMQ_PASSWORD = os.getenv("RABBITMQ_PASSWORD", "")

# mesmo segredo do NextBid (login dos admins no painel)
JWT_SECRET = os.getenv("JWT_SECRET", "")

# exchange do NextBid (ja existe) e fila propria da IA
EXCHANGE = "nextbid.events"
FILA = os.getenv("FILA", "ia-fraude")

MODELO = os.getenv("MODELO", "/app/modelo/modelo/isolation_forest.joblib")
PORTA = int(os.getenv("PORTA", "8090"))

# nome desta instancia
INSTANCIA = os.getenv("INSTANCIA") or socket.gethostname()
