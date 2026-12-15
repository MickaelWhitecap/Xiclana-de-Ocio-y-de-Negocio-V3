#!/usr/bin/env python3
"""SIMULACIÓN (no escribe nada): compara cada ficha con la información de su web.

Pedido por Miguel (15-dic-2026): «que las fichas cuya información coincida con la
de su web se consideren verificadas; indícame antes cuántas cambiarían».

Para cada ficha publicada con web (en cualquier estado) se lee la página que
figura en la ficha y hasta 4 páginas de contacto del mismo sitio, y se mira si la
web publica los mismos datos que la ficha:

- teléfono: algún teléfono de la ficha aparece en la web;
- correo: el correo de la ficha aparece en la web;
- dirección: la calle (sus palabras propias) y el número de la ficha aparecen en la web;
- nombre: la web nombra el negocio (misma regla que leer_web_propia.py).

Coincide = mismo teléfono o mismo correo, o bien nombre + dirección.
Propuesta de estado (solo propuesta, para que Miguel la apruebe):
- coincide y no está verificada            -> verificada
- verificada, web legible y no coincide en nada (ni nombre, ni teléfono, ni
  correo, ni dirección)                    -> pendiente (la web puede no ser suya)
- la web se presenta en otro municipio y no coincide teléfono/correo/dirección
                                           -> dudosa
- web que no se puede leer                 -> sin cambio

Resultado: comparar-fichas-web.json (resumen + detalle) y comparar-fichas-web.csv.
"""
import argparse, concurrent.futures as cf, csv, json, pathlib, re, sys, time, urllib.parse
from collections import Counter

ROOT = pathlib.Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
import catalogo_supabase as catalog
import leer_web_propia as lector
import rastreo_web_publico as rad

NO_LEGIBLES = ("facebook.com", "instagram.com", "tiktok.com", "google.com", "goo.gl", "linktr.ee", "wa.me",
               "api.whatsapp.com", "twitter.com", "x.com", "youtube.com")
VIA = set("""calle c cl avda avenida av plaza pza pz paseo camino carretera ctra cr urbanizacion urb poligono pol
pg local bajo edificio centro comercial cc numero n no km s sn de del la el los las y en chiclana frontera cadiz
barriada bda glorieta ronda travesia pasaje callejon sector parcela nave puerta piso esquina""".split())


def tokens_direccion(direccion):
    t = rad.norm(direccion)
    t = re.sub(r"\b111\d\d\b", " ", t)
    palabras = [w for w in t.split() if not w.isdigit() and len(w) > 2 and w not in VIA]
    numero = next((w for w in t.split() if w.isdigit() and len(w) <= 4), "")
    return palabras, numero


def coincide_direccion(direccion, texto_norm):
    palabras, numero = tokens_direccion(direccion)
    if not palabras:
        return False
    evidencia = set(texto_norm.split())
    if not all(p in evidencia for p in palabras[:3]):
        return False
    if not numero:
        return len(palabras) >= 2
    # El número debe aparecer cerca de la calle (hasta 6 palabras después).
    for m in re.finditer(re.escape(palabras[0]), texto_norm):
        trozo = texto_norm[m.start():m.start() + 120].split()[:12]
        if numero in trozo:
            return True
    return False


def leer_todo(ficha):
    web = str(ficha.get("w") or "").strip()
    host = lector.host_de(web)
    if any(host == h or host.endswith("." + h) for h in NO_LEGIBLES):
        return None, "red_social_o_enlace_no_legible"
    try:
        portada, final = lector.leer_pagina(web)
    except Exception:
        return None, "web_no_accesible"
    if not portada:
        return None, "web_no_accesible_o_robots"
    paginas = [(final, portada)]
    host_f = lector.host_de(final)
    extra = []
    for _c, href, texto in portada[0].links:
        u = urllib.parse.urljoin(final, str(href)).split("#")[0]
        if lector.host_de(u) != host_f or u.rstrip("/") == final.rstrip("/"):
            continue
        clave = rad.norm(urllib.parse.unquote(urllib.parse.urlsplit(u).path) + " " + texto).replace(" ", "-")
        if any(h in clave for h in lector.PISTAS_CONTACTO) and u not in extra:
            extra.append(u)
    for u in extra[:lector.MAX_PAGINAS_EXTRA]:
        try:
            datos, fin = lector.leer_pagina(u)
        except Exception:
            datos = None
        if datos:
            paginas.append((fin, datos))
    return paginas, "leida"


