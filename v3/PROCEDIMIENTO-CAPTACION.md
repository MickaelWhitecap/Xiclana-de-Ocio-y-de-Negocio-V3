# Procedimiento único de captación de datos

Este es el único procedimiento para encontrar el ocio y el negocio de Chiclana y
completar sus fichas. Cada fallo que hemos tenido deja aquí una regla y un
control para que no se repita. Si un fallo nuevo aparece, se añade su lección al
final y su control a la tabla, en el mismo cambio que lo arregla.

Los siete datos que buscamos en cada ficha: **dirección, teléfono, correo, web,
horario, descripción y redes**. El contador de completitud (Administración >
Contador de datos) mide el resultado.

Además, cuando el negocio lo tiene, su **logotipo** (desde el 11-dic-2026): se saca
solo de su web propia ya confirmada y se guarda una copia pequeña propia en
`v3/logos` (decisión de Miguel: gasto cero y sin ancho de banda de Supabase).

## Las cinco fases (siempre en este orden)

| Fase | Qué hace | Herramienta | Cuándo corre |
|---|---|---|---|
| 1. Detectar | Saber qué negocios existen (solo pistas: nombre, calle, tipo) | Overture Maps (`captacion_overture.py`, `captacion-overture.yml`), OSM (`auditoria-osm-municipal.yml`), detector de Google en el cupo gratis (`detector_google_places.py`), visitas de Miguel, «Añadir un sitio» | Overture: cada jueves mira si hay versión nueva y la prepara; OSM: lunes; Google solo con cupo |
| 2. Comparar y dar de alta | Cruzar pistas con el catálogo; revisar **también** los «dudosos» | `cmp.py`, detector (familias y palabras de zona), barrera de duplicados en la base de datos | Cada vez que llega una lista |
| 3. Buscar la web propia | A cada ficha **sin web** se le busca su web | `buscar_web_propia.py` (`buscar-web-propia.yml`) | Lunes y jueves 03:53 |
| 4. Leer la web propia | A cada ficha **con web** se le leen los huecos y se verifica | `rastreo_fichas_con_web.py` + `leer_web_propia.py` (`rastreo-fichas-con-web.yml`) | Lunes y jueves 04:23 |
| 4 bis. Logotipo | A cada ficha con web **ya confirmada** (fuente `web_oficial`) y sin logo se le busca el logotipo en la portada y se guarda una copia de ~4 KB | `logo_web_propia.py` (`logos-web-propia.yml`) | Lunes y jueves 06:53 |
| 5. Vigilar | Encontrar errores y duplicados nuevos | `auditoria_revisar()` (pg_cron 04:15 UTC), vigilancia de duplicados (03:45 UTC), contador | Cada día |
| 5 bis. Webs caducadas | Retirar webs cuyo dominio caducó, está en venta, aparcado o ya no existe (y el correo de ese dominio); las que solo fallan no se tocan | `revisar_webs_caducadas.py` (`revisar-webs-caducadas.yml`); lo retirado queda en `w_descartada` / `e_descartado` | Día 3 de cada mes 05:40 |

La fase 3 va antes que la 4: una ficha a la que se le encuentra web se lee en la
misma pasada, y la fase 4 relee lo que haya quedado.

### Overture cada mes

`captacion-overture.yml` comprueba cada jueves si Overture ha publicado versión
nueva (sale a mitad de mes). Si la hay, `captacion_overture.py` la descarga, la
cruza con el catálogo (también la papelera y lo ya captado antes) y deja en los
artefactos de la ejecución: `alta.sql`, `completar.sql`, sus deshacer,
`dudosos.csv`, `revisar.csv` (posibles particulares y poca fiabilidad) y un
resumen, en la rama `captacion-overture-resultados` (una carpeta por versión).
Solo propone lo que es nuevo respecto a la versión anterior (lo de antes ya se
revisó). **No escribe en las fichas**: se revisan los dudosos y las altas una a
una (son pocas cada mes), y Miguel ejecuta los SQL en el SQL Editor. Solo anota en
`site_settings.catalogo.captacion_overture` qué versión ya preparó.

### Código QR de cada ficha (14-dic-2026)

Los QR de Instagram y WhatsApp no están publicados en la red: los crea la app al
momento y no se pueden bajar con un robot (y no rastreamos Instagram, Facebook ni
Maps). Por eso **no se captan imágenes de QR**: la web pública genera el QR en el
navegador al abrir la ficha, desde su mejor enlace, en este orden:
**web propia, si no Instagram, si no Facebook** (decisión de Miguel). No se
guarda ninguna imagen y no cuesta nada. Un QR puesto a mano en Administración
(`q`, `qe`) manda siempre sobre el automático.

