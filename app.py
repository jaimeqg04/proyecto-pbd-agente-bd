"""Interfaz web del asistente de consultas a bases de datos con LLMs (Streamlit).

Soporta:
- AgenteMongo (MongoDB) y AgentePostgres (PostgreSQL) integrados bajo la misma interfaz común.
- Modo individual (MongoDB o PostgreSQL) y modo comparativo lado a lado ("Comparar ambas").
- Pestaña interactiva tipo chat con consulta generada, tabla de resultados y tiempos.
- Pestaña de evaluación que carga automáticamente los CSVs `resultados_*.csv`.
"""

from __future__ import annotations

import csv
import importlib
import json
import os
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st
from dotenv import load_dotenv
from langchain_core.messages import HumanMessage

from agente_mongo import AgenteMongo
from comun.interfaz import Respuesta
from comun.llm import cargar_modelo

RAIZ = Path(__file__).resolve().parent
load_dotenv(RAIZ / ".env")

MODELOS_BASE = [
    "ollama:qwen2.5-coder",
    "ollama:llama3",
    "ollama:mistral",
]

# Preguntas originales de demostración (distintas a preguntas.json)
EJEMPLOS_RAPIDOS = [
    "¿Qué clientes viven en Sevilla? Devuelve nombre y fecha de alta.",
    "¿Qué productos de la categoría Informática cuestan menos de 200 euros? Devuelve nombre y precio.",
    "¿Cuál es el precio medio de los productos de la categoría Hogar?",
    "Dame los 3 productos con menos stock (nombre y stock), de menor a mayor.",
    "¿Cuántos pedidos cancelados ha hecho cada ciudad? Devuelve ciudad y número.",
]


@st.cache_resource(show_spinner="Conectando con MongoDB (usuario solo lectura)...")
def cargar_agente_mongo() -> AgenteMongo:
    return AgenteMongo()


@st.cache_resource(show_spinner="Cargando AgentePostgres...")
def cargar_agente_postgres():
    """Intenta importar `agente_postgres:AgentePostgres` si existe en el proyecto."""
    try:
        mod = importlib.import_module("agente_postgres")
        clase = getattr(mod, "AgentePostgres")
        return clase(), None
    except ModuleNotFoundError:
        return None, "No se encontró `agente_postgres.py` en el proyecto."
    except Exception as e:
        return None, f"Error al inicializar AgentePostgres: {e}"


@st.cache_resource(show_spinner=False)
def cargar_llm_explicacion(modelo: str):
    llm = cargar_modelo(modelo)
    if modelo.startswith("ollama:"):
        llm = llm.model_copy(update={"num_predict": 200})
    return llm


def explicar_resultado_generico(
    pregunta: str,
    nombre_bd: str,
    consulta: str,
    resultado: list[Any],
    modelo: str,
) -> str:
    """Redacta una respuesta breve en español para agentes sin método propio de explicación."""
    llm = cargar_llm_explicacion(modelo)
    muestra = resultado[:20]
    prompt = (
        f"Responde brevemente en español y de forma clara a la pregunta del usuario "
        f"basándote ÚNICAMENTE en los resultados devueltos por {nombre_bd}.\n"
        f"Pregunta: {pregunta}\n"
        f"Consulta ejecutada: {consulta}\n"
        f"Resultados ({len(resultado)} filas, mostrando hasta 20): "
        f"{json.dumps(muestra, ensure_ascii=False, default=str)}"
    )
    resp = llm.invoke([HumanMessage(content=prompt)])
    return resp.content if isinstance(resp.content, str) else str(resp.content)


def formatear_consulta(consulta: str, es_mongo: bool) -> str:
    """Formatea pipelines de MongoDB con indentación legible para mostrar en pantalla."""
    if not consulta:
        return ""
    if es_mongo and ".aggregate(" in consulta and consulta.endswith(")"):
        prefijo, resto = consulta.split(".aggregate(", 1)
        json_str = resto[:-1]
        try:
            pipeline = json.loads(json_str)
            return f"{prefijo}.aggregate(\n{json.dumps(pipeline, ensure_ascii=False, indent=2)}\n)"
        except Exception:
            return consulta
    return consulta


