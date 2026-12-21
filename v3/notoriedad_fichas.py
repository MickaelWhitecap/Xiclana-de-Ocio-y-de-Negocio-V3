#!/usr/bin/env python3
"""Notoriedad de las fichas (21-dic-2026, criterios aprobados por Miguel).

Objetivo: que no se escapen los establecimientos más valorados. Calcula una
puntuación de notoriedad por ficha, separada de la solidez de sus datos, y
dice cuáles de las notorias NO están verificadas y qué sitios notorios faltan.

SOLO LEE: no escribe nada en Supabase. Gasto cero: no consulta Google.

Criterios (por orden de peso):
1. Presencia en varias fuentes independientes: OpenStreetMap, Overture Maps
   (y, dentro de Overture, si lo traen 2+ conjuntos: Meta, Microsoft,
   Foursquare...), Ayuntamiento (datos abiertos), detector de Google y guías
   locales (rastreo RAD). 1,5 puntos por fuente; +1 si Overture lo trae de 2+
   conjuntos.
2. Reconocimiento oficial o cultural: web de Turismo de Chiclana, Wikipedia o
   Wikidata (etiquetas de OSM), patrimonio, museo o espacio protegido. +3, y
   +1,5 más si es Wikipedia/Wikidata o la web de Turismo.
3. Reseñas de Google: el detector nunca guardó el número de reseñas (pide solo
   id, nombre, sitio, dirección, tipo y estado), así que hoy no puntúa. Para
   tenerlo habría que pedir un campo más a Google: no se hace sin permiso.
4. Antigüedad en los datos abiertos: en los datos del Ayuntamiento (2023) o en
   OSM desde hace años (identificador antiguo). +1.
5. Actividad propia: web propia que se pudo leer y no está caducada (+1) y
   redes sociales enlazadas (+0,5). Que publiquen a menudo no se puede
   comprobar sin entrar en las redes.
6. Presencia en la agenda de eventos (eventos.listing_id o lugar). +1,5.

Niveles: «Imprescindible» >= 7, «Conocido» >= 4,5, «Local» el resto.

Uso:
  python3 v3/notoriedad_fichas.py --salida notoriedad            # exporta de Supabase
  python3 v3/notoriedad_fichas.py --catalogo cat.json --overture ov.json --eventos ev.json
  python3 v3/notoriedad_fichas.py --self-test
"""
import argparse, csv, gzip, json, pathlib, re, sys, tempfile
from collections import Counter
from datetime import datetime, timezone

ROOT = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import detector_google_places as D  # noqa: E402
import captacion_overture as CO  # noqa: E402

OSM_FICHERO = ROOT / "osm_extraccion_inicial.json.gz"
UMBRAL_IMPRESCINDIBLE = 7.0
UMBRAL_CONOCIDO = 4.5
PESO_FUENTE = 1.5
# Identificadores de OSM anteriores a ~2016 (nodos) y ~2016 (vías).
OSM_ANTIGUO = {"node": 4_000_000_000, "way": 400_000_000, "relation": 6_000_000}
CATEGORIAS_PATRIMONIO = ("patrimonio", "museo", "playa", "espacio natural", "espacios naturales",
                         "paraje", "monumento", "castillo", "yacimiento")


def texto(v):
    return str(v or "").strip()


def ids_de(item):
    ids = {texto(item.get("id"))}
    for a in item.get("ids_alternativos") or []:
        ids.add(texto(a))
    # Referencia de OSM anotada a mano (no es una fusión), p. ej. Iglesia Mayor.
    ids.add(texto(item.get("osm_ref")))
    return {i for i in ids if i}


def integradas(item):
    v = item.get("fuentes_integradas") or []
    return " ".join(texto(x) for x in v) if isinstance(v, list) else texto(v)


def clave_nombre(nombre):
    pal = D.palabras(nombre)
    return "".join(sorted(pal)) if pal else D.norm(nombre)


