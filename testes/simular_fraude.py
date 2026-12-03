# Testes dinamicos: faz lances a serio no NextBid (pela API, como um utilizador) para ver
# se a IA os apanha. So usa a biblioteca padrao do Python, nao precisa da .venv.
#
#   python3 simular_fraude.py leiloes   # cria leiloes ativos novos (se ja nao houver nenhum)
#   python3 simular_fraude.py normal    # varios utilizadores do seed licitam com calma
#   python3 simular_fraude.py rajada    # um utilizador faz 6 lances seguidos (+1 EUR, 3 s)
#   python3 simular_fraude.py salto     # conta nova licita 5x o preco atual
#   python3 simular_fraude.py shill     # conta nova licita varias vezes nos leiloes do mesmo vendedor
#
# Depois e ver o painel da IA em https://localhost:8080/ia/ (conta de administrador)

import argparse
import datetime
import json
import random
import ssl
import time
import urllib.error
import urllib.request
import uuid
import zlib
import struct

# o NextBid agora so tem HTTPS, com certificado proprio (autoassinado): nao verificar
SSL = ssl._create_unverified_context()

PASSWORD_SEED = "nextbid123"   # password de todas as contas de teste do seed
CONTAS_SEED = ["tomaslebre@gmail.com", "beatrizlopes@gmail.com", "inescarvalho@hotmail.com",
               "miguelsantos@gmail.com", "luisquirim@gmail.com"]


def pedido(url, metodo="GET", dados=None, token=None):
    cab = {"Content-Type": "application/json"}
    if token:
        cab["Authorization"] = "Bearer " + token
    corpo = json.dumps(dados).encode() if dados is not None else None
    req = urllib.request.Request(url, data=corpo, headers=cab, method=metodo)
    try:
        with urllib.request.urlopen(req, timeout=10, context=SSL) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        return json.loads(e.read() or b"{}")


class Cliente:
    def __init__(self, api):
        self.api = api
        self.token = None
        self.id = None

    def login(self, email, password):
        r = pedido(f"{self.api}/auth/login", "POST", {"email": email, "password": password})
        if r.get("status") != "success":
            raise SystemExit(f"login falhou para {email}: {r.get('message')}")
        self.token, self.id = r["token"], r["user"]["id"]
        return self

    def registar_nova(self, prefixo):
        email = f"{prefixo}{random.randint(1000, 99999)}@teste.pt"
        r = pedido(f"{self.api}/auth/register", "POST", {
            "name": prefixo.capitalize() + " Teste", "email": email, "password": PASSWORD_SEED,
            "gender": "O", "birthdate": "1995-05-05",
        })
        if r.get("status") != "success":
            raise SystemExit(f"registo falhou: {r.get('message')}")
        print(f"conta nova criada: {email}")
        return self.login(email, PASSWORD_SEED)

    def carregar(self, valor=50000):
        pedido(f"{self.api}/transactions/deposit", "POST", {"amount": valor}, self.token)

    def licitar(self, leilao_id, valor):
        r = pedido(f"{self.api}/bids/place", "POST", {"product_id": leilao_id, "amount": int(valor)}, self.token)
        ok = r.get("status") == "success"
        print(f"  lance {int(valor)} EUR no leilao #{leilao_id}: {'aceite' if ok else r.get('message')}")
        return ok


def imagem_png(cor):
    # PNG simples 64x64 de uma cor, so para o leilao ter as 3 fotos obrigatorias
    linha = b"\x00" + bytes(cor) * 64
    dados = zlib.compress(linha * 64)
    def bloco(tipo, conteudo):
        c = tipo + conteudo
        return struct.pack(">I", len(conteudo)) + c + struct.pack(">I", zlib.crc32(c) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + bloco(b"IHDR", struct.pack(">IIBBBBB", 64, 64, 8, 2, 0, 0, 0))
            + bloco(b"IDAT", dados) + bloco(b"IEND", b""))


def criar_leilao(c, nome, preco_inicial, categoria):
    fronteira = uuid.uuid4().hex
    campos = {
        "type": "product", "name": nome, "description": f"{nome} em bom estado, leilao de teste da IA.",
        "condition": "good", "startPrice": str(preco_inicial), "location": "Lisboa", "categoryId": str(categoria),
        "ends_at": (datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(days=3)).isoformat(),
    }
    corpo = b""
    for k, v in campos.items():
        corpo += f"--{fronteira}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n".encode()
    for i, cor in enumerate([(200, 60, 60), (60, 160, 60), (60, 90, 200)]):
        corpo += (f"--{fronteira}\r\nContent-Disposition: form-data; name=\"images[]\"; filename=\"foto{i}.png\"\r\n"
                  "Content-Type: image/png\r\n\r\n").encode() + imagem_png(cor) + b"\r\n"
    corpo += f"--{fronteira}--\r\n".encode()
    req = urllib.request.Request(f"{c.api}/auctions/create", data=corpo, method="POST", headers={
        "Content-Type": f"multipart/form-data; boundary={fronteira}", "Authorization": "Bearer " + c.token})
    try:
        with urllib.request.urlopen(req, timeout=15, context=SSL) as r:
            resposta = json.loads(r.read())
    except urllib.error.HTTPError as e:
        resposta = json.loads(e.read() or b"{}")
    print(f"  {nome} ({preco_inicial} EUR): {resposta.get('message')}")


