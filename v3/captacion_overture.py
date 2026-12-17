#!/usr/bin/env python3
"""Fase 1 y 2 del procedimiento único: captación mensual de Overture Maps.

Cada mes Overture Maps publica una versión nueva de sus lugares (datos abiertos,
licencia CDLA-Permissive-2.0). Este script:

1. Busca la última versión publicada (o la que se pida con --version).
2. Descarga solo los lugares de Chiclana (lecturas por rangos, gasto cero).
3. Los cruza con el catálogo (incluida la papelera y lo ya captado antes).
4. Prepara, SIN ESCRIBIR NADA EN LAS FICHAS:
   - alta.sql / deshacer-alta.sql: sitios que faltan, claros, con contacto.
   - completar.sql / deshacer-completar.sql: fichas emparejadas con seguridad
     (mismo nombre a menos de 150 m) a las que les falta web, redes o teléfono fijo.
   - dudosos.csv: parecidos a una ficha; se revisan siempre (lección Greda).
   - revisar.csv: posibles particulares o sin datos suficientes.
   - resumen.json y resumen.md con las cifras.

Las fichas solo cambian cuando Miguel ejecuta los SQL en el SQL Editor de la V3.
Nunca se guardan móviles (6xx/7xx): pueden ser de particulares (RGPD).
"""
import argparse
import csv
import io
import json
import math
import pathlib
import re
import sys
import tempfile
from collections import Counter
from datetime import datetime, timezone

ROOT = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import detector_google_places as D  # noqa: E402
import functools  # noqa: E402

# Se comparan miles de nombres contra miles de fichas: se recuerdan las palabras
# de cada nombre en vez de recalcularlas en cada comparación (mismo resultado).
D.palabras = functools.lru_cache(maxsize=None)(D.palabras)
D.familia = functools.lru_cache(maxsize=None)(D.familia)

BUCKET = "https://overturemaps-us-west-2.s3.us-west-2.amazonaws.com/"
CAJA = (-6.26, 36.29, -6.02, 36.48)  # oeste, sur, este, norte (término de Chiclana y alrededores)
CLAVE_ESTADO = "captacion_overture"
FUENTE = "Overture Maps"
LICENCIA = "CDLA-Permissive-2.0"
CP_CHICLANA = ("11130", "11138", "11139")
CP_FUERA = ("11149", "11100", "11140")
LOCALIDADES = ("chiclana", "sancti petri", "barrosa", "novo", "roche")

# Tipos que no son ocio ni negocio que interese dar de alta (lugares públicos,
# naturaleza, culto, viviendas, infraestructuras) o que suelen ser particulares.
EXCLUIR = (
    "private_lodging", "apartment", "condominium", "beach", "park", "national_park", "river", "lake",
    "island", "geographic", "historic_site", "monument", "sculpture", "landmark", "bridge",
    "religious", "worship", "church", "government", "community_and_government", "courthouse",
    "police", "military", "political", "civic_", "public_plaza", "public_utility", "utility_provider",
    "public_transit", "train_station", "atm", "playground", "recreational_trail", "parking",
    "ev_charging", "campus_building", "research_institute", "elementary_school", "preschool",
    "high_school", "senior_living", "hospital", "emergency", "social_or_community_service",
    "youth_organization", "family_service", "sport_league", "sport_team", "adult_entertainment",
    "cemetery", "funeral",
)

# (palabra clave del tipo de Overture, tipo de ficha, categoría de ficha). Gana la primera.
CATEGORIAS = (
    ("fast_food", "ocio", "Comida rápida"), ("food_truck", "ocio", "Comida rápida"),
    ("restaurant", "ocio", "Restaurante"), ("casual_eatery", "ocio", "Restaurante"),
    ("food_service", "ocio", "Restaurante"), ("food_and_drink", "ocio", "Restaurante"),
    ("dance_club", "ocio", "Discoteca"), ("nightlife", "ocio", "Discoteca"),
    ("bar", "ocio", "Bar"), ("pub", "ocio", "Bar"), ("lounge", "ocio", "Bar"), ("brewery", "ocio", "Bar"),
    ("alcoholic_beverage_venue", "ocio", "Bar"), ("winery", "ocio", "Ocio y cultura"),
    ("cafe", "ocio", "Cafetería"), ("coffee", "ocio", "Cafetería"), ("non_alcoholic", "ocio", "Cafetería"),
    ("juice", "ocio", "Cafetería"), ("ice_cream", "ocio", "Heladería"), ("dessert", "ocio", "Heladería"),
    ("gym", "ocio", "Gimnasio"), ("fitness", "ocio", "Gimnasio"), ("golf", "ocio", "Golf"),
    ("marina", "ocio", "Náutica"), ("swimming_pool", "ocio", "Instalación deportiva"),
    ("sport", "ocio", "Instalación deportiva"), ("stadium", "ocio", "Instalación deportiva"),
    ("skate", "ocio", "Instalación deportiva"), ("museum", "ocio", "Museo"), ("art_gallery", "ocio", "Ocio y cultura"),
    ("arts_and_entertainment", "ocio", "Ocio y cultura"), ("music_venue", "ocio", "Ocio y cultura"),
    ("theatre", "ocio", "Ocio y cultura"), ("performing_arts", "ocio", "Ocio y cultura"),
    ("movie_theater", "ocio", "Ocio y cultura"), ("amusement", "ocio", "Ocio y cultura"),
    ("arcade", "ocio", "Ocio y cultura"), ("gaming", "ocio", "Ocio y cultura"), ("casino", "ocio", "Ocio y cultura"),
    ("cultural_center", "ocio", "Espacios culturales"), ("event_venue", "ocio", "Ocio y cultura"),
    ("science_attraction", "ocio", "Ocio y cultura"), ("recreational_equipment_rental", "ocio", "Deporte"),
    ("campground", "negocio", "Alojamiento"), ("bed_and_breakfast", "negocio", "Hostal"),
    ("resort", "negocio", "Hotel"), ("hotel", "negocio", "Hotel"), ("lodging", "negocio", "Alojamiento"),
    ("personal_or_beauty", "negocio", "Peluquería"), ("beauty", "negocio", "Estética"),
    ("fashion", "negocio", "Ropa"), ("hardware", "negocio", "Ferretería"),
    ("real_estate", "negocio", "Inmobiliaria"), ("housing_or_property", "negocio", "Inmobiliaria"),
    ("attorney", "negocio", "Servicios profesionales"), ("legal_service", "negocio", "Servicios profesionales"),
    ("professional", "negocio", "Servicios profesionales"), ("design_service", "negocio", "Servicios profesionales"),
    ("supermarket", "negocio", "Supermercado"), ("food_and_beverage_store", "negocio", "Alimentación"),
    ("convenience_store", "negocio", "Tienda de barrio"), ("farmers_market", "negocio", "Alimentación"),
    ("vehicle_dealer", "negocio", "Concesionario"), ("auto_dealer", "negocio", "Concesionario"),
    ("automotive", "negocio", "Taller mecánico"), ("vehicle", "negocio", "Automoción"),
    ("gas_station", "negocio", "Gasolinera"), ("fueling", "negocio", "Gasolinera"),
    ("dental", "negocio", "Dentista"), ("pharmacy", "negocio", "Farmacia"), ("vision", "negocio", "Óptica"),
    ("animal", "negocio", "Veterinario"), ("health", "negocio", "Salud"), ("medic", "negocio", "Salud"),
    ("clinic", "negocio", "Salud"), ("physical_medicine", "negocio", "Salud"), ("diagnostics", "negocio", "Salud"),
    ("wellness", "negocio", "Estética"), ("school", "negocio", "Educación"), ("learning", "negocio", "Educación"),
    ("education", "negocio", "Educación"), ("tutoring", "negocio", "Educación"), ("academy", "negocio", "Educación"),
    ("bank", "negocio", "Banco"), ("financial", "negocio", "Servicios profesionales"),
    ("electronics", "negocio", "Electrónica"), ("laundry", "negocio", "Lavandería"),
    ("building_or_construction", "negocio", "Oficios y artesanía"), ("home_service", "negocio", "Oficios y artesanía"),
    ("technical_service", "negocio", "Oficios y artesanía"), ("shopping_mall", "negocio", "Comercio"),
    ("store", "negocio", "Comercio"), ("shopping", "negocio", "Comercio"),
)

