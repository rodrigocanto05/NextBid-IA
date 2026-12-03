# Arranque do servico ia-fraude: consumidor do RabbitMQ numa thread e painel web na principal.
import logging
import threading

from config import PORTA

logging.basicConfig(level=logging.INFO, format="%(asctime)s ia-fraude %(name)s: %(message)s")
logging.getLogger("pika").setLevel(logging.WARNING)
logging.getLogger("werkzeug").setLevel(logging.WARNING)

import consumidor  # noqa: E402
from painel import app  # noqa: E402

threading.Thread(target=consumidor.correr, daemon=True).start()
app.run(host="0.0.0.0", port=PORTA)