def osm_nombres(ruta=OSM_FICHERO):
    """Nombres de los locales de OSM en el término municipal. La extracción solo
    guarda etiquetas (sin coordenadas), así que se compara solo por nombre."""
    out = set()
    if not pathlib.Path(ruta).exists():
        return out
    for e in json.load(gzip.open(ruta)):
        t = e.get("tags") or {}
        if t.get("name") and any(k in t for k in ("amenity", "shop", "tourism", "leisure", "craft",
                                                  "office", "historic", "healthcare", "club", "sport")):
            for k in ("name", "alt_name", "old_name", "brand"):
                if t.get(k) and (k == "name" or k == "alt_name"):
                    c = clave_nombre(t[k])
                    if len(c) >= 4:
                        out.add(c)
    return out


def fuentes_de(item, overture_ids, overture_match, nombres_osm=frozenset()):
    """Fuentes independientes en las que aparece la ficha."""
    ids = ids_de(item)
    pref = {i.split(":", 1)[0] for i in ids}
    f = texto(item.get("f")).lower()
    integ = integradas(item).lower()
    tipos_fd = [x for x in item.get("fuentes_datos") or [] if isinstance(x, dict)]
    s = set()
    if pref & {"osm", "osm-extra"} or "openstreetmap" in f or "openstreetmap" in integ or \
            "v3/data.json" in integ or clave_nombre(item.get("n")) in nombres_osm:
        s.add("OSM")
    if "overture" in pref or overture_ids or overture_match or any(x.get("fuente") == CO.FUENTE for x in tipos_fd):
        s.add("Overture")
    if "detector" in pref or item.get("google_place_id"):
        s.add("Google")
    if "oficial" in pref or "ayuntamiento" in f or "ayuntamiento" in integ or "oficiales.json" in integ:
        s.add("Ayuntamiento")
    if "rad" in pref or "rastreo web" in f:
        s.add("Guía local")
    if "turismo" in pref or "turismo de chiclana" in f or "turismo.json" in integ:
        s.add("Turismo de Chiclana")
    return s


def web_activa(item):
    if not texto(item.get("w")):
        return False
    leida, caducada = "", ""
    for x in item.get("fuentes_datos") or []:
        if not isinstance(x, dict):
            continue
        if x.get("tipo") in ("web_oficial", "verificacion_web", "logo_web_oficial"):
            leida = max(leida, texto(x.get("fecha")) or "0")
        if x.get("tipo") == "web_caducada":
            caducada = max(caducada, texto(x.get("fecha")) or "0")
    return bool(leida) and leida >= caducada


def osm_antiguo(ids):
    for i in ids:
        partes = i.split(":")
        if len(partes) == 3 and partes[0] in ("osm", "osm-extra") and partes[2].isdigit():
            if int(partes[2]) < OSM_ANTIGUO.get(partes[1], 0):
                return True
    return False


def osm_notables(ruta=OSM_FICHERO):
    """Objetos de OSM con Wikipedia/Wikidata, patrimonio, museo o atracción."""
    out = {}
    if not pathlib.Path(ruta).exists():
        return out
    for e in json.load(gzip.open(ruta)):
        t = e.get("tags") or {}
        if not t.get("name") or any(k in t for k in ("place", "highway", "public_transport", "route")) or \
                t.get("type") in ("route", "route_master", "public_transport") or \
                t.get("boundary", "protected_area") not in ("protected_area", "national_park") or \
                t.get("natural") in ("bay", "peninsula", "strait"):
            continue
        wiki = "wikidata" in t or "wikipedia" in t
        if not wiki and t.get("historic") in ("memorial", "wreck", "wayside_cross", "boundary_stone"):
            continue  # placas y recuerdos: no son sitios notorios por sí mismos
        patrimonio = any(k.startswith("heritage") for k in t) or "historic" in t or \
            t.get("tourism") in ("museum", "attraction", "gallery") or t.get("leisure") == "nature_reserve"
        if wiki or patrimonio:
            out[f"osm:{e['type']}:{e['id']}"] = {"nombre": t["name"], "wiki": wiki,
                                                  "clase": t.get("tourism") or t.get("historic") or
                                                  t.get("amenity") or t.get("natural") or ""}
    return out