# Tipos donde un nombre de persona sin web suele ser un particular: no se da de
# alta solo, va a revisar.csv.
TIPOS_PERSONALES = ("personal_or_beauty", "home_service", "professional", "attorney", "legal_service",
                    "design_service", "wellness", "behavioral", "physical_medicine", "tutoring",
                    "complementary", "building_or_construction", "technical_service", "media_service")
# Nombres de pila frecuentes: un nombre de tres o más palabras que contiene uno
# y ninguna palabra de negocio suele ser una persona (RGPD), no un local.
NOMBRES_DE_PILA = set(
    "maria jose juan antonio manuel francisco rafael bartolome sebastian ramon encarnacion vicente "
    "cristobal bernardo mateo aniceta angel ana carmen dolores pedro luis miguel javier jesus david "
    "daniel carlos alberto alejandro andres fernando pablo sergio jorge diego isabel pilar rosa "
    "lucia laura cristina marta elena teresa eugenia fernanda luisa josefa mercedes concepcion "
    "joaquin ignacio enrique alfonso ricardo raul ruben victor oscar adrian alvaro ivan".split())
# Cadenas y grandes empresas: su web y teléfono son de la central; a revisar.
MARCAS_CADENA = ("avis", "sixt", "europcar", "banca march", "endesa", "allianz", "catalana occidente",
                 "mapfre", "prevision espanola", "plenergy", "repsol", "cepsa", "galp", "decathlon",
                 "mercadona", "carrefour", "lidl", "aldi", "supersol", "kis")
PALABRAS_NEGOCIO = set(
    "bar restaurante cafe cafeteria taller tienda centro clinica estudio salon peluqueria academia "
    "asesoria despacho abogados gestoria inmobiliaria hotel hostal apartamentos club escuela "
    "servicios reformas construcciones instalaciones fisioterapia estetica belleza spa gimnasio "
    "sl s.l sa sll grupo asociados hermanos hnos y cia studio beauty hair nails barber shop casa "
    "bodega venta meson taberna carniceria panaderia muebles cocinas".split())


# ---------------------------------------------------------------- Overture

def _sesion():
    import requests
    from requests.adapters import HTTPAdapter
    from urllib3.util.retry import Retry
    s = requests.Session()
    # S3 corta a veces la conexión: se reintenta hasta 6 veces con espera creciente.
    reintentos = Retry(total=6, connect=6, read=6, backoff_factor=2,
                       status_forcelist=(429, 500, 502, 503, 504), allowed_methods=("GET", "HEAD"))
    s.mount("https://", HTTPAdapter(max_retries=reintentos))
    s.headers["User-Agent"] = "Xiclana-RAD (captacion Overture)"
    return s


def versiones_publicadas(sesion):
    texto = sesion.get(BUCKET, params={"list-type": "2", "prefix": "release/", "delimiter": "/"}, timeout=60).text
    return sorted(re.findall(r"<Prefix>release/(\d{4}-\d{2}-\d{2}\.\d+)/</Prefix>", texto))


def descargar(sesion, version):
    """Lee solo los grupos de filas de los parquet cuya caja toca Chiclana."""
    import pyarrow.parquet as pq

    prefijo = f"release/{version}/theme=places/type=place/"
    claves, token = [], None
    while True:
        params = {"list-type": "2", "prefix": prefijo}
        if token:
            params["continuation-token"] = token
        texto = sesion.get(BUCKET, params=params, timeout=60).text
        claves += re.findall(r"<Key>([^<]*\.parquet)</Key>", texto)
        m = re.search(r"<NextContinuationToken>([^<]*)<", texto)
        if not m:
            break
        token = m.group(1)
    if not claves:
        raise RuntimeError(f"La versión {version} no tiene lugares publicados.")

    class Rangos(io.RawIOBase):
        def __init__(self, url):
            self.url, self.pos = url, 0
            self.size = int(sesion.head(url, timeout=60).headers["Content-Length"])

        def seekable(self):
            return True

        def readable(self):
            return True

        def tell(self):
            return self.pos

        def seek(self, o, w=0):
            self.pos = o if w == 0 else (self.pos + o if w == 1 else self.size + o)
            return self.pos

        def readinto(self, b):
            n = min(len(b), self.size - self.pos)
            if n <= 0:
                return 0
            d = sesion.get(self.url, headers={"Range": f"bytes={self.pos}-{self.pos + n - 1}"}, timeout=120).content
            b[:len(d)] = d
            self.pos += len(d)
            return len(d)

    oeste, sur, este, norte = CAJA
    filas = []
    for clave in claves:
        print(json.dumps({"evento": "leyendo", "fichero": clave[-48:]}), flush=True)
        f = pq.ParquetFile(io.BufferedReader(Rangos(BUCKET + clave), buffer_size=1 << 20))
        md = f.metadata
        ix = {md.schema.column(i).path: i for i in range(md.num_columns)}
        for c in ("bbox.xmin", "bbox.xmax", "bbox.ymin", "bbox.ymax"):
            if c not in ix:
                raise RuntimeError(f"Esquema de Overture cambiado: falta la columna {c} (versión {version}).")
        grupos = []
        for r in range(md.num_row_groups):
            g = md.row_group(r)

            def st(c):
                s = g.column(ix[c]).statistics
                return s.min, s.max
            if st("bbox.xmin")[0] <= este and st("bbox.xmax")[1] >= oeste and \
                    st("bbox.ymin")[0] <= norte and st("bbox.ymax")[1] >= sur:
                grupos.append(r)
        if grupos:
            for x in f.read_row_groups(grupos).to_pylist():
                bb = x.get("bbox") or {}
                if oeste <= bb.get("xmin", 99) <= este and sur <= bb.get("ymin", 99) <= norte:
                    x.pop("geometry", None)
                    filas.append(x)
    return filas


