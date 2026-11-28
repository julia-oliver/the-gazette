#!/usr/bin/env python3
"""
Gera a edição diária do jornal (EPUB) a partir das newsletters do Substack que você assina.

    python build.py              # edição real, lendo config.yaml
    python build.py --amostra    # edição de teste com os feeds de samples/

Saída em out/ (ou out/<JORNAL_SEGREDO>/ se a variável estiver definida):
    latest.epub, jornal-AAAA-MM-DD.epub, capa.png
"""
from __future__ import annotations

import argparse
import base64
import datetime as dt
import hashlib
import html
import io
import json
import os
import pathlib
import random
import re
import shutil
import sys
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from zoneinfo import ZoneInfo

import feedparser
import yaml
from bs4 import BeautifulSoup, NavigableString
from ebooklib import epub
from jinja2 import Environment, FileSystemLoader
from PIL import Image, ImageOps

RAIZ = pathlib.Path(__file__).resolve().parent
FONTES = RAIZ / "fonts"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
CABECALHOS = {
    "User-Agent": UA,
    "Accept-Language": "pt-BR,pt;q=0.9,en-US;q=0.8,en;q=0.7",
}

DIAS = ["segunda-feira", "terça-feira", "quarta-feira", "quinta-feira",
        "sexta-feira", "sábado", "domingo"]
MESES = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho",
         "agosto", "setembro", "outubro", "novembro", "dezembro"]


def log(*a):
    print("[jornal]", *a, file=sys.stderr)


# ───────────────────────────── modelo ─────────────────────────────

@dataclass
class Post:
    titulo: str
    subtitulo: str
    autor: str
    publicacao: str
    link: str
    data: dt.datetime
    html: str
    imagem: str | None = None     # URL da imagem de capa do post
    logo: str | None = None       # logo da publicação (reserva)
    base: str = ""                # diretório base (amostras locais)
    subdominio: str = ""
    midia: str = ""               # "audio"/"video" quando o feed traz um anexo de mídia
    do_arquivo: bool = False      # texto antigo, usado quando não há novidades          # subdomínio .substack.com (para posts pagos)
    # preenchidos depois
    n: int = 0
    arquivo: str = ""
    corpo: str = ""
    texto: str = ""
    previa: bool = False
    img_capa: bytes | None = field(default=None, repr=False)


# ───────────────────────────── feeds ─────────────────────────────

def url_do_feed(s: str) -> str:
    s = s.strip()
    if not s.startswith("http"):
        s = "https://" + (s if "." in s else f"{s}.substack.com")
    s = s.rstrip("/")
    return s if s.endswith("/feed") else s + "/feed"


def ler_feed(fonte: str, base: str = "", subdominio: str = "") -> list[Post]:
    d = feedparser.parse(fonte, agent=UA, request_headers={"Accept-Language": CABECALHOS["Accept-Language"]})
    if not d.entries:
        log(f"falha ao ler {fonte}: HTTP {d.get('status', '?')} {d.get('bozo_exception', '')}")
        return []
    pub = d.feed.get("title", "Substack")
    logo = (d.feed.get("image") or {}).get("href")
    posts = []
    for e in d.entries:
        quando = e.get("published_parsed") or e.get("updated_parsed")
        if not quando:
            continue
        data = dt.datetime(*quando[:6], tzinfo=dt.timezone.utc)
        corpo = (e.get("content") or [{}])[0].get("value") or e.get("summary", "")
        imagem, midia = None, ""
        for enc in e.get("enclosures", []):
            tipo, href = enc.get("type", ""), enc.get("href", "")
            if tipo.startswith(("audio", "video")) or re.search(r"\.(mp3|m4a|mp4|m3u8)(\?|$)", href, re.I):
                midia = "video" if (tipo.startswith("video") or ".mp4" in href or ".m3u8" in href) else "audio"
            elif not imagem and (tipo.startswith("image") or re.search(r"\.(jpe?g|png|webp)", href, re.I)):
                imagem = href
        posts.append(Post(
            titulo=e.get("title", "Sem título").strip(),
            subtitulo=BeautifulSoup(e.get("summary", "") if e.get("content") else "", "html.parser").get_text(" ").strip(),
            autor=e.get("author", "").strip(),
            publicacao=pub.strip(),
            link=e.get("link", ""),
            data=data,
            html=corpo,
            imagem=imagem,
            logo=logo,
            base=base,
            subdominio=subdominio,
            midia=midia,
        ))
    log(f"{pub}: {len(posts)} posts")
    return posts