def ejecutar_en_agente(
    agente: Any,
    nombre_bd: str,
    pregunta: str,
    modelo: str,
    con_explicacion: bool,
) -> dict[str, Any]:
    inicio = time.perf_counter()
    try:
        resp: Respuesta = agente.preguntar(pregunta, modelo)
    except Exception as e:
        return {
            "bd": nombre_bd,
            "modelo": modelo,
            "consulta": "",
            "resultado": [],
            "tiempo": round(time.perf_counter() - inicio, 2),
            "error": str(e),
            "explicacion": "",
        }

    tiempo_real = resp.tiempo if resp.tiempo else round(time.perf_counter() - inicio, 2)
    explicacion = ""
    if con_explicacion and not resp.error:
        try:
            if hasattr(agente, "explicar_resultado"):
                explicacion = agente.explicar_resultado(pregunta, resp.consulta, resp.resultado, modelo)
            else:
                explicacion = explicar_resultado_generico(pregunta, nombre_bd, resp.consulta, resp.resultado, modelo)
        except Exception:
            explicacion = ""
    return {
        "bd": nombre_bd,
        "modelo": modelo,
        "consulta": resp.consulta,
        "resultado": resp.resultado,
        "tiempo": tiempo_real,
        "error": resp.error,
        "explicacion": explicacion,
    }


def renderizar_bloque_respuesta(item: dict[str, Any]) -> None:
    es_mongo = item["bd"] == "MongoDB"
    st.caption(f"**{item['bd']}** · `{item['modelo']}` · {item['tiempo']:.2f} s")

    if item["error"]:
        st.error(f"Error al ejecutar la consulta:\n\n{item['error']}")
    else:
        if item.get("explicacion"):
            st.markdown(item["explicacion"])

        filas = item["resultado"]
        if filas:
            df = pd.DataFrame(filas)
            st.dataframe(df, width="stretch", hide_index=True)
        else:
            st.info("La consulta se ejecutó correctamente pero no devolvió resultados (0 filas).")

    if item["consulta"]:
        etiqueta = "Pipeline MongoDB generado" if es_mongo else "Consulta SQL generada"
        lenguaje = "javascript" if es_mongo else "sql"
        with st.expander(etiqueta, expanded=bool(item["error"])):
            st.code(formatear_consulta(item["consulta"], es_mongo), language=lenguaje)


def cargar_csvs_evaluacion() -> list[dict[str, Any]]:
    registros = []
    for ruta in sorted(RAIZ.glob("resultados_*.csv")):
        if "AgenteEjemplo" in ruta.name:
            continue
        nombre = ruta.stem.removeprefix("resultados_")
        partes = nombre.split("_", 1)
        agente_nombre = partes[0]
        modelo_nombre = partes[1] if len(partes) > 1 else "desconocido"

        filas = []
        with ruta.open("r", encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f, delimiter=";")
            for row in reader:
                row["correcta_bool"] = str(row["correcta"]).strip().lower() == "true"
                row["segundos_num"] = float(row["segundos"]) if row["segundos"] else 0.0
                filas.append(row)

        if not filas:
            continue

        por_nivel: dict[str, list[bool]] = defaultdict(list)
        for r in filas:
            por_nivel[r["nivel"]].append(r["correcta_bool"])

        total_ok = sum(r["correcta_bool"] for r in filas)
        tiempo_medio = sum(r["segundos_num"] for r in filas) / len(filas)
        registros.append(
            {
                "archivo": ruta.name,
                "agente": agente_nombre,
                "modelo": modelo_nombre,
                "etiqueta": f"{agente_nombre} ({modelo_nombre})",
                "total_ok": total_ok,
                "total": len(filas),
                "precision": round(100 * total_ok / len(filas), 1),
                "facil": f"{sum(por_nivel['fácil'])}/{len(por_nivel['fácil'])}",
                "media": f"{sum(por_nivel['media'])}/{len(por_nivel['media'])}",
                "dificil": f"{sum(por_nivel['difícil'])}/{len(por_nivel['difícil'])}",
                "tiempo_medio": round(tiempo_medio, 1),
                "filas": filas,
            }
        )
    return registros


