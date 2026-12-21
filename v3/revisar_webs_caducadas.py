#!/usr/bin/env python3
"""Busca fichas cuya web ya no es del negocio: dominio caducado, en venta o aparcado.

Por qué existe (21-dic-2026, caso Bubble Aventuras): la ficha enlazaba
www.bubbleaventuras.com, pero el dominio había caducado y redirigía a
expireddomains.com. La lectura de webs solo mira cada web una vez (al darse de
alta la ficha), así que nadie volvía a comprobar si la web seguía viva.

Qué hace: abre la portada de cada web (una petición por dominio) y la clasifica:
- «caducada_redirige»: acaba en un sitio de compraventa o aparcamiento de dominios
  (expireddomains.com, sedo.com, dan.com, hugedomains.com, afternic.com...).
- «caducada_contenido»: la portada dice que el dominio está en venta, caducado o
  aparcado («this domain is for sale», «dominio en venta»...).
- «dominio_no_existe»: el dominio no existe en DNS (comprobado dos veces).
- «no_responde»: error de red o del servidor; NO se toca (puede ser pasajero).
- «viva»: responde con contenido normal.

Con --aplicar, solo en las tres primeras clases: la web pasa a data.w_descartada
(con motivo, fecha y destino), se quitan de web_alternativas las del mismo dominio
y el correo de ese dominio pasa a data.e_descartado (un correo de un dominio caducado
rebota). Nada se borra: el SQL de deshacer puede devolver w y e desde esos campos.
Sin --aplicar, solo informa (revisar-webs-caducadas-result.json y .csv).
"""
import argparse, csv, json, pathlib, re, socket, sys, time, urllib.error, urllib.parse, urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

ROOT = pathlib.Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

UA = "Xiclana-RevisarWebs/1.0 (+https://mickaelwhitecap.github.io/Xiclana-de-Ocio-y-de-Negocio-V3/)"
TIMEOUT = 20
CADUCADAS = ("caducada_redirige", "caducada_contenido", "dominio_no_existe")
# Sitios de compraventa, subasta o aparcamiento de dominios.
HOSTS_APARCAMIENTO = (
    "expireddomains.com", "expireddomains.net", "sedo.com", "sedoparking.com", "dan.com", "afternic.com",
    "hugedomains.com", "bodis.com", "parkingcrew.net", "above.com", "domainmarket.com", "undeveloped.com",
    "buydomains.com", "uniregistry.com", "domainnamesales.com", "brandbucket.com", "squadhelp.com", "atom.com",
    "efty.com", "epik.com", "dynadot.com", "spaceship.com", "namecheap.com", "domainlore.uk", "parklogic.com",
    "domainagents.com", "sav.com", "perfectdomain.com", "voodoo.com", "sedo.de", "dondominio.com",
    "dominios.es", "domaintools.com", "whois.com", "parked.com", "searchhounds.com", "domainsponsor.com",
    "rookmedia.net", "smartname.com", "fabulous.com", "trellian.com", "internettraffic.com", "1plus.net",
)
# Frases que solo aparecen en páginas de dominios en venta, caducados o aparcados.
FRASES_APARCAMIENTO = re.compile(
    r"(?i)this domain (?:name )?(?:is|may be) for sale|domain (?:name )?is for sale|buy this domain|"
    r"this domain has expired|domain (?:has )?expired|the domain [\w.-]+ (?:is|may be) for sale|"
    r"este dominio (?:est[aá]|puede estar) (?:a la |en )venta|dominio en venta|comprar este dominio|"
    r"este dominio ha (?:caducado|expirado)|el dominio [\w.-]+ ha (?:caducado|expirado)|dominio caducado|"
    r"dominio aparcado|domain parking|parked (?:free|domain)|this domain is parked|is parked free|"
    r"sedoparking|parkingcrew|bodis\.com|courtesy of godaddy|this web page is parked|"
    r"renew (?:this|your) domain|renueva (?:este|tu) dominio|future home of something quite cool"
)
RE_META_REFRESH = re.compile(r"""(?is)<meta[^>]+http-equiv=["']?refresh["']?[^>]*content=["']?\s*\d+\s*;\s*url=([^"'>\s]+)""")
RE_JS_LOCATION = re.compile(r"""(?is)(?:window\.|document\.)?location(?:\.href)?\s*=\s*["']([^"']+)["']""")
RE_TITULO = re.compile(r"(?is)<title[^>]*>(.*?)</title>")
RE_ETIQUETAS = re.compile(r"(?is)<script.*?</script>|<style.*?</style>|<[^>]+>")


