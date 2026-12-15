#!/usr/bin/env python3
"""Fase 4 bis del procedimiento único: el logotipo de cada ficha, sacado de su web propia.

Petición de Miguel (11-dic-2026): «si existe un logotipo para un establecimiento,
inclúyelo en su ficha». Decisión de Miguel: se guarda una copia pequeña propia
(unos 4 KB, WebP) en el repositorio, que se publica con la web en GitHub Pages:
gasto cero y sin tocar el ancho de banda de Supabase. En la ficha solo se guarda
la ruta (`data.l`, p. ej. «logos/abc123.webp») y de dónde salió (`data.l_origen`).

Reglas (las del procedimiento, aplicadas al logo):
- Solo fichas cuya web ya se confirmó como propia en la fase 4 (tienen una fuente
  `web_oficial`): así no se coge el logo de otro negocio, de un portal o de una cadena.
- Solo la portada de esa web, respetando robots.txt (robot `Xiclana-RAD`).
- Orden de preferencia: logo declarado en sus datos estructurados (JSON-LD), imagen
  marcada como «logo» en la cabecera, icono de la web para móviles (apple-touch-icon)
  o icono grande. Nunca la foto para redes (og:image), que suele ser una foto.
- Se descartan sellos y logos ajenos: Kit Digital, fondos europeos, medios de pago,
  redes sociales, plantillas (Wix, WordPress...), premios y guías.
- La imagen debe ser real: tamaño mínimo, proporción razonable, no de un solo color.
- Solo rellena huecos: si la ficha ya tiene logo, no se toca.
- Siempre se simula primero y se revisa la hoja de contacto (revision-logos.html).

Uso:
  python v3/logo_web_propia.py --self-test
  python v3/logo_web_propia.py --simular --max-fichas 60 --salida /tmp/logos   (no guarda nada)
  python v3/logo_web_propia.py --descargar --max-fichas 300                     (escribe v3/logos y logos-plan.json)
  python v3/logo_web_propia.py --aplicar logos-plan.json                        (apunta el logo en cada ficha)
"""
import argparse, hashlib, html, io, json, pathlib, re, sys, tempfile, time, urllib.parse, urllib.request
from collections import Counter
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser

ROOT = pathlib.Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
import rastreo_web_publico as rad
import leer_web_propia as lector

CARPETA_LOGOS = ROOT / "logos"
CLAVE_ESTADO = "logos_web_propia"
REINTENTO_DIAS = 60
MAX_BYTES_IMAGEN = 1_500_000
MAX_BYTES_SVG = 400_000
CAJA = (240, 120)  # doble de lo que se ve (120x60) para pantallas nítidas
SECTORES = ("ocio", "negocio")

# Sellos, logos ajenos e imágenes de plantilla que aparecen marcados como «logo».
AJENOS = re.compile(
    r"(?i)kit[\s_-]*digital|next[\s_-]*generation|nextgen|uni[oó]n[\s_-]*europea|european|\beu[\s_-]|feder|fse\b|"
    r"plan[\s_-]*de[\s_-]*recuperaci|prtr|ministerio|gobierno|junta[\s_-]*de[\s_-]*andaluc|diputaci|ayuntamiento|"
    r"financiad|fondos|acelera[\s_-]*pyme|red\.es|camara[\s_-]*de[\s_-]*comercio|"
    r"\bwix\b|wordpress|woocommerce|elementor|squarespace|shopify|godaddy|webnode|jimdo|powered|"
    r"\bvisa\b|mastercard|paypal|bizum|amex|stripe|redsys|"
    r"google|facebook|instagram|tripadvisor|thefork|eltenedor|booking|whatsapp|twitter|tiktok|youtube|linkedin|"
    r"pinterest|glovo|just[\s_-]*eat|uber[\s_-]*eats|trustpilot|"
    r"michelin|soles[\s_-]*repsol|guia[\s_-]*repsol|award|premio|certific|sello|\biso[\s_-]?\d|"
    r"placeholder|default|dummy|blank|spinner|loading|lazy|pixel|spacer|1x1|"
    r"partner|sponsor|patrocin|colabora|cliente|marca[s]?[\s_-]*(?:que|con)|"
    r"logo[\s_-]*(?:footer|pie)|footer[\s_-]*logo|kit_digital|gdpr|cookie|/plugins/|advantix|composici[oó]n|opiniones|verificad|skeepers|rese[ñn]as|reviews?\b")
