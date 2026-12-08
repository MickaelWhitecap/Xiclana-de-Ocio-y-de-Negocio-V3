// Pruebas del buscador inteligente: node --test v3/test_buscador.js
const test=require("node:test");const assert=require("node:assert");
const B=require("./buscador.js");
const F=[
 {n:"Charcutería Pedro Sánchez",c:"Alimentación",t:"negocio",d:"Los quesos muy ricos, hay quesos para todos los gustos."},
 {n:"Casa Manolo Venta Florentina",c:"Restaurante",t:"ocio",h:"Martes, miércoles, jueves, viernes, sábado 07:00-23:45; Domingo 07:00-18:00",d:"Atún de almadraba y quesos de la sierra."},
 {n:"Chaves Gourmet Market",c:"Alimentación",c0:"Delicatessen",t:"negocio"},
 {n:"Bar Paco",c:"Bar",t:"ocio"},
 {n:"Barbería Juan",c:"Peluquería",t:"negocio"},
 {n:"Pizzería Roma",c:"Comida rápida",t:"ocio",h:"Mo-Su 20:00-23:30"},
 {n:"Trattoria Nuovo Sassari",c:"Restaurante",t:"ocio",h:"Lunes cerrado - M, X, J y D 13:00–16:00",d:"Cocina: pizza, italiana"},
 {n:"Restaurante El Mirador",c:"Restaurante",t:"ocio"},
 {n:"Parque Infantil Amaranto",c:"Ocio infantil y familiar",c0:"Parques infantiles",t:"ocio"},
 {n:"Escuela Infantil Fantasía",c:"Colegios y guarderías",c0:"Guardería",t:"negocio"},
 {n:"Farmacia La Plaza",c:"Farmacia",t:"negocio",p:"956 40 12 34"}
];
const nombres=r=>r.lista.map(x=>x.n);
const lunes21h=new Date(2026,11,7,21,0),martes21h=new Date(2026,11,8,21,0);

test("«quiero comer queso» ignora palabras vacías y pone primero quien lo menciona",()=>{const r=B.buscar(F,"quiero comer queso");const n=nombres(r);
 assert.ok(n.indexOf("Casa Manolo Venta Florentina")<2&&n.indexOf("Charcutería Pedro Sánchez")<2,n.join(", "));
 assert.ok(n.includes("Chaves Gourmet Market"));assert.ok(!n.includes("Farmacia La Plaza"));assert.deepStrictEqual(r.entendido,["queso"])});
test("«bar» no saca barberías",()=>{const n=nombres(B.buscar(F,"bar"));assert.ok(n.includes("Bar Paco"));assert.ok(!n.includes("Barbería Juan"))});
test("«pizza» encuentra pizzerías por nombre y por descripción",()=>{const n=nombres(B.buscar(F,"pizza"));assert.deepStrictEqual(n.slice(0,2).sort(),["Pizzería Roma","Trattoria Nuovo Sassari"])});
test("corrige faltas: «piza» → pizza",()=>{const r=B.buscar(F,"piza");assert.deepStrictEqual(r.correcciones,[["piza","pizza"]]);assert.ok(nombres(r).includes("Pizzería Roma"))});
test("«abierto ahora» quita los cerrados según el horario",()=>{let n=nombres(B.buscar(F,"pizza abierta ahora",{ahora:lunes21h}));assert.ok(n.includes("Pizzería Roma"));assert.ok(!n.includes("Trattoria Nuovo Sassari"));
 n=nombres(B.buscar(F,"pizza abierta ahora",{ahora:martes21h}));assert.ok(n.includes("Pizzería Roma"))});
test("«con niños» va a ocio infantil, no a guarderías",()=>{const r=B.buscar(F,"sitio para ir con niños cerca");assert.strictEqual(r.lista[0].n,"Parque Infantil Amaranto");assert.ok(r.filtros.cerca);assert.ok(!nombres(r).includes("Escuela Infantil Fantasía"))});
test("nombre de dos palabras: lo que casa con las dos va primero",()=>{const r=B.buscar(F,"casa manolo");assert.strictEqual(r.lista[0].n,"Casa Manolo Venta Florentina")});
test("busca por teléfono",()=>{assert.strictEqual(B.buscar(F,"956 40 12 34").lista[0].n,"Farmacia La Plaza")});
test("horarios en varios formatos",()=>{
 assert.strictEqual(B.abiertoAhora("24/7",lunes21h),true);
 assert.strictEqual(B.abiertoAhora("Lunes a viernes 9:00h a 14:00h y 17:00h a 20:00h",new Date(2026,11,9,18,0)),true);
 assert.strictEqual(B.abiertoAhora("Lunes a viernes 9:00h a 14:00h y 17:00h a 20:00h",new Date(2026,11,12,18,0)),false);
 assert.strictEqual(B.abiertoAhora("Viernes y sábado de 13.00 a 1.00",new Date(2026,11,13,0,30)),true);
 assert.strictEqual(B.abiertoAhora("12:05 29 Mar 23",lunes21h),null);
 assert.strictEqual(B.abiertoAhora("",lunes21h),null)});
test("eventos de la agenda que casan",()=>{const ev=[{titulo:"Zambomba flamenca",categoria:"Música"},{titulo:"Mercadillo navideño"}];
 assert.deepStrictEqual(B.buscarEventos(ev,"zambomba").map(e=>e.titulo),["Zambomba flamenca"]);assert.strictEqual(B.buscarEventos(ev,"qué hacer este finde").length,2)});