Así el QR va solo detrás de las fases 3 y 4: cada web o red que se le encuentra
a una ficha le da también su QR, sin ningún paso más.

## Reglas que no se saltan

1. **Simular antes de escribir.** Toda tanda nueva se ejecuta primero en modo
   simular y se revisa una muestra real antes de guardar nada. Ninguna tanda
   masiva sin muestra revisada.
2. **Solo rellenar huecos.** Nunca se cambia un dato que ya existe. Lo descartado
   se guarda en un campo `*_descartada` o `*_anterior`, no se borra.
3. **Toda escritura deja rastro** en `fuentes_datos` (fuente, fecha y campos) y
   tiene una forma de deshacerla (copia en una tabla o SQL de deshacer).
4. **Una web se acepta solo si es del negocio**: el texto la nombra, nombra
   Chiclana (o coincide el teléfono) y no es una cadena, un portal ni un dominio
   compartido por varias fichas.
5. **Google y los directorios son solo pista.** No se copian sus datos. Los datos
   de la ficha salen de la web del propio negocio, de fuentes abiertas o del
   propio negocio a través del portal.
6. **Gasto cero.** Siempre dentro del cupo gratis (tope del script: 4.000 Nearby
   al mes). Nunca se usa el crédito de prueba.
7. **Respetar robots.txt y los bloqueos.** El robot se identifica como
   `Xiclana-RAD`. Si una web lo bloquea, no se esquiva.
8. **Solo la V3** (repo V3 y Supabase `pewfqucupmbkgamwvaic`).
9. **Medir antes y después** con el contador de completitud en cada tanda.
10. **Lo que no está claro va a «Datos dudosos»**, no se verifica. Si la web del
    negocio se presenta en otro municipio (título o descripción) y no en Chiclana,
    se guardan sus datos pero la ficha queda en «Datos dudosos» (Administración >
    Revisarlas) hasta que una persona confirme dónde está.

## Lecciones (fallos reales y su control)