# ───────────────────────────── fontes ─────────────────────────────

def http_json(url: str, sid: str | None = None, timeout: int = 30):
    cab = dict(CABECALHOS, Accept="application/json, text/plain, */*",
               Referer="https://substack.com/")
    if sid:
        cab["Cookie"] = f"substack.sid={sid}"
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=cab), timeout=timeout) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        # registra o motivo do bloqueio para diagnóstico (sem expor o cookie)
        corpo = e.read(300).decode("utf-8", "replace")
        corpo = re.sub(r"\s+", " ", BeautifulSoup(corpo, "html.parser").get_text(" "))[:160]
        dicas = {k: e.headers.get(k) for k in ("server", "cf-ray", "cf-mitigated") if e.headers.get(k)}
        raise RuntimeError(f"HTTP {e.code} {dicas} {corpo!r}") from None


def minhas_assinaturas(usuario: str, sid: str | None) -> list[dict]:
    """Lista as newsletters que você assina, a partir do seu perfil do Substack.

    Com SUBSTACK_SID, usa o endpoint do próprio usuário (traz tudo, inclusive
    assinaturas ocultas). Sem ele, só as que aparecem no seu perfil público.
    Os endpoints não são oficiais e podem mudar.
    """
    usuario = usuario.strip().lstrip("@")
    urls = ([f"https://substack.com/api/v1/user/{usuario}/public_profile/self"] if sid else []) + \
           [f"https://substack.com/api/v1/user/{usuario}/public_profile"]
    for url in urls:
        try:
            dados = http_json(url, sid)
        except Exception as e:  # noqa: BLE001
            log(f"perfil {url}: {e}")
            continue
        subs = []
        for s in dados.get("subscriptions", []) or []:
            pub = s.get("publication") or {}
            if not pub.get("subdomain"):
                continue
            subs.append({
                "nome": pub.get("name") or pub["subdomain"],
                "subdominio": pub["subdomain"],
                "dominio": pub.get("custom_domain") or f"{pub['subdomain']}.substack.com",
                "estado": s.get("membership_state", ""),
            })
        if subs:
            log(f"{len(subs)} assinaturas encontradas em @{usuario}")
            return subs
    log(f"nenhuma assinatura encontrada para @{usuario}. "
        "Deixe as assinaturas visíveis no perfil ou defina SUBSTACK_SID.")
    return []


def coletar_fontes(cfg: dict, sid: str | None) -> list[dict]:
    """Suas assinaturas + newsletters extras, sem repetição."""
    sub = cfg.get("substack") or {}
    ignorar = {str(x).lower().strip().lstrip("@") for x in sub.get("ignorar") or []}
    fontes, vistos = [], set()

    def add(url, subdominio):
        if url.lower() not in vistos:
            vistos.add(url.lower())
            fontes.append({"url": url, "subdominio": subdominio})

    if sub.get("usuario") and sub.get("incluir_assinaturas", True):
        for a in minhas_assinaturas(sub["usuario"], sid):
            if {a["nome"].lower(), a["subdominio"].lower(), a["dominio"].lower()} & ignorar:
                continue
            add(f"https://{a['dominio']}/feed", a["subdominio"])
    for x in sub.get("extras") or []:
        if not isinstance(x, str):  # ex.: on/yes/no sem aspas viram booleanos no YAML
            log(f"ignorado em extras: {x!r} (coloque entre aspas)")
            continue
        add(url_do_feed(x), x if ("." not in x and not x.startswith("http")) else "")
    return fontes