def notables_por_nombre(notables):
    out = {}
    for n in notables.values():
        c = clave_nombre(n["nombre"])
        if len(c) >= 4:
            out.setdefault(c, []).append(n)
    return out


def nivel(p):
    return "Imprescindible" if p >= UMBRAL_IMPRESCINDIBLE else ("Conocido" if p >= UMBRAL_CONOCIDO else "Local")


def puntuar(item, ctx):
    ids = ids_de(item)
    om = ctx["overture_por_ficha"].get(item["id"])
    fuentes = fuentes_de(item, ids & ctx["overture_ids_catalogo"], om, ctx.get("osm_nombres", frozenset()))
    motivos, p = [], 0.0
    indep = fuentes - {"Turismo de Chiclana"}
    p += PESO_FUENTE * len(indep)
    if indep:
        motivos.append("fuentes: " + ", ".join(sorted(indep)))
    if om and len(om["conjuntos"]) >= 2:
        p += 1
        motivos.append("Overture lo trae de " + "+".join(om["conjuntos"]))
    oficial = []
    if "Turismo de Chiclana" in fuentes:
        oficial.append("web de Turismo de Chiclana")
    notables = [ctx["osm_notables"][i] for i in ids if i in ctx["osm_notables"]]
    notables += ctx.get("notables_por_nombre", {}).get(clave_nombre(item.get("n")), [])
    for n in notables:
        oficial.append("Wikipedia/Wikidata" if n["wiki"] else f"patrimonio en OSM ({n['clase'] or 'espacio protegido'})")
    cat = D.norm(item.get("c"))
    # «Patrimonio y culto» incluye cualquier templo: solo cuenta con otra prueba.
    if any(k in cat for k in CATEGORIAS_PATRIMONIO) and "culto" not in cat:
        oficial.append(f"categoría {item.get('c')}")
    if oficial:
        p += 3
        # Wikipedia/Wikidata o la web de Turismo pesan más que la sola categoría:
        # una playa o un monumento no salen en tantas fuentes como un negocio.
        if any(o in ("Wikipedia/Wikidata", "web de Turismo de Chiclana") for o in oficial):
            p += 1.5
        motivos.append("reconocimiento: " + ", ".join(sorted(set(oficial))))
    if "Ayuntamiento" in fuentes or osm_antiguo(ids):
        p += 1
        motivos.append("antigüedad en datos abiertos")
    if web_activa(item):
        p += 1
        motivos.append("web propia activa")
    if texto(item.get("r")):
        p += 0.5
        motivos.append("redes")
    ev = ctx["eventos_por_ficha"].get(item["id"]) or []
    if ev:
        p += 1.5
        motivos.append(f"agenda ({len(ev)} evento{'s' if len(ev) > 1 else ''})")
    return round(p, 1), fuentes, motivos


def estado_verificacion(item):
    e = texto(item.get("estado_verificacion"))
    if e == "verificada" or (not e and item.get("verified_at")):
        return "Verificada"
    if e == "insuficiente":
        return "Datos dudosos"
    return "Pendiente"


def eventos_por_ficha(eventos, items):
    por_nombre = {}
    for it in items:
        por_nombre.setdefault(D.norm(it.get("n")), []).append(it["id"])
    alias = {}
    for it in items:
        for i in ids_de(it):
            alias[i] = it["id"]
    out = {}
    for ev in eventos:
        if ev.get("publicado") is False:
            continue
        destino = alias.get(texto(ev.get("listing_id")))
        if not destino:
            cand = por_nombre.get(D.norm(ev.get("lugar")))
            destino = cand[0] if cand and len(cand) == 1 else None
        if destino:
            out.setdefault(destino, []).append(texto(ev.get("titulo")))
    return out


