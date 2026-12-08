/* Buscador inteligente de Xiclana de Ocio y de Negocio.
   Funciona entero en el navegador, con reglas y un diccionario propio: no llama a ninguna API (gasto cero).
   Entiende frases («quiero comer queso»), quita las palabras vacías, busca palabra por palabra,
   deduce qué ofrece un sitio por su categoría y su nombre, corrige faltas sencillas
   y reconoce «abierto ahora», «cerca de mí» y «con niños».
   Uso: XiclanaBuscador.buscar(lista, "quiero comer queso", {ahora: new Date()}) */
(function(raiz){
"use strict";
const norm=v=>String(v||"").normalize("NFD").replace(/[̀-ͯ]/g,"").toLowerCase();

// Palabras que no aportan nada a la búsqueda.
const VACIAS=new Set(("quiero quisiera queria querria busco buscar buscando busca necesito necesitamos necesito me te se nos os le les mi mis tu tus su sus "+
 "un una unos unas uno el la los las lo de del al a en con sin para por que q donde adonde hay haya algun alguna algunos algunas algo alguien "+
 "sitio sitios lugar lugares local locales establecimiento establecimientos negocio negocios sitito y o e u ni hoy esta este esto estos estas ese esa eso esos esas "+
 "muy mas menos bien bueno buena buenos buenas buen mejor mejores rico rica ricos ricas chiclana frontera como cual cuales cuando poder puedo puede pueden podemos podria "+
 "ir vamos voy hacer ver tener tiene tienen tengan tenga quiere quieren gustaria encontrar conocer recomiendame recomienda recomiendas recomendar recomendacion "+
 "sobre aqui alli ahi zona favor porfa porfavor ya solo tambien poco mucho muchos mucha muchas cosa cosas sea son es esta estan estoy hola gracias dime decir saber "+
 "the in tipo clase tal hay").split(" "));

/* Diccionario de ideas. Cada entrada:
   p: palabras o frases que la disparan (sin tildes, en singular o como se dicen)
   cat: categorías (sin tildes) y su peso; nom: trozos de nombre que delatan el sitio; txt: palabras que, si aparecen en la ficha, cuentan mucho
   gen: verbo general («comer», «comprar»): solo manda si no hay nada más concreto
   et: cómo se lo explicamos al usuario */
const CONCEPTOS=[
 // Comer y beber: verbos generales
 {p:["comer","comida","almorzar","almuerzo","cenar","cena","menu","menu del dia","hambre"],cat:{restaurante:5,restauracion:5,bar:4,"comida rapida":3,cafeteria:2},gen:true,et:"comer"},
 {p:["tapa","tapear","tapeo","tapitas","raciones","racion"],cat:{bar:6,restaurante:4,restauracion:4},nom:["taperia","tapas","taberna","venta"],txt:["tapa","tapas","raciones"],et:"tapas"},
 {p:["desayunar","desayuno","merendar","merienda","tostada","tostadas"],cat:{cafeteria:6,bar:4,panaderia:3,alimentacion:0},nom:["cafeteria","cafe","churreria","panaderia","pasteleria","confiteria"],txt:["desayuno","desayunos","tostada","tostadas","merienda"],et:"desayunar"},
 {p:["tomar","tomar algo","beber","picar"],cat:{bar:5,cafeteria:4,restaurante:2,restauracion:2},gen:true,et:"tomar algo"},
 {p:["cafe","cafes","cafeteria","capuchino"],cat:{cafeteria:7,bar:2},nom:["cafe","cafeteria"],txt:["cafe","cafes"],et:"café"},
 {p:["copa","copas","cubata","coctel","cocteles","cocktail","salir de noche","marcha","fiesta","copas de noche"],cat:{discoteca:7,bar:4,baile:3},nom:["pub","disco","lounge","cocteleria","beach club","sala"],txt:["copas","cocteles","cocktails","musica en directo","dj"],et:"copas y noche"},
 {p:["cerveza","cervezas","cana","canas","cerveceria"],cat:{bar:5,restaurante:1,restauracion:1},nom:["cerveceria","beer","craft"],txt:["cerveza","cervezas","artesana"],et:"cerveza"},
 {p:["vino","vinos","vinoteca","bodega","bodegas","fino","manzanilla","moscatel"],cat:{bodega:7,"bodega y licores":7,bar:2,restaurante:1},nom:["bodega","vinoteca","vinos","venencia"],txt:["vino","vinos","bodega","fino","moscatel"],et:"vino y bodegas"},
 {p:["queso","quesos","queseria","payoyo"],cat:{delicatessen:6,bar:1,restaurante:1,restauracion:1},nom:["queso","queseria","charcut","gourmet","iberic","chacin","ultramarino","jamon"],txt:["queso","quesos","queseria","payoyo"],et:"queso"},
 {p:["jamon","jamones","iberico","ibericos","embutido","embutidos","chacina","chacinas","charcuteria"],cat:{carniceria:5,delicatessen:6,bar:1,restaurante:1},nom:["charcut","iberic","jamon","chacin","embutido","gourmet","guijuelo"],txt:["jamon","jamones","iberico","ibericos","embutidos","chacinas"],et:"jamón e ibéricos"},
 {p:["gourmet","delicatessen","productos tipicos","conservas","regalo gourmet","cesta","cestas"],cat:{delicatessen:7,alimentacion:1},nom:["gourmet","delicatessen","ultramarino","iberic"],txt:["gourmet","conservas","cestas"],et:"productos gourmet"},
 {p:["pizza","pizzas","pizzeria","italiano","italiana","comida italiana","pasta","lasana","risotto"],cat:{},nom:["pizz","italia","trattoria","pasta","napoli","roma","toscana","piccolo","mamma"],txt:["pizza","pizzas","pizzeria","italiana","italiano","pasta"],et:"pizza e italiano"},
 {p:["hamburguesa","hamburguesas","burger","burguer","hamburgueseria"],cat:{"comida rapida":4,restaurante:1},nom:["burger","burguer","hamburgues","mcdonald","burger king","goiko"],txt:["hamburguesa","hamburguesas","burger"],et:"hamburguesas"},
 {p:["sushi","japones","japonesa","comida japonesa","ramen","wok","asiatico","asiatica","chino","china","comida china","oriental","thai","tailandes"],cat:{},nom:["sushi","japo","asia","wok","china","chino","oriental","ramen","thai","tokyo","tokio","sake","oishi","sakura"],txt:["sushi","japonesa","japones","asiatica","china","wok","ramen"],et:"cocina asiática"},
 {p:["mexicano","mexicana","comida mexicana","tacos","taco","burrito","burritos","tex mex"],cat:{},nom:["mexic","taco","taqueria","burrito","cantina","azteca"],txt:["mexicana","mexicano","tacos","burritos"],et:"cocina mexicana"},
 {p:["kebab","kebap","doner","shawarma","falafel","durum"],cat:{"comida rapida":3},nom:["kebab","kebap","doner","shawarma","turk"],txt:["kebab","durum","falafel"],et:"kebab"},
 {p:["pescado","pescados","pescaito","pescaito frito","marisco","mariscos","gamba","gambas","langostino","langostinos","choco","chocos","adobo","atun","almadraba","freiduria","marisqueria","frito"],cat:{pescaderia:5,restaurante:2,restauracion:2,bar:1},nom:["marisq","freidor","pescad","pescaito","marinero","atun","almadraba"],txt:["pescado","pescaito","marisco","mariscos","gambas","langostinos","atun","almadraba","chocos","adobo","frito","fritura"],et:"pescado y marisco"},
 {p:["carne","carnes","brasa","a la brasa","parrilla","asador","barbacoa","chuleton","entrecot","retinto","retinta","grill"],cat:{carniceria:4,restaurante:2,restauracion:2},nom:["asador","brasa","parrilla","grill","steak","carnes","meson","venta"],txt:["carne","carnes","brasa","parrilla","chuleton","retinto","retinta","entrecot"],et:"carne y brasa"},
 {p:["pollo","pollos","pollos asados","pollo asado","alitas"],cat:{"comida rapida":2,carniceria:2,restaurante:1},nom:["pollo","asador","kfc","chicken"],txt:["pollo","pollos","alitas"],et:"pollo"},
 {p:["vegano","vegana","veganos","vegetariano","vegetariana","vegetarianos","sin gluten","celiaco","celiacos","saludable","healthy","ensalada","ensaladas","poke"],cat:{},nom:["veg","green","healthy","poke","natural","bio"],txt:["vegano","vegana","vegetariano","vegetariana","sin gluten","celiacos","saludable","ensaladas","poke"],et:"comida vegana, vegetariana o sin gluten"},
 {p:["churro","churros","churreria","chocolate con churros"],cat:{cafeteria:3,bar:1},nom:["churr"],txt:["churros","churreria"],et:"churros"},
 {p:["dulce","dulces","pastel","pasteles","pasteleria","tarta","tartas","confiteria","bolleria","postre","postres"],cat:{panaderia:4,cafeteria:2,alimentacion:0},nom:["pasteler","confiter","dulce","obrador","horno","tarta"],txt:["pasteles","tartas","dulces","postres","reposteria"],et:"dulces y pasteles"},
 {p:["pan","panaderia","panadero","barra de pan","horno"],cat:{panaderia:7,alimentacion:1,supermercado:1},nom:["panader","horno","obrador","pan "],txt:["pan","panaderia"],et:"pan"},
 {p:["helado","helados","heladeria","granizado","granizados","horchata","yogur helado"],cat:{heladeria:8,cafeteria:1},nom:["helad","gelat","ice cream","yogur"],txt:["helados","heladeria","granizados","horchata"],et:"helados"},
 {p:["comida rapida","rapido","para llevar","take away","domicilio","a domicilio","reparto","delivery"],cat:{"comida rapida":7,restaurante:1},txt:["para llevar","take away","domicilio","reparto","delivery"],et:"comida rápida o para llevar"},
 {p:["chiringuito","chiringuitos","beach","beach club"],cat:{bar:2,restaurante:2,restauracion:2,playa:1},nom:["chiringuito","beach","playa","sancti petri","barrosa"],txt:["chiringuito","a pie de playa","primera linea","beach"],et:"chiringuitos"},
 {p:["terraza","terrazas","al aire libre","exterior"],cat:{},txt:["terraza","terrazas","aire libre"],et:"con terraza"},
 {p:["vistas","vista","vistas al mar","atardecer","puesta de sol"],cat:{"miradores y paseos":4,mirador:4},nom:["mirador","vista"],txt:["vistas","vista al mar","atardecer","puesta de sol","mirador"],et:"con vistas"},
 {p:["musica en directo","musica","concierto","conciertos","en directo","flamenco","karaoke"],cat:{discoteca:3,bar:1,baile:2,cultura:2},nom:["flamenc","pena","karaoke","sala"],txt:["musica en directo","conciertos","flamenco","karaoke","actuaciones","dj"],et:"música"},
 // Compras de comida
 {p:["compra","compras","hacer la compra","supermercado","super","mercadona","lidl","aldi","carrefour"],cat:{supermercado:7,alimentacion:3,mercado:3},nom:["mercadona","lidl","aldi","carrefour","dia ","supermercado","super"],et:"supermercados"},
 {p:["fruta","frutas","fruteria","verdura","verduras"],cat:{fruteria:8,alimentacion:2,supermercado:1,mercado:3},nom:["fruta","fruteria","verdura"],txt:["fruta","frutas","verduras"],et:"fruta y verdura"},
 {p:["carniceria","carnicero"],cat:{carniceria:8},nom:["carnic"],et:"carnicerías"},
 {p:["pescaderia","pescadero"],cat:{pescaderia:8,mercado:3},nom:["pescader"],et:"pescaderías"},
 {p:["mercado de abastos","plaza de abastos","abastos","mercado"],cat:{mercado:8},nom:["mercado","abastos"],et:"mercados"},
 // Dormir
 {p:["dormir","alojamiento","alojarse","hospedaje","hospedarse","hotel","hoteles","hostal","pension","apartamento","apartamentos","casa rural","camping","acampar","noche de hotel"],cat:{hotel:7,hostal:7,alojamiento:7,apartamentos:6,camping:5},nom:["hotel","hostal","apartament","camping","pension","resort","suites"],et:"dormir"},
 // Ocio
 {p:["playa","playas","bano","banarse","banarme","mar","arena","costa"],cat:{playa:9,chiringuito:2,nautica:1},nom:["playa"],txt:["playa"],et:"playas"},
 {p:["nino","ninos","nina","ninas","crio","crios","peques","infantil","familia","familiar","con ninos","para ninos","hijos","bebe","bebes"],cat:{"ocio infantil y familiar":8,"ocio infantil":8,"ocio familiar":8,"parques infantiles":8,parque:4,playa:2,atraccion:3,aventura:3},nom:["parque infantil","kids","bolera","ludoteca","bubble","aventura","jump"],txt:["ninos","parque infantil","zona infantil","ludoteca","cumpleanos","familias","ocio infantil"],et:"con niños"},
 {p:["parque","parques","jardin","jardines","pasear","paseo","paseos","naturaleza","campo","sendero","senderismo","ruta","rutas","pinar","marisma"],cat:{parque:7,naturaleza:7,"miradores y paseos":5,"ruta cultural":3},nom:["parque","pinar","sendero","ruta","paseo","marisma"],et:"pasear y naturaleza"},
 {p:["cultura","museo","museos","visitar","turismo","monumento","monumentos","patrimonio","historia","iglesia","iglesias","castillo","exposicion","exposiciones","teatro","cine","biblioteca"],cat:{museo:7,patrimonio:6,"patrimonio y culto":6,cultura:6,"ocio y cultura":6,"espacios culturales":6,"ruta cultural":5,"arte publico":4,biblioteca:4,"informacion turistica":3},nom:["museo","iglesia","castillo","teatro","cine","biblioteca","ermita","capilla"],et:"cultura y monumentos"},
 {p:["deporte","deportes","hacer deporte","gimnasio","gym","entrenar","crossfit","yoga","pilates","piscina","padel","tenis","futbol","correr","fitness","polideportivo"],cat:{gimnasio:7,deporte:6,"instalaciones deportivas":6,"instalacion deportiva":6},nom:["gym","gimnasio","fitness","crossfit","padel","yoga","pilates","piscina","polideportivo","club"],txt:["gimnasio","padel","yoga","pilates","piscina","crossfit","fitness"],et:"deporte"},
 {p:["golf"],cat:{golf:9},nom:["golf"],et:"golf"},
 {p:["surf","kite","kitesurf","windsurf","vela","kayak","paddle","paddle surf","nautica","barco","barcos","buceo","bucear","submarinismo","puerto deportivo","pesca"],cat:{nautica:8,buceo:8,aventura:3},nom:["surf","kite","nautic","vela","kayak","paddle","buceo","dive","sail","club"],txt:["surf","kitesurf","kayak","paddle","vela","buceo"],et:"deportes de agua"},
 {p:["spa","balneario","masaje","masajes","relax","relajarse","circuito termal"],cat:{"balneario y spa":9,estetica:3,bienestar:4},nom:["spa","thalasso","balneario","masaje","wellness"],txt:["spa","masaje","masajes","circuito"],et:"spa y relax"},
 {p:["bailar","baile","discoteca","discotecas","salsa","bachata","sevillanas"],cat:{discoteca:8,baile:8},nom:["disco","baile","dance","sala"],txt:["bailar","baile","salsa","sevillanas"],et:"bailar"},
 {p:["aventura","multiaventura","paintball","karting","quad","quads","escape room","bolera","atraccion","atracciones","caballo","caballos","hipica","rutas a caballo"],cat:{aventura:8,atraccion:7,"ocio infantil y familiar":2},nom:["aventura","paintball","karting","quad","escape","bolera","hipica","ecuestre"],txt:["aventura","paintball","karting","quads","caballo","caballos"],et:"aventura"},
 {p:["informacion turistica","oficina de turismo","turismo"],cat:{"informacion turistica":9,"oficina de turismo":9},et:"información turística"},
 // Salud y cuidados
 {p:["medico","medicos","doctor","doctora","salud","clinica","clinicas","centro de salud","hospital","urgencia","urgencias","fisio","fisioterapeuta","fisioterapia","podologo","psicologo","enfermo","me duele"],cat:{salud:7,clinica:7,"consulta medica":7,emergencias:4,farmacia:2},nom:["clinica","medic","salud","fisio","podolog","psicolog","hospital","urgencia","centro de salud"],txt:["fisioterapia","podologia","psicologia","medicina"],et:"médicos y salud"},
 {p:["farmacia","farmacias","medicina","medicinas","medicamento","medicamentos","pastillas","parafarmacia"],cat:{farmacia:9},nom:["farmacia"],et:"farmacias"},
 {p:["dentista","dentistas","dental","dientes","muela","muelas","ortodoncia","odontologo"],cat:{dentista:9,salud:1},nom:["dental","dentista","odontolog","sonrisa"],et:"dentistas"},
 {p:["gafas","optica","opticas","lentillas","vista cansada","oculista"],cat:{optica:9},nom:["optic","vision"],et:"ópticas"},
 {p:["pelo","peluqueria","peluquerias","cortar el pelo","corte de pelo","peluquero","tinte","barberia","barbero","barba"],cat:{peluqueria:9,estetica:2},nom:["peluquer","barber","hair","estilista","salon"],et:"peluquerías"},
 {p:["estetica","belleza","unas","manicura","pedicura","depilacion","maquillaje","cejas","pestanas","tatuaje","tatuajes","tattoo"],cat:{estetica:8,peluqueria:2,"belleza y deporte":6,bienestar:4},nom:["estetica","beauty","belleza","nails","unas","tattoo","tatu","laser"],txt:["manicura","depilacion","unas","pestanas","tatuajes"],et:"estética y belleza"},
 {p:["perro","perros","gato","gatos","mascota","mascotas","veterinario","veterinaria","animales","pienso","peluqueria canina"],cat:{veterinario:8,mascotas:8,"veterinario y mascotas":8},nom:["veterinar","mascota","animal","pet","can","guau","miau"],et:"mascotas y veterinarios"},
 // Coche y transporte
 {p:["gasolina","gasolinera","gasolineras","gasoil","diesel","repostar","combustible"],cat:{gasolinera:9},nom:["gasolinera","repsol","cepsa","bp","shell","galp","petroprix","ballenoil"],et:"gasolineras"},
 {p:["aparcar","aparcamiento","parking","aparcamientos","garaje"],cat:{parking:9},nom:["parking","aparcamiento"],et:"aparcar"},
 {p:["taller","talleres","mecanico","coche roto","averia","itv","neumatico","neumaticos","ruedas","chapa","pintura coche","lavar el coche","lavado","lavadero"],cat:{"talleres y automocion":8,"taller mecanico":8,neumaticos:8,automocion:6,"lavado de coches":6},nom:["taller","motor","neumatic","auto","lavado","chapa"],et:"talleres de coche"},
 {p:["coche","coches","comprar coche","concesionario","moto","motos"],cat:{concesionario:7,"talleres y automocion":3,"alquiler de coches":3},nom:["motor","auto","car","moto"],et:"coches y motos"},
 {p:["alquilar coche","alquiler de coche","alquiler de coches","rent a car"],cat:{"alquiler de coches":9},nom:["rent","alquiler"],et:"alquiler de coches"},
 {p:["taxi","taxis","autobus","bus","transporte","tren","traslado"],cat:{transporte:9},nom:["taxi","bus","transporte","traslado"],et:"transporte"},
 {p:["bici","bicis","bicicleta","bicicletas","ciclismo"],cat:{bicicletas:9,"tienda de deportes":3},nom:["bici","bike","cicl"],et:"bicicletas"},
 // Dinero y trámites
 {p:["cajero","cajeros","banco","bancos","dinero","sacar dinero"],cat:{banco:9},nom:["banco","caixa","santander","bbva","unicaja","sabadell","cajamar","ing","caja rural"],et:"bancos y cajeros"},
 {p:["seguro","seguros","aseguradora"],cat:{seguros:9},nom:["seguro","mapfre","allianz","axa"],et:"seguros"},
 {p:["piso","pisos","comprar casa","comprar piso","alquilar piso","alquiler","inmobiliaria","inmobiliarias","vivienda"],cat:{inmobiliaria:9},nom:["inmobiliar","fincas","home","casas","properties","real estate"],et:"inmobiliarias"},
 {p:["abogado","abogados","asesor","asesoria","gestoria","gestor","notario","contable","fiscal","laboral","herencia","divorcio"],cat:{abogado:8,"servicios profesionales":5},nom:["abogad","asesor","gestor","notar","jurid","legal","consult"],txt:["abogados","asesoria","gestoria","fiscal"],et:"abogados y gestorías"},
 {p:["ayuntamiento","tramite","tramites","oficina municipal","policia","guardia civil","bomberos","correos","carta","paquete","servicios sociales"],cat:{"servicio publico":8,"servicios publicos":8,emergencias:6,correos:8,"servicios sociales":7},nom:["ayuntamiento","policia","guardia civil","bomberos","correos","delegacion"],et:"servicios públicos"},
 // Tiendas
 {p:["comprar","tienda","tiendas","compras","ir de compras","shopping","centro comercial"],cat:{comercio:3,"ropa y calzado":2,"bazar, regalos y juguetes":2},nom:["centro comercial","tienda","shop","store"],gen:true,et:"tiendas"},
 {p:["ropa","vestido","vestidos","camisa","camisetas","pantalon","moda","zapatos","zapateria","calzado","zapatillas","bolso","bolsos","bano bikini","bikini","banador"],cat:{ropa:8,"ropa y calzado":8,calzado:8,telas:3},nom:["moda","boutique","ropa","zapat","calzad","fashion","shoes","textil"],et:"ropa y calzado"},
 {p:["regalo","regalos","juguete","juguetes","jugueteria","bazar","chinos","todo a 100","souvenir","souvenirs","recuerdos"],cat:{"bazar, regalos y juguetes":8,regalos:8,juguetes:8,bazar:7},nom:["regalo","juguet","bazar","souvenir","toys"],et:"regalos y juguetes"},
 {p:["flor","flores","floristeria","ramo","plantas","vivero","jardineria","jardin"],cat:{floristeria:9,jardineria:7,"ferreteria y jardineria":3},nom:["flor","florist","vivero","garden","planta"],et:"flores y plantas"},
 {p:["joya","joyas","joyeria","reloj","relojes","relojeria","anillo","pendientes","oro"],cat:{joyeria:9,"joyeria y relojeria":9},nom:["joyer","reloj","oro","plata"],et:"joyerías"},
 {p:["movil","moviles","telefono","telefonia","ordenador","ordenadores","informatica","electronica","tablet","reparar movil","electrodomesticos","television"],cat:{"electronica y telefonia":8,electronica:8,telefonia:8},nom:["movil","phone","informatic","electro","tecno","pc","computer","digital"],et:"electrónica y móviles"},
 {p:["ferreteria","herramienta","herramientas","bricolaje","tornillos","pintura","fontanero","fontaneria","electricista","cerrajero","carpintero","albanil","reformas","obra","obras","aire acondicionado","climatizacion"],cat:{ferreteria:7,"ferreteria y jardineria":7,"oficios y artesania":6},nom:["ferreter","bricol","fontaner","electric","cerrajer","carpinter","reforma","construc","clima","aluminio","pintur","cristaler"],txt:["fontaneria","reformas","electricidad","climatizacion","cerrajeria","carpinteria"],et:"ferretería, reformas y oficios"},
 {p:["mueble","muebles","decoracion","sofa","sofas","colchon","colchones","cocina","cocinas","cortinas","iluminacion","lamparas"],cat:{"muebles y decoracion":9,muebles:9,decoracion:9},nom:["mueble","decora","colchon","cocina","sofa","home","hogar"],et:"muebles y decoración"},
 {p:["libro","libros","libreria","papeleria","periodico","periodicos","prensa","revista","tabaco","estanco","loteria","quiosco","material escolar","fotocopias"],cat:{"prensa, papeleria y estanco":8,libreria:8,papeleria:8,estanco:8,quiosco:8},nom:["librer","papeler","estanco","prensa","quiosco","kiosko","loteria","copister"],et:"prensa, papelería y estanco"},
 {p:["deportes tienda","tienda de deportes","material deportivo","decathlon"],cat:{"tienda de deportes":9,deportes:8},nom:["sport","deport","decathlon"],et:"tiendas de deporte"},
 {p:["lavanderia","tintoreria","lavar ropa","planchar"],cat:{lavanderia:9},nom:["lavander","tintorer","laundry","wash"],et:"lavanderías"},
 // Educación y otros servicios
 {p:["colegio","colegios","escuela","instituto","guarderia","guarderias","academia","academias","clases","ingles","idiomas","clases particulares","autoescuela","carnet de conducir"],cat:{"colegios y guarderias":7,colegio:7,guarderia:7,educacion:7,autoescuela:6},nom:["colegio","escuela","academia","ies","ceip","guarder","infantil","english","idiomas","autoescuela"],et:"colegios y academias"},
 {p:["viaje","viajes","agencia de viajes","vacaciones","excursion","excursiones"],cat:{"agencia de viajes":9},nom:["viaje","travel","tour"],et:"viajes"}
];

const SINGULAR=w=>{if(w.length>4&&/[^aeiou]es$/.test(w)&&!/(ces)$/.test(w))return w.slice(0,-2);if(w.length>4&&/ces$/.test(w))return w.slice(0,-3)+"z";if(w.length>3&&/s$/.test(w))return w.slice(0,-1);return w};
const FORMAS=w=>{const s=new Set([w]);const a=SINGULAR(w);s.add(a);if(w.length>3&&w.endsWith("s"))s.add(w.slice(0,-1));return [...s]};

// Índices del diccionario: palabras sueltas y frases.
const PALABRA_A_CONCEPTO=new Map(),FRASES=[];
CONCEPTOS.forEach(c=>c.p.forEach(t=>{const n=norm(t);if(n.includes(" "))FRASES.push([n,c]);else FORMAS(n).forEach(f=>{if(!PALABRA_A_CONCEPTO.has(f))PALABRA_A_CONCEPTO.set(f,c)})}));
FRASES.sort((a,b)=>b[0].length-a[0].length);

// Filtros que se piden con palabras.
const FILTROS=[
 {k:"abierto",frases:["abierto ahora","abierta ahora","abiertos ahora","abiertas ahora","ahora mismo","que este abierto","que esten abiertos","abierto hoy","abierto","abierta","abiertos","abiertas","24 horas","de guardia"]},
 {k:"cerca",frases:["cerca de mi","cerca de aqui","cerca","cercano","cercana","cercanos","cercanas","al lado","a mi lado","por aqui","proximo","proxima","a pie","andando"]}
];
const AGENDA=["agenda","evento","eventos","plan","planes","que hacer","fin de semana","finde","esta noche","este finde","actividades","actividad","fiesta","fiestas","feria","navidad","zambomba","zambombas","belen","belenes","cabalgata","reyes","carnaval","semana santa","mercadillo","concierto","conciertos","espectaculo","espectaculos","festival","teatro"];

function escapar(s){return s.replace(/[.*+?^${}()|[\]\\]/g,"\\$&")}
// ¿Aparece «w» como palabra (o como principio de palabra si es larga) dentro de «texto»?
const cacheRe=new Map();
function reDe(w,prefijo){const k=w+(prefijo?"*":"");let r=cacheRe.get(k);if(!r){r=new RegExp("(^|[^a-z0-9])"+escapar(w)+(prefijo?"":"(s|es)?(?![a-z0-9])"));cacheRe.set(k,r)}return r}
const tiene=(texto,w)=>texto&&reDe(w,w.length>=5&&!w.includes(" ")).test(texto);

// Texto normalizado de cada ficha, guardado para no repetir el trabajo.
const cacheFicha=new WeakMap();
function campos(x){let c=cacheFicha.get(x);if(!c){c={n:norm(x.n),c:norm(x.c),c0:norm(x.c0||""),d:norm([x.d,x.s].filter(Boolean).join(" · ")),a:norm(x.a),otros:norm([x.p,x.e,x.w].filter(Boolean).join(" ")),tel:String(x.p||"").replace(/\D/g,"")};cacheFicha.set(x,c)}return c}

// Distancia entre palabras (para corregir faltas: «piza» → «pizza»).
function distancia(a,b,max){if(Math.abs(a.length-b.length)>max)return max+1;const d=[];for(let i=0;i<=a.length;i++){d[i]=[i];for(let j=1;j<=b.length;j++)d[i][j]=i?0:j}
 for(let i=1;i<=a.length;i++){let fila=1e9;for(let j=1;j<=b.length;j++){const c=a[i-1]===b[j-1]?0:1;d[i][j]=Math.min(d[i-1][j]+1,d[i][j-1]+1,d[i-1][j-1]+c);if(i>1&&j>1&&a[i-1]===b[j-2]&&a[i-2]===b[j-1])d[i][j]=Math.min(d[i][j],d[i-2][j-2]+1);fila=Math.min(fila,d[i][j])}if(fila>max)return max+1}return d[a.length][b.length]}
let vocabulario=null,vocabLista=null;
function vocab(lista){if(vocabulario&&vocabLista===lista.length)return vocabulario;const m=new Map();const add=(w,p)=>{if(w.length>=4&&!VACIAS.has(w))m.set(w,(m.get(w)||0)+p)};
 PALABRA_A_CONCEPTO.forEach((c,w)=>add(w,1000));
 lista.forEach(x=>{const f=campos(x);(f.c+" "+f.c0).split(/[^a-z]+/).forEach(w=>add(w,20));f.n.split(/[^a-z]+/).forEach(w=>add(w,1))});
 vocabulario=m;vocabLista=lista.length;return m}
function corregir(w,lista){if(w.length<4||/\d/.test(w))return null;const max=w.length>=7?2:1;let mejor=null,dm=max+1,pm=0;
 vocab(lista).forEach((peso,v)=>{if(v[0]!==w[0]&&w.length<6)return;const d=distancia(w,v,max);if(d<dm||(d===dm&&peso>pm)){mejor=v;dm=d;pm=peso}});return dm<=max?mejor:null}

/* Entiende la pregunta: qué ideas pide, qué palabras sueltas busca y qué filtros. */
function interpretar(q){let t=" "+norm(q).replace(/[¿?¡!.,;:()"«»']/g," ").replace(/\s+/g," ").trim()+" ";
 const res={filtros:{},conceptos:[],palabras:[],agenda:false,original:String(q||"").trim()};
 // Un teléfono escrito con espacios («956 40 12 34») se busca entero.
 if(/^[\d\s+().-]{6,}$/.test(res.original)){res.palabras.push({w:res.original.replace(/\D/g,"")});return res}
 // «quiero algo abierto» → filtro; se quita del texto para que no se busque como palabra.
 FILTROS.forEach(f=>f.frases.forEach(fr=>{if(t.includes(" "+fr+" ")){res.filtros[f.k]=true;t=t.replace(" "+fr+" "," ")}}));
 AGENDA.forEach(a=>{if(t.includes(" "+a+" "))res.agenda=true});
 FRASES.forEach(([fr,c])=>{if(t.includes(" "+fr+" ")){if(!res.conceptos.includes(c))res.conceptos.push(c);t=t.replace(" "+fr+" "," ")}});
 t.trim().split(" ").filter(Boolean).forEach(w=>{if(VACIAS.has(w))return;let c=null;for(const f of FORMAS(w)){c=PALABRA_A_CONCEPTO.get(f);if(c)break}
  if(c){if(!res.conceptos.includes(c))res.conceptos.push(c);res.palabras.push({w,concepto:c})}else res.palabras.push({w})});
 // Si todo eran palabras vacías («dónde hay»), se busca la frase tal cual.
 if(!res.conceptos.length&&!res.palabras.length&&!Object.keys(res.filtros).length&&res.original){const n=norm(res.original).trim();if(n)res.palabras.push({w:n})}
 return res}

// Puntos que da una palabra suelta a una ficha.
function puntosPalabra(f,w){let p=0;const fs=FORMAS(w);
 if(/^\d{3,}$/.test(w))return f.tel.includes(w)?12:0;
 if(fs.some(v=>tiene(f.n,v)))p=Math.max(p,12);
 else{const comp=f.n.replace(/[^a-z0-9]/g,"");if(w.length>=4&&comp.includes(w))p=Math.max(p,8)}
 if(fs.some(v=>tiene(f.c,v)||tiene(f.c0,v)))p=Math.max(p,9);
 if(fs.some(v=>tiene(f.d,v)))p=Math.max(p,9);
 if(w.length>=4&&fs.some(v=>tiene(f.a,v)))p=Math.max(p,4);
 if(w.length>=4&&f.otros.includes(w))p=Math.max(p,3);
 return p}
// Puntos que da una idea del diccionario a una ficha.
function puntosConcepto(f,c){let p=0;const cat=c.cat||{};
 const pc=Math.max(cat[f.c]||0,cat[f.c0]||0);p=Math.max(p,pc);
 if(c.nom&&c.nom.some(v=>tiene(f.n,norm(v))))p=Math.max(p,Math.max(6,pc));
 // Que la ficha lo diga con todas las letras vale más que deducirlo.
 if(c.txt&&c.txt.some(v=>tiene(f.d,norm(v))))p=Math.max(p,10);
 if(c.txt&&c.txt.some(v=>tiene(f.n,norm(v))))p=Math.max(p,11);
 return p}

/* Horario: ¿está abierto en este momento? Devuelve true, false o null (horario desconocido o ilegible). */
const DIAS={lun:1,mar:2,mie:3,jue:4,vie:5,sab:6,dom:0,mo:1,tu:2,we:3,th:4,fr:5,sa:6,su:0,l:1,m:2,x:3,j:4,v:5,s:6,d:0};
function leerHorario(h){const t=" "+norm(h).replace(/[–—]/g,"-").replace(/\s+/g," ")+" ";
 if(/24\s*\/\s*7|24 ?h(oras)?\b|abierto todo el dia/.test(t))return "siempre";
 const semana=[[],[],[],[],[],[],[]];let grupo=[],ultimoFueHora=false,algo=false,pendienteRango=false;
 const re=/(\d{1,2})(?:[:.h](\d{2}))?\s*h?\s*(?:-|a|hasta)\s*(\d{1,2})(?:[:.h](\d{2}))?\s*h?|\b(lunes|martes|miercoles|jueves|viernes|sabados?|domingos?|lun|mar|mie|jue|vie|sab|dom|mo|tu|we|th|fr|sa|su|[lmxjvsd])\b|(\s-\s?|\s?-\s|\ba\b|\bal\b|-)|(todos los dias|diario|cada dia)|(cerrad[oa]s?|off|closed)/g;
 let m;while((m=re.exec(t))){
  if(m[1]!==undefined){const a=+m[1]*60+(+m[2]||0);let b=+m[3]*60+(+m[4]||0);if(+m[1]>24||+m[3]>24)continue;if(b<=a)b+=1440;const dias=grupo.length?grupo:[0,1,2,3,4,5,6];dias.forEach(d=>semana[d].push([a,b]));ultimoFueHora=true;algo=true;pendienteRango=false;continue}
  if(m[5]){const d=DIAS[m[5].slice(0,3)]??DIAS[m[5].slice(0,2)]??DIAS[m[5]];if(d===undefined)continue;if(ultimoFueHora){grupo=[];ultimoFueHora=false}
   if(pendienteRango&&grupo.length){let i=grupo[grupo.length-1];while(i!==d){i=(i+1)%7;grupo.push(i)}}else grupo.push(d);pendienteRango=false;continue}
  if(m[6]){if(grupo.length&&!ultimoFueHora)pendienteRango=true;continue}
  if(m[7]){if(ultimoFueHora){ultimoFueHora=false}grupo=[0,1,2,3,4,5,6];continue}
  // «Lunes cerrado»: esos días no abren y lo siguiente empieza un grupo nuevo.
  if(m[8]){grupo.forEach(d=>{semana[d]=[]});grupo=[];ultimoFueHora=true;pendienteRango=false;algo=true}}
 return algo?semana:null}
function abiertoAhora(h,ahora){if(!h)return null;const s=leerHorario(h);if(!s)return null;if(s==="siempre")return true;const d=(ahora||new Date());const dia=d.getDay(),min=d.getHours()*60+d.getMinutes();
 if(s[dia].some(([a,b])=>min>=a&&min<b))return true;const ayer=(dia+6)%7;if(s[ayer].some(([a,b])=>b>1440&&min+1440<b))return true;return false}

function motivo(x,terminos){const orig=[x.d,x.s].filter(Boolean).join(" · ");if(!orig||!terminos.length)return "";const f=campos(x);if(f.d.length!==orig.length)return "";
 for(const w of terminos){const m=reDe(w,w.length>=5&&!w.includes(" ")).exec(f.d);if(!m)continue;const i=m.index+m[1].length;let a=Math.max(0,i-45),b=Math.min(orig.length,i+w.length+55);
  if(a>0){const e=orig.indexOf(" ",a);if(e>-1&&e<i)a=e+1}if(b<orig.length){const e=orig.lastIndexOf(" ",b);if(e>i+w.length)b=e}
  return (a>0?"…":"")+orig.slice(a,b).replace(/\s+/g," ").trim()+(b<orig.length?"…":"")}return ""}
/* Búsqueda completa. Devuelve {lista, entendido, filtros, correcciones, agenda}.
   «lista» va ordenada por relevancia y, a igualdad, en el orden de entrada (ya viene por calidad).
   Cada ficha devuelta lleva _nivel: 1 = lo menciona o es justo eso; 2 = suele tenerlo. */
function buscar(lista,q,opc){opc=opc||{};const ahora=opc.ahora||new Date();const I=interpretar(q);const correcciones=[];
 if(!I.original)return {lista:lista,entendido:null,filtros:{},correcciones,agenda:false,interpretacion:I};
 // Palabras sin concepto que no aparecen en ninguna ficha: probar a corregir la falta.
 I.palabras.forEach(p=>{if(p.concepto)return;if(lista.some(x=>puntosPalabra(campos(x),p.w)>0))return;const c=corregir(p.w,lista);if(!c)return;correcciones.push([p.w,c]);p.w=c;
  for(const f of FORMAS(c)){const k=PALABRA_A_CONCEPTO.get(f);if(k){p.concepto=k;if(!I.conceptos.includes(k))I.conceptos.push(k);break}}});
 const concretos=I.conceptos.filter(c=>!c.gen),generales=I.conceptos.filter(c=>c.gen);
 const sueltas=I.palabras.filter(p=>!p.concepto);
 const hayConcreto=concretos.length>0||sueltas.length>0;
 const puntuadas=[];
 const piezas=sueltas.length+concretos.length;
 lista.forEach((x,i)=>{const f=campos(x);let total=0,partes=0,fuerte=false,minimo=99;
  // Cada palabra suelta y cada idea concreta suman; cumplirlas todas es lo que pone una ficha arriba.
  const sumar=v=>{if(v){total+=v;partes++}minimo=Math.min(minimo,v)};
  sueltas.forEach(p=>sumar(puntosPalabra(f,p.w)));
  concretos.forEach(c=>{const pal=I.palabras.find(p=>p.concepto===c);let v=puntosConcepto(f,c);if(pal)v=Math.max(v,puntosPalabra(f,pal.w));sumar(v)});
  if(hayConcreto){if(!total)return;fuerte=partes===piezas&&minimo>=6;if(piezas>1&&partes===piezas)total+=6;generales.forEach(c=>{if(puntosConcepto(f,c)>=2)total+=1})}
  else{generales.forEach(c=>{const v=puntosConcepto(f,c);if(v){total+=v;if(v>=4)fuerte=true}});if(!total&&!Object.keys(I.filtros).length)return;if(!generales.length)fuerte=true}
  puntuadas.push({x,total,i,fuerte})});
 let r=puntuadas;
 // Filtro «abierto ahora»: fuera los que sabemos cerrados; primero los que sabemos abiertos.
 if(I.filtros.abierto){r=r.filter(o=>{o.abierto=abiertoAhora(o.x.h,ahora);return o.abierto!==false})}
 r.sort((a,b)=>(I.filtros.abierto?((b.abierto===true)-(a.abierto===true)):0)||(b.fuerte-a.fuerte)||(b.total-a.total)||(a.i-b.i));
 // Por qué sale: el trozo de la descripción donde lo dice («…quesos de la sierra…»).
 const terminos=sueltas.flatMap(p=>FORMAS(p.w)).concat(concretos.flatMap(c=>(c.txt||[]).map(norm)),I.palabras.filter(p=>p.concepto&&!p.concepto.gen).flatMap(p=>FORMAS(p.w))).filter(w=>w.length>=3);
 const salida=r.map(o=>{o.x._nivel=o.fuerte?1:2;o.x._abierto=o.abierto;o.x._motivo=o.fuerte?motivo(o.x,terminos):"";return o.x});
 // Lo que hemos entendido, para enseñárselo al usuario.
 const trozos=[];I.conceptos.forEach(c=>{if(c.gen&&hayConcreto)return;trozos.push(c.et)});sueltas.forEach(p=>trozos.push("«"+p.w+"»"));
 if(I.filtros.abierto)trozos.push("abierto ahora");if(I.filtros.cerca)trozos.push("cerca de ti");
 return {lista:salida,entendido:trozos.length?trozos:null,filtros:I.filtros,correcciones,agenda:I.agenda,interpretacion:I}}

/* Eventos de la agenda que casan con la pregunta. */
function buscarEventos(eventos,q){const I=interpretar(q);if(!Array.isArray(eventos)||!eventos.length)return [];const ws=I.palabras.map(p=>p.w).filter(w=>w.length>=3);
 const terminos=ws.concat(I.conceptos.flatMap(c=>(c.txt||[]).map(norm)));
 const r=eventos.filter(e=>{const t=norm([e.titulo,e.categoria,e.descripcion,e.lugar].join(" "));return terminos.some(w=>tiene(t,w))});
 return r.length||!I.agenda?r:eventos}

const API={buscar,interpretar,abiertoAhora,leerHorario,buscarEventos,normalizar:norm,CONCEPTOS};
if(typeof module!=="undefined"&&module.exports)module.exports=API;else raiz.XiclanaBuscador=API;
})(typeof window!=="undefined"?window:globalThis);