def precisa_completar(p: Post) -> bool:
    return bool(PAYWALL.search(texto_puro(p.html))) or len(texto_puro(p.html).split()) < 120


def completar_pago(p: Post, sid: str | None) -> bool:
    """Para newsletters que você PAGA: busca o texto completo com a sua sessão."""
    if not sid:
        return False
    m = re.search(r"/p/([^/?#]+)", p.link)
    if not m:
        return False
    host = f"{p.subdominio}.substack.com" if p.subdominio else urllib.parse.urlparse(p.link).netloc
    try:
        dados = http_json(f"https://{host}/api/v1/posts/{m.group(1)}", sid)
    except Exception as e:  # noqa: BLE001
        log(f"texto completo indisponível ({p.titulo[:40]}…): {e}")
        return False
    corpo = dados.get("body_html") or ""
    if len(texto_puro(corpo).split()) > len(texto_puro(p.html).split()) + 50:
        p.html = corpo
        log(f"texto completo (assinatura paga): {p.titulo[:50]}")
        return True
    return False


# ───────────────────────── só textos completos ─────────────────────────

LEIA_MAIS = re.compile(r"^\s*(read more|continue reading|keep reading|leia mais|continue lendo|ler mais)\W*$", re.I)


def info_do_post(p: Post) -> dict | None:
    """Metadados do post na API pública do Substack (tipo, público, corpo)."""
    m = re.search(r"/p/([^/?#]+)", p.link)
    if not m:
        return None
    host = f"{p.subdominio}.substack.com" if p.subdominio else urllib.parse.urlparse(p.link).netloc
    try:
        return http_json(f"https://{host}/api/v1/posts/{m.group(1)}")
    except Exception as e:  # noqa: BLE001
        log(f"sem metadados para '{p.titulo[:40]}': {e}")
        return None


def tem_leia_mais(h: str) -> bool:
    return any(LEIA_MAIS.match(a.get_text(" ", strip=True) or "")
               for a in BeautifulSoup(h, "html.parser").find_all("a"))


def aprovar(p: Post, sid: str | None, consultar: bool = True) -> bool:
    """True se o post é um texto completo (não é prévia de post pago nem áudio/vídeo)."""
    info = info_do_post(p) if consultar else None
    if info:
        if info.get("type") in ("podcast", "video"):
            log(f"fora (áudio/vídeo): {p.publicacao} — {p.titulo}")
            return False
        corpo = info.get("body_html") or ""
        if corpo and len(texto_puro(corpo).split()) > len(texto_puro(p.html).split()):
            p.html = corpo  # a API às vezes traz o texto mais completo que o RSS
        if info.get("audience") in ("only_paid", "founding") and not corpo:
            log(f"fora (só para assinantes pagos): {p.publicacao} — {p.titulo}")
            return False
    if p.midia or (re.search(r"native-audio-embed|native-video-embed|<audio\b|<video\b", p.html, re.I)
                   and len(texto_puro(p.html).split()) < 400):
        log(f"fora (áudio/vídeo): {p.publicacao} — {p.titulo}")
        return False
    if PAYWALL.search(texto_puro(p.html)) or tem_leia_mais(p.html):
        if not completar_pago(p, sid):
            log(f"fora (prévia): {p.publicacao} — {p.titulo}")
            return False
    return True


# ───────────────────────────── seleção ─────────────────────────────