def emparejar_overture(lugares, activos, todos):
    """Para cada ficha, el lugar de Overture que le corresponde (por id o por nombre y sitio)."""
    por_ficha, sin_ficha = {}, []
    conocidos = {}
    for it in todos:
        for i in CO.ids_overture_conocidos([it]):
            conocidos[i] = it["id"]
    with tempfile.TemporaryDirectory() as tmp:
        fichas = CO._catalogo_en_fichero(activos, tmp)
    cerca = CO.Cercanas(fichas)
    for lg in lugares:
        conj = [c for c in lg["origen"].split("+") if c]
        info = {"oid": lg["oid"], "conjuntos": conj, "nombre": lg["nombre"], "confianza": lg["confianza"]}
        destino = conocidos.get(lg["oid"])
        if not destino and lg["nombre"]:
            estado, f = D.buscar_en_catalogo(lg, cerca.de(lg["lat"], lg["lon"]))
            destino = f["id"] if estado == "en_catalogo" else None
            if estado == "dudoso":
                info["dudosa"] = f["id"]
        if destino:
            previo = por_ficha.get(destino)
            if not previo or len(conj) > len(previo["conjuntos"]):
                por_ficha[destino] = info
        elif not lg["cerrado"]:
            sin_ficha.append(dict(info, lat=lg["lat"], lon=lg["lon"], tipo=lg["tipo"], web=lg["web"]))
    return por_ficha, sin_ficha


def analizar(items, lugares, eventos, notables):
    activos = [x for x in items if not x.get("_xiclana_deleted") and x.get("is_published", True)]
    papelera = [x for x in items if x.get("_xiclana_deleted")]
    overture_ids_catalogo = {f"overture:{i}" for i in CO.ids_overture_conocidos(items)}
    por_ficha, sin_ficha = emparejar_overture(lugares, activos, items)
    ctx = {"overture_por_ficha": por_ficha, "overture_ids_catalogo": overture_ids_catalogo,
           "osm_notables": notables, "osm_nombres": osm_nombres(),
           "notables_por_nombre": notables_por_nombre(notables), "eventos_por_ficha": eventos_por_ficha(eventos, activos)}
    filas = []
    for it in activos:
        p, fuentes, motivos = puntuar(it, ctx)
        filas.append({"id": it["id"], "nombre": texto(it.get("n")), "categoria": texto(it.get("c")),
                      "apartado": texto(it.get("t")), "nivel": nivel(p), "puntos": p,
                      "n_fuentes": len(fuentes - {"Turismo de Chiclana"}),
                      "estado": estado_verificacion(it), "motivos": "; ".join(motivos),
                      "web": texto(it.get("w")), "telefono": texto(it.get("p")), "direccion": texto(it.get("a"))})
    filas.sort(key=lambda f: (-f["puntos"], f["nombre"]))

    # Sitios notorios que faltan: OSM con Wikipedia/patrimonio sin ficha, y lugares
    # de Overture que traen 3+ conjuntos con confianza alta y sin ficha.
    ids_activos, ids_papelera = set(), {}
    for it in activos:
        ids_activos |= ids_de(it)
    for it in papelera:
        for i in ids_de(it):
            ids_papelera[i] = it["id"]
    nombres = {}
    for it in activos:
        for n in [it.get("n")] + [a if isinstance(a, str) else (a or {}).get("nombre")
                                  for a in it.get("nombres_alternativos") or []]:
            if n:
                nombres.setdefault(D.norm(n), it["id"])
    faltan = []
    for oid, n in sorted(notables.items(), key=lambda kv: kv[1]["nombre"]):
        if oid in ids_activos or D.norm(n["nombre"]) in nombres:
            continue
        # Sin tipo (un caño, un parque natural) no se propone ficha: «Caño de Sancti Petri» no es la tienda «Casa Cano».
        parecida = next((it["id"] for it in activos if D.parecido(n["nombre"], it.get("n")) >= 1.0
                         and n["clase"] and D.familias_compatibles(n["clase"], it.get("c"))), "")
        faltan.append({"fuente": "OpenStreetMap", "id": oid, "nombre": n["nombre"],
                       "motivo": "Wikipedia/Wikidata" if n["wiki"] else f"patrimonio ({n['clase']})",
                       "situacion": "en la papelera" if oid in ids_papelera else ("posible ficha parecida" if parecida else "falta"),
                       "ficha_parecida": parecida or ids_papelera.get(oid, "")})
    for s in sorted(sin_ficha, key=lambda s: (-len(s["conjuntos"]), s["nombre"])):
        if len(s["conjuntos"]) >= 3 and s["confianza"] >= 0.9:
            faltan.append({"fuente": "Overture Maps", "id": f"overture:{s['oid']}", "nombre": s["nombre"],
                           "motivo": f"{len(s['conjuntos'])} conjuntos ({'+'.join(s['conjuntos'])}), confianza {s['confianza']}",
                           "situacion": "en la papelera" if f"overture:{s['oid']}" in ids_papelera
                           else ("dudosa" if s.get("dudosa") else "falta"),
                           "ficha_parecida": s.get("dudosa", "") or ids_papelera.get(f"overture:{s['oid']}", "")})
    return filas, faltan


