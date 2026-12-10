"""
Bot "Mercado da Bola"
- Corinthians, Palmeiras, Sao Paulo e Santos: TODAS as noticias
- Outros grandes do Brasileirao: so CHEGADAS de jogadores confirmadas
Manda no Telegram (com foto) e um botao que abre o WhatsApp com o texto
e o link original da materia (o WhatsApp gera a previa com a foto).
"""
import html
import json
import os
import re
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime

# ======================= CONFIGURACAO =======================
TOKEN = os.environ["TELEGRAM_TOKEN"]
CHAT_ID = os.environ["TELEGRAM_CHAT_ID"]

PORTAIS = [
    # portais
    "ge.globo.com", "uol.com.br/esporte", "gazetaesportiva.com",
    # sites de clubes / torcedores
    "meutimao.com.br", "nosso-palestra.com.br", "arquibancadatricolor.com.br",
    "colunadofla.com", "torcedores.com",
    # sites oficiais dos clubes
    "santosfc.com.br", "corinthians.com.br", "palmeiras.com.br", "saopaulofc.net",
]

# Os 4 de SP: recebe TUDO. (nomes / apelidos que aparecem nos titulos)
CLUBES_SP = {
    "Corinthians": {"emoji": "⚫⚪", "nomes": ["corinthians", "timao"]},
    "Palmeiras": {"emoji": "🟢⚪", "nomes": ["palmeiras", "verdao"]},
    "São Paulo": {"emoji": "🔴⚪⚫", "nomes": ["sao paulo", "spfc", "tricolor paulista"]},
    "Santos": {"emoji": "⚪⚫", "nomes": ["santos", "peixe", "neymar"]},
}

# Outros grandes: so chegada de jogador confirmada
GRANDES = {
    "Flamengo": ["flamengo", "mengao"],
    "Fluminense": ["fluminense", "flu"],
    "Vasco": ["vasco"],
    "Botafogo": ["botafogo", "fogao"],
    "Grêmio": ["gremio"],
    "Internacional": ["internacional", "colorado"],
    "Atlético-MG": ["atleticomg", "atletico mineiro", "galo"],
    "Cruzeiro": ["cruzeiro", "raposa"],
    "Bahia": ["bahia"],
}

# Palavras de confirmacao oficial
OFICIAL = [
    "oficializa", "oficial", "anuncia", "assina", "acerto confirmado",
    "e apresentado", "apresenta", "confirma", "fecha com", "novo reforco",
    "here we go",
]
# Palavras de CHEGADA
CHEGADA = [
    "contrat", "reforco", "chega", "acerta com", "assina com", "anuncia o",
    "anuncia a chegada", "apresentado", "novo jogador", "emprestimo",
]
# Se tiver isso, NAO e chegada de jogador
NAO_CHEGADA = [
    "saida", "deixa", "rescis", "dispensa", "vende", "venda",
    "tecnico", "treinador", "diretor", "auxiliar", "patrocin", "feminin",
    "sub20", "sub17", "base",
]
# Especulacao (so vale pros outros grandes; dos 4 de SP chega tudo)
BOATO = {
    "sonda", "interesse", "negocia", "negociacao", "negociacoes", "proposta",
    "pode", "quer", "especula", "rumor", "avalia", "mira", "estuda", "perto",
    "encaminha", "encaminhado", "deve", "sondagem", "alvo",
}

ARQUIVO_VISTOS = "vistos.json"
MAX_POR_RODADA = 3   # no maximo 3 por rodada (roda a cada 2 min) pra nao lotar
MAX_IDADE_MIN = 20   # ignora noticia publicada ha mais de 20 min
MAX_VISTOS = 1500
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36"
# ============================================================


def normalizar(texto):
    texto = unicodedata.normalize("NFKD", texto.lower())
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    return " " + re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]", "", texto)).strip() + " "


def tem(titulo_norm, palavras):
    # casa pelo comeco da palavra: "contrat" pega "contratacao", "galo" nao pega "regalo"
    return any(" " + normalizar(p).strip() in titulo_norm for p in palavras)