def ahora():
    return datetime.now(timezone.utc)


def host_de(url):
    return (urllib.parse.urlsplit(str(url or "").strip()).hostname or "").lower().removeprefix("www.")


def es_aparcamiento(host):
    host = (host or "").lower().removeprefix("www.")
    return any(host == h or host.endswith("." + h) for h in HOSTS_APARCAMIENTO)


def texto_visible(html):
    return re.sub(r"\s+", " ", RE_ETIQUETAS.sub(" ", html or "")).strip()


def clasificar_pagina(host_original, final_url, html):
    """Decide a partir de la URL final y del HTML de la portada. Devuelve (clase, detalle)."""
    final_host = host_de(final_url)
    if final_host != host_original and es_aparcamiento(final_host):
        return "caducada_redirige", final_url
    for patron in (RE_META_REFRESH, RE_JS_LOCATION):
        for destino in patron.findall(html[:20000] if html else ""):
            h = host_de(urllib.parse.urljoin(final_url, destino))
            if h != host_original and es_aparcamiento(h):
                return "caducada_redirige", urllib.parse.urljoin(final_url, destino)
    titulo = texto_visible((RE_TITULO.search(html or "") or [None, ""])[1])
    visible = texto_visible(html)
    # Una página de aparcamiento es corta; en una web real larga, la frase podría ser una noticia.
    muestra = titulo + " " + visible[:4000]
    m = FRASES_APARCAMIENTO.search(muestra)
    if m and (len(visible) < 6000 or FRASES_APARCAMIENTO.search(titulo)):
        return "caducada_contenido", m.group(0)
    return "viva", titulo[:120]


def dominio_existe(host):
    """False solo si el DNS dice dos veces que el nombre no existe; None si no se sabe."""
    for intento in range(2):
        try:
            socket.getaddrinfo(host, 443)
            return True
        except socket.gaierror as exc:
            if exc.errno != socket.EAI_NONAME:
                return None
        except OSError:
            return None
        if intento == 0:
            time.sleep(3)
    return False


def revisar_web(url):
    host = host_de(url)
    if not host:
        return {"web": url, "clase": "sin_web"}
    if not re.fullmatch(r"[a-z0-9.-]+\.[a-z]{2,}", host) or " " in str(url).strip():
        # Dos webs en el mismo campo, espacios...: se informa para corregir a mano, no se retira.
        return {"web": url, "clase": "web_mal_escrita", "detalle": host}
    # Sin www y con www: solo si ninguno existe se da por inexistente.
    if dominio_existe(host) is False and dominio_existe("www." + host) is False:
        return {"web": url, "clase": "dominio_no_existe", "detalle": host}
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html,application/xhtml+xml"})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            final = r.geturl()
            if es_aparcamiento(host_de(final)) and host_de(final) != host:
                return {"web": url, "clase": "caducada_redirige", "detalle": final}
            charset = r.headers.get_content_charset() or "utf-8"
            html = r.read(400000).decode(charset, errors="replace")
    except urllib.error.HTTPError as exc:
        final = exc.geturl() or url
        if es_aparcamiento(host_de(final)) and host_de(final) != host:
            return {"web": url, "clase": "caducada_redirige", "detalle": final}
        try:
            html = exc.read(200000).decode("utf-8", errors="replace")
        except Exception:
            html = ""
        clase, detalle = clasificar_pagina(host, final, html)
        if clase != "viva":
            return {"web": url, "clase": clase, "detalle": detalle}
        return {"web": url, "clase": "no_responde", "detalle": f"HTTP {exc.code}"}
    except Exception as exc:
        return {"web": url, "clase": "no_responde", "detalle": str(exc)[:160]}
    clase, detalle = clasificar_pagina(host, final, html)
    return {"web": url, "clase": clase, "detalle": detalle, "final": final}