TIPOS_ENTIDAD = re.compile(r"(?i)organization|business|restaurant|store|hotel|lodging|bar|cafe|shop|club|"
                           r"service|clinic|dentist|school|agency|establishment|place|brand")


def ahora():
    return datetime.now(timezone.utc)


class LectorLogos(HTMLParser):
    """Recoge las imágenes y los iconos de la portada con su contexto."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.pila = []  # (etiqueta, clase+id)
        self.imagenes = []  # dict(src, alt, contexto, en_cabecera, en_pie, en_enlace_inicio, orden)
        self.iconos = []  # dict(href, rel, sizes, type)
        self._enlace = None

    def handle_starttag(self, tag, attrs):
        a = {k: (v or "") for k, v in attrs}
        marca = (a.get("class", "") + " " + a.get("id", "")).strip()
        if tag == "link":
            rel = a.get("rel", "").lower()
            if "icon" in rel and a.get("href"):
                self.iconos.append({"href": a["href"], "rel": rel, "sizes": a.get("sizes", ""), "type": a.get("type", "")})
            return
        if tag == "a":
            self._enlace = a.get("href", "")
        if tag == "img":
            src = a.get("src", "")
            # Plantillas con carga diferida: la imagen real va en data-src o srcset.
            for k in ("data-src", "data-lazy-src", "data-original"):
                if a.get(k) and (not src or src.startswith("data:")):
                    src = a[k]
            if (not src or src.startswith("data:")) and a.get("srcset"):
                src = a["srcset"].split(",")[0].strip().split(" ")[0]
            if src and not src.startswith("data:"):
                etiquetas = [t for t, _m in self.pila]
                self.imagenes.append({
                    "src": src, "alt": a.get("alt", ""), "propio": marca,
                    "contexto": " ".join(m for _t, m in self.pila[-4:]) + " " + marca,
                    "en_cabecera": "header" in etiquetas or "nav" in etiquetas
                                   or any(re.search(r"(?i)header|cabecera|navbar|masthead|top-?bar", m) for _t, m in self.pila),
                    "en_pie": "footer" in etiquetas or any(re.search(r"(?i)footer|\bpie\b", m) for _t, m in self.pila),
                    "en_enlace_inicio": self._enlace is not None and _es_inicio(self._enlace),
                    "orden": len(self.imagenes),
                })
            return
        if tag in ("br", "hr", "meta", "input", "source", "wbr", "area", "base", "col", "embed", "param", "track"):
            return
        self.pila.append((tag, marca))

    def handle_endtag(self, tag):
        if tag == "a":
            self._enlace = None
        for i in range(len(self.pila) - 1, -1, -1):
            if self.pila[i][0] == tag:
                del self.pila[i:]
                break


def _es_inicio(href):
    partes = urllib.parse.urlsplit(href.strip())
    return partes.path.strip("/").lower() in ("", "es", "inicio", "home", "index.html", "index.php") and not partes.query


def _mayor_tamano(sizes):
    nums = [int(n) for n in re.findall(r"(\d+)x\d+", sizes or "")]
    return max(nums) if nums else 0


def logo_jsonld(jsonld):
    for ent in jsonld:
        if not isinstance(ent, dict):
            continue
        tipo = ent.get("@type")
        tipo = " ".join(tipo) if isinstance(tipo, list) else str(tipo or "")
        logo = ent.get("logo")
        if logo and (not tipo or TIPOS_ENTIDAD.search(tipo)):
            if isinstance(logo, list):
                logo = logo[0] if logo else ""
            if isinstance(logo, dict):
                logo = logo.get("url") or logo.get("contentUrl") or ""
            if isinstance(logo, str) and logo.strip():
                return logo.strip()
    return ""


def candidatos(cuerpo_html, url_base, nombre="", host=""):
    """Lista ordenada de (url_absoluta, origen) donde puede estar el logo del negocio."""
    lector_html = LectorLogos()
    pagina = rad.Page()
    for p in (lector_html, pagina):
        try:
            p.feed(cuerpo_html)
        except Exception:
            pass
    jsonld = []
    for raw in pagina.jsonld:
        try:
            jsonld.extend(rad.flatten_jsonld(json.loads(raw)))
        except Exception:
            pass
    salida = []

    def añadir(u, origen):
        u = urllib.parse.urljoin(url_base, html.unescape(str(u or "").strip()))
        if urllib.parse.urlsplit(u).scheme in ("http", "https") and not AJENOS.search(urllib.parse.unquote(u)) \
                and u not in [x for x, _o in salida]:
            salida.append((u, origen))

    j = logo_jsonld(jsonld)
    if j:
        añadir(j, "datos_estructurados")
    claves = [t for t in lector.tokens_nombre(nombre) if len(t) >= 4]
    dominio = (host or lector.host_de(url_base)).split(".")[0]

    def puntos(img):
        texto = (img["src"] + " " + img["alt"] + " " + img["contexto"]).lower()
        if AJENOS.search(urllib.parse.unquote(img["src"]) + " " + img["alt"] + " " + img["propio"]) or img["en_pie"]:
            return -1
        p = 0
        if re.search(r"logo|brand|marca|emblem|isotipo|site-?title|custom-logo", texto):
            p += 3
        if img["en_cabecera"]:
            p += 2
        if img["en_enlace_inicio"]:
            p += 2
        nombre_txt = rad.norm(img["alt"] + " " + urllib.parse.unquote(img["src"]))
        if any(c in nombre_txt for c in claves) or (len(dominio) >= 4 and dominio in nombre_txt.replace(" ", "")):
            p += 1
        return p

    # Una imagen vale como logo si se marca como logo o, sin decirlo, está en la cabecera,
    # enlaza a la portada y lleva el nombre del negocio (11-dic: «advantix.png» en Garola).
    def dice_logo(i):
        return re.search(r"(?i)logo|brand|marca|emblem|isotipo|site-?title|custom-logo", i["src"] + " " + i["alt"] + " " + i["contexto"])
    buenas = [(puntos(i), i["orden"], i) for i in lector_html.imagenes]
    buenas = [x for x in buenas if (x[0] >= 3 and dice_logo(x[2])) or x[0] >= 5]
    # Fuertes: el archivo o su texto alternativo dicen «logo» o el nombre del negocio. Las demás
    # (solo el contenedor lo dice) van detrás del icono de la web (11-dic: «adtab.png» en Garola).
    def fuerte(i):
        t = rad.norm(i["alt"] + " " + urllib.parse.unquote(i["src"]))
        return bool(re.search(r"logo|brand|marca|isotipo", t) or any(c in t for c in claves)
                    or (len(dominio) >= 4 and dominio in t.replace(" ", "")))
    elegidas = [x[2] for x in sorted(buenas, key=lambda x: (-x[0], x[1]))[:3]]
    for img in [i for i in elegidas if fuerte(i)]:
        añadir(img["src"], "imagen_logo_portada")
    iconos = sorted(lector_html.iconos, key=lambda i: ("apple-touch" not in i["rel"], -_mayor_tamano(i["sizes"])))
    for ico in iconos:
        if "apple-touch" in ico["rel"] or _mayor_tamano(ico["sizes"]) >= 96:
            añadir(ico["href"], "icono_web")
    for img in [i for i in elegidas if not fuerte(i)]:
        añadir(img["src"], "imagen_logo_portada")
    return salida


def es_svg_seguro(datos):
    if len(datos) > MAX_BYTES_SVG:
        return False
    texto = datos.decode("utf-8", errors="replace").lower()
    if "<svg" not in texto:
        return False
    return not re.search(r"<script|<foreignobject|\son\w+\s*=|javascript:|<iframe|<!entity|xlink:href\s*=\s*[\"']https?:", texto)


def reducir(datos, tipo=""):
    """Devuelve (extension, bytes, es_claro) de una copia pequeña, o (None, motivo, False) si no vale."""
    cabeza = datos[:400].lstrip().lower()
    if "svg" in tipo or cabeza.startswith(b"<svg") or (cabeza.startswith(b"<?xml") and b"<svg" in datos[:2000].lower()):
        # 11-dic: un SVG blanco no se distingue por el nombre; se pasa a imagen y se trata como las demás.
        if not es_svg_seguro(datos):
            return None, "svg_no_seguro_o_grande", False
        try:
            import cairosvg
            datos = cairosvg.svg2png(bytestring=datos, output_width=CAJA[0] * 2, unsafe=False)
        except Exception:
            return None, "svg_no_se_puede_dibujar", False
    try:
        from PIL import Image
    except ImportError:  # pragma: no cover
        return None, "falta_pillow", False
    try:
        im = Image.open(io.BytesIO(datos))
        im.load()
    except Exception:
        return None, "no_es_imagen", False
    if getattr(im, "n_frames", 1) > 1:
        im.seek(0)
    im = im.convert("RGBA")
    alfa = im.getchannel("A")
    caja = alfa.point(lambda v: 255 if v > 8 else 0).getbbox()
    if not caja:
        return None, "imagen_transparente", False
    im = im.crop(caja)
    w, h = im.size
    if max(w, h) < 48 or min(w, h) < 16:
        return None, "imagen_demasiado_pequena", False
    if not (1 / 6 <= w / h <= 9):  # los logotipos de solo letras son muy apaisados
        return None, "proporcion_rara", False
    muestra = im.copy()
    muestra.thumbnail((64, 64))
    colores = muestra.convert("RGB").getcolors(64 * 64) or []
    if len(colores) < 2:
        return None, "un_solo_color", False
    # Logo claro (blanco sobre transparente): en la ficha irá sobre fondo oscuro.
    crudo = muestra.tobytes()
    visibles = [tuple(crudo[i:i + 4]) for i in range(0, len(crudo), 4) if crudo[i + 3] > 128]
    claro = bool(visibles) and len(visibles) < 0.97 * muestra.width * muestra.height and \
        sum(0.299 * r + 0.587 * g + 0.114 * b for r, g, b, _a in visibles) / len(visibles) > 200
    im.thumbnail(CAJA, Image.LANCZOS)
    for calidad in (88, 75, 60):
        salida = io.BytesIO()
        im.save(salida, "WEBP", quality=calidad, method=6)
        if salida.tell() <= 12_000:
            break
    return "webp", salida.getvalue(), claro


def descargar(url):
    """Descarga una imagen respetando robots.txt y un tamaño máximo."""
    if not rad.allowed(url):
        return None, "", "robots_no_permite"
    req = urllib.request.Request(url, headers={"User-Agent": rad.UA, "Accept": "image/avif,image/webp,image/png,image/svg+xml,image/*;q=0.8"})
    with urllib.request.urlopen(req, timeout=rad.TIMEOUT) as r:
        tipo = r.headers.get_content_type() or ""
        datos = r.read(MAX_BYTES_IMAGEN + 1)
    if len(datos) > MAX_BYTES_IMAGEN:
        return None, tipo, "imagen_demasiado_grande"
    if tipo and not (tipo.startswith("image/") or tipo in ("application/octet-stream", "binary/octet-stream", "text/xml", "application/xml")):
        return None, tipo, "no_es_imagen"
    return datos, tipo, ""


def nombre_archivo(ident, ext, claro=False):
    """El sufijo «-claro» avisa a la web de que el logo es blanco y va sobre fondo oscuro."""
    limpio = re.sub(r"[^A-Za-z0-9_-]", "_", str(ident))[:40]
    corto = hashlib.sha1(str(ident).encode()).hexdigest()[:6]
    return f"{limpio}-{corto}{'-claro' if claro else ''}.{ext}"


def buscar_logo(ficha):
    """Lee la portada de la web propia y devuelve dict con el logo listo, o con el motivo de no tenerlo."""
    web = str(ficha.get("w") or "").strip()
    if not rad.allowed(web):
        return {"motivo": "robots_no_permite"}
    cuerpo, final, tipo = rad.get(web)
    if "html" not in tipo and "<html" not in cuerpo[:1000].lower():
        return {"motivo": "portada_no_html"}
    host = lector.host_de(final)
    if host != lector.host_de(web) and any(host == h or host.endswith("." + h) for h in lector.HOSTS_NO_PROPIOS):
        return {"motivo": "redirige_a_otro_sitio"}
    lista = candidatos(cuerpo, final, ficha.get("n") or "", host)
    if not lista:
        return {"motivo": "sin_logo_en_portada"}
    descartes = []
    for url, origen in lista[:4]:
        try:
            datos, tipo_img, motivo = descargar(url)
        except Exception as exc:
            descartes.append({"url": url, "motivo": "error_descarga", "error": str(exc)[:120]})
            continue
        if not datos:
            descartes.append({"url": url, "motivo": motivo})
            continue
        ext, contenido, claro = reducir(datos, tipo_img)
        if not ext:
            descartes.append({"url": url, "motivo": contenido})
            continue
        return {"motivo": "logo_encontrado", "origen": origen, "url": url, "ext": ext, "bytes": contenido, "claro": claro,
                "pagina": final, "descartes": descartes}
    return {"motivo": "candidatos_descartados", "descartes": descartes}


def activas(data):
    return [x for x in data.get("items", []) if isinstance(x, dict) and x.get("id")
            and x.get("is_published") is True and not x.get("_xiclana_deleted")
            and str(x.get("t") or "").strip().lower() in SECTORES]


def web_confirmada(item):
    """Solo fichas cuya web ya se aceptó como propia (fase 4) y siguen con esa web."""
    fuentes = item.get("fuentes_datos")
    if not isinstance(fuentes, list) or not str(item.get("w") or "").strip():
        return False
    return any(isinstance(x, dict) and x.get("tipo") == "web_oficial" for x in fuentes)


def pendientes(data, intentos, hoy=None):
    hoy = hoy or ahora()
    limite = hoy - timedelta(days=REINTENTO_DIAS)
    cola = []
    for item in activas(data):
        if str(item.get("l") or "").strip() or not web_confirmada(item):
            continue
        ok, _m = lector.es_web_propia(item.get("w"))
        if not ok:
            continue
        previo = intentos.get(str(item["id"]))
        if isinstance(previo, dict) and previo.get("web") == item.get("w"):
            try:
                if datetime.fromisoformat(str(previo.get("fecha_utc"))) >= limite:
                    continue
            except ValueError:
                pass
        cola.append(str(item["id"]))
    return cola


def hoja_revision(filas, carpeta):
    """Página HTML con cada logo encontrado, para revisarlos a ojo antes de guardar."""
    trozos = ["<!doctype html><meta charset=utf-8><title>Revisión de logos</title><style>"
              "body{font-family:system-ui;margin:1rem;background:#f6f1e6}h1{font-size:1.2rem}"
              ".g{display:grid;grid-template-columns:repeat(auto-fill,minmax(230px,1fr));gap:.7rem}"
              ".c{background:#fff;border:1px solid #d9a441;border-radius:10px;padding:.6rem;font-size:.8rem}"
              ".l{height:60px;display:flex;align-items:center;justify-content:center;background:#fff;border:1px dashed #ccc;border-radius:6px;margin-bottom:.4rem}"
              ".l img{max-height:60px;max-width:120px;object-fit:contain}.l.claro{background:#102b46}.o{color:#666}.n{font-weight:700}</style>"
              f"<h1>Logos encontrados: {sum(1 for f in filas if f.get('archivo'))} de {len(filas)} fichas leídas</h1><div class=g>"]
    for f in filas:
        if not f.get("archivo"):
            continue
        trozos.append(f"<div class=c><div class='l{" claro" if "-claro." in f["archivo"] else ""}'><img src='{html.escape(f['archivo'])}' alt=''></div>"
                      f"<div class=n>{html.escape(str(f.get('nombre') or ''))}</div>"
                      f"<div><a href='{html.escape(str(f.get('web') or ''))}'>{html.escape(lector.host_de(f.get('web')))}</a></div>"
                      f"<div class=o>{html.escape(f.get('origen', ''))} · {f.get('peso', 0)} bytes</div></div>")
    trozos.append("</div><h2>Sin logo</h2><ul>")
    for f in filas:
        if not f.get("archivo"):
            trozos.append(f"<li>{html.escape(str(f.get('nombre') or ''))} — {html.escape(f.get('motivo', ''))}</li>")
    trozos.append("</ul>")
    (carpeta / "revision-logos.html").write_text("".join(trozos), encoding="utf-8")


def guardar_intentos(intentos):
    import catalogo_supabase as catalog
    with tempfile.TemporaryDirectory(prefix="xiclana-logos-meta-") as tmp:
        path = pathlib.Path(tmp) / "meta.json"
        path.write_text(json.dumps({"items": [], CLAVE_ESTADO: intentos}, ensure_ascii=False), encoding="utf-8")
        catalog.sync_metadata(path, [CLAVE_ESTADO])


def aplicar_plan(plan_path):
    """Apunta en cada ficha la ruta de su logo (ya publicado). Solo si la ficha no tiene logo."""
    import catalogo_supabase as catalog
    base, key = catalog.connection()
    plan = json.loads(pathlib.Path(plan_path).read_text(encoding="utf-8"))
    hoy = ahora().date().isoformat()
    resumen = Counter()
    for paso in plan.get("logos", []):
        ident = str(paso["id"])
        filas, _ = catalog.request(base + "/listings?" + urllib.parse.urlencode(
            {"select": "id,data,is_published,is_deleted,updated_at", "id": "eq." + ident}), key)
        if not filas or filas[0].get("is_deleted") or filas[0].get("is_published") is not True:
            resumen["ficha_inactiva"] += 1
            continue
        fila = filas[0]
        datos = dict(fila.get("data") or {})
        if str(datos.get("l") or "").strip():
            resumen["ya_tenia_logo"] += 1
            continue
        datos["l"] = "logos/" + paso["archivo"]
        datos["l_origen"] = paso["url"]
        fuentes = list(datos.get("fuentes_datos") or []) if isinstance(datos.get("fuentes_datos"), list) else []
        fuentes.append({"url": paso["pagina"], "tipo": "logo_web_oficial", "campos": ["logo"], "fecha": hoy,
                        "imagen": paso["url"], "origen": paso["origen"]})
        datos["fuentes_datos"] = fuentes
        filtro = {"id": "eq." + ident, "updated_at": "eq." + fila["updated_at"] if fila.get("updated_at") else "is.null"}
        res, cab = catalog.request(base + "/listings?" + urllib.parse.urlencode(filtro), key, method="PATCH",
                                   payload={"data": datos, "updated_at": ahora().isoformat()}, headers=catalog.PREFER_MINIMAL)
        resumen["logo_anadido" if catalog.affected_rows(res, cab) else "cambio_concurrente"] += 1
    print(json.dumps({"aplicar_logos": dict(resumen)}, ensure_ascii=False), flush=True)
    return resumen


def self_test():
    pagina = """<html><head><link rel="icon" href="/favicon.ico"><link rel="apple-touch-icon" sizes="180x180" href="/apple.png">
    <script type="application/ld+json">{"@type":"Restaurant","name":"Venta Bonilla","logo":{"@type":"ImageObject","url":"/img/vb-logo.png"}}</script></head>
    <body><header class="site-header"><a href="/"><img class="custom-logo" src="/img/cabecera-logo.png" alt="Venta Bonilla"></a></header>
    <main><img src="/img/plato.jpg" alt="Plato"></main>
    <footer><img src="/img/logo-kit-digital.png" alt="Financiado por la Unión Europea"><img src="/img/logo-pie.png" alt="logo"></footer></body></html>"""
    lista = candidatos(pagina, "https://ventabonilla.com/", "Venta Bonilla", "ventabonilla.com")
    assert [u for u, _o in lista] == ["https://ventabonilla.com/img/vb-logo.png", "https://ventabonilla.com/img/cabecera-logo.png",
                                      "https://ventabonilla.com/apple.png"], lista
    # Sin «logo» ni cabecera: no se toma ninguna foto; el Kit Digital nunca.
    lista = candidatos('<body><img src="/foto.jpg"><div class="logos"><img src="/kit-digital-logo.png"></div></body>', "https://x.es/", "X", "x.es")
    assert lista == [], lista
    # Carga diferida (data-src) y logo marcado solo en el contenedor.
    lista = candidatos('<div id="logo"><a href="https://x.es/"><img src="data:image/gif;base64,R0" data-src="/l.webp"></a></div>', "https://x.es/", "X", "x.es")
    assert lista and lista[0][0] == "https://x.es/l.webp", lista
    assert es_svg_seguro(b'<svg xmlns="http://www.w3.org/2000/svg"><path d="M0 0"/></svg>')
    assert not es_svg_seguro(b'<svg onload="alert(1)"></svg>')
    assert not es_svg_seguro(b'<svg><script>x</script></svg>')
    ext, _d, claro = reducir(b'<svg xmlns="http://www.w3.org/2000/svg" width="300" height="100"><rect x="120" y="30" width="170" height="40" fill="#fff"/><circle cx="50" cy="50" r="40" fill="#eee"/></svg>', "image/svg+xml")
    assert ext == "webp" and claro is True, (ext, claro)
    assert candidatos('<header><img class="logo" src="/up/composicion-logos-blanco-90.png"></header>', "https://e.es/", "Esencia", "e.es") == []
    from PIL import Image, ImageDraw
    def png(w, h, dibujar=True):
        im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        if dibujar:
            d = ImageDraw.Draw(im)
            d.rectangle([2, 2, w - 3, h - 3], fill=(16, 43, 70, 255))
            d.ellipse([w // 4, h // 4, w // 2, h // 2], fill=(220, 160, 68, 255))
        b = io.BytesIO(); im.save(b, "PNG"); return b.getvalue()
    ext, datos, claro = reducir(png(600, 200))
    assert ext == "webp" and len(datos) < 12_000 and not claro
    assert Image.open(io.BytesIO(datos)).size[0] <= CAJA[0]
    assert reducir(png(20, 20))[:2] == (None, "imagen_demasiado_pequena")
    assert reducir(png(1200, 60))[:2] == (None, "proporcion_rara")
    assert reducir(png(700, 100))[0] == "webp"  # logotipo de letras (Generali, Garola)
    lista = candidatos('<head><link rel="apple-touch-icon" href="/a.png"></head><header class="logo"><a href="/"><img src="/img/adtab.png"></a></header>', "https://garola.com/", "Garola", "garola.com")
    assert [u for u, _o in lista] == ["https://garola.com/a.png", "https://garola.com/img/adtab.png"], lista
    assert candidatos('<header><img class="logo" src="/i/OpinionesVerificadas-Logo.svg"></header>', "https://g.es/", "G", "g.es") == []
    assert reducir(png(200, 200, dibujar=False))[:2] == (None, "imagen_transparente")
    assert reducir(b"<html>no</html>")[:2] == (None, "no_es_imagen")
    # Logo blanco sobre transparente (11-dic: «logo-blanco.png»): se marca como claro.
    im = Image.new("RGBA", (300, 100), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    d.text((10, 10), "LOGO", fill=(255, 255, 255, 255)); d.rectangle([150, 20, 280, 80], fill=(250, 250, 250, 255))
    d.ellipse([10, 50, 60, 95], fill=(230, 230, 230, 255))
    b = io.BytesIO(); im.save(b, "PNG")
    assert reducir(b.getvalue())[2] is True
    assert nombre_archivo("x", "webp", True).endswith("-claro.webp")
    # Plugin de cookies (11-dic: «gdpr-logo.png» en El Fogón de Mariana) y producto en la cabecera.
    assert candidatos('<header><img class="logo" src="/wp-content/plugins/gdpr-cookie-compliance/dist/images/gdpr-logo.png"></header>', "https://f.es/", "Fogón", "f.es") == []
    assert candidatos('<header><a href="/"><img src="/img/advantix.png"></a></header>', "https://agricentrogarola.com/", "Garola", "agricentrogarola.com") == []
    assert candidatos('<header><a href="/"><img src="/img/garola.png"></a></header>', "https://agricentrogarola.com/", "Garola", "agricentrogarola.com") != []
    assert nombre_archivo("osm/node 1", "webp").startswith("osm_node_1-")
    hoy = datetime(2026, 12, 11, tzinfo=timezone.utc)
    data = {"items": [
        {"id": "a", "t": "ocio", "is_published": True, "w": "https://a.es/", "fuentes_datos": [{"tipo": "web_oficial"}]},
        {"id": "b", "t": "ocio", "is_published": True, "w": "https://b.es/", "fuentes_datos": [{"tipo": "web_oficial"}], "l": "logos/b.webp"},
        {"id": "c", "t": "ocio", "is_published": True, "w": "https://c.es/"},
        {"id": "d", "t": "ocio", "is_published": True, "w": "https://d.es/", "fuentes_datos": [{"tipo": "web_oficial"}]},
        {"id": "e", "t": "ocio", "is_published": True, "w": "https://e.es/carta/", "fuentes_datos": [{"tipo": "web_oficial"}]},
    ]}
    intentos = {"d": {"fecha_utc": "2026-12-01T00:00:00+00:00", "web": "https://d.es/"}}
    assert pendientes(data, intentos, hoy) == ["a"], pendientes(data, intentos, hoy)
    print("logo_web_propia: pruebas internas OK")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--simular", action="store_true", help="Busca y reduce logos en una carpeta aparte; no toca nada.")
    parser.add_argument("--descargar", action="store_true", help="Guarda los logos en v3/logos y escribe logos-plan.json.")
    parser.add_argument("--aplicar", default="", help="Apunta en Supabase los logos de un logos-plan.json ya publicado.")
    parser.add_argument("--max-fichas", type=int, default=60)
    parser.add_argument("--minutos", type=float, default=120)
    parser.add_argument("--ids", default="")
    parser.add_argument("--salida", default="revision-logos")
    args = parser.parse_args()
    if args.self_test:
        self_test()
        return
    if args.aplicar:
        aplicar_plan(args.aplicar)
        return
    if not (args.simular or args.descargar):
        parser.error("Indica --simular, --descargar o --aplicar.")

    import catalogo_supabase as catalog
    inicio = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="xiclana-logos-") as tmp:
        ruta = pathlib.Path(tmp) / "catalogo.json"
        catalog.export_catalog(ruta)
        data = json.loads(ruta.read_text(encoding="utf-8"))
    estado = data.get(CLAVE_ESTADO)
    intentos = estado if isinstance(estado, dict) else {}
    por_id = {str(x["id"]): x for x in activas(data)}
    cola = [x.strip() for x in args.ids.split(",") if x.strip()] if args.ids else pendientes(data, intentos)
    total = len(cola)
    cola = cola[:args.max_fichas]
    carpeta = pathlib.Path(args.salida) if args.simular else CARPETA_LOGOS
    carpeta.mkdir(parents=True, exist_ok=True)
    filas, plan = [], []
    print(json.dumps({"evento": "inicio", "pendientes": total, "en_esta_tanda": len(cola)}, ensure_ascii=False), flush=True)
    for n, ident in enumerate(cola, 1):
        if (time.monotonic() - inicio) / 60 > args.minutos:
            break
        ficha = por_id.get(ident)
        if not ficha:
            continue
        fila = {"id": ident, "nombre": ficha.get("n"), "web": ficha.get("w")}
        try:
            r = buscar_logo(ficha)
        except Exception as exc:
            r = {"motivo": "error", "error": str(exc)[:160]}
        fila["motivo"] = r["motivo"]
        if r.get("bytes"):
            archivo = nombre_archivo(ident, r["ext"], r.get("claro"))
            (carpeta / archivo).write_bytes(r["bytes"])
            fila.update(archivo=archivo, origen=r["origen"], url=r["url"], pagina=r["pagina"], peso=len(r["bytes"]))
            plan.append({k: fila[k] for k in ("id", "archivo", "url", "pagina", "origen")})
        if r.get("descartes"):
            fila["descartes"] = r["descartes"]
        if r.get("error"):
            fila["error"] = r["error"]
        filas.append(fila)
        intentos[ident] = {"fecha_utc": ahora().isoformat(), "web": ficha.get("w"), "motivo": fila["motivo"]}
        print(json.dumps({"n": n, **{k: v for k, v in fila.items() if k != "descartes"}}, ensure_ascii=False), flush=True)
    resumen = {"pendientes_al_empezar": total, "fichas_leidas": len(filas), "logos": len(plan),
               "peso_total_bytes": sum(f.get("peso", 0) for f in filas),
               "motivos": dict(Counter(f["motivo"] for f in filas)), "detalle": filas}
    if args.simular:
        hoja_revision(filas, carpeta)
        (carpeta / "resultado.json").write_text(json.dumps(resumen, ensure_ascii=False, indent=2), encoding="utf-8")
    else:
        pathlib.Path("logos-plan.json").write_text(json.dumps({"logos": plan}, ensure_ascii=False, indent=2), encoding="utf-8")
        pathlib.Path("logos-resultado.json").write_text(json.dumps(resumen, ensure_ascii=False, indent=2), encoding="utf-8")
        guardar_intentos(intentos)
    print(json.dumps({k: v for k, v in resumen.items() if k != "detalle"}, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
