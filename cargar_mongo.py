"""Carga los datos de la tienda en MongoDB con modelo documental (3 colecciones).

Decisiones de modelado:
- clientes y productos en sus propias colecciones.
- lineas_pedido se embebe como array `lineas` dentro de cada documento de `pedidos`.
- Se mantiene `id` numérico y `_id` automático (ObjectId).
- Las fechas se mantienen como texto ISO `AAAA-MM-DD`.
- Se crea un usuario de solo lectura (`lector`) para el agente LLM.
"""

import json
import os
import time
from collections import defaultdict
from pathlib import Path

from dotenv import load_dotenv
from pymongo import ASCENDING, MongoClient
from pymongo.errors import OperationFailure

RAIZ = Path(__file__).resolve().parent
DATOS = RAIZ / "datos"


def leer_json(nombre: str) -> list[dict]:
    return json.loads((DATOS / f"{nombre}.json").read_text(encoding="utf-8"))


def esperar_mongo(uri: str, intentos: int = 15) -> MongoClient:
    for i in range(1, intentos + 1):
        try:
            client = MongoClient(uri, serverSelectionTimeoutMS=2000)
            client.admin.command("ping")
            return client
        except Exception as e:
            if i == intentos:
                raise RuntimeError(f"No se pudo conectar a MongoDB tras {intentos} intentos: {e}") from e
            time.sleep(1)


def crear_usuario_solo_lectura(db, usuario: str, password: str, db_name: str) -> None:
    roles = [{"role": "read", "db": db_name}]
    try:
        db.command("createUser", usuario, pwd=password, roles=roles)
        print(f"Usuario de solo lectura '{usuario}' creado en '{db_name}'.")
    except OperationFailure as e:
        if e.code == 51003:  # User already exists
            db.command("updateUser", usuario, pwd=password, roles=roles)
            print(f"Usuario de solo lectura '{usuario}' ya existía; permisos actualizados.")
        else:
            raise


def main() -> None:
    load_dotenv(RAIZ / ".env")

    uri_admin = os.getenv("MONGO_URI_ADMIN", "mongodb://admin:adminpass@localhost:27017/?authSource=admin")
    uri_readonly = os.getenv("MONGO_URI_READONLY", "mongodb://lector:lectorpass@localhost:27017/tienda?authSource=tienda")
    db_name = os.getenv("MONGO_DB", "tienda")
    ro_user = os.getenv("MONGO_READONLY_USER", "lector")
    ro_pass = os.getenv("MONGO_READONLY_PASS", "lectorpass")

    clientes = leer_json("clientes")
    productos = leer_json("productos")
    pedidos = leer_json("pedidos")
    lineas = leer_json("lineas_pedido")

    # Agrupar líneas por pedido_id para embeberlas en cada pedido
    lineas_por_pedido: dict[int, list[dict]] = defaultdict(list)
    for l in lineas:
        lineas_por_pedido[l["pedido_id"]].append(
            {
                "id": l["id"],
                "producto_id": l["producto_id"],
                "cantidad": l["cantidad"],
                "precio_unitario": l["precio_unitario"],
            }
        )

    pedidos_docs = []
    for p in pedidos:
        doc = dict(p)
        doc["lineas"] = lineas_por_pedido[p["id"]]
        pedidos_docs.append(doc)

    print("Conectando a MongoDB como administrador...")
    client = esperar_mongo(uri_admin)
    db = client[db_name]

    # Reiniciar colecciones para carga idempotente
    for col in ("clientes", "productos", "pedidos"):
        db[col].drop()

    db.clientes.insert_many(clientes)
    db.productos.insert_many(productos)
    db.pedidos.insert_many(pedidos_docs)

    # Crear índices útiles
    db.clientes.create_index([("id", ASCENDING)], unique=True)
    db.clientes.create_index([("ciudad", ASCENDING)])

    db.productos.create_index([("id", ASCENDING)], unique=True)
    db.productos.create_index([("categoria", ASCENDING)])
    db.productos.create_index([("nombre", ASCENDING)])

    db.pedidos.create_index([("id", ASCENDING)], unique=True)
    db.pedidos.create_index([("cliente_id", ASCENDING)])
    db.pedidos.create_index([("estado", ASCENDING)])
    db.pedidos.create_index([("fecha", ASCENDING)])
    db.pedidos.create_index([("lineas.producto_id", ASCENDING)])

    crear_usuario_solo_lectura(db, ro_user, ro_pass, db_name)
    client.close()

    # Verificación con el usuario de SOLO LECTURA
    print("\n--- Verificación con usuario de solo lectura ---")
    ro_client = esperar_mongo(uri_readonly)
    ro_db = ro_client[db_name]

    n_clientes = ro_db.clientes.count_documents({})
    n_productos = ro_db.productos.count_documents({})
    n_pedidos = ro_db.pedidos.count_documents({})
    n_lineas = next(
        ro_db.pedidos.aggregate([{"$project": {"n": {"$size": "$lineas"}}}, {"$group": {"_id": None, "total": {"$sum": "$n"}}}])
    )["total"]

    print(f"clientes:  {n_clientes} documentos (esperado: 40)")
    print(f"productos: {n_productos} documentos (esperado: 20)")
    print(f"pedidos:   {n_pedidos} documentos (esperado: 200)")
    print(f"lineas:    {n_lineas} líneas embebidas (esperado: {len(lineas)})")

    # Comprobar que el usuario lector NO puede escribir
    try:
        ro_db.clientes.insert_one({"id": 9999, "nombre": "Prueba"})
        raise AssertionError("ERROR DE SEGURIDAD: el usuario lector pudo escribir.")
    except OperationFailure:
        print("Seguridad OK: el usuario 'lector' tiene bloqueada la escritura.")

    ejemplo = ro_db.pedidos.find_one({"id": 1}, {"_id": 0})
    print("\nEjemplo de documento en 'pedidos':")
    print(json.dumps(ejemplo, ensure_ascii=False, indent=2))
    ro_client.close()


if __name__ == "__main__":
    main()