# ---------------------------------------------------------------- Normalizar un lugar

def tipo_overture(x):
    t = x.get("basic_category")
    if not t:
        t = ((x.get("categories") or {}).get("primary")) if isinstance(x.get("categories"), dict) else None
    if not t and isinstance(x.get("taxonomy"), dict):
        t = x["taxonomy"].get("primary")
    return str(t or "")


def es_chiclana(x):
    for a in x.get("addresses") or []:
        loc = D.norm(a.get("locality"))
        cp = str(a.get("postcode") or "")
        if cp in CP_CHICLANA or (any(k in loc for k in LOCALIDADES) and cp not in CP_FUERA):
            return True
    return False


def es_movil(tel):
    d = re.sub(r"\D", "", str(tel or ""))
    if d.startswith("34") and len(d) == 11:
        d = d[2:]
    return d[:1] in ("6", "7")


def es_fijo_espanol(tel):
    d = re.sub(r"\D", "", str(tel or ""))
    if d.startswith("34") and len(d) == 11:
        d = d[2:]
    return len(d) == 9 and d[:1] in ("8", "9")


def telefono_fijo(x):
    """Solo fijos españoles (8xx/9xx): ni móviles (RGPD) ni números extranjeros."""
    for t in x.get("phones") or []:
        if t and es_fijo_espanol(t):
            return str(t)
    return ""


def hay_movil(x):
    return any(es_movil(t) for t in x.get("phones") or [])


# Plataformas y portales que no son la web de un negocio (lección 17-dic).
PLATAFORMAS = ("twitter.com", "x.com", "facebook.com", "instagram.com", "airbnb.", "booking.com", "wallapop.com",
               "bit.ly", "t.me", "wa.me", "myshopify.com", "systeme.io", "ueniweb.com", "placeweb.site",
               "negocio.site", "g.page", "goo.gl", "linktr.ee", "wixsite.com", "turismochiclana.es",
               "hoteldiario.com", "farmasi.", "exialoe.", "telepizza.", "titanlux.", "goldcar.", "mapfre.",
               "benetton.", "allianz.", "endesa.", "kis-espana.", "aldiana.com")


def web_aceptable(url):
    """Solo la portada de un dominio propio: ni plataformas, ni páginas interiores
    de cadenas (goldcar.es/oficinas/sevilla...), ni enlaces con ?utm o promociones."""
    url = str(url or "").strip()
    m = re.match(r"^https?://([^/?#]+)(/[^?#]*)?(\?[^#]*)?", url, re.I)
    if not m:
        return False
    host = re.sub(r"^www\.", "", m.group(1).lower())
    ruta = (m.group(2) or "/").strip("/")
    if any(p in host for p in PLATAFORMAS) or m.group(3):
        return False
    return ruta.count("/") == 0 and len(ruta) <= 20


def web_propia(x):
    try:
        import leer_web_propia as L
        no_propios = L.HOSTS_NO_PROPIOS
    except Exception:  # pragma: no cover - el lector siempre está en el repo
        no_propios = ()
    for w in x.get("websites") or []:
        host = re.sub(r"^www\.", "", re.sub(r"^https?://", "", str(w)).split("/")[0].lower())
        if host and not any(host == h or host.endswith("." + h) for h in no_propios) and web_aceptable(w):
            return str(w)
    return ""


def redes(x):
    return " ".join(str(s) for s in (x.get("socials") or [])[:2] if s)


def _contiene(tipo, clave):
    """La clave empieza en un límite de palabra del tipo: «sport» no casa con
    «transportation» (lección 12-dic: «Transportes Chiclana» salía como
    instalación deportiva)."""
    return ("_" + tipo).find("_" + clave) >= 0


def categoria(tipo):
    """(t, c) de la ficha o None si el tipo no se da de alta."""
    tipo = tipo or ""
    if any(_contiene(tipo, k) for k in EXCLUIR):
        return None
    for clave, t, c in CATEGORIAS:
        if _contiene(tipo, clave):
            return t, c
    return "negocio", "Servicios y negocios"


def zona(lat, lon):
    if 36.412 <= lat <= 36.426 and -6.159 <= lon <= -6.140:
        return "Centro"
    if lat < 36.395:
        return "Costa"
    return "Resto del término"


def parece_persona(nombre):
    palabras = D.norm(nombre).split()
    return len(palabras) >= 3 and not set(palabras) & PALABRAS_NEGOCIO and bool(set(palabras) & NOMBRES_DE_PILA)


def es_cadena(nombre, web):
    texto = " " + D.norm(nombre + " " + re.sub(r"[./:-]", " ", web or "")) + " "
    return any(" " + m + " " in texto for m in MARCAS_CADENA)


def posible_particular(nombre, tipo, web):
    if not web and parece_persona(nombre):
        return True
    if web or not any(k in tipo for k in TIPOS_PERSONALES):
        return False
    palabras = D.norm(nombre).split()
    if not 2 <= len(palabras) <= 4 or set(palabras) & PALABRAS_NEGOCIO:
        return False
    return all(p[:1].isupper() for p in re.findall(r"[A-Za-zÁÉÍÓÚÑáéíóúñ]+", nombre) if len(p) > 2)


def lugar(x):
    bb = x.get("bbox") or {}
    nombre = ((x.get("names") or {}).get("primary") or "").strip()
    addr = (x.get("addresses") or [{}])[0] or {}
    direccion = (addr.get("freeform") or "").strip()
    if direccion and "chiclana" not in D.norm(direccion):
        direccion += ", Chiclana de la Frontera"
    tipo = tipo_overture(x)
    return {
        "oid": str(x.get("id") or ""), "nombre": nombre, "tipo": tipo,
        "lat": round(float(bb.get("ymin")), 6), "lon": round(float(bb.get("xmin")), 6),
        "confianza": round(float(x.get("confidence") or 0), 2),
        "cerrado": str(x.get("operating_status") or "") in ("permanently_closed", "closed"),
        "web": web_propia(x), "redes": redes(x), "telefono": telefono_fijo(x), "movil": hay_movil(x),
        "direccion": direccion,
        "marca": str((((x.get("brand") or {}).get("names") or {}).get("primary")) or ""),
        "origen": "+".join(sorted({str(s.get("dataset")) for s in x.get("sources") or []
                                   if s and s.get("dataset") not in (None, "Overture")})),
    }


