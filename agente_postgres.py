"""Agente que traduce lenguaje natural a SQL y lo ejecuta en PostgreSQL como 'lector'.
Evaluar: python -m comun.evaluar agente_postgres:AgentePostgres ollama:llama3
Preguntar: python agente_postgres.py ollama:llama3"""
import os
import re
import sys
import time
from pathlib import Path

import psycopg
from dotenv import load_dotenv
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from comun.interfaz import Respuesta
from comun.llm import cargar_modelo

load_dotenv(Path(__file__).resolve().parent / ".env")

INSTRUCCIONES = """Eres un experto en PostgreSQL. Traduce la pregunta a UNA sola consulta SELECT.

Esquema:
{esquema}

Reglas:
- Responde solo con el SQL, sin explicaciones.
- Usa únicamente las tablas y columnas del esquema.
- Devuelve solo las columnas que pide la pregunta.
- El importe de una línea es cantidad * precio_unitario.
- No filtres por estado salvo que la pregunta lo pida.
- La columna es categoria, sin tilde. Escríbela exactamente así.
- No añadas JOIN con tablas que no sean necesarias.
- Para contar filas usa COUNT(*). Usa COUNT(DISTINCT columna) solo si se piden valores o clientes distintos.
- "Unidades" es SUM(cantidad); "importe" o "gasto" es SUM(cantidad * precio_unitario).
- Para medias o totales "por pedido", agrupa primero por pedido.
- Para contar pedidos no unas con lineas_pedido.
- Para filtrar un mes usa un rango de fechas completo.
"""


def extraer_sql(texto: str) -> str:
    bloque = re.search(r"```(?:sql)?\s*(.*?)```", texto, re.S | re.I)
    if bloque:
        texto = bloque.group(1)
    inicio = re.search(r"^\s*(SELECT|WITH)\b", texto, re.I | re.M) or re.search(r"\b(SELECT|WITH)\b", texto)
    if not inicio:
        return texto.strip()
    return texto[inicio.start():].split(";")[0].strip()


class AgentePostgres:
    def __init__(self, intentos: int = 3):
        self.intentos = intentos
        self.conexion = dict(
            host="localhost", port=int(os.getenv("PG_PORT", "5432")), dbname="tienda", client_encoding="utf8",
            user="lector", password=os.environ["PG_LECTOR_PASSWORD"])
        self.esquema = self._leer_esquema()
        self.modelos = {}

    def _leer_esquema(self) -> str:
        with psycopg.connect(**self.conexion) as con:
            columnas = con.execute("""
                SELECT table_name, string_agg(column_name || ' ' || data_type, ', ' ORDER BY ordinal_position)
                FROM information_schema.columns WHERE table_schema = 'public'
                GROUP BY table_name ORDER BY table_name""").fetchall()
            restricciones = con.execute("""
                SELECT conrelid::regclass::text, pg_get_constraintdef(oid)
                FROM pg_constraint
                WHERE connamespace = 'public'::regnamespace AND contype IN ('p', 'f', 'c')
                ORDER BY 1, 2""").fetchall()
        lineas = [f"{tabla}({cols})" for tabla, cols in columnas]
        lineas += [f"{tabla}: {definicion}" for tabla, definicion in restricciones]
        return "\n".join(lineas)

    def _ejecutar(self, consulta: str) -> list:
        with psycopg.connect(**self.conexion) as con:
            con.read_only = True
            # prepare=True impide enviar varias sentencias a la vez
            return con.execute(consulta, prepare=True).fetchall()

    def preguntar(self, texto: str, modelo: str) -> Respuesta:
        inicio = time.perf_counter()
        if modelo not in self.modelos:
            self.modelos[modelo] = cargar_modelo(modelo)
        mensajes = [SystemMessage(INSTRUCCIONES.format(esquema=self.esquema)), HumanMessage(texto)]
        consulta, error = "", None
        # Si la consulta falla, se le devuelve el error al modelo para que la corrija
        for _ in range(self.intentos):
            contenido = self.modelos[modelo].invoke(mensajes).content
            consulta = extraer_sql(contenido)
            try:
                filas = self._ejecutar(consulta)
                return Respuesta(consulta, filas, time.perf_counter() - inicio)
            except psycopg.Error as e:
                error = str(e)
                mensajes += [AIMessage(contenido),
                             HumanMessage(f"Error de PostgreSQL: {error}\nCorrige la consulta. Solo SQL.")]
        return Respuesta(consulta, [], time.perf_counter() - inicio, error)


if __name__ == "__main__":
    agente = AgentePostgres()
    modelo = sys.argv[1] if len(sys.argv) > 1 else "ollama:llama3"
    while texto := input("\nPregunta (Enter para salir): ").strip():
        r = agente.preguntar(texto, modelo)
        print(r.consulta)
        print(r.error or r.resultado)