def leer_fichas(base, key):
    import catalogo_supabase as catalog
    filas, desde = [], 0
    consulta = urllib.parse.urlencode({
        "select": "id,n:data->>n,w:data->>w,e:data->>e",
        "is_published": "eq.true", "is_deleted": "eq.false", "data->>w": "neq.", "order": "id"})
    while True:
        pagina, _ = catalog.request(f"{base}/listings?{consulta}", key,
                                    headers={"Range": f"{desde}-{desde + 999}", "Range-Unit": "items"})
        filas.extend(pagina or [])
        if not pagina or len(pagina) < 1000:
            return [f for f in filas if host_de(f.get("w"))]
        desde += len(pagina)


def quitar_web(datos, resultado, hoy):
    """Devuelve una copia de data sin la web caducada (ni su correo). No escribe nada."""
    nuevo = dict(datos)
    host = host_de(nuevo.get("w"))
    if nuevo.get("w_descartada"):
        anteriores = nuevo.get("w_descartadas_anteriores")
        nuevo["w_descartadas_anteriores"] = (anteriores if isinstance(anteriores, list) else []) + [nuevo["w_descartada"]]
    nuevo["w_descartada"] = {"url": nuevo.get("w"), "motivo": resultado["clase"],
                             "detalle": resultado.get("detalle", ""), "fecha": hoy}
    nuevo["w"] = ""
    alternativas = nuevo.get("web_alternativas")
    if isinstance(alternativas, list):
        nuevo["web_alternativas"] = [u for u in alternativas if host_de(u) != host]
    correo = str(nuevo.get("e") or "").strip().lower()
    if host and correo.endswith("@" + host):
        nuevo["e_descartado"] = {"correo": nuevo.get("e"), "motivo": "dominio de la web caducada", "fecha": hoy}
        nuevo["e"] = ""
    fuentes = list(nuevo.get("fuentes_datos") or []) if isinstance(nuevo.get("fuentes_datos"), list) else []
    fuentes.append({"tipo": "web_caducada", "url": nuevo["w_descartada"]["url"], "fecha": hoy,
                    "nota": "Web retirada: el dominio ya no es del negocio (" + resultado["clase"] + ")"})
    nuevo["fuentes_datos"] = fuentes
    if str(nuevo.get("f") or "").strip() and host_de(nuevo.get("f")) == host:
        nuevo["f"] = "Web propia retirada por caducada; pendiente de nueva comprobación"
    return nuevo


def aplicar(base, key, ident, resultado):
    import catalogo_supabase as catalog
    filas, _ = catalog.request(base + "/listings?" + urllib.parse.urlencode(
        {"select": "id,data,updated_at", "id": "eq." + ident}), key)
    if not filas:
        return "ficha_no_encontrada"
    fila = filas[0]
    datos = fila.get("data") or {}
    if host_de(datos.get("w")) != host_de(resultado["web"]):
        return "la_web_ya_cambio"
    nuevo = quitar_web(datos, resultado, ahora().date().isoformat())
    filtro = {"id": "eq." + ident, "updated_at": "eq." + fila["updated_at"] if fila.get("updated_at") else "is.null"}
    res, cab = catalog.request(base + "/listings?" + urllib.parse.urlencode(filtro), key, method="PATCH",
                               payload={"data": nuevo, "updated_at": ahora().isoformat()},
                               headers=catalog.PREFER_MINIMAL)
    return "web_retirada" if catalog.affected_rows(res, cab) else "cambio_concurrente"