def chave_titulo(titulo):
    return normalizar(titulo).strip()[:70]


def baixar(url, dados=None, headers=None, timeout=20):
    h = {"User-Agent": UA}
    h.update(headers or {})
    req = urllib.request.Request(url, data=dados, headers=h)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read(), r.geturl()


def busca_google(consulta):
    q = f"{consulta} ({' OR '.join('site:' + p for p in PORTAIS)}) when:1h"
    return "https://news.google.com/rss/search?" + urllib.parse.urlencode(
        {"q": q, "hl": "pt-BR", "gl": "BR", "ceid": "BR:pt-419"}
    )


def ler_feed(url):
    raiz = ET.fromstring(baixar(url)[0])
    noticias = []
    for item in raiz.iter("item"):
        titulo = html.unescape((item.findtext("title") or "").strip())
        fonte_tag = item.find("source")
        fonte = fonte_tag.text.strip() if fonte_tag is not None and fonte_tag.text else ""
        if fonte and titulo.endswith(" - " + fonte):
            titulo = titulo[: -len(" - " + fonte)]
        try:
            data = parsedate_to_datetime(item.findtext("pubDate")).timestamp()
        except Exception:
            data = 0
        noticias.append({
            "id": (item.findtext("guid") or item.findtext("link") or titulo).strip(),
            "titulo": titulo,
            "fonte": fonte,
            "link": (item.findtext("link") or "").strip(),
            "data": data,
        })
    return noticias


# ---------- classificacao ----------
NAO_CLUBE = ["governo de sao paulo", "estado de sao paulo", "prefeitura de sao paulo",
             "cidade de sao paulo", "prefeitura de santos", "porto de santos"]


# Outros esportes: corta (Corinthians, Santos etc. tambem tem basquete, volei...)
OUTROS_ESPORTES = ["basquete", "nbb", "volei", "voleibol", "futsal", "handebol",
                   "nba", "superliga", "ginastica", "natacao", "atletismo", "skate",
                   "esports", "efootball", "e-sports"]
# "Santos" como sobrenome ou lugar, nao o time
SANTOS_NAO_TIME = ["dos santos", "de santos", "das santos", "santos dumont",
                   "todos os santos", "dia de santos", "litoral", "baixada santista"]


def clube_sp(titulo_norm):
    if tem(titulo_norm, OUTROS_ESPORTES):
        return None
    for nome, info in CLUBES_SP.items():
        if nome in ("São Paulo", "Santos") and tem(titulo_norm, NAO_CLUBE):
            continue
        if nome == "Santos" and tem(titulo_norm, SANTOS_NAO_TIME) and not tem(titulo_norm, ["peixe", "santos fc", "vila belmiro", "neymar"]):
            continue
        if tem(titulo_norm, info["nomes"]):
            return nome
    return None


def chegada_grande(titulo_norm, bruto):
    if "?" in bruto:
        return None
    clube = next((c for c, nomes in GRANDES.items() if tem(titulo_norm, nomes)), None)
    if not clube:
        return None
    if not tem(titulo_norm, OFICIAL) or not tem(titulo_norm, CHEGADA):
        return None
    if tem(titulo_norm, NAO_CHEGADA) or BOATO & set(titulo_norm.split()):
        return None
    return clube


def classificar(n):
    t = normalizar(n["titulo"])
    sp = clube_sp(t)
    if sp and eh_jogo(t) and not tem(t, POLEMICA):
        sp = None  # cobertura de jogo dos 4 de SP: so passa se tiver polemica
    if sp:
        info = CLUBES_SP[sp]
        return f"{info['emoji']} {sp.upper()}"
    if mercado_geral(t):
        return "🔁 MERCADO DA BOLA"
    return None



