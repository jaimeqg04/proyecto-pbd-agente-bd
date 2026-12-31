"""Crea la base 'tienda', carga datos/*.json y crea el usuario de solo lectura 'lector'.
Se puede ejecutar varias veces: borra las tablas y las vuelve a crear."""
import json
import os
from pathlib import Path

import psycopg
from dotenv import load_dotenv
from psycopg import sql

RAIZ = Path(__file__).resolve().parent
load_dotenv(RAIZ / ".env")
ADMIN = dict(host="localhost", port=int(os.getenv("PG_PORT", "5432")),
             user="postgres", password=os.environ["PG_ADMIN_PASSWORD"])
CLAVE_LECTOR = os.environ["PG_LECTOR_PASSWORD"]
DATOS = RAIZ / "datos"

ESQUEMA = """
DROP TABLE IF EXISTS lineas_pedido, pedidos, productos, clientes;
CREATE TABLE clientes (
    id int PRIMARY KEY, nombre text NOT NULL, ciudad text NOT NULL, fecha_alta date NOT NULL);
CREATE TABLE productos (
    id int PRIMARY KEY, nombre text NOT NULL, categoria text NOT NULL,
    precio int NOT NULL, stock int NOT NULL);
CREATE TABLE pedidos (
    id int PRIMARY KEY, cliente_id int NOT NULL REFERENCES clientes, fecha date NOT NULL,
    estado text NOT NULL CHECK (estado IN ('entregado','enviado','pendiente','cancelado')));
CREATE TABLE lineas_pedido (
    id int PRIMARY KEY, pedido_id int NOT NULL REFERENCES pedidos,
    producto_id int NOT NULL REFERENCES productos,
    cantidad int NOT NULL, precio_unitario int NOT NULL);
"""

with psycopg.connect(dbname="postgres", autocommit=True, **ADMIN) as con:
    if not con.execute("SELECT 1 FROM pg_database WHERE datname = 'tienda'").fetchone():
        con.execute("CREATE DATABASE tienda")

with psycopg.connect(dbname="tienda", **ADMIN) as con:
    con.execute(ESQUEMA)
    for tabla in ["clientes", "productos", "pedidos", "lineas_pedido"]:
        filas = json.loads((DATOS / f"{tabla}.json").read_text(encoding="utf-8"))
        columnas = list(filas[0])
        consulta = sql.SQL("INSERT INTO {} ({}) VALUES ({})").format(
            sql.Identifier(tabla),
            sql.SQL(", ").join(map(sql.Identifier, columnas)),
            sql.SQL(", ").join(sql.Placeholder() * len(columnas)))
        con.cursor().executemany(consulta, [list(f.values()) for f in filas])
        print(f"{tabla}: {len(filas)} filas")

    accion = "ALTER" if con.execute("SELECT 1 FROM pg_roles WHERE rolname = 'lector'").fetchone() else "CREATE"
    con.execute(sql.SQL(accion + " ROLE lector LOGIN PASSWORD {}").format(sql.Literal(CLAVE_LECTOR)))
    con.execute("GRANT CONNECT ON DATABASE tienda TO lector")
    con.execute("GRANT USAGE ON SCHEMA public TO lector")
    con.execute("GRANT SELECT ON ALL TABLES IN SCHEMA public TO lector")
    con.execute("ALTER ROLE lector SET statement_timeout = '10s'")

print("Listo")