def main() -> None:
    st.set_page_config(
        page_title="Asistente BD con LLMs (MongoDB & PostgreSQL)",
        page_icon="🗄️",
        layout="wide",
    )

    st.title("Asistente de Consultas a Bases de Datos con LLMs")
    st.caption("Consultas en lenguaje natural traducidas y ejecutadas sobre MongoDB y PostgreSQL con LangChain.")

    # Inicialización de agentes
    mongo_error = None
    agente_mongo = None
    try:
        agente_mongo = cargar_agente_mongo()
    except Exception as e:
        mongo_error = str(e)

    agente_postgres, postgres_msg = cargar_agente_postgres()

    # Sidebar
    with st.sidebar:
        st.header("Configuración")

        opciones_bd = ["MongoDB"]
        if agente_postgres is not None:
            opciones_bd.extend(["PostgreSQL", "Comparar ambas"])
        modo_bd = st.radio("Base de datos", opciones_bd, index=0)

        modelos_disponibles = list(MODELOS_BASE)
        if os.getenv("OPENAI_API_KEY"):
            modelos_disponibles.append("openai:gpt-4o-mini")

        modelo = st.selectbox("Modelo LLM", modelos_disponibles, index=0)
        modelo_custom = st.text_input("O escribe otro modelo (`proveedor:nombre`)", value="")
        if modelo_custom.strip():
            modelo = modelo_custom.strip()

        con_explicacion = st.checkbox(
            "Generar respuesta redactada en español",
            value=False,
            help="Añade una segunda llamada al LLM para redactar la respuesta en texto natural.",
        )

        st.divider()
        st.subheader("Estado de conexiones")
        if agente_mongo is not None:
            st.success("MongoDB conectado (usuario solo lectura)")
        else:
            st.error(f"MongoDB no disponible: {mongo_error}")

        if agente_postgres is not None:
            st.success("PostgreSQL conectado (usuario solo lectura)")
        else:
            st.info(postgres_msg)

        st.divider()
        st.subheader("Preguntas de prueba")
        pregunta_ejemplo = None
        for idx, ej in enumerate(EJEMPLOS_RAPIDOS):
            if st.button(ej, key=f"ej_{idx}", width="stretch"):
                pregunta_ejemplo = ej

        st.divider()
        if st.button("Limpiar conversación", width="stretch"):
            st.session_state.historial = []
            st.rerun()

    if "historial" not in st.session_state:
        st.session_state.historial = []

    tab_chat, tab_eval = st.tabs(["Asistente interactivo", "Resultados de evaluación"])

    # ---------------- TAB 1: ASISTENTE ----------------
    with tab_chat:
        for turno in st.session_state.historial:
            with st.chat_message("user"):
                st.markdown(turno["pregunta"])
            with st.chat_message("assistant"):
                respuestas = turno["respuestas"]
                if len(respuestas) == 2:
                    col1, col2 = st.columns(2)
                    with col1:
                        renderizar_bloque_respuesta(respuestas[0])
                    with col2:
                        renderizar_bloque_respuesta(respuestas[1])
                else:
                    renderizar_bloque_respuesta(respuestas[0])

        entrada_usuario = st.chat_input("Haz una pregunta sobre la tienda (clientes, productos, pedidos)...")
        pregunta_actual = pregunta_ejemplo or entrada_usuario

        if pregunta_actual:
            with st.chat_message("user"):
                st.markdown(pregunta_actual)

            respuestas_turno = []
            with st.chat_message("assistant"):
                if modo_bd == "MongoDB":
                    if agente_mongo is None:
                        st.error("MongoDB no está conectado. Asegúrate de tener Docker levantado.")
                    else:
                        with st.spinner(f"Consultando MongoDB con `{modelo}`..."):
                            item = ejecutar_en_agente(agente_mongo, "MongoDB", pregunta_actual, modelo, con_explicacion)
                        renderizar_bloque_respuesta(item)
                        respuestas_turno.append(item)

                elif modo_bd == "PostgreSQL" and agente_postgres is not None:
                    with st.spinner(f"Consultando PostgreSQL con `{modelo}`..."):
                        item = ejecutar_en_agente(agente_postgres, "PostgreSQL", pregunta_actual, modelo, con_explicacion)
                    renderizar_bloque_respuesta(item)
                    respuestas_turno.append(item)

                elif modo_bd == "Comparar ambas" and agente_mongo is not None and agente_postgres is not None:
                    col1, col2 = st.columns(2)
                    with col1:
                        with st.spinner(f"Consultando MongoDB con `{modelo}`..."):
                            item_m = ejecutar_en_agente(agente_mongo, "MongoDB", pregunta_actual, modelo, con_explicacion)
                        renderizar_bloque_respuesta(item_m)
                        respuestas_turno.append(item_m)
                    with col2:
                        with st.spinner(f"Consultando PostgreSQL con `{modelo}`..."):
                            item_p = ejecutar_en_agente(agente_postgres, "PostgreSQL", pregunta_actual, modelo, con_explicacion)
                        renderizar_bloque_respuesta(item_p)
                        respuestas_turno.append(item_p)

            if respuestas_turno:
                st.session_state.historial.append(
                    {"pregunta": pregunta_actual, "respuestas": respuestas_turno}
                )

    # ---------------- TAB 2: EVALUACIÓN ----------------
    with tab_eval:
        datos_eval = cargar_csvs_evaluacion()
        if not datos_eval:
            st.info(
                "No se encontraron archivos `resultados_*.csv` en la carpeta del proyecto. "
                "Ejecuta `python -m comun.evaluar ...` para ver aquí la comparativa."
            )
        else:
            st.subheader("Resumen comparativo")
            cols = st.columns(len(datos_eval))
            for col, d in zip(cols, datos_eval):
                col.metric(
                    label=d["etiqueta"],
                    value=f"{d['total_ok']}/{d['total']} ({d['precision']}%)",
                    delta=f"{d['tiempo_medio']} s/preg.",
                    delta_color="off",
                )

            tabla_resumen = pd.DataFrame(
                [
                    {
                        "Agente": d["agente"],
                        "Modelo": d["modelo"],
                        "Fácil": d["facil"],
                        "Media": d["media"],
                        "Difícil": d["dificil"],
                        "Total": f"{d['total_ok']}/{d['total']}",
                        "Precisión (%)": d["precision"],
                        "Tiempo medio (s)": d["tiempo_medio"],
                    }
                    for d in datos_eval
                ]
            )
            st.dataframe(tabla_resumen, width="stretch", hide_index=True)

            st.subheader("Precisión por modelo (%)")
            df_chart = pd.DataFrame(
                {"Modelo": [d["etiqueta"] for d in datos_eval], "Precisión (%)": [d["precision"] for d in datos_eval]}
            ).set_index("Modelo")
            st.bar_chart(df_chart, width="stretch")

            st.subheader("Detalle por pregunta")
            seleccion = st.selectbox(
                "Selecciona una evaluación para inspeccionar sus 30 preguntas:",
                options=range(len(datos_eval)),
                format_func=lambda i: datos_eval[i]["etiqueta"],
            )
            solo_fallos = st.checkbox("Mostrar solo fallos", value=False)
            filas_sel = datos_eval[seleccion]["filas"]
            if solo_fallos:
                filas_sel = [r for r in filas_sel if not r["correcta_bool"]]

            df_det = pd.DataFrame(
                [
                    {
                        "ID": int(r["id"]),
                        "Nivel": r["nivel"],
                        "Correcta": "✅" if r["correcta_bool"] else "❌",
                        "Segundos": r["segundos_num"],
                        "Pregunta": r["pregunta"],
                        "Consulta": r["consulta"],
                        "Error": r["error"],
                    }
                    for r in filas_sel
                ]
            )
            st.dataframe(df_det, width="stretch", hide_index=True)


if __name__ == "__main__":
    main()