def escribir(carpeta, filas, faltan, version):
    carpeta = pathlib.Path(carpeta)
    carpeta.mkdir(parents=True, exist_ok=True)
    cols = ["nivel", "puntos", "estado", "nombre", "categoria", "apartado", "n_fuentes", "motivos",
            "web", "telefono", "direccion", "id"]
    with open(carpeta / "notoriedad-fichas.csv", "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, delimiter=";", extrasaction="ignore")
        w.writeheader()
        w.writerows(filas)
    notorias_sin = [f for f in filas if f["nivel"] != "Local" and f["estado"] != "Verificada"]
    with open(carpeta / "notorias-sin-verificar.csv", "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, delimiter=";", extrasaction="ignore")
        w.writeheader()
        w.writerows(notorias_sin)
    with open(carpeta / "notorios-que-faltan.csv", "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=["situacion", "nombre", "fuente", "motivo", "ficha_parecida", "id"],
                           delimiter=";", extrasaction="ignore")
        w.writeheader()
        w.writerows(faltan)
    cuenta = Counter((f["nivel"], f["estado"]) for f in filas)
    resumen = {"fecha": datetime.now(timezone.utc).isoformat(), "overture": version, "fichas": len(filas),
               "por_nivel_y_estado": {f"{a} / {b}": n for (a, b), n in sorted(cuenta.items())},
               "notorias_sin_verificar": len(notorias_sin), "notorios_que_faltan": len(faltan),
               "faltan_por_situacion": dict(Counter(f["situacion"] for f in faltan))}
    (carpeta / "resumen.json").write_text(json.dumps(resumen, ensure_ascii=False, indent=2), encoding="utf-8")
    lineas = [f"## Notoriedad de las fichas ({resumen['fecha'][:10]}, Overture {version})", "",
              "| Nivel | Verificada | Pendiente | Datos dudosos |", "|---|---|---|---|"]
    for nv in ("Imprescindible", "Conocido", "Local"):
        lineas.append(f"| {nv} | " + " | ".join(str(cuenta.get((nv, e), 0))
                                                 for e in ("Verificada", "Pendiente", "Datos dudosos")) + " |")
    lineas += ["", f"Notorias sin verificar: {len(notorias_sin)}. Sitios notorios que faltan: {len(faltan)}.", ""]
    (carpeta / "resumen.md").write_text("\n".join(lineas), encoding="utf-8")
    print(json.dumps(resumen, ensure_ascii=False, indent=2))


def self_test():
    base = {"id": "osm:node:100", "n": "Iglesia Mayor", "c": "Patrimonio y culto", "t": "ocio",
            "f": "Turismo de Chiclana, web oficial (captura del 18/10/2026) + OpenStreetMap",
            "ids_alternativos": ["oficial:abc"], "w": "https://www.iglesiamayor.com", "r": "x",
            "fuentes_datos": [{"tipo": "web_oficial", "fecha": "2026-11-26"}], "estado_verificacion": "pendiente"}
    ctx = {"overture_por_ficha": {"osm:node:100": {"conjuntos": ["meta", "Foursquare"]}},
           "overture_ids_catalogo": set(), "osm_notables": {"osm:node:100": {"wiki": True, "clase": "church"}},
           "eventos_por_ficha": {"osm:node:100": ["Misa"]}}
    p, fuentes, motivos = puntuar(base, ctx)
    assert fuentes == {"OSM", "Overture", "Ayuntamiento", "Turismo de Chiclana"}, fuentes
    assert p == 4.5 + 1 + 3 + 1.5 + 1 + 1 + 0.5 + 1.5, p
    assert nivel(p) == "Imprescindible"
    vacia = {"id": "overture:x", "n": "Bar Pepe", "c": "Bar"}
    p2, _, _ = puntuar(vacia, dict(ctx, osm_notables={}, overture_por_ficha={}, eventos_por_ficha={}))
    assert nivel(p2) == "Local", p2
    caducada = {"w": "https://a.es", "fuentes_datos": [{"tipo": "web_oficial", "fecha": "2026-11-01"},
                                                      {"tipo": "web_caducada", "fecha": "2026-12-21"}]}
    assert not web_activa(caducada)
    assert osm_antiguo({"osm:node:1566460469"}) and not osm_antiguo({"osm:node:13541492395"})
    assert estado_verificacion({"estado_verificacion": "insuficiente"}) == "Datos dudosos"
    _, f3, _ = puntuar({"id": "overture:y", "n": "Venta Bonilla"},
                       dict(ctx, osm_notables={}, overture_por_ficha={}, eventos_por_ficha={},
                            osm_nombres={clave_nombre("Venta Bonilla")}))
    assert "OSM" in f3, f3
    assert "osm:way:1" in ids_de({"id": "manual:x", "osm_ref": "osm:way:1"})
    print("self-test ok")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--catalogo", default="")
    ap.add_argument("--overture", default="", help="JSON de Overture ya descargado (si no, se descarga).")
    ap.add_argument("--version", default="", help="Versión de Overture (vacío = la última).")
    ap.add_argument("--eventos", default="")
    ap.add_argument("--salida", default="notoriedad")
    a = ap.parse_args()
    if a.self_test:
        self_test()
        return
    if a.catalogo:
        data = json.loads(pathlib.Path(a.catalogo).read_text(encoding="utf-8"))
    else:
        import catalogo_supabase as catalog
        with tempfile.TemporaryDirectory() as tmp:
            ruta = pathlib.Path(tmp) / "catalogo.json"
            catalog.export_catalog(ruta)
            data = json.loads(ruta.read_text(encoding="utf-8"))
    items = [x for x in (data.get("items") if isinstance(data, dict) else data) if isinstance(x, dict)]
    if a.eventos:
        eventos = json.loads(pathlib.Path(a.eventos).read_text(encoding="utf-8"))
    else:
        import catalogo_supabase as catalog
        base, key = catalog.connection()
        eventos, _ = catalog.request(f"{base}/eventos?select=titulo,lugar,listing_id,publicado", key)
    sesion = CO._sesion()
    version = a.version or ("local" if a.overture else CO.versiones_publicadas(sesion)[-1])
    filas_ov = json.loads(pathlib.Path(a.overture).read_text(encoding="utf-8")) if a.overture \
        else CO.descargar(sesion, version)
    lugares = [CO.lugar(x) for x in filas_ov if CO.es_chiclana(x)]
    filas, faltan = analizar(items, lugares, eventos or [], osm_notables())
    escribir(a.salida, filas, faltan, version)


if __name__ == "__main__":
    main()