# ---------------------------------------------------------------- Comparar con el catálogo

def ids_overture_conocidos(items):
    """Ids de Overture ya captados alguna vez (activos, en la papelera o fusionados)."""
    conocidos = set()
    for it in items:
        ident = str(it.get("id") or "")
        if ident.startswith("overture:"):
            conocidos.add(ident.split(":", 1)[1])
        for alt in it.get("ids_alternativos") or []:
            if str(alt).startswith("overture:"):
                conocidos.add(str(alt).split(":", 1)[1])
        for f in it.get("fuentes_datos") or []:
            if isinstance(f, dict) and f.get("fuente") == FUENTE:
                conocidos.update(str(i) for i in f.get("ids") or [])
    return conocidos


def _catalogo_en_fichero(items, tmp):
    ruta = pathlib.Path(tmp) / "fichas.json"
    ruta.write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")
    return D.cargar_catalogo(ruta)


class Cercanas:
    """Para no comparar cada lugar con las 3.000 fichas: solo las que no tienen
    coordenadas y las que están a menos de ~500 m (buscar_en_catalogo descarta
    de todas formas las que están a más de 400 m)."""

    CELDA = 0.005  # grados (~450-550 m)

    def __init__(self, fichas):
        self.sin_coord = [f for f in fichas if f["lat"] is None]
        self.celdas = {}
        for f in fichas:
            if f["lat"] is not None:
                self.celdas.setdefault(self._celda(f["lat"], f["lon"]), []).append(f)

    def _celda(self, lat, lon):
        return int(math.floor(lat / self.CELDA)), int(math.floor(lon / self.CELDA))

    def de(self, lat, lon):
        y, x = self._celda(lat, lon)
        cerca = [f for dy in (-1, 0, 1) for dx in (-1, 0, 1) for f in self.celdas.get((y + dy, x + dx), ())]
        return self.sin_coord + cerca


def mismo_nombre_en_otro_sitio(lg, fichas):
    exacto = D.norm(lg["nombre"])
    for f in fichas:
        # Nombre idéntico: da igual la familia («Meta Sport» tienda / deporte, lección 23-nov).
        if exacto and exacto in {D.norm(n) for n in f["nombres"]}:
            return f
        if D.familias_compatibles(lg["tipo"], f.get("c")) and \
                max((D.parecido(lg["nombre"], n) for n in f["nombres"]), default=0.0) >= 1.0:
            return f
    return None


def solo_digitos(tel):
    d = re.sub(r"\D", "", str(tel or ""))
    return d[2:] if d.startswith("34") and len(d) == 11 else d


def vacio(v):
    return not str(v or "").strip()


def comparar(lugares, items, version, fecha, ya_estaban=None):
    """ya_estaban: ids de Overture que ya venían en la versión anterior. Esos ya se
    revisaron (y los rechazados se rechazaron a propósito): solo sirven para
    completar fichas, no se vuelven a proponer como altas ni dudosos."""
    ya_estaban = ya_estaban or set()
    activas = [x for x in items if not x.get("_xiclana_deleted")]
    borradas = [x for x in items if x.get("_xiclana_deleted")]
    por_id = {str(x.get("id")): x for x in items}
    conocidos = ids_overture_conocidos(items)
    with tempfile.TemporaryDirectory() as tmp:
        fichas_borradas = _catalogo_en_fichero(borradas, tmp) if borradas else []
        fichas = _catalogo_en_fichero(activas, tmp)  # el último carga los pesos de palabras
    cerca_activas, cerca_borradas = Cercanas(fichas), Cercanas(fichas_borradas)
    por_telefono = {}
    for x in activas:
        t = solo_digitos(x.get("p"))
        if len(t) == 9:
            por_telefono.setdefault(t, str(x.get("id")))

    r = {"altas": [], "completar": [], "dudosos": [], "revisar": []}
    cuenta = Counter()
    vistos = {}
    for lg in lugares:
        if not lg["nombre"] or not lg["oid"]:
            cuenta["sin_nombre"] += 1
            continue
        if lg["cerrado"]:
            cuenta["cerrado"] += 1
            continue
        estado, ficha = D.buscar_en_catalogo(lg, cerca_activas.de(lg["lat"], lg["lon"]))
        if estado == "en_catalogo":
            cuenta["ya_en_catalogo"] += 1
            item = por_id.get(str(ficha["id"])) or {}
            mismo_nombre = D.norm(lg["nombre"]) in {D.norm(n) for n in ficha["nombres"]}
            cerca = ficha["lat"] is not None and D.distancia_m(lg["lat"], lg["lon"], ficha["lat"], ficha["lon"]) < 150
            if mismo_nombre and cerca:
                nuevos = {}
                if vacio(item.get("w")) and lg["web"]:
                    nuevos["w"] = lg["web"]
                if vacio(item.get("r")) and lg["redes"]:
                    nuevos["r"] = lg["redes"]
                if vacio(item.get("p")) and lg["telefono"]:
                    nuevos["p"] = lg["telefono"]
                if nuevos:
                    r["completar"].append({"id": str(ficha["id"]), "nombre": item.get("n") or lg["nombre"],
                                           "oid": lg["oid"], **nuevos})
            continue
        if lg["oid"] in conocidos:
            cuenta["captado_antes"] += 1
            continue
        if lg["oid"] in ya_estaban:
            cuenta["ya_estaba_en_la_version_anterior"] += 1
            continue
        if fichas_borradas and D.buscar_en_catalogo(lg, cerca_borradas.de(lg["lat"], lg["lon"]))[0] == "en_catalogo":
            cuenta["en_papelera"] += 1
            continue
        if estado == "falta":
            # Overture repite a veces un negocio con otro identificador y en otra
            # posición (copias de Meta a cientos de metros): si el mismo nombre ya
            # está en el catálogo en cualquier sitio, no es alta sino dudoso
            # (lección 12-dic: Neksus, Las 5 farolas, Casa Cuatro).
            lejos = mismo_nombre_en_otro_sitio(lg, fichas)
            if lejos:
                estado, ficha = "dudoso", lejos
                cuenta["mismo_nombre_en_otro_sitio"] += 1
        tel = solo_digitos(lg["telefono"])
        if estado == "falta" and tel in por_telefono:
            # Mismo fijo que una ficha activa: es ese negocio con otro nombre
            # (lección 17-dic: 16 de 162 altas de diciembre ya existían).
            otra = por_id.get(por_telefono[tel]) or {}
            estado, ficha = "dudoso", {"id": por_telefono[tel], "nombres": [otra.get("n") or ""]}
            cuenta["mismo_telefono"] += 1
        if estado == "dudoso":
            cuenta["dudoso"] += 1
            r["dudosos"].append({**lg, "parecido_a": ficha["nombres"][0], "parecido_id": ficha["id"]})
            continue
        cat = categoria(lg["tipo"])
        if cat is None:
            cuenta["tipo_excluido"] += 1
            continue
        if not (lg["web"] or lg["redes"] or lg["telefono"]):
            cuenta["sin_contacto"] += 1
            continue
        if lg["confianza"] < 0.7:
            cuenta["poca_fiabilidad"] += 1
            r["revisar"].append({**lg, "motivo": "fiabilidad baja"})
            continue
        if not lg["direccion"]:
            # Sin calle no se puede comprobar dónde está (Portobello Terraza,
            # «Urbanización San Andrés Golf»): a revisar, no alta directa.
            cuenta["sin_direccion"] += 1
            r["revisar"].append({**lg, "motivo": "sin dirección"})
            continue
        if lg.get("marca") or es_cadena(lg["nombre"], lg["web"]):
            cuenta["cadena"] += 1
            r["revisar"].append({**lg, "motivo": "cadena (" + (lg.get("marca") or lg["nombre"]) + ")"})
            continue
        if lg["origen"] == "Foursquare" and not (lg["web"] or lg["redes"]) and lg["confianza"] < 0.8:
            # Foursquare trae listados antiguos de guía (lección 17-dic): con solo un
            # teléfono no se sabe si sigue abierto. Se comprueba antes de darlo de alta.
            cuenta["solo_foursquare"] += 1
            r["revisar"].append({**lg, "motivo": "solo Foursquare con teléfono: comprobar que sigue abierto"})
            continue
        if posible_particular(lg["nombre"], lg["tipo"], lg["web"]):
            cuenta["posible_particular"] += 1
            r["revisar"].append({**lg, "motivo": "posible particular"})
            continue
        clave = (D.norm(lg["nombre"]), lg["web"] or lg["telefono"] or lg["redes"])
        if clave in vistos:
            cuenta["repetido_en_overture"] += 1
            continue
        vistos[clave] = True
        r["altas"].append({**lg, "t": cat[0], "c": cat[1]})
    r["cuenta"] = dict(cuenta)
    return r