| Fecha | Caso | Qué falló | Control que lo evita |
|---|---|---|---|
| 19-nov | todociudad.es | 67 fichas con la portada de un directorio como «web» | Lista `HOSTS_NO_PROPIOS`; dominios compartidos por 3 o más fichas no son web propia |
| 20-nov | Cantina de Santa Mónica | Solo está en Google e Instagram: ninguna fuente la tenía | Detector de Google como pista + visitas; campo `r` (redes) |
| 21-nov | Venta Bonilla | Ficha con web que nadie leyó (el ciclo RAD fijaba la lista al empezar y se canceló) | Fase 4 con estado propio (`lectura_web_propia`): toda ficha con web se intenta y se reintenta a los 30 días |
| 21-nov | Primera tanda de lectura | Basura (cookies, textos legales, teléfonos sueltos, webs de cadenas) | `leer_web_propia.py`: solo datos con forma clara, máximo 2 teléfonos, filtros de texto |
| 21-nov | Segunda tanda | Redes del diseñador de la plantilla, web de otro negocio | `perfil_relacionado`, `identifica_negocio`; regla 1 (simular) |
| 21-nov | Duplicados de Overture | El mismo negocio dado de alta dos veces | Barrera de duplicados en la base de datos + revisión diaria |
| 23-nov | Cadenas borradas | «Mismo nombre + misma web» borró 11 locales reales de cadenas | Las cadenas no se fusionan por nombre y web; `alta_confirmada` |
| 23-nov | Greda (alta) | Marcado «dudoso» por parecerse a «Farmacia La Barrosa»; nadie revisó los dudosos | Palabras de zona no cuentan; familias de negocio; **los dudosos se revisan siempre** |
| 26-nov | Greda (datos) | Dado de alta sin web; la fase 4 solo trabaja con fichas que ya tienen web | Fase 3 (`buscar_web_propia.py`): toda ficha sin web se busca y se reintenta a los 60 días |
| 26-nov | Bubble TAI | Web de una franquicia aceptada como propia | `parece_cadena`: webs que nombran muchas ciudades o franquicias se rechazan |
| 26-nov | Ohana, «Costa de la Luz» | Un alquiler vacacional y una villa aceptados como restaurante y hotel: la «calle» coincidía solo por «Barrosa» y «bar» casaba dentro de «Barrosa» | Las palabras de zona no cuentan como calle; la categoría debe ser palabra entera; nombres solo de zona no se buscan |
| 26-nov | BigMat, Don Gatto | Correo de plantilla (`info@website.com`) y descripción mal descodificada | Correos de plantilla y textos con «�» se descartan |
| 27-nov | Centollo Dive | La web coincidía por teléfono y nombraba Chiclana, pero se presenta «en Tarifa»; la ficha quedó verificada | Regla 10: `otro_municipio` en `leer_web_propia.py`; la ficha pasa a «Datos dudosos» (fases 3 y 4) |
| 11-dic | Logotipos | Muchas webs llevan sellos ajenos marcados como «logo» (Kit Digital, fondos europeos, pagos, redes, plantillas) y la foto para redes no es el logo | `logo_web_propia.py`: solo webs ya confirmadas, nunca `og:image`, lista `AJENOS`, pie de página excluido, imagen con tamaño y proporción reales; hoja de revisión en cada simulación |
| 12-dic | Overture «cada mes» | Figuraba como mensual, pero no había ninguna tarea: solo se hizo a mano el 21-nov; desde el 26-nov no entraron sitios nuevos | `captacion-overture.yml` prepara cada versión nueva sola; el estado `captacion_overture` dice cuál fue la última |
| 12-dic | Copias de Overture | Overture repite negocios con otro identificador y a cientos de metros (Neksus, Las 5 farolas, Casa Cuatro): salían como «falta» | Mismo nombre en cualquier punto del catálogo = dudoso, nunca alta directa; sin calle o de una cadena = a revisar |
| 17-dic | Overture de diciembre | 162 altas propuestas: 16 ya estaban con otro nombre (mismo teléfono), 1 con el mismo nombre en otra familia (Meta Sport), personas con nombre y apellidos, cadenas (Avis, Allianz, Endesa), un cementerio, «Transportes» como instalación deportiva y 144 de Foursquare con solo teléfono (guía antigua) | Mismo fijo que una ficha = dudoso; nombre idéntico = dudoso sin mirar familia; personas, cadenas y «solo Foursquare con teléfono» van a revisar; tipos por palabra entera; solo se aceptan webs que sean la portada de un dominio propio (ni Twitter, Airbnb, acortadores ni páginas interiores de cadenas) |
| 14-dic | QR de las fichas | Se pidió «captar los QR de la red», pero los de Instagram y WhatsApp no están publicados; además `vendor/` no se publicaba y «Generar QR» de Administración fallaba en la web | QR automático en el navegador desde web, Instagram o Facebook; `publicar-v3.yml` copia `v3/vendor/` |
| 21-dic | Bubble Aventuras | Ficha verificada cuya web había caducado y redirigía a expireddomains.com: cada web solo se leía una vez, al darse de alta | Fase 5 bis: revisión mensual de todas las webs (`revisar_webs_caducadas.py`); dominio en venta, aparcado o inexistente = web y correo retirados |

## Comprobación de un sitio notorio

Cuando falte un sitio conocido (o tenga la ficha vacía), se comprueba en este
orden y se anota la causa en la tabla de lecciones:

1. ¿Está en `listings`, en la papelera o fusionado? (`ids_alternativos`)
2. ¿Lo tenía alguna fuente (Overture, OSM, detector)? ¿Como «falta» o como «dudoso»?
3. Si está, ¿tiene web? Si no, ¿qué dijo la fase 3 (`busqueda_web_propia` en
   `site_settings.catalogo`)? Si tiene web, ¿qué dijo la fase 4
   (`lectura_web_propia`)?
4. Arreglar la causa en el script de la fase que falló, con una prueba en su
   `--self-test`, y añadir la lección aquí.

Para no esperar a que alguien eche en falta un sitio, `v3/notoriedad_fichas.py`
(tarea «Notoriedad de las fichas», día 5 de cada mes, solo lectura) puntúa
cada ficha con los criterios aprobados por Miguel el 21-dic-2026 (varias
fuentes, reconocimiento oficial o cultural, antigüedad, web y redes, agenda) y
deja en la rama `notoriedad-resultados` las fichas «Imprescindible» y
«Conocido» que no están verificadas y los sitios notorios que faltan. Las
reseñas de Google no cuentan: el detector nunca guardó esa cifra.