def selecionar(posts: list[Post], cfg: dict, agora: dt.datetime, amostra: bool,
               sid: str | None = None, ja_saiu: frozenset[str] = frozenset()) -> list[Post]:
    """Os textos completos mais recentes que ainda não saíram em edições anteriores."""
    sel = cfg["selecao"]
    dias = sel.get("janela_dias", 7)
    todos = sorted(posts, key=lambda p: p.data, reverse=True)
    posts, antigos = todos, []
    if not amostra:
        limite = agora - dt.timedelta(days=dias)
        nao_lidos = [p for p in todos if p.link not in ja_saiu]
        posts = [p for p in nao_lidos if p.data >= limite]
        antigos = [p for p in nao_lidos if p.data < limite]
        log(f"{len(posts)} posts dos últimos {dias} dias ainda não saíram no jornal")

    # só textos completos; respeita o limite por publicação e para de consultar quando há de sobra
    aprovados: list[Post] = []
    por_pub: dict[str, int] = {}

    def aprovar_lote(lista: list[Post], meta: int) -> None:
        for p in lista:
            if len(aprovados) >= meta:
                break
            if por_pub.get(p.publicacao, 0) >= sel["max_por_publicacao"]:
                continue
            if aprovar(p, sid, consultar=not amostra):
                aprovados.append(p)
                por_pub[p.publicacao] = por_pub.get(p.publicacao, 0) + 1

    aprovar_lote(posts, sel["max_artigos"] * 2)

    # sem novidades: completa com textos antigos que ainda não saíram, sorteados
    minimo = sel.get("minimo_artigos", 1)
    if len(aprovados) < minimo and sel.get("usar_arquivo", True) and antigos:
        log(f"só {len(aprovados)} texto(s) novo(s); completando com textos do arquivo")
        sorteio = random.Random(agora.date().isoformat())
        sorteio.shuffle(antigos)
        antes = len(aprovados)
        aprovar_lote(antigos, sel["max_artigos"])
        for p in aprovados[antes:]:
            p.do_arquivo = True

    # alterna entre publicações (do mais recente para o mais antigo) para dar variedade
    filas: dict[str, list[Post]] = {}
    for p in aprovados:
        filas.setdefault(p.publicacao, []).append(p)
    candidatos, listas = [], list(filas.values())
    while any(listas):
        for f in listas:
            if f:
                candidatos.append(f.pop(0))

    ordem = curar(candidatos, cfg)
    if ordem:
        candidatos = ordem
    return candidatos[: sel["max_artigos"]]