def self_test():
    assert es_aparcamiento("www.expireddomains.com") and es_aparcamiento("sedo.com") and not es_aparcamiento("bubbleburguer.com")
    # Bubble Aventuras (21-dic-2026): redirección a expireddomains.com.
    assert clasificar_pagina("bubbleaventuras.com",
                             "https://expireddomains.com/domain/bubbleaventuras.com?utm_source=redi", "")[0] == "caducada_redirige"
    assert clasificar_pagina("x.es", "https://x.es/", '<meta http-equiv="refresh" content="0; url=https://www.hugedomains.com/domain_profile.cfm?d=x.es">')[0] == "caducada_redirige"
    assert clasificar_pagina("x.es", "https://x.es/", "<title>x.es</title><p>This domain is for sale! Buy now.</p>")[0] == "caducada_contenido"
    assert clasificar_pagina("x.es", "https://x.es/", "<title>Dominio en venta</title>" + "<p>texto</p>" * 3000)[0] == "caducada_contenido"
    # Una web real larga que menciona la frase en una noticia no se toca.
    assert clasificar_pagina("x.es", "https://x.es/", "<title>Bar Pepe</title>" + "<p>menú del día</p>" * 600 + "dominio en venta")[0] == "viva"
    assert clasificar_pagina("bar.es", "https://bar.es/", "<title>Bar Pepe Chiclana</title><p>Tapas</p>")[0] == "viva"
    datos = {"n": "Bubble Aventuras", "w": "https://www.bubbleaventuras.com/", "e": "info@bubbleaventuras.com",
             "web_alternativas": ["https://bubbleaventuras.com", "https://otra.es"], "f": "Verificado por Xiclana"}
    nuevo = quitar_web(datos, {"web": datos["w"], "clase": "caducada_redirige", "detalle": "expireddomains"}, "2026-12-21")
    assert nuevo["w"] == "" and nuevo["w_descartada"]["url"] == "https://www.bubbleaventuras.com/"
    assert nuevo["e"] == "" and nuevo["e_descartado"]["correo"] == "info@bubbleaventuras.com"
    assert nuevo["web_alternativas"] == ["https://otra.es"] and nuevo["f"] == "Verificado por Xiclana"
    assert datos["w"] and datos["e"]  # no modifica el original
    previa = quitar_web({"w": "http://b.es", "w_descartada": {"url": "http://vieja.es"}}, {"web": "http://b.es", "clase": "dominio_no_existe"}, "2026-12-21")
    assert previa["w_descartadas_anteriores"] == [{"url": "http://vieja.es"}] and previa["w_descartada"]["url"] == "http://b.es"
    assert revisar_web("https://www.surfkitehouse.com / www.surfkitehouse.es")["clase"] == "web_mal_escrita"
    otro = quitar_web({"w": "http://a.es", "e": "a@gmail.com"}, {"web": "http://a.es", "clase": "dominio_no_existe"}, "2026-12-21")
    assert otro["e"] == "a@gmail.com" and "e_descartado" not in otro
    print("revisar_webs_caducadas: pruebas internas OK")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--aplicar", action="store_true", help="Retira las webs caducadas (si no, solo informa).")
    parser.add_argument("--hilos", type=int, default=8)
    args = parser.parse_args()
    if args.self_test:
        self_test()
        return
    import catalogo_supabase as catalog
    base, key = catalog.connection()
    fichas = leer_fichas(base, key)
    webs = sorted({f["w"].strip() for f in fichas})
    print(json.dumps({"evento": "inicio", "fichas_con_web": len(fichas), "webs": len(webs)}), flush=True)
    with ThreadPoolExecutor(max_workers=args.hilos) as pool:
        por_web = dict(zip(webs, pool.map(revisar_web, webs)))
    detalle, clases, acciones = [], Counter(), Counter()
    for f in fichas:
        r = por_web[f["w"].strip()]
        fila = {"id": f["id"], "nombre": f.get("n"), "web": f["w"], "correo": f.get("e") or "",
                "clase": r["clase"], "detalle": r.get("detalle", "")}
        clases[r["clase"]] += 1
        if r["clase"] in CADUCADAS and args.aplicar:
            try:
                fila["accion"] = aplicar(base, key, f["id"], r)
            except Exception as exc:
                fila["accion"] = "error: " + str(exc)[:120]
            acciones[fila["accion"]] += 1
        detalle.append(fila)
    resumen = {"fecha_utc": ahora().isoformat(), "aplicado": args.aplicar, "fichas_con_web": len(fichas),
               "webs_revisadas": len(webs), "clases": dict(clases), "acciones": dict(acciones),
               "caducadas": [d for d in detalle if d["clase"] in CADUCADAS]}
    pathlib.Path("revisar-webs-caducadas-result.json").write_text(json.dumps(resumen, ensure_ascii=False, indent=2), encoding="utf-8")
    with open("revisar-webs-caducadas.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["id", "nombre", "web", "correo", "clase", "detalle", "accion"])
        w.writeheader()
        w.writerows(sorted(detalle, key=lambda d: (d["clase"], str(d["nombre"]))))
    print(json.dumps({k: v for k, v in resumen.items() if k != "caducadas"}, ensure_ascii=False), flush=True)
    for d in resumen["caducadas"]:
        print(json.dumps(d, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