# ---------------------------------------------------------------- SQL

def lit(valor):
    return "'" + str(valor).replace("'", "''") + "'"


def ficha_alta(a, version, fecha):
    campos = ["n", "a"] + [k for k, v in (("p", a["telefono"]), ("w", a["web"]), ("r", a["redes"])) if v] + ["lat"]
    ident = "overture:" + a["oid"]
    return {
        "id": ident, "n": a["nombre"], "t": a["t"], "c": a["c"], "a": a["direccion"],
        "p": a["telefono"], "e": "", "w": a["web"], "h": "", "d": "", "r": a["redes"], "s": "",
        "f": "Overture Maps (datos abiertos), pendiente de verificar",
        "fuente_estado": f"Alta desde Overture Maps el {fecha}; pendiente de verificación propia",
        "estado_verificacion": "pendiente", "zona_detector": zona(a["lat"], a["lon"]), "is_new": True,
        "lat": a["lat"], "lon": a["lon"], "coordenadas_fuente": f"Overture Maps {version}",
        "fuentes_datos": [{"fuente": FUENTE, "version": version, "licencia": LICENCIA,
                           "url": "https://overturemaps.org", "fecha": fecha, "ids": [a["oid"]], "campos": campos}],
    }


def sql_alta(altas, version, fecha):
    cab = (f"-- Alta de {len(altas)} sitios que faltaban, de Overture Maps {version} (datos abiertos, {LICENCIA}).\n"
           f"-- Preparado automáticamente el {fecha}. Quedan «Pendiente de verificar». Solo teléfonos fijos.\n"
           "-- No toca ninguna ficha existente. La barrera de duplicados oculta los que se parezcan a otra ficha.\n"
           "-- Pegar entero en Supabase (V3, pewfqucupmbkgamwvaic) > SQL Editor y pulsar Run.\n"
           f"-- Para deshacer: deshacer-alta.sql\n")
    if not altas:
        return cab + "-- No hay altas este mes.\n"
    filas = ",\n".join(
        f"  ({lit(ficha_alta(a, version, fecha)['id'])}, {lit(json.dumps(ficha_alta(a, version, fecha), ensure_ascii=False))}::jsonb, true, false)"
        for a in altas)
    return (cab + "insert into listings (id, data, is_published, is_deleted) values\n" + filas +
            "\non conflict (id) do nothing;\n\n"
            f"-- Comprobación: debe salir {len(altas)} (o menos si alguna ya existía)\n"
            f"select count(*) as altas_overture_{version.replace('-', '_').replace('.', '_')} from listings\n"
            f"where id like 'overture:%' and data->'fuentes_datos' @> "
            f"'[{{\"fuente\":\"{FUENTE}\",\"version\":\"{version}\"}}]' and data->>'is_new' = 'true'\n"
            f"  and data->>'fuente_estado' like 'Alta desde Overture Maps el {fecha}%';\n")


def sql_deshacer_alta(altas, version, fecha):
    cab = f"-- Deshace alta.sql (Overture {version}, preparado el {fecha}): borra solo esas fichas nuevas.\n"
    if not altas:
        return cab + "-- No hubo altas.\n"
    ids = ", ".join(lit("overture:" + a["oid"]) for a in altas)
    return (cab + "set local xiclana.saltar_vigilancia = 'si';\n"
            f"delete from listings where id in ({ids})\n"
            f"  and data->>'fuente_estado' like 'Alta desde Overture Maps el {fecha}%';\n\n"
            f"-- Comprobación: debe salir 0\nselect count(*) from listings where id in ({ids});\n")