def curar(posts: list[Post], cfg: dict) -> list[Post] | None:
    c = cfg.get("curadoria") or {}
    chave = os.environ.get("ANTHROPIC_API_KEY")
    if not (c.get("ativa") and chave and posts):
        return None
    itens = "\n".join(
        f"[{i}] {p.publicacao} — {p.titulo}. {p.subtitulo} | {texto_puro(p.html)[:500]}"
        for i, p in enumerate(posts)
    )
    n = cfg["selecao"]["max_artigos"]
    prompt = (
        "Você é o editor de um jornal matinal pessoal. "
        f"Interesses do leitor: {c.get('interesses', '')}\n\n"
        f"Candidatos:\n{itens}\n\n"
        f"Escolha até {n} textos e ordene do mais importante ao menos importante "
        "(o primeiro vira a manchete). Responda apenas com JSON no formato "
        '{"ordem": [índices]}.'
    )
    corpo = json.dumps({
        "model": c.get("modelo", "claude-haiku-5-5"),
        "max_tokens": 300,
        "messages": [{"role": "user", "content": prompt}],
    }).encode()
    req = urllib.request.Request(
        "https://api.anthropic.com/v1/messages", data=corpo, method="POST",
        headers={"x-api-key": chave, "anthropic-version": "2023-06-01",
                 "content-type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            resp = json.load(r)
        txt = "".join(b.get("text", "") for b in resp.get("content", []))
        idx = json.loads(re.search(r"\{.*\}", txt, re.S).group(0))["ordem"]
        escolhidos = [posts[i] for i in idx if isinstance(i, int) and 0 <= i < len(posts)]
        log(f"curadoria: {len(escolhidos)} escolhidos")
        vistos, unicos = set(), []
        for p in escolhidos:
            if id(p) not in vistos:
                vistos.add(id(p))
                unicos.append(p)
        return unicos or None
    except Exception as e:  # noqa: BLE001
        log(f"curadoria falhou ({e}); usando ordem padrão")
        return None


# ───────────────────────────── imagens ─────────────────────────────

_cache_img: dict[str, bytes | None] = {}


def baixar_imagem(url: str, base: str = "", largura_max: int = 1000) -> bytes | None:
    """Baixa, converte para tons de cinza e comprime (JPEG) para e-ink."""
    if not url:
        return None
    chave = f"{base}|{url}|{largura_max}"
    if chave in _cache_img:
        return _cache_img[chave]
    dados = None
    try:
        if url.startswith(("http://", "https://")):
            req = urllib.request.Request(url, headers=dict(
                CABECALHOS, Accept="image/jpeg,image/png,image/webp;q=0.9,image/*;q=0.5"))
            with urllib.request.urlopen(req, timeout=25) as r:
                bruto = r.read()
        else:
            caminho = pathlib.Path(url.removeprefix("file://"))
            if not caminho.is_absolute():
                caminho = pathlib.Path(base) / caminho
            bruto = caminho.read_bytes()
        im = ImageOps.exif_transpose(Image.open(io.BytesIO(bruto)))
        if im.mode in ("RGBA", "LA", "P"):
            im = im.convert("RGBA")
            fundo = Image.new("RGBA", im.size, "white")
            fundo.alpha_composite(im)
            im = fundo
        im = ImageOps.autocontrast(im.convert("L"), cutoff=1)
        if im.width > largura_max:
            im = im.resize((largura_max, round(im.height * largura_max / im.width)), Image.LANCZOS)
        if im.width < 40 or im.height < 40:      # pixels de rastreio, ícones
            raise ValueError("imagem pequena demais")
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=72, optimize=True)
        dados = buf.getvalue()
    except Exception as e:  # noqa: BLE001
        log(f"imagem ignorada ({url[:80]}…): {e}")
    _cache_img[chave] = dados
    return dados


# ───────────────────────────── limpeza do HTML ─────────────────────────────

REMOVER_TAGS = ["script", "style", "iframe", "form", "button", "svg", "video",
                "audio", "noscript", "source", "input", "object", "embed"]
REMOVER_CLASSES = [
    "subscription-widget-wrap", "subscription-widget", "subscribe-widget",
    "button-wrapper", "captioned-button-wrap", "image-link-expand",
    "restack-image", "view-image", "share-dialog", "post-ufi", "tweet",
    "poll-embed", "digest-post-embed", "youtube-wrap", "install-substack-app-embed",
    "community-chat", "apple-podcast-container", "spotify-wrap", "paywall-jump",
]
ATRIBUTOS_OK = {"href", "src", "alt", "id", "colspan", "rowspan"}


def texto_puro(h: str) -> str:
    return re.sub(r"\s+", " ", BeautifulSoup(h, "html.parser").get_text(" ")).strip()


def limpar(post: Post, registrar_imagem) -> str:
    soup = BeautifulSoup(post.html, "html.parser")
    for t in soup(["head", "title"]):
        t.decompose()
    for t in soup(["html", "body", "main", "article", "doc", "graphic"]):
        t.unwrap()
    for t in soup(REMOVER_TAGS):
        t.decompose()
    for cls in REMOVER_CLASSES:
        for t in soup.select("." + cls):
            t.decompose()
    for pic in soup.find_all("picture"):
        img = pic.find("img")
        pic.replace_with(img) if img else pic.decompose()
    for a in soup.find_all("a"):
        if a.find("img"):
            a.unwrap()
    for img in soup.find_all("img"):
        src = img.get("src") or img.get("data-src") or ""
        nome = registrar_imagem(src, post.base)
        if nome:
            img.attrs = {"src": nome, "alt": img.get("alt", "")}
        else:
            img.decompose()
    # títulos internos ficam abaixo do título do artigo
    for t in soup.find_all(["h1", "h2"]):
        t.name = "h3"
    for t in soup.find_all(["h5", "h6"]):
        t.name = "h4"
    # notas de rodapé do Substack apontam para a URL do post; torná-las internas
    for a in soup.find_all("a", href=True):
        m = re.search(r"#(footnote(?:-anchor)?-\d+)$", a["href"])
        if m:
            a["href"] = "#" + m.group(1)
    for t in soup.find_all(True):
        t.attrs = {k: v for k, v in t.attrs.items() if k in ATRIBUTOS_OK}
    # divs de embrulho sem conteúdo útil
    for d in soup.find_all("div"):
        if not d.get_text(strip=True) and not d.find("img"):
            d.decompose()
    for p in soup.find_all("p"):
        if not p.get_text(strip=True) and not p.find("img"):
            p.decompose()
    post.texto = re.sub(r"\s+", " ", soup.get_text(" ")).strip()  # antes da capitular
    capitular(soup)
    return str(soup)


PAYWALL = re.compile(
    r"for paid subscribers|keep reading with a \d+-day free trial|subscribe to .{0,60}to (keep|continue) reading"
    r"|exclusivo para assinantes|assine para continuar", re.I)


def eh_previa(p: Post) -> bool:
    """Posts pagos chegam truncados no RSS do Substack."""
    return bool(PAYWALL.search(texto_puro(p.html)))


def capitular(soup: BeautifulSoup) -> None:
    """Letra capitular no primeiro parágrafo de texto."""
    for p in soup.find_all("p"):
        if len(p.get_text(strip=True)) < 80:
            continue
        no = next((n for n in p.descendants if isinstance(n, NavigableString) and n.strip()), None)
        if no is None:
            return
        txt = str(no)
        i = len(txt) - len(txt.lstrip())
        k = i + 1
        if txt[i] in "“\"«'‘" and len(txt) > i + 1:
            k = i + 2
        if not txt[k - 1].isalpha():
            return
        span = soup.new_tag("span", attrs={"class": "capitular"})
        span.string = txt[i:k]
        antes, depois = NavigableString(txt[:i]), NavigableString(txt[k:])
        no.replace_with(antes)
        antes.insert_after(span)
        span.insert_after(depois)
        p["class"] = "abre"
        return


# ───────────────────────────── datas ─────────────────────────────

def data_extenso(d: dt.date) -> str:
    return f"{DIAS[d.weekday()]}, {d.day} de {MESES[d.month - 1]} de {d.year}"


def data_curta(d: dt.datetime) -> str:
    return f"{d.day} {MESES[d.month - 1][:3]}. {d.year}"


# ───────────────────────────── capa ─────────────────────────────

def data_uri(b: bytes | None) -> str | None:
    return "data:image/jpeg;base64," + base64.b64encode(b).decode() if b else None


def gerar_capa(cfg: dict, artigos: list[Post], hoje: dt.date, edicao: int, destino: pathlib.Path) -> bytes:
    env = Environment(loader=FileSystemLoader(RAIZ / "templates"), autoescape=True)
    w, h = cfg["capa"]["largura"], cfg["capa"]["altura"]
    slots = {}
    for nome, p in zip("ABCDEFG", artigos):
        slots[nome] = {
            "titulo": p.titulo, "subtitulo": p.subtitulo, "publicacao": p.publicacao,
            "autor": p.autor, "texto": p.texto[:1800], "n": p.n, "do_arquivo": p.do_arquivo,
            "img": data_uri(p.img_capa),
        }
    pagina = env.get_template("capa.html").render(
        j=cfg["jornal"], s=slots, w=w, h=h,
        base=[(k, c) for k, c in zip("DEFG", ("c1", "c2", "c3", "c4")) if k in slots], fontes=FONTES.as_uri(),
        data=data_extenso(hoje).upper(), edicao=edicao,
    )
    tmp = destino / "_capa.html"
    tmp.write_text(pagina, encoding="utf-8")

    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        try:
            nav = pw.chromium.launch()
        except Exception:  # noqa: BLE001  (sem o chromium do Playwright: usa o Chrome do sistema)
            exe = os.environ.get("CHROME_PATH") or shutil.which("google-chrome") or shutil.which("chromium")
            nav = pw.chromium.launch(executable_path=exe)
        pg = nav.new_page(viewport={"width": w, "height": h}, device_scale_factor=1)
        pg.goto(tmp.as_uri())
        pg.wait_for_function("document.body.dataset.pronto === '1'", timeout=30000)
        png = pg.screenshot(full_page=False)
        nav.close()
    tmp.unlink()
    im = Image.open(io.BytesIO(png)).convert("L")
    buf = io.BytesIO()
    im.save(buf, "PNG", optimize=True)
    return buf.getvalue()


# ───────────────────────────── EPUB ─────────────────────────────

def montar_epub(cfg: dict, artigos: list[Post], capa_png: bytes, hoje: dt.date,
                edicao: int, imagens: dict[str, bytes]) -> epub.EpubBook:
    j = cfg["jornal"]
    env = Environment(loader=FileSystemLoader(RAIZ / "templates"), autoescape=True)
    livro = epub.EpubBook()
    livro.set_identifier(f"jornal-{hoje.isoformat()}")
    livro.set_title(f"{j['nome']} — {data_curta(dt.datetime.combine(hoje, dt.time()))}")
    livro.set_language(j.get("idioma", "pt-BR"))
    livro.add_author(j["nome"])
    livro.add_metadata("DC", "date", hoje.isoformat())
    livro.add_metadata("DC", "publisher", j["nome"])
    livro.add_metadata("DC", "description", " · ".join(p.titulo for p in artigos))
    livro.add_metadata("DC", "subject", "Jornal")
    # série: na estante as edições aparecem agrupadas e numeradas
    livro.add_metadata(None, "meta", "", {"name": "calibre:series", "content": j["nome"]})
    livro.add_metadata(None, "meta", "", {"name": "calibre:series_index", "content": str(edicao)})
    livro.add_metadata(None, "meta", j["nome"], {"property": "belongs-to-collection", "id": "serie"})
    livro.add_metadata(None, "meta", "series", {"refines": "#serie", "property": "collection-type"})
    livro.add_metadata(None, "meta", str(edicao), {"refines": "#serie", "property": "group-position"})
    livro.set_cover("capa.png", capa_png, create_page=True)

    css = epub.EpubItem(uid="css", file_name="estilo/jornal.css", media_type="text/css",
                        content=(RAIZ / "templates" / "jornal.css").read_bytes())
    livro.add_item(css)
    for f in sorted(FONTES.glob("*.ttf")):
        livro.add_item(epub.EpubItem(uid="f-" + f.stem, file_name=f"fonts/{f.name}",
                                     media_type="font/ttf", content=f.read_bytes()))
    for nome, dados in imagens.items():
        im = epub.EpubImage()
        im.file_name, im.media_type, im.content = nome, "image/jpeg", dados
        im.id = "i-" + pathlib.Path(nome).stem
        livro.add_item(im)

    def pagina(nome, titulo, conteudo):
        c = epub.EpubHtml(title=titulo, file_name=nome, lang=j.get("idioma", "pt-BR"))
        c.content = conteudo
        c.add_item(css)
        livro.add_item(c)
        return c

    sumario = pagina("sumario.xhtml", "Nesta edição", env.get_template("sumario.html").render(
        j=j, artigos=artigos, data=data_extenso(hoje), edicao=edicao))
    caps = []
    for p in artigos:
        caps.append(pagina(p.arquivo, p.titulo, env.get_template("artigo.html").render(
            p=p, data=data_curta(p.data), corpo=p.corpo)))

    livro.toc = [epub.Link("sumario.xhtml", "Nesta edição", "sumario")] + caps
    livro.add_item(epub.EpubNcx())
    livro.add_item(epub.EpubNav())
    capa_pg = livro.get_item_with_id("cover")
    capa_pg.is_linear = True          # a capa é a primeira página da leitura
    livro.spine = [capa_pg, sumario] + caps
    return livro


# ───────────────────────────── principal ─────────────────────────────

def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", default=RAIZ / "config.yaml")
    ap.add_argument("--amostra", action="store_true", help="usa os feeds locais de samples/")
    ap.add_argument("--saida", default=RAIZ / "out")
    args = ap.parse_args()

    cfg = yaml.safe_load(pathlib.Path(args.config).read_text(encoding="utf-8"))
    fuso = ZoneInfo(cfg["jornal"].get("fuso", "America/Sao_Paulo"))
    agora = dt.datetime.now(dt.timezone.utc)
    hoje = agora.astimezone(fuso).date()
    fundado = cfg["jornal"].get("fundado_em") or hoje
    if isinstance(fundado, str):
        fundado = dt.date.fromisoformat(fundado)
    edicao = max(1, (hoje - fundado).days + 1)

    sid = os.environ.get("SUBSTACK_SID", "").strip() or None

    # 1. coleta
    posts: list[Post] = []
    if args.amostra:
        for f in sorted((RAIZ / "samples").glob("*.xml")):
            posts += ler_feed(str(f), base=str(f.parent))
    else:
        for f in coletar_fontes(cfg, sid):
            posts += ler_feed(f["url"], subdominio=f["subdominio"])
    if not posts:
        sys.exit("Nenhum post encontrado. Se a lista de assinaturas foi bloqueada pelo Substack, "
                 "coloque suas newsletters em substack.extras no config.yaml.")

    # 2. seleção / curadoria
    saida = pathlib.Path(args.saida)
    segredo = os.environ.get("JORNAL_SEGREDO", "").strip("/")
    if segredo:
        saida = saida / segredo
    saida.mkdir(parents=True, exist_ok=True)

    # histórico: o que já saiu em edições anteriores não se repete
    hist_arq = saida / "historico.json"
    try:
        historico: dict[str, str] = json.loads(hist_arq.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        historico = {}
    ja_saiu = frozenset(link for link, dia in historico.items() if dia != hoje.isoformat())

    artigos = selecionar(posts, cfg, agora, args.amostra, sid, ja_saiu)
    log(f"edição nº {edicao}: {len(artigos)} artigos")
    if not artigos:
        sys.exit("Nenhum texto completo novo para publicar; a edição não foi gerada.")

    # 3. limpeza + imagens
    imagens: dict[str, bytes] = {}

    def registrar(src: str, base: str) -> str | None:
        dados = baixar_imagem(src, base)
        if not dados:
            return None
        nome = f"img/{hashlib.sha1(src.encode()).hexdigest()[:12]}.jpg"
        imagens[nome] = dados
        return nome

    for i, p in enumerate(artigos, 1):
        p.n, p.arquivo = i, f"artigo{i:02d}.xhtml"
        p.corpo = limpar(p, registrar)
        p.previa = eh_previa(p)
        p.img_capa = baixar_imagem(p.imagem, p.base, 900) if p.imagem else None
        if not p.img_capa:  # primeira imagem do texto, se houver
            m = re.search(r'src="(img/[^"]+)"', p.corpo)
            p.img_capa = imagens.get(m.group(1)) if m else None

    # 4. capa + EPUB

    capa = gerar_capa(cfg, artigos, hoje, edicao, saida)
    (saida / "capa.png").write_bytes(capa)
    livro = montar_epub(cfg, artigos, capa, hoje, edicao, imagens)
    arq = saida / f"jornal-{hoje.isoformat()}.epub"
    epub.write_epub(str(arq), livro, {})
    shutil.copyfile(arq, saida / "latest.epub")
    (saida / "edicao.txt").write_text(hoje.isoformat() + "\n")
    if not args.amostra:
        corte = (hoje - dt.timedelta(days=60)).isoformat()
        historico = {k: v for k, v in historico.items() if v >= corte}
        historico.update({p.link: hoje.isoformat() for p in artigos})
        hist_arq.write_text(json.dumps(historico, indent=1, ensure_ascii=False), encoding="utf-8")
    log(f"pronto: {arq} ({arq.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
