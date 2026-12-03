FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# o modelo e treinado durante a construcao da imagem (dados sinteticos v2)
COPY modelo/gerar_dados.py modelo/features.py modelo/treinar.py /app/modelo/
WORKDIR /app/modelo
RUN python gerar_dados.py && python treinar.py

COPY servico/ /app/servico/
WORKDIR /app/servico
# "features" tem de estar no path para o joblib carregar o modelo (usa escala_log)
ENV PYTHONPATH=/app/modelo:/app/servico PYTHONUNBUFFERED=1
EXPOSE 8090
CMD ["python", "main.py"]