def sql_completar(completar, version, fecha):
    cab = (f"-- Completar {len(completar)} fichas con datos abiertos de Overture Maps {version} ({LICENCIA}).\n"
           "-- Solo rellena web (w), redes (r) y teléfono fijo (p) cuando la ficha los tiene VACÍOS. Nunca sobrescribe.\n"
           "-- Cada ficha cambiada guarda en fuentes_datos de dónde viene el dato. Para deshacer: deshacer-completar.sql\n")
    if not completar:
        return cab + "-- No hay fichas que completar este mes.\n"
    valores = ",\n".join(
        f"({lit(c['id'])},{lit(c['w']) if c.get('w') else 'NULL'},{lit(c['r']) if c.get('r') else 'NULL'},"
        f"{lit(c['p']) if c.get('p') else 'NULL'},{lit(json.dumps([c['oid']]))})" for c in completar)
    return (cab + f"with v(id,w,r,p,oids) as (values\n{valores}\n),\n"
            "u as (\n  select l.id, v.oids::jsonb oids,\n"
            "    case when coalesce(l.data->>'w','')='' then v.w end nw,\n"
            "    case when coalesce(l.data->>'r','')='' then v.r end nr,\n"
            "    case when coalesce(l.data->>'p','')='' then v.p end np\n"
            "  from listings l join v on v.id=l.id where not l.is_deleted\n)\n"
            "update listings l set\n"
            "  data = l.data\n"
            "    || case when u.nw is not null then jsonb_build_object('w',u.nw) else '{}'::jsonb end\n"
            "    || case when u.nr is not null then jsonb_build_object('r',u.nr) else '{}'::jsonb end\n"
            "    || case when u.np is not null then jsonb_build_object('p',u.np) else '{}'::jsonb end\n"
            "    || jsonb_build_object('fuentes_datos', (case when jsonb_typeof(l.data->'fuentes_datos')='array' "
            "then l.data->'fuentes_datos' else '[]'::jsonb end)\n"
            "         || jsonb_build_array(jsonb_build_object(\n"
            f"              'fuente','{FUENTE}','version','{version}','licencia','{LICENCIA}',\n"
            f"              'url','https://overturemaps.org','fecha','{fecha}','ids',u.oids,\n"
            "              'campos', to_jsonb(array_remove(array[case when u.nw is not null then 'w' end, "
            "case when u.nr is not null then 'r' end, case when u.np is not null then 'p' end], null))))),\n"
            "  updated_at = now()\nfrom u\nwhere l.id=u.id and coalesce(u.nw,u.nr,u.np) is not null;\n\n"
            f"-- Comprobación: fichas completadas con esta versión (debe salir {len(completar)} o menos)\n"
            "select count(*) as fichas_completadas from listings\n"
            f"where data->'fuentes_datos' @> '[{{\"fuente\":\"{FUENTE}\",\"version\":\"{version}\",\"fecha\":\"{fecha}\"}}]'\n"
            f"  and not (id like 'overture:%' and data->>'fuente_estado' like 'Alta desde Overture Maps el {fecha}%');\n")


def sql_deshacer_completar(version, fecha):
    marca = f'[{{"fuente":"{FUENTE}","version":"{version}","fecha":"{fecha}"}}]'
    cond = f"e->>'fuente'='{FUENTE}' and e->>'version'='{version}' and e->>'fecha'='{fecha}'"
    return (f"-- Deshace completar.sql (Overture {version}, {fecha}): vacía los campos rellenados y quita la nota.\n"
            "update listings l set\n  data = (l.data || x.reset) || jsonb_build_object('fuentes_datos', x.rest),\n"
            "  updated_at = now()\nfrom (\n  select id,\n"
            "    (select coalesce(jsonb_object_agg(c, to_jsonb(''::text)), '{}'::jsonb)\n"
            "       from jsonb_array_elements(data->'fuentes_datos') e, jsonb_array_elements_text(e->'campos') c\n"
            f"      where {cond}) reset,\n"
            "    (select coalesce(jsonb_agg(e), '[]'::jsonb)\n       from jsonb_array_elements(data->'fuentes_datos') e\n"
            f"      where not ({cond})) rest\n"
            f"  from listings\n  where data->'fuentes_datos' @> '{marca}'\n    and not (id like 'overture:%' and data->>'fuente_estado' like 'Alta desde Overture Maps el {fecha}%')\n) x\n"
            "where l.id=x.id;\n\n-- Comprobación: debe salir 0 (sin contar las altas de este mes)\n"
            f"select count(*) from listings where data->'fuentes_datos' @> '{marca}'\n"
            f"  and not (id like 'overture:%' and data->>'fuente_estado' like 'Alta desde Overture Maps el {fecha}%');\n")


# ---------------------------------------------------------------- Ficheros

COLUMNAS = ["nombre", "tipo", "direccion", "telefono", "web", "redes", "confianza", "origen",
            "lat", "lon", "oid"]