def comparar(ficha, estado):
    fila = {"id": ficha["id"], "nombre": ficha.get("n") or "", "estado_actual": estado, "web": ficha.get("w") or "",
            "telefono_ficha": ficha.get("p") or "", "correo_ficha": ficha.get("e") or "", "direccion_ficha": ficha.get("a") or ""}
    try:
        paginas, motivo = leer_todo(ficha)
    except Exception:
        paginas, motivo = None, "error"
    fila["lectura"] = motivo
    if not paginas:
        return fila
    partes, tels_web, mails_web = [], set(), set()
    for url, (p, j) in paginas:
        hrefs = [str(h) for _c, h, _t in p.links]
        bruto = " ".join(p.title_parts + p.headings + p.text + [p.meta.get(k, "") for k in p.meta] + hrefs
                         + [json.dumps(x, ensure_ascii=False) for x in j])
        partes.append(bruto)
        tels_web.update(rad.extract_phones(bruto))
        tels_web.update(rad.extract_phones(" ".join(urllib.parse.unquote(h) for h in hrefs if h.lower().startswith("tel:"))))
        mails_web.update(m.lower() for m in re.findall(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", urllib.parse.unquote(bruto)))
    texto = " ".join(partes)
    texto_norm = rad.norm(texto)
    tels_ficha = set(rad.extract_phones(ficha.get("p") or ""))
    mails_ficha = {m.lower() for m in re.findall(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", str(ficha.get("e") or ""))}
    c_tel = bool(tels_ficha & tels_web)
    c_mail = bool(mails_ficha & mails_web)
    c_dir = bool(ficha.get("a")) and coincide_direccion(ficha.get("a"), texto_norm)
    c_nom = lector.identifica_negocio(ficha.get("n") or "", texto, lector.host_de(paginas[0][0]))
    chiclana = lector.menciona_chiclana(texto)
    p0 = paginas[0][1][0]
    presentacion = " ".join(p0.title_parts) + " " + " ".join(p0.meta.get(k, "") for k in ("description", "og:description", "og:title"))
    otro = lector.otro_municipio(presentacion)
    fila.update(nombre_en_web="sí" if c_nom else "no", telefono_coincide="sí" if c_tel else ("no" if tels_ficha else "ficha sin tel."),
                correo_coincide="sí" if c_mail else ("no" if mails_ficha else "ficha sin correo"),
                direccion_coincide="sí" if c_dir else ("no" if ficha.get("a") else "ficha sin dirección"),
                web_nombra_chiclana="sí" if chiclana else "no", otro_municipio=otro,
                telefonos_coinciden=" / ".join(sorted(tels_ficha & tels_web)),
                telefonos_web=" / ".join(sorted(tels_web))[:120])
    return fila


def decidir(fila, telefonos_compartidos):
    """Propuesta de estado a partir de lo leído. Reglas prudentes (revisión del 15-dic-2026):
    - un directorio (esplaces.me, páginas amarillas...) no es la web del negocio;
    - un teléfono que comparten 3 o más fichas (centralita de una cadena) no basta;
    - el teléfono solo basta si la web también nombra el negocio o publica su correo;
    - las fichas en «Datos dudosos» no se tocan: su duda es de ubicación o identidad;
    - «otro municipio» solo si la web no nombra Chiclana en ningún sitio (ni en la
      dirección de la página) y el municipio no forma parte del nombre de la ficha."""
    estado = fila["estado_actual"]
    if fila.get("lectura") != "leida":
        return estado, "no se pudo leer la web"
    host = lector.host_de(fila["web"])
    if any(host == h or host.endswith("." + h) for h in rad.HOSTS_NO_WEB_PROPIA + ("esplaces.me",)):
        return estado, "el enlace es un directorio, no la web del negocio"
    si = lambda k: fila.get(k) == "sí"
    propios = [t for t in str(fila.get("telefonos_coinciden") or "").split(" / ") if t and telefonos_compartidos.get(t, 0) < 3]
    c_tel = bool(propios) and (si("nombre_en_web") or si("correo_coincide"))
    c_mail, c_nom, c_dir = si("correo_coincide"), si("nombre_en_web"), si("direccion_coincide")
    otro = fila.get("otro_municipio") or ""
    chiclana = si("web_nombra_chiclana") or "chiclana" in fila["web"].lower()
    if estado == "insuficiente":
        return estado, "ficha en Datos dudosos: se deja para revisión humana"
    if otro and not chiclana and otro not in rad.norm(fila["nombre"]) and not (fila.get("telefonos_coinciden") or c_mail or c_dir):
        return "insuficiente", f"la web se presenta en {otro.title()} y no nombra Chiclana"
    if c_tel or c_mail or (c_nom and c_dir):
        return "verificada", "la web publica " + ", ".join(
            x for x, ok in (("el mismo teléfono", c_tel), ("el mismo correo", c_mail), ("nombre y dirección", c_nom and c_dir)) if ok)
    if estado == "verificada" and not (c_nom or fila.get("telefonos_coinciden") or c_mail or c_dir):
        return "pendiente", "la web no nombra el negocio ni publica ninguno de sus datos"
    return estado, "sin coincidencia suficiente; se deja como está"


def resumir(out):
    compartidos = Counter(t for f in out for t in set(rad.extract_phones(f.get("telefono_ficha") or "")))
    for f in out:
        f["propuesta"], f["razon"] = decidir(f, compartidos)
        f["coincide"] = "sí" if f["propuesta"] == "verificada" else ""
    trans = Counter((f["estado_actual"], f["propuesta"]) for f in out)
    return {
        "fichas_con_web": len(out),
        "antes": dict(Counter(f["estado_actual"] for f in out)),
        "despues": dict(Counter(f["propuesta"] for f in out)),
        "cambios": {f"{a} -> {b}": n for (a, b), n in sorted(trans.items()) if a != b},
        "sin_cambio": {a: n for (a, b), n in sorted(trans.items()) if a == b},
        "lectura": dict(Counter(f["lectura"] for f in out)),
        "razones": dict(Counter(f"{f['estado_actual']} -> {f['propuesta']}: {f['razon']}" for f in out)),
    }


def escribir(out, resumen, carpeta="."):
    carpeta = pathlib.Path(carpeta)
    (carpeta / "comparar-fichas-web.json").write_text(json.dumps({"resumen": resumen, "detalle": out}, ensure_ascii=False, indent=1), encoding="utf-8")
    campos = ["id", "nombre", "estado_actual", "propuesta", "razon", "web", "lectura", "nombre_en_web",
              "telefono_coincide", "correo_coincide", "direccion_coincide", "web_nombra_chiclana", "otro_municipio",
              "telefono_ficha", "telefonos_web", "correo_ficha", "direccion_ficha"]
    with open(carpeta / "comparar-fichas-web.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=campos, extrasaction="ignore")
        w.writeheader()
        for f in sorted(out, key=lambda x: (x["estado_actual"] == x["propuesta"], x["estado_actual"], x["propuesta"], x["nombre"])):
            w.writerow(f)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--hilos", type=int, default=24)
    ap.add_argument("--limite", type=int, default=0)
    ap.add_argument("--reclasificar", help="Recalcula propuestas desde un comparar-fichas-web.json ya leído.")
    args = ap.parse_args()
    if args.reclasificar:
        out = json.loads(pathlib.Path(args.reclasificar).read_text(encoding="utf-8"))["detalle"]
        for f in out:  # informes antiguos sin esta columna
            if "telefonos_coinciden" not in f and f.get("lectura") == "leida":
                web = set(str(f.get("telefonos_web") or "").split(" / "))
                f["telefonos_coinciden"] = " / ".join(sorted(set(rad.extract_phones(f.get("telefono_ficha") or "")) & web))
        resumen = resumir(out)
        escribir(out, resumen, pathlib.Path(args.reclasificar).parent)
        print(json.dumps(resumen, ensure_ascii=False, indent=1))
        return
    base, key = catalog.connection()
    filas = catalog.fetch_all(base, key, "listings", "id,data,is_published,is_deleted", "id.asc")
    fichas = []
    for r in filas:
        d = r.get("data") or {}
        if r.get("is_deleted") or r.get("is_published") is not True:
            continue
        w = urllib.parse.urlsplit(str(d.get("w") or "").strip())
        if w.scheme.lower() not in ("http", "https") or not w.netloc:
            continue
        est = str(d.get("estado_verificacion") or "pendiente").lower()
        est = est if est in ("verificada", "insuficiente") else "pendiente"
        fichas.append(({**d, "id": r["id"]}, est))
    if args.limite:
        fichas = fichas[:args.limite]
    print(f"Fichas con web: {len(fichas)}", flush=True)
    inicio, out = time.monotonic(), []
    with cf.ThreadPoolExecutor(args.hilos) as ex:
        futuros = [ex.submit(comparar, f, e) for f, e in fichas]
        for n, fu in enumerate(cf.as_completed(futuros), 1):
            out.append(fu.result())
            if n % 50 == 0:
                print(f"{n}/{len(fichas)} en {round(time.monotonic() - inicio)} s", flush=True)
    resumen = resumir(out)
    escribir(out, resumen)
    print(json.dumps(resumen, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