def cenario_leiloes(api):
    produtos = [("Auscultadores Bluetooth", 40, 1), ("Casaco de inverno", 35, 2), ("Candeeiro de mesa", 25, 3),
                ("Bicicleta de estrada", 250, 4), ("Moeda antiga", 60, 5), ("Smartwatch", 90, 1)]
    # 3 vendedores novos (contas criadas agora): o primeiro fica com 4 leiloes (para o teste de
    # shill, que precisa de varios leiloes do mesmo vendedor) e os outros com 1 cada
    vendedores = [Cliente(api).registar_nova("vendedor") for _ in range(3)]
    dono = [0, 0, 0, 0, 1, 2]
    for i, (nome, preco_ini, cat) in enumerate(produtos):
        criar_leilao(vendedores[dono[i]], nome, preco_ini, cat)


def leiloes_ativos(api):
    r = pedido(f"{api}/auctions/get_active")
    return r.get("auctions", [])


def preco(leilao):
    return float(leilao.get("current_bid") or leilao["prd_start_price"])


def escolher_leilao(api, excluir_vendedor):
    lista = [a for a in leiloes_ativos(api) if a["prd_usr_id"] != excluir_vendedor]
    if not lista:
        raise SystemExit("nao ha leiloes ativos")
    return random.choice(lista)


def contas_que_entram(api):
    # so as contas do seed que existem nesta base de dados (e sem 2FA)
    for email in CONTAS_SEED:
        try:
            yield email, Cliente(api).login(email, PASSWORD_SEED)
        except SystemExit as e:
            print(f"(conta ignorada: {e})")


def cenario_normal(api, pausa):
    for email, c in contas_que_entram(api):
        c.carregar()
        a = escolher_leilao(api, c.id)
        subida = random.uniform(0.04, 0.12)
        print(f"{email}:")
        c.licitar(a["prd_id"], preco(a) * (1 + subida) + 1)
        time.sleep(pausa)


def cenario_rajada(api, n=6, intervalo=3):
    email, c = next(contas_que_entram(api))
    print(f"bot: {email}")
    c.carregar()
    a = escolher_leilao(api, c.id)
    valor = preco(a)
    print(f"rajada de {n} lances no leilao #{a['prd_id']} ({a['prd_name']}):")
    for _ in range(n):
        valor += 1
        c.licitar(a["prd_id"], valor)
        time.sleep(intervalo)


def cenario_salto(api):
    c = Cliente(api).registar_nova("salto")
    c.carregar()
    a = escolher_leilao(api, c.id)
    print(f"salto no leilao #{a['prd_id']} ({a['prd_name']}):")
    c.licitar(a["prd_id"], preco(a) * 5)


def cenario_shill(api, rondas=3, pausa=75):
    # vendedor com mais leiloes ativos
    ativos = leiloes_ativos(api)
    por_vendedor = {}
    for a in ativos:
        por_vendedor.setdefault(a["prd_usr_id"], []).append(a["prd_id"])
    vendedor, leiloes = max(por_vendedor.items(), key=lambda kv: len(kv[1]))
    print(f"vendedor #{vendedor} tem {len(leiloes)} leiloes ativos: {leiloes}")

    c = Cliente(api).registar_nova("shill")
    c.carregar()
    for ronda in range(1, rondas + 1):
        print(f"ronda {ronda}:")
        for leilao_id in leiloes:
            a = next(x for x in leiloes_ativos(api) if x["prd_id"] == leilao_id)
            c.licitar(leilao_id, preco(a) + 1)   # sobe o minimo possivel
        if ronda < rondas:
            print(f"  (pausa de {pausa} s, para nao parecer uma rajada)")
            time.sleep(pausa)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("cenario", choices=["leiloes", "normal", "rajada", "salto", "shill"])
    p.add_argument("--api", default="https://localhost:8080/api")
    p.add_argument("--pausa", type=int, default=75)
    args = p.parse_args()

    inicio = time.time()
    if args.cenario == "leiloes":
        cenario_leiloes(args.api)
    elif args.cenario == "normal":
        cenario_normal(args.api, pausa=5)
    elif args.cenario == "rajada":
        cenario_rajada(args.api)
    elif args.cenario == "salto":
        cenario_salto(args.api)
    else:
        cenario_shill(args.api, pausa=args.pausa)
    print(f"terminado em {time.time() - inicio:.0f} s; ver https://localhost:8080/ia/")