# ---------- mercado geral (estilo pagina de transferencias) ----------
MERCADO = [
    "contrat", "reforco", "acerto", "acerta", "fecha com", "assina", "anuncia",
    "oficializa", "proposta", "oferta", "negocia", "sonda", "interesse",
    "renova", "renovacao", "emprest", "venda", "vende", "compra", "rescis",
    "saida", "deixa o", "deixa a", "de saida", "transfer", "mercado",
    "clausula", "multa rescisoria", "here we go", "chega", "apresentado",
    "novo tecnico", "novo treinador", "demit", "dispensa", "retorno",
]


def mercado_geral(t):
    if tem(t, OUTROS_ESPORTES):
        return False
    return tem(t, MERCADO)


# ---------- jogo dos 4 de SP (nao quer, so se tiver polemica) ----------
JOGO = [
    "escalacao", "escalado", "provavel time", "onde assistir", "ao vivo",
    "minuto a minuto", "tempo real", "gols de", "melhores momentos", "placar",
    "resultado", "vence", "venceu", "vitoria", "perde", "perdeu", "derrota",
    "empata", "empatou", "empate", "goleia", "goleada", "atuacoes", "notas",
    "pre jogo", "pos jogo", "classificacao", "tabela", "rodada", "palpite",
    "odds", "horario", "transmissao", "relacionados", "desfalques",
    "x corinthians", "x palmeiras", "x sao paulo", "x santos",
    "corinthians x", "palmeiras x", "sao paulo x", "santos x",
]
POLEMICA = [
    "briga", "confusao", "polemica", "polemico", "expuls", "cartao vermelho",
    "racismo", "racista", "injuria", "agressao", "agride", "ameaca", "revolta",
    "protesto", "invasao", "invade", "var", "arbitragem", "arbitro", "juiz",
    "penalti polemico", "stjd", "punicao", "punido", "denuncia", "xinga",
    "bate boca", "discussao", "vaia", "crise", "torcida organizada", "pancadaria",
]


def eh_jogo(t):
    return tem(t, JOGO)


# ---------- link original + foto ----------
def link_original(link_google):
    """Converte o link do Google Noticias no link real da materia."""
    try:
        m = re.search(r"/articles/([^?/]+)", link_google)
        if not m:
            return link_google
        art_id = m.group(1)
        pagina = baixar(f"https://news.google.com/articles/{art_id}")[0].decode("utf-8", "replace")
        sg = re.search(r'data-n-a-sg="([^"]+)"', pagina)
        ts = re.search(r'data-n-a-ts="([^"]+)"', pagina)
        if not sg or not ts:
            return link_google
        pedido = [
            "Fbv4je",
            f'["garturlreq",[["X","X",["X","X"],null,null,1,1,"US:en",null,1,null,null,null,null,null,0,1],'
            f'"X","X",1,[1,1,1],1,1,null,0,0,null,0],"{art_id}",{ts.group(1)},"{sg.group(1)}"]',
        ]
        corpo = "f.req=" + urllib.parse.quote(json.dumps([[pedido]]))
        resp = baixar(
            "https://news.google.com/_/DotsSplashUi/data/batchexecute",
            dados=corpo.encode(),
            headers={"Content-Type": "application/x-www-form-urlencoded;charset=UTF-8"},
        )[0].decode("utf-8", "replace")
        dados = json.loads(resp.split("\n\n")[1])[:-2]
        url = json.loads(dados[0][2])[1]
        return url if url.startswith("http") else link_google
    except Exception as e:
        print("Nao deu pra pegar o link original:", e)
        return link_google


