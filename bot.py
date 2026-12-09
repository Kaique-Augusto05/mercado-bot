"""
Bot "Mercado da Bola"
Busca noticias de transferencias no Google Noticias e manda no seu Telegram,
com um botao que abre o WhatsApp com a mensagem ja escrita.
"""
import json
import os
import re
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime

# ----------------- CONFIGURACAO -----------------
TOKEN = os.environ["TELEGRAM_TOKEN"]
CHAT_ID = os.environ["TELEGRAM_CHAT_ID"]

# O que buscar no Google Noticias (pode mudar pela variavel BUSCA no GitHub)
PORTAIS = [
    "ge.globo.com", "espn.com.br", "lance.com.br", "uol.com.br/esporte",
    "gazetaesportiva.com", "terra.com.br/esportes", "cnnbrasil.com.br/esportes",
    "trivela.com.br", "goal.com", "itatiaia.com.br", "meutimao.com.br",
    "colunadofla.com", "nosso-palestra.com.br", "torcedores.com",
]
BUSCA = os.environ.get("BUSCA") or (
    "(oficializa OR anuncia OR assina OR contratação OR reforço OR renova) ("
    + " OR ".join("site:" + p for p in PORTAIS) + ") when:1d"
)

# O TITULO precisa ter uma palavra de confirmacao oficial...
PALAVRAS_OFICIAL = [
    "oficializa", "oficial", "anuncia", "assina", "here we go",
    "novo reforco", "apresenta", "acerto confirmado", "e do ", "fecha com",
    "renova", "confirma",
]
# ...E uma palavra de mercado
PALAVRAS_MERCADO = [
    "contrat", "reforco", "saida", "renova", "emprest", "acerto", "transfer",
    "tecnico", "treinador", "atacante", "zagueiro", "meia", "volante",
    "lateral", "goleiro", "centroavante", "ponta", "jogador", "meiaatacante",
    "here we go", "venda", "compra", "chega", "dispensa", "rescis",
]
# Descarta titulos de especulacao
PALAVRAS_BOATO = {
    "sonda", "interesse", "negocia", "negociacao", "negociacoes", "proposta",
    "pode", "quer", "especula", "rumor", "avalia", "mira", "estuda", "perto",
    "encaminha", "encaminhado", "deve", "sondagem", "alvo",
}

# Deixe vazio para todos os clubes, ou ex: "Corinthians,Palmeiras"
CLUBES = [c.strip() for c in os.environ.get("CLUBES", "").split(",") if c.strip()]

ARQUIVO_VISTOS = "vistos.json"
MAX_POR_RODADA = 5   # evita flood se acumular muita noticia
MAX_VISTOS = 800     # tamanho maximo do historico
# ------------------------------------------------

FEED = "https://news.google.com/rss/search?" + urllib.parse.urlencode(
    {"q": BUSCA, "hl": "pt-BR", "gl": "BR", "ceid": "BR:pt-419"}
)


def normalizar(texto):
    texto = unicodedata.normalize("NFKD", texto.lower())
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9 ]", "", texto)


def chave_titulo(titulo):
    # mesma noticia em portais diferentes costuma ter titulo parecido
    return normalizar(titulo)[:70]