def escribir_csv(ruta, filas, extra):
    with open(ruta, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(extra + COLUMNAS + ["mapa"])
        for x in filas:
            w.writerow([x.get(k, "") for k in extra + COLUMNAS] +
                       [f"https://www.openstreetmap.org/?mlat={x['lat']}&mlon={x['lon']}#map=19/{x['lat']}/{x['lon']}"])


def escribir_salida(carpeta, version, fecha, total, en_chiclana, r, anterior="", aviso=""):
    carpeta = pathlib.Path(carpeta)
    carpeta.mkdir(parents=True, exist_ok=True)
    (carpeta / "alta.sql").write_text(sql_alta(r["altas"], version, fecha), encoding="utf-8")
    (carpeta / "deshacer-alta.sql").write_text(sql_deshacer_alta(r["altas"], version, fecha), encoding="utf-8")
    (carpeta / "completar.sql").write_text(sql_completar(r["completar"], version, fecha), encoding="utf-8")
    (carpeta / "deshacer-completar.sql").write_text(sql_deshacer_completar(version, fecha), encoding="utf-8")
    escribir_csv(carpeta / "altas.csv", r["altas"], ["c"])
    escribir_csv(carpeta / "dudosos.csv", r["dudosos"], ["parecido_a", "parecido_id"])
    escribir_csv(carpeta / "revisar.csv", r["revisar"], ["motivo"])
    campos = Counter(k for c in r["completar"] for k in ("w", "r", "p") if c.get(k))
    resumen = {
        "version": version, "version_anterior": anterior, "aviso": aviso, "fecha": fecha, "lugares_en_la_caja": total, "lugares_en_chiclana": en_chiclana,
        "altas": len(r["altas"]), "altas_por_categoria": dict(Counter(a["c"] for a in r["altas"]).most_common()),
        "fichas_a_completar": len(r["completar"]),
        "datos_a_completar": {"web": campos["w"], "redes": campos["r"], "telefono": campos["p"]},
        "dudosos_a_revisar": len(r["dudosos"]), "otros_a_revisar": len(r["revisar"]), "motivos": r["cuenta"],
    }
    (carpeta / "resumen.json").write_text(json.dumps(resumen, ensure_ascii=False, indent=2), encoding="utf-8")
    md = [f"## Captación de Overture Maps {version}", "",
          f"Comparada con la versión anterior {anterior or '(ninguna)'}: solo se proponen sitios nuevos.", ""]
    if aviso:
        md += [f"**Aviso:** {aviso}", ""]
    md += [
          f"- Lugares de Overture en Chiclana: **{en_chiclana}**",
          f"- Sitios nuevos para dar de alta: **{resumen['altas']}** (`alta.sql`)",
          f"- Fichas que se pueden completar: **{resumen['fichas_a_completar']}** "
          f"(web {campos['w']}, redes {campos['r']}, teléfono {campos['p']}) (`completar.sql`)",
          f"- Dudosos que hay que revisar antes: **{resumen['dudosos_a_revisar']}** (`dudosos.csv`)",
          f"- Otros para revisar (particulares, poca fiabilidad): **{resumen['otros_a_revisar']}** (`revisar.csv`)",
          "", f"Motivos: {json.dumps(r['cuenta'], ensure_ascii=False)}", "",
          "Nada se ha escrito en las fichas: los SQL los ejecuta Miguel en el SQL Editor, cada uno con su deshacer."]
    (carpeta / "resumen.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    return resumen


# ---------------------------------------------------------------- Pruebas internas

def self_test():
    assert es_movil("+34 612 34 56 78") and es_movil("711223344") and not es_movil("+34 956 40 29 89")
    assert es_fijo_espanol("+34 956 40 29 89") and not es_fijo_espanol("+595991938318") and not es_fijo_espanol("612345678")
    assert web_aceptable("http://www.corleo.es") and web_aceptable("https://pizzajoy.es/")
    assert not web_aceptable("https://www.goldcar.es/oficinas/oficina-goldcar-sevilla-estacion-de-ave/")
    assert not web_aceptable("https://twitter.com/NohaSanctiPetri") and not web_aceptable("https://www.exialoe.es/?promoc=1")
    assert not web_aceptable("https://www.airbnb.fr/rooms/12508718") and not web_aceptable("http://www.telepizza.es")
    assert categoria("private_lodging") is None and categoria("beach") is None
    assert categoria("christian_place_of_worship") is None
    assert categoria("restaurant") == ("ocio", "Restaurante")
    assert categoria("fast_food_restaurant") == ("ocio", "Comida rápida")
    assert categoria("bar") == ("ocio", "Bar") and categoria("hotel") == ("negocio", "Hotel")
    assert categoria("hardware_home_and_garden_store") == ("negocio", "Ferretería")
    assert categoria("b2b_transportation_and_storage_service") == ("negocio", "Servicios y negocios")
    assert categoria("cemetery") is None and categoria("barber_shop") != ("ocio", "Instalación deportiva")
    assert parece_persona("Rafael Delgado Gonzalez") and not parece_persona("Casa Paco Cortés")
    assert es_cadena("Avis Car Rental", "") and es_cadena("Agencia Lugo 5", "http://www.allianz.es") and not es_cadena("Bar Avisado", "")
    assert categoria("algo_raro") == ("negocio", "Servicios y negocios")
    assert posible_particular("María López García", "personal_or_beauty_service", "")
    assert not posible_particular("Peluquería María López", "personal_or_beauty_service", "")
    assert not posible_particular("María López", "personal_or_beauty_service", "https://marialopez.es")
    assert not posible_particular("Venta Bonilla", "restaurant", "")
    x = {"id": "abc", "names": {"primary": "Venta Bonilla"}, "bbox": {"xmin": -6.1, "ymin": 36.4},
         "confidence": 0.9, "phones": ["+34 612345678", "+34 956 00 00 00"], "websites": ["https://todociudad.es/x"],
         "socials": ["https://www.facebook.com/1"], "addresses": [{"freeform": "Calle Real 1", "postcode": "11130"}],
         "basic_category": "restaurant", "sources": [{"dataset": "meta"}]}
    lg = lugar(x)
    assert lg["marca"] == "" and lugar({**x, "brand": {"names": {"primary": "Dia"}}})["marca"] == "Dia"
    assert lg["telefono"] == "+34 956 00 00 00" and lg["movil"], lg
    assert lg["web"] == "", "todociudad no es web propia"
    assert lg["direccion"].endswith("Chiclana de la Frontera") and es_chiclana(x)
    items = [
        {"id": "osm:1", "n": "Venta Zacarías", "c": "Restaurante", "lat": 36.4001, "lon": -6.1001, "w": "", "p": "", "r": ""},
        {"id": "osm:2", "n": "Bar El Sitio", "c": "Bar", "lat": 36.41, "lon": -6.11, "w": "", "p": "", "r": "x"},
        {"id": "overture:viejo", "n": "Tienda Vieja", "c": "Comercio", "lat": 36.42, "lon": -6.12, "_xiclana_deleted": True},
        {"id": "osm:3", "n": "Farmacia Borrada", "c": "Farmacia", "lat": 36.43, "lon": -6.13, "_xiclana_deleted": True},
    ]
    lugares = [lg,
               {**lg, "oid": "b", "nombre": "Bar El Sitio", "lat": 36.41, "lon": -6.11, "tipo": "bar"},
               {**lg, "oid": "viejo", "nombre": "Otro nombre", "lat": 36.42, "lon": -6.12, "tipo": "shopping"},
               {**lg, "oid": "c", "nombre": "Farmacia Borrada", "lat": 36.43, "lon": -6.13, "tipo": "pharmacy_and_drug_store"},
               {**lg, "oid": "d", "nombre": "Ana Pérez Ruiz", "tipo": "home_service", "lat": 36.44, "lon": -6.14},
               {**lg, "oid": "e", "nombre": "Playa X", "tipo": "beach", "lat": 36.35, "lon": -6.2},
               {**lg, "oid": "f", "nombre": "Cerrado", "cerrado": True}]
    r = comparar(lugares, items, "2026-12-16.0", "2026-12-17")
    altas = {a["oid"] for a in r["altas"]}
    assert altas == {"abc"}, (altas, r["cuenta"])  # Venta Bonilla ≠ Venta Zacarías (lección 21-nov)
    assert r["completar"] and r["completar"][0]["id"] == "osm:2" and "r" not in r["completar"][0], r["completar"]
    assert r["cuenta"]["captado_antes"] == 1 and r["cuenta"]["en_papelera"] == 1, r["cuenta"]
    assert r["cuenta"]["posible_particular"] == 1 and r["cuenta"]["tipo_excluido"] == 1 and r["cuenta"]["cerrado"] == 1
    lejos = {**lg, "oid": "g", "nombre": "Bar El Sitio", "lat": 36.30, "lon": -6.20, "tipo": "bar"}
    r3 = comparar([lejos], items, "v", "f")
    assert not r3["altas"] and r3["dudosos"] and r3["cuenta"]["mismo_nombre_en_otro_sitio"] == 1, r3["cuenta"]
    r4 = comparar([{**lg, "oid": "h", "nombre": "Terraza Nueva", "direccion": ""},
                   {**lg, "oid": "i", "nombre": "Dia Market", "marca": "Dia", "lat": 36.45, "lon": -6.15}], items, "v", "f")
    assert not r4["altas"] and r4["cuenta"]["sin_direccion"] == 1 and r4["cuenta"]["cadena"] == 1, r4["cuenta"]
    items_t = items + [{"id": "osm:9", "n": "Carpintería Pepe", "c": "Oficios", "p": "+34 956 11 22 33", "lat": 36.2, "lon": -6.0}]
    r5 = comparar([{**lg, "oid": "j", "nombre": "Maderas P. S.L.", "telefono": "956112233", "lat": 36.46, "lon": -6.16},
                   {**lg, "oid": "k", "nombre": "Bar Viejo", "origen": "Foursquare", "web": "", "redes": "",
                    "confianza": 0.7, "lat": 36.47, "lon": -6.17},
                   {**lg, "oid": "l", "nombre": "Venta Zacarías", "tipo": "hardware_home_and_garden_store", "lat": 36.30, "lon": -6.25}],
                  items_t, "v", "f")
    assert not r5["altas"] and r5["cuenta"]["mismo_telefono"] == 1 and r5["cuenta"]["solo_foursquare"] == 1, r5["cuenta"]
    assert r5["cuenta"]["mismo_nombre_en_otro_sitio"] == 1, r5["cuenta"]
    r2 = comparar(lugares, items, "2026-12-16.0", "2026-12-17", ya_estaban={"abc"})
    assert not r2["altas"] and r2["cuenta"]["ya_estaba_en_la_version_anterior"] == 1 and r2["completar"], r2["cuenta"]
    s = sql_alta(r["altas"], "2026-12-16.0", "2026-12-17")
    assert "on conflict (id) do nothing" in s and "612" not in s
    assert "O''" in lit("O'") and "delete from listings" in sql_deshacer_alta(r["altas"], "v", "f")
    print("captacion_overture: pruebas internas OK")


# ---------------------------------------------------------------- Principal

def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--self-test", action="store_true")
    p.add_argument("--version", default="", help="Versión de Overture (vacío = la última publicada).")
    p.add_argument("--catalogo", default="", help="JSON del catálogo ya exportado (si no, se exporta de Supabase).")
    p.add_argument("--overture", default="", help="JSON de lugares ya descargado (para pruebas).")
    p.add_argument("--anterior", default="", help="Versión con la que comparar (vacío = la anterior).")
    p.add_argument("--salida", default="captacion-overture")
    p.add_argument("--forzar", action="store_true", help="Preparar aunque la versión ya se haya procesado.")
    p.add_argument("--guardar-estado", action="store_true",
                   help="Anotar en site_settings.catalogo que esta versión ya se preparó (no toca fichas).")
    args = p.parse_args()
    if args.self_test:
        self_test()
        return

    fecha = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    sesion = _sesion()
    version = args.version or (versiones_publicadas(sesion) or [""])[-1]
    if not version:
        raise RuntimeError("No se encontró ninguna versión publicada de Overture.")

    print(json.dumps({"evento": "version", "version": version}), flush=True)
    if args.catalogo:
        data = json.loads(pathlib.Path(args.catalogo).read_text(encoding="utf-8"))
    else:
        import catalogo_supabase as catalog
        with tempfile.TemporaryDirectory(prefix="xiclana-overture-") as tmp:
            ruta = pathlib.Path(tmp) / "catalogo.json"
            catalog.export_catalog(ruta)
            data = json.loads(ruta.read_text(encoding="utf-8"))
    items = [x for x in (data.get("items") if isinstance(data, dict) else data) or [] if isinstance(x, dict)]
    estado = (data.get(CLAVE_ESTADO) if isinstance(data, dict) else None) or {}
    pathlib.Path(args.salida).mkdir(parents=True, exist_ok=True)
    if estado.get("ultima_version") == version and not args.forzar:
        res = {"version": version, "status": "ya_preparada", "preparada_el": estado.get("fecha")}
        pathlib.Path(args.salida, "resumen.json").write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
        pathlib.Path(args.salida, "resumen.md").write_text(
            f"## Captación de Overture Maps {version}\n\nEsta versión ya se preparó el {estado.get('fecha')}. "
            "No hay versión nueva todavía.\n", encoding="utf-8")
        print(json.dumps(res, ensure_ascii=False))
        return

    filas = json.loads(pathlib.Path(args.overture).read_text(encoding="utf-8")) if args.overture else descargar(sesion, version)
    print(json.dumps({"evento": "descargado", "lugares": len(filas)}), flush=True)
    en_chiclana = [x for x in filas if es_chiclana(x)]
    lugares = [lugar(x) for x in en_chiclana]

    # Versión anterior: la última preparada o, si no, la publicada justo antes.
    anterior = args.anterior
    if not anterior and not args.overture:
        previas = [v for v in versiones_publicadas(sesion) if v < version]
        ultima = str(estado.get("ultima_version") or "")
        anterior = ultima if ultima and ultima < version else (previas[-1] if previas else "")
    ya_estaban, aviso = set(), ""
    if anterior:
        ya_estaban = {str(x.get("id")) for x in descargar(sesion, anterior) if es_chiclana(x)}
        nuevos = sum(1 for lg in lugares if lg["oid"] not in ya_estaban)
        print(json.dumps({"evento": "anterior", "version": anterior, "lugares": len(ya_estaban), "nuevos": nuevos}), flush=True)
        if lugares and nuevos > len(lugares) / 2:
            aviso = (f"{nuevos} de {len(lugares)} lugares tienen identificador nuevo respecto a {anterior}: "
                     "puede que Overture haya cambiado los identificadores. Revisar con más cuidado.")
    r = comparar(lugares, items, version, fecha, ya_estaban)
    resumen = escribir_salida(args.salida, version, fecha, len(filas), len(en_chiclana), r, anterior, aviso)
    resumen["status"] = "preparada"
    print(json.dumps(resumen, ensure_ascii=False))

    if args.guardar_estado:
        import catalogo_supabase as catalog
        with tempfile.TemporaryDirectory() as tmp:
            ruta = pathlib.Path(tmp) / "estado.json"
            ruta.write_text(json.dumps({"items": [], CLAVE_ESTADO: {
                "ultima_version": version, "fecha": fecha,
                "resumen": {k: resumen[k] for k in ("altas", "fichas_a_completar", "dudosos_a_revisar", "otros_a_revisar")},
            }}, ensure_ascii=False), encoding="utf-8")
            catalog.sync_metadata(ruta, [CLAVE_ESTADO])


if __name__ == "__main__":
    main()