def foto_da_materia(url):
    try:
        pagina = baixar(url, timeout=15)[0][:400000].decode("utf-8", "replace")
        for padrao in (
            r'<meta[^>]+property=["\']og:image["\'][^>]+content=["\']([^"\']+)',
            r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+property=["\']og:image',
            r'<meta[^>]+name=["\']twitter:image["\'][^>]+content=["\']([^"\']+)',
        ):
            m = re.search(padrao, pagina, re.I)
            if m:
                return html.unescape(m.group(1))
    except Exception as e:
        print("Sem foto:", e)
    return None


# ---------- telegram ----------
def telegram(metodo, dados):
    corpo = urllib.parse.urlencode(dados).encode()
    req = urllib.request.Request(f"https://api.telegram.org/bot{TOKEN}/{metodo}", data=corpo)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        detalhe = e.read().decode(errors="replace")
        if "chat not found" in detalhe or e.code in (401, 404):
            raise SystemExit(f"Telegram recusou ({e.code}): {detalhe}")
        raise RuntimeError(f"Telegram {e.code}: {detalhe}")


def esc(t):
    return t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def enviar_noticia(n, etiqueta):
    link = link_original(n["link"])
    foto = foto_da_materia(link) if link != n["link"] else None

    texto_wpp = f"*KIQ NEWS INFORMA📰*\n*{etiqueta}*\n\n{n['titulo']}\n\n🔗 {link}"
    botao = json.dumps({"inline_keyboard": [[{
        "text": "📲 Enviar no WhatsApp",
        "url": "https://wa.me/?text=" + urllib.parse.quote(texto_wpp),
    }]]})
    texto_tg = (
        f"<b>KIQ NEWS INFORMA📰</b>\n<b>{esc(etiqueta)}</b>\n\n{esc(n['titulo'])}\n\n"
        f"📰 {esc(n['fonte'])} · <a href=\"{esc(link)}\">abrir notícia</a>"
    )

    if foto:
        try:
            telegram("sendPhoto", {"chat_id": CHAT_ID, "photo": foto, "caption": texto_tg,
                                   "parse_mode": "HTML", "reply_markup": botao})
            return
        except Exception as e:
            print("Foto falhou, mandando so texto:", e)
    telegram("sendMessage", {"chat_id": CHAT_ID, "text": texto_tg, "parse_mode": "HTML",
                             "reply_markup": botao})


# ---------- historico ----------
def carregar_vistos():
    if not os.path.exists(ARQUIVO_VISTOS):
        return []
    with open(ARQUIVO_VISTOS, encoding="utf-8") as f:
        return json.load(f)


def salvar_vistos(vistos):
    with open(ARQUIVO_VISTOS, "w", encoding="utf-8") as f:
        json.dump(vistos[-MAX_VISTOS:], f, ensure_ascii=False, indent=0)


def main():
    consultas = [
        # tudo dos 4 de SP
        "Corinthians OR Timão",
        "Palmeiras OR Verdão",
        '"São Paulo" OR SPFC',
        '("Santos FC" OR Peixe OR "Vila Belmiro" OR Neymar OR (Santos futebol))',
        # chegadas confirmadas dos outros grandes
        "(contratação OR reforço OR proposta OR negocia OR acerto OR renova OR "
        "empréstimo OR transferência OR \"mercado da bola\" OR oficializa OR anuncia)",
    ]
    noticias = []
    for c in consultas:
        try:
            noticias += ler_feed(busca_google(c))
        except Exception as e:
            print("Erro na busca", c, e)
    noticias.sort(key=lambda n: n["data"])

    vistos = carregar_vistos()
    ja_vistos = set(vistos)
    novas = []
    import time
    agora = time.time()
    for n in noticias:
        if n["data"] and agora - n["data"] > MAX_IDADE_MIN * 60:
            continue  # noticia velha: nao manda
        chave = chave_titulo(n["titulo"])
        if n["id"] in ja_vistos or chave in ja_vistos:
            continue
        ja_vistos.update([n["id"], chave])
        vistos += [n["id"], chave]
        etiqueta = classificar(n)
        if etiqueta:
            novas.append((n, etiqueta))

    enviadas = 0
    for n, etiqueta in novas[-MAX_POR_RODADA:]:
        try:
            enviar_noticia(n, etiqueta)
            enviadas += 1
        except Exception as e:
            print("Erro ao enviar:", n["titulo"], e)

    salvar_vistos(vistos)
    print(f"{len(noticias)} no feed, {len(novas)} novas que passaram no filtro, {enviadas} enviadas.")


if __name__ == "__main__":
    main()
