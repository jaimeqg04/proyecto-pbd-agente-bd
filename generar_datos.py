"""Genera los datos y las respuestas esperadas. Ya está ejecutado: no hace falta relanzarlo."""
import json, random
from collections import defaultdict
from datetime import date, timedelta

r = random.Random(42)
ciudades = ["Madrid", "Sevilla", "Valencia", "Cáceres", "Bilbao"]
nombres = ["Ana", "Luis", "Marta", "Pablo", "Lucía", "Javier", "Elena", "Carlos", "Sara", "Diego"]
apellidos = ["García", "López", "Pérez", "Sánchez", "Romero", "Díaz", "Moreno", "Ruiz"]
combos = r.sample([f"{n} {a}" for n in nombres for a in apellidos], 40)
clientes = [{"id": i, "nombre": n, "ciudad": r.choice(ciudades),
             "fecha_alta": str(date(2023, 1, 1) + timedelta(r.randrange(700)))}
            for i, n in enumerate(combos, 1)]
catalogo = {"Informática": ["Portátil", "Monitor", "Teclado", "Ratón", "Disco SSD", "Webcam"],
            "Audio": ["Auriculares", "Altavoz", "Micrófono", "Barra de sonido"],
            "Hogar": ["Lámpara", "Cafetera", "Aspiradora", "Ventilador", "Tostadora"],
            "Oficina": ["Silla", "Escritorio", "Impresora", "Archivador", "Pizarra"]}
productos = []
for cat, lista in catalogo.items():
    for n in lista:
        productos.append({"id": len(productos) + 1, "nombre": n, "categoria": cat,
                          "precio": r.randrange(10, 600), "stock": r.randrange(0, 60)})
pedidos, lineas = [], []
for i in range(1, 201):
    pedidos.append({"id": i, "cliente_id": r.randrange(1, 37),  # 37-40 sin pedidos
                    "fecha": str(date(2025, 1, 1) + timedelta(r.randrange(365))),
                    "estado": r.choices(["entregado", "enviado", "pendiente", "cancelado"], [6, 2, 1, 1])[0]})
    for p in r.sample(productos[:-1], r.randrange(1, 5)):  # el último nunca se vende
        lineas.append({"id": len(lineas) + 1, "pedido_id": i, "producto_id": p["id"],
                       "cantidad": r.randrange(1, 4), "precio_unitario": p["precio"]})

C = {c["id"]: c for c in clientes}
P = {p["id"]: p for p in productos}
O = {o["id"]: o for o in pedidos}
imp = lambda l: l["cantidad"] * l["precio_unitario"]

def suma(filas, clave, valor):
    d = defaultdict(int)
    for f in filas:
        d[clave(f)] += valor(f)
    return dict(d)

def filas(d):
    return [[k, v] for k, v in d.items()]

def top(d, n):
    orden = sorted(d.items(), key=lambda x: -x[1])
    assert len(orden) == n or orden[n - 1][1] != orden[n][1], "empate en el corte del top"
    assert len({v for _, v in orden[:n]}) == n, "empate dentro del top"
    return [[k, v] for k, v in orden[:n]]

validas = [l for l in lineas if O[l["pedido_id"]]["estado"] != "cancelado"]
gasto = suma(validas, lambda l: C[O[l["pedido_id"]]["cliente_id"]]["nombre"], imp)
unidades = suma(lineas, lambda l: P[l["producto_id"]]["nombre"], lambda l: l["cantidad"])
total_pedido = suma(lineas, lambda l: l["pedido_id"], imp)
por_cliente = suma(pedidos, lambda o: o["cliente_id"], lambda o: 1)
media = sum(p["precio"] for p in productos) / len(productos)
vendidos = {l["producto_id"] for l in lineas}

Q = []
def q(nivel, pregunta, esperado, ordenado=False):
    assert esperado, "respuesta vacía: " + pregunta
    Q.append({"id": len(Q) + 1, "nivel": nivel, "pregunta": pregunta,
              "esperado": esperado, "ordenado": ordenado})
F, M, D = "fácil", "media", "difícil"