def baixar(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read()


def ler_noticias():
    raiz = ET.fromstring(baixar(FEED))
    noticias = []
    for item in raiz.iter("item"):
        titulo_completo = (item.findtext("title") or "").strip()
        fonte_tag = item.find("source")
        fonte = fonte_tag.text.strip() if fonte_tag is not None and fonte_tag.text else ""
        titulo = titulo_completo
        if fonte and titulo.endswith(" - " + fonte):
            titulo = titulo[: -len(" - " + fonte)]
        try:
            data = parsedate_to_datetime(item.findtext("pubDate"))
        except Exception:
            data = None
        noticias.append({
            "id": (item.findtext("guid") or item.findtext("link") or titulo).strip(),
            "titulo": titulo,
            "fonte": fonte,
            "link": (item.findtext("link") or "").strip(),
            "data": data,
        })
    noticias.sort(key=lambda n: n["data"].timestamp() if n["data"] else 0)
    return noticias  # da mais antiga para a mais nova


def passa_filtro(noticia):
    bruto = noticia["titulo"].lower()
    titulo = normalizar(noticia["titulo"])
    if "?" in bruto:
        return False
    if not any(normalizar(p) in titulo for p in PALAVRAS_OFICIAL):
        return False
    if not any(p in titulo for p in PALAVRAS_MERCADO):
        return False
    if PALAVRAS_BOATO & set(titulo.split()):
        return False
    if CLUBES and not any(normalizar(c) in titulo for c in CLUBES):
        return False
    return True


def mandar_telegram(texto, botao_url=None):
    dados = {
        "chat_id": CHAT_ID,
        "text": texto,
        "parse_mode": "HTML",
        "disable_web_page_preview": False,
    }
    if botao_url:
        dados["reply_markup"] = json.dumps(
            {"inline_keyboard": [[{"text": "📲 Enviar no WhatsApp", "url": botao_url}]]}
        )
    corpo = urllib.parse.urlencode(dados).encode()
    req = urllib.request.Request(
        f"https://api.telegram.org/bot{TOKEN}/sendMessage", data=corpo
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        detalhe = e.read().decode(errors="replace")
        raise SystemExit(f"Telegram recusou a mensagem ({e.code}): {detalhe}")


def esc(t):
    return t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def enviar_noticia(n):
    # Texto que vai pro WhatsApp (WhatsApp usa *negrito*)
    texto_wpp = f"🔁 *MERCADO DA BOLA*\n\n{n['titulo']}\n\n🔗 {n['link']}"
    link_wpp = "https://wa.me/?text=" + urllib.parse.quote(texto_wpp)

    # Texto que aparece no Telegram
    texto_tg = (
        f"🔁 <b>MERCADO DA BOLA</b>\n\n{esc(n['titulo'])}\n\n"
        f"📰 {esc(n['fonte'])} · <a href=\"{esc(n['link'])}\">abrir notícia</a>"
    )
    mandar_telegram(texto_tg, link_wpp)


def carregar_vistos():
    if not os.path.exists(ARQUIVO_VISTOS):
        return None
    with open(ARQUIVO_VISTOS, encoding="utf-8") as f:
        return json.load(f)


def salvar_vistos(vistos):
    with open(ARQUIVO_VISTOS, "w", encoding="utf-8") as f:
        json.dump(vistos[-MAX_VISTOS:], f, ensure_ascii=False, indent=0)


def main():
    noticias = [n for n in ler_noticias() if passa_filtro(n)]
    vistos = carregar_vistos()
    primeira_vez = vistos is None
    vistos = vistos or []
    ja_vistos = set(vistos)

    novas = []
    for n in noticias:
        chave = chave_titulo(n["titulo"])
        if n["id"] in ja_vistos or chave in ja_vistos:
            continue
        ja_vistos.add(chave)  # evita a mesma noticia de 2 portais na mesma rodada
        novas.append(n)

    if primeira_vez:
        # Na primeira execucao manda so as 3 mais recentes, pra nao lotar
        mandar_telegram("✅ Bot do Mercado da Bola ligado! Aqui vão as últimas notícias:")
        a_enviar = novas[-3:]
    else:
        a_enviar = novas[-MAX_POR_RODADA:]

    for n in a_enviar:
        try:
            enviar_noticia(n)
        except Exception as e:
            print("Erro ao enviar:", n["titulo"], e)

    # marca todas as novas como vistas (mesmo as que nao foram enviadas)
    for n in novas:
        vistos.append(n["id"])
        vistos.append(chave_titulo(n["titulo"]))
    salvar_vistos(vistos)
    print(f"{len(noticias)} no feed, {len(novas)} novas, {len(a_enviar)} enviadas.")


if __name__ == "__main__":
    main()