q(F, "¿Cuántos clientes hay?", [[len(clientes)]])
q(F, "¿Cuántos productos hay?", [[len(productos)]])
q(F, "Dame los nombres de los clientes de Cáceres.", [[c["nombre"]] for c in clientes if c["ciudad"] == "Cáceres"])
q(F, "Dame el nombre y el precio de los productos de la categoría Audio.", [[p["nombre"], p["precio"]] for p in productos if p["categoria"] == "Audio"])
q(F, "Dame los nombres de los productos que cuestan más de 300 euros.", [[p["nombre"]] for p in productos if p["precio"] > 300])
q(F, "¿Cuántos pedidos están pendientes?", [[sum(o["estado"] == "pendiente" for o in pedidos)]])
q(F, "¿Cuál es el precio del producto más caro?", [[max(p["precio"] for p in productos)]])
q(F, "¿Cuántas categorías distintas de productos hay?", [[len(catalogo)]])
q(F, "Dame los nombres de los productos con stock inferior a 10 unidades.", [[p["nombre"]] for p in productos if p["stock"] < 10])
q(F, "¿Cuántos pedidos se hicieron en marzo de 2025?", [[sum(o["fecha"].startswith("2025-03") for o in pedidos)]])
q(M, "¿Cuántos clientes hay en cada ciudad? Devuelve ciudad y número.", filas(suma(clientes, lambda c: c["ciudad"], lambda c: 1)))
q(M, "¿Cuántos pedidos hay en cada estado? Devuelve estado y número.", filas(suma(pedidos, lambda o: o["estado"], lambda o: 1)))
q(M, "Precio medio de los productos de cada categoría, con 2 decimales. Devuelve categoría y media.",
  [[c, round(sum(p["precio"] for p in productos if p["categoria"] == c) / len(l), 2)] for c, l in catalogo.items()])
q(M, "Stock total de cada categoría. Devuelve categoría y stock.", filas(suma(productos, lambda p: p["categoria"], lambda p: p["stock"])))
q(M, "Dame los 3 productos más caros (nombre y precio), de mayor a menor precio.", top({p["nombre"]: p["precio"] for p in productos}, 3), True)
q(M, "¿Cuántos pedidos han hecho los clientes de Madrid?", [[sum(C[o["cliente_id"]]["ciudad"] == "Madrid" for o in pedidos)]])
q(M, "¿Cuántas unidades se han pedido del producto Teclado, contando todos los pedidos?", [[unidades["Teclado"]]])
q(M, "Dame los nombres de los clientes que no han hecho ningún pedido.", [[c["nombre"]] for c in clientes if c["id"] not in por_cliente])
q(M, "Dame los nombres de los productos que nunca se han pedido.", [[p["nombre"]] for p in productos if p["id"] not in vendidos])
q(M, "¿Cuál es el importe total de todos los pedidos no cancelados? El importe es cantidad por precio unitario.", [[sum(map(imp, validas))]])
q(D, "Dame los 5 clientes que más han gastado sin contar pedidos cancelados (nombre y total), de mayor a menor.", top(gasto, 5), True)
q(D, "Importe vendido por categoría sin contar pedidos cancelados. Devuelve categoría e importe.",
  filas(suma(validas, lambda l: P[l["producto_id"]]["categoria"], imp)))
q(D, "¿Cuál es el producto con más unidades pedidas, contando todos los pedidos? Devuelve nombre y unidades.", top(unidades, 1))
q(D, "Importe de los pedidos no cancelados de cada mes de 2025. Devuelve el número de mes y el importe, ordenado por mes.",
  [[k, v] for k, v in sorted(suma(validas, lambda l: int(O[l["pedido_id"]]["fecha"][5:7]), imp).items())], True)
q(D, "Dame los nombres de los clientes con más de 8 pedidos.", [[C[k]["nombre"]] for k, v in por_cliente.items() if v > 8])
q(D, "¿Cuál es el importe medio por pedido, contando todos los pedidos? Con 2 decimales.", [[round(sum(total_pedido.values()) / len(total_pedido), 2)]])
q(D, "Dame los nombres de los productos con precio superior al precio medio.", [[p["nombre"]] for p in productos if p["precio"] > media])
q(D, "Gasto total por ciudad sin contar pedidos cancelados. Devuelve ciudad y total.",
  filas(suma(validas, lambda l: C[O[l["pedido_id"]]["cliente_id"]]["ciudad"], imp)))
q(D, "¿Cuántos clientes distintos han pedido algún producto de la categoría Audio?",
  [[len({O[l["pedido_id"]]["cliente_id"] for l in lineas if P[l["producto_id"]]["categoria"] == "Audio"})]])
q(D, "¿Cuál es el pedido de mayor importe? Devuelve id del pedido, nombre del cliente e importe.",
  [[k, C[O[k]["cliente_id"]]["nombre"], v] for k, v in top(total_pedido, 1)])

for nombre, datos in [("clientes", clientes), ("productos", productos), ("pedidos", pedidos),
                      ("lineas_pedido", lineas), ("../preguntas", Q)]:
    with open(f"datos/{nombre}.json", "w", encoding="utf-8") as f:
        json.dump(datos, f, ensure_ascii=False, indent=1)
