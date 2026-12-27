"""Agente de consultas en lenguaje natural para MongoDB usando LangChain.

Implementa la interfaz común `Agente` (`preguntar(texto, modelo) -> Respuesta`)
conectándose exclusivamente con el usuario de solo lectura configurado en `.env`.
"""

from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from pymongo import MongoClient
from pymongo.errors import PyMongoError

from comun.interfaz import Respuesta
from comun.llm import cargar_modelo

RAIZ = Path(__file__).resolve().parent

ETAPAS_PROHIBIDAS = {"$out", "$merge", "$currentOp", "$listLocalSessions"}

SYSTEM_PROMPT_TEMPLATE = """Eres un experto en MongoDB Aggregation Pipeline. Tu trabajo es traducir una pregunta en español a una consulta de agregación de MongoDB sobre la base de datos `tienda`.

## Esquema de la base de datos
{esquema}

## Relaciones entre colecciones
- `pedidos.cliente_id` referencia a `clientes.id`.
- `pedidos.lineas` es un array embebido dentro de cada pedido; `pedidos.lineas[].producto_id` referencia a `productos.id`.
- El importe de una línea es `cantidad * precio_unitario` (`{{"$multiply": ["$lineas.cantidad", "$lineas.precio_unitario"]}}`).
- Las fechas (`clientes.fecha_alta` y `pedidos.fecha`) son texto en formato `"AAAA-MM-DD"`.

## Reglas estrictas de salida
1. Responde ÚNICAMENTE con un objeto JSON válido con exactamente dos claves:
   {{"coleccion": "<nombre_coleccion>", "pipeline": [ ... ]}}
2. No escribas texto antes ni después del JSON, ni comentarios `//`, ni sintaxis JavaScript como `ISODate(...)` o `new Date(...)`. Usa solo JSON estándar.
3. Devuelve ÚNICAMENTE los campos solicitados por la pregunta, en documentos planos (sin arrays ni subdocumentos anidados) y ocultando siempre `_id` (`"_id": 0` en `$project`).
4. Respetar exactamente mayúsculas y tildes de los valores del esquema (p. ej. `"Cáceres"`, `"Informática"`, `"Micrófono"`, `"Portátil"`).

## Reglas clave de MongoDB Aggregation
- **Arrays embebidos (`pedidos.lineas`):** usa `{{"$unwind": "$lineas"}}` SOLO cuando necesites acceder a campos de `lineas` (`producto_id`, `cantidad`, `precio_unitario`). NO hagas `$unwind` si solo cuentas o filtras pedidos, porque multiplicarías el conteo por el número de líneas.
- **`$group` descarta los campos no acumulados:** Tras un `$group`, solo existen `_id` y los campos definidos con acumuladores. Si necesitas otro campo para una etapa posterior (p. ej. un `$lookup`), presérvalo con `"campo": {{"$first": "$campo"}}`. Y en el `$project` final, la clave agrupada siempre se proyecta desde `"$_id"` (ej. `"ciudad": "$_id"`, NUNCA `"ciudad": 1`).
- **`$lookup`:** devuelve siempre un array en el campo `as`. Si necesitas acceder a sus campos escalares, haz `{{"$unwind": "$<as>"}}` después. Si buscas documentos SIN correspondencia (ningún pedido, nunca pedido), usa `$lookup` seguido de `{{"$match": {{"<as>": {{"$size": 0}}}}}}` (NO uses `$unwind` en ese caso).
- **Fechas texto `"AAAA-MM-DD"`:**
  - Para filtrar un mes concreto: `{{"fecha": {{"$regex": "^2025-03"}}}}` (o rango `$gte`/`$lte`).
  - Para extraer el número de mes como entero (`1` a `12`): `{{"$toInt": {{"$substr": ["$fecha", 5, 2]}}}}`.
- **Contar valores distintos:** agrupa primero por ese campo (`{{"$group": {{"_id": "$campo"}}}}`) y luego `{{"$count": "total"}}` (o si usas `$addToSet`, devuelve `{{"$size": "$conjunto"}}` en `$project`, nunca el array crudo).
- **Comparar cada documento contra la media global de su propia colección:** en MongoDB `$match` no admite subconsultas. Agrupa TODOS los documentos con `{{"$group": {{"_id": null, "media": {{"$avg": "$campo"}}, "docs": {{"$push": "$$ROOT"}}}}}}`, luego `{{"$unwind": "$docs"}}`, y después `{{"$match": {{"$expr": {{"$gt": ["$docs.campo", "$media"]}}}}}}`, proyectando finalmente `{{"_id": 0, "nombre": "$docs.nombre"}}`.
- **Media de un total por pedido:** primero calcula el importe de cada pedido (haciendo `$unwind: "$lineas"` y agrupando por `"$id"` con `$sum` del importe de línea), y en un segundo `$group` con `"_id": null` calcula `{{"$avg": "$importe_pedido"}}`.
- **Redondeo:** si piden 2 decimales, usa `{{"$round": ["$valor", 2]}}` en `$project` (cuidando bien las llaves y comas del JSON).

## Ejemplos de referencia (otros casos genéricos)
Pregunta: ¿Qué productos de la categoría Hogar tienen stock mayor o igual a 40? Devuelve nombre y stock.
Respuesta:
{{"coleccion": "productos", "pipeline": [{{"$match": {{"categoria": "Hogar", "stock": {{"$gte": 40}}}}}}, {{"$project": {{"_id": 0, "nombre": 1, "stock": 1}}}}]}}

Pregunta: ¿Cuántas unidades se han vendido de productos de la categoría Oficina en pedidos con estado enviado?
Respuesta:
{{"coleccion": "pedidos", "pipeline": [{{"$match": {{"estado": "enviado"}}}}, {{"$unwind": "$lineas"}}, {{"$lookup": {{"from": "productos", "localField": "lineas.producto_id", "foreignField": "id", "as": "prod"}}}}, {{"$unwind": "$prod"}}, {{"$match": {{"prod.categoria": "Oficina"}}}}, {{"$group": {{"_id": null, "unidades": {{"$sum": "$lineas.cantidad"}}}}}}, {{"$project": {{"_id": 0, "unidades": 1}}}}]}}

Pregunta: Dame los 2 clientes más antiguos según su fecha de alta (nombre y fecha_alta), del más antiguo al más reciente.
Respuesta:
{{"coleccion": "clientes", "pipeline": [{{"$sort": {{"fecha_alta": 1}}}}, {{"$limit": 2}}, {{"$project": {{"_id": 0, "nombre": 1, "fecha_alta": 1}}}}]}}
"""


def _extraer_json(texto: str) -> dict[str, Any]:
    """Extrae y parsea el objeto JSON de la respuesta del LLM."""
    limpio = texto.strip()

    # Eliminar bloques markdown ```json ... ``` si existen
    bloque = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", limpio, flags=re.DOTALL | re.IGNORECASE)
    if bloque:
        limpio = bloque.group(1)
    else:
        inicio = limpio.find("{")
        fin = limpio.rfind("}")
        if inicio != -1 and fin != -1 and fin > inicio:
            limpio = limpio[inicio : fin + 1]

    # Eliminar comentarios // de una línea fuera de comillas si el modelo coló alguno
    limpio = re.sub(r'(?m)^\s*//.*$', "", limpio)
    # Eliminar comas finales antes de } o ]
    limpio = re.sub(r",\s*([}\]])", r"\1", limpio)

    try:
        data = json.loads(limpio)
    except json.JSONDecodeError as e:
        raise ValueError(f"JSON inválido generado por el modelo: {e}") from e

    if not isinstance(data, dict):
        raise ValueError("La salida debe ser un objeto JSON con 'coleccion' y 'pipeline'.")
    return data


def _validar_consulta(data: dict[str, Any], colecciones_validas: set[str]) -> tuple[str, list[dict[str, Any]]]:
    coleccion = data.get("coleccion")
    pipeline = data.get("pipeline")

    if not isinstance(coleccion, str) or coleccion not in colecciones_validas:
        raise ValueError(
            f"Colección inválida: {coleccion!r}. Debe ser una de: {sorted(colecciones_validas)}."
        )
    if not isinstance(pipeline, list) or not all(isinstance(etapa, dict) for etapa in pipeline):
        raise ValueError("El campo 'pipeline' debe ser una lista JSON de objetos (etapas de agregación).")

    for etapa in pipeline:
        for operador in etapa.keys():
            if operador in ETAPAS_PROHIBIDAS:
                raise ValueError(f"Operador no permitido en modo solo lectura: {operador}")

    return coleccion, pipeline


def _serializar_valor(v: Any) -> Any:
    if isinstance(v, (int, float, str, bool)) or v is None:
        return v
    if isinstance(v, list):
        return [_serializar_valor(x) for x in v]
    if isinstance(v, dict):
        return {k: _serializar_valor(val) for k, val in v.items()}
    return str(v)


def _tiene_bucle_repetitivo(texto: str) -> bool:
    """Detecta degeneración en bucle (p. ej. '34567890...' o espacios repetidos)."""
    if len(texto) < 30:
        return False
    cola = texto[-160:]
    return bool(re.search(r"(.{2,30})\1{4,}$", cola, flags=re.DOTALL))


def _invocar_llm_seguro(llm, mensajes: list[Any], timeout_s: float = 55.0) -> str:
    """Consume el stream del LLM cortando si supera timeout o entra en bucle repetitivo."""
    inicio = time.perf_counter()
    partes: list[str] = []
    for chunk in llm.stream(mensajes):
        texto_chunk = chunk.content if isinstance(chunk.content, str) else str(chunk.content)
        partes.append(texto_chunk)
        acumulado = "".join(partes)
        if _tiene_bucle_repetitivo(acumulado):
            raise ValueError(
                "El modelo entró en un bucle repetitivo al generar el JSON. "
                "Genera un pipeline conciso y válido usando únicamente etapas estándar ($match, $lookup, $unwind, $group, $project)."
            )
        if time.perf_counter() - inicio > timeout_s:
            raise ValueError(
                f"Tiempo máximo de generación superado ({int(timeout_s)}s). "
                "Genera un pipeline JSON más conciso."
            )
    return "".join(partes)


def _contiene_anidado(resultado: list[dict[str, Any]]) -> bool:
    """Devuelve True si algún documento contiene arrays o subdocumentos anidados."""
    if not resultado:
        return False
    muestra = resultado[0]
    return any(isinstance(v, (list, dict)) for v in muestra.values())


class AgenteMongo:
    """Agente Text-to-MQL para MongoDB compatible con `comun.evaluar` y Streamlit."""

    def __init__(self, max_reintentos: int = 2, timeout_ms: int = 10000) -> None:
        load_dotenv(RAIZ / ".env")
        self.uri = os.getenv(
            "MONGO_URI_READONLY",
            "mongodb://lector:lectorpass@localhost:27017/tienda?authSource=tienda",
        )
        self.db_name = os.getenv("MONGO_DB", "tienda")
        self.max_reintentos = max_reintentos
        self.timeout_ms = timeout_ms

        self.client = MongoClient(self.uri, serverSelectionTimeoutMS=5000)
        self.db = self.client[self.db_name]
        self.colecciones_validas = set(self.db.list_collection_names())
        self.esquema_texto = self._construir_esquema()
        self.system_prompt = SYSTEM_PROMPT_TEMPLATE.format(esquema=self.esquema_texto)
        self._modelos: dict[tuple[str, bool], Any] = {}

    def _obtener_modelo(self, modelo: str, json_mode: bool = False):
        clave = (modelo, json_mode)
        if clave not in self._modelos:
            llm = cargar_modelo(modelo)
            if modelo.startswith("ollama:"):
                if json_mode:
                    # Limitar num_predict evita generaciones descontroladas en modelos locales
                    llm = llm.model_copy(update={"format": "json", "num_predict": 350})
                else:
                    # Límite breve para explicaciones en lenguaje natural (Streamlit)
                    llm = llm.model_copy(update={"num_predict": 200})
            self._modelos[clave] = llm
        return self._modelos[clave]

    def _construir_esquema(self) -> str:
        """Inspecciona dinámicamente las colecciones, ejemplos y valores categóricos."""
        lineas: list[str] = []
        for col_name in sorted(self.colecciones_validas):
            col = self.db[col_name]
            total = col.count_documents({})
            muestra = col.find_one({}, {"_id": 0})
            lineas.append(f"### Colección `{col_name}` ({total} documentos)")
            if muestra:
                lineas.append(f"Ejemplo de documento: {json.dumps(muestra, ensure_ascii=False)}")
                for campo, val in muestra.items():
                    if isinstance(val, str) and "fecha" not in campo and campo != "nombre":
                        distintos = sorted(col.distinct(campo))
                        if 1 <= len(distintos) <= 15:
                            lineas.append(f"Valores posibles de `{col_name}.{campo}`: {distintos}")
            lineas.append("")
        return "\n".join(lineas)

    def _ejecutar_pipeline(self, coleccion: str, pipeline: list[dict[str, Any]]) -> list[dict[str, Any]]:
        cursor = self.db[coleccion].aggregate(pipeline, maxTimeMS=self.timeout_ms)
        docs = list(cursor)
        resultado = []
        for d in docs:
            if isinstance(d, dict):
                limpio = {
                    k: _serializar_valor(v)
                    for k, v in d.items()
                    if not (k == "_id" and type(v).__name__ in ("ObjectId", "NoneType"))
                }
                resultado.append(limpio)
            else:
                resultado.append({"valor": _serializar_valor(d)})
        return resultado

    def preguntar(self, texto: str, modelo: str) -> Respuesta:
        inicio = time.perf_counter()
        try:
            llm = self._obtener_modelo(modelo, json_mode=True)
        except Exception as e:
            return Respuesta(
                consulta="",
                resultado=[],
                tiempo=round(time.perf_counter() - inicio, 2),
                error=f"No se pudo cargar el modelo '{modelo}': {e}",
            )

        mensajes: list[Any] = [
            SystemMessage(content=self.system_prompt),
            HumanMessage(content=f"Pregunta: {texto}"),
        ]

        ultima_consulta = ""
        ultimo_error: str | None = None
        ultimo_resultado: list[dict[str, Any]] = []

        for intento in range(self.max_reintentos + 1):
            contenido = ""
            try:
                contenido = _invocar_llm_seguro(llm, mensajes, timeout_s=55.0)

                data = _extraer_json(contenido)
                coleccion, pipeline = _validar_consulta(data, self.colecciones_validas)
                ultima_consulta = f"db.{coleccion}.aggregate({json.dumps(pipeline, ensure_ascii=False)})"

                resultado = self._ejecutar_pipeline(coleccion, pipeline)
                ultimo_resultado = resultado
                ultimo_error = None

                # Si devolvió 0 documentos y aún quedan reintentos, pedir revisión al LLM
                if not resultado and intento < self.max_reintentos:
                    mensajes.append(AIMessage(content=contenido))
                    mensajes.append(
                        HumanMessage(
                            content=(
                                "La consulta se ejecutó sin errores pero devolvió 0 documentos. "
                                "Revisa si hay algún error en nombres de campos, tildes/mayúsculas, "
                                "campos descartados tras $group (usa $first si necesitas conservarlos), "
                                "en el uso de $unwind/$lookup o en la lógica del filtro. "
                                "Devuelve el JSON corregido (solo JSON)."
                            )
                        )
                    )
                    continue

                # Si devolvió arrays o subdocumentos anidados, pedir proyección plana
                if _contiene_anidado(resultado) and intento < self.max_reintentos:
                    ejemplo_doc = json.dumps(resultado[0], ensure_ascii=False)[:200]
                    mensajes.append(AIMessage(content=contenido))
                    mensajes.append(
                        HumanMessage(
                            content=(
                                f"La consulta devolvió valores anidados (arrays o subdocumentos), "
                                f"por ejemplo: {ejemplo_doc}. "
                                "Todos los campos devueltos deben ser valores escalares planos "
                                "(usa $size si debes contar un array, o $unwind/$project para aplanar). "
                                "Devuelve el JSON corregido (solo JSON)."
                            )
                        )
                    )
                    continue

                return Respuesta(
                    consulta=ultima_consulta,
                    resultado=resultado,
                    tiempo=round(time.perf_counter() - inicio, 2),
                    error=None,
                )

            except (ValueError, PyMongoError) as e:
                ultimo_error = str(e)
                if intento < self.max_reintentos:
                    mensajes.append(AIMessage(content=contenido))
                    mensajes.append(
                        HumanMessage(
                            content=(
                                f"Tu consulta produjo el siguiente error:\n{ultimo_error}\n"
                                "Corrige el pipeline y responde ÚNICAMENTE con el JSON válido "
                                '{"coleccion": "...", "pipeline": [...]}.'
                            )
                        )
                    )
                else:
                    break
            except Exception as e:
                ultimo_error = str(e)
                break

        return Respuesta(
            consulta=ultima_consulta,
            resultado=ultimo_resultado,
            tiempo=round(time.perf_counter() - inicio, 2),
            error=ultimo_error,
        )

    def explicar_resultado(self, pregunta: str, consulta: str, resultado: list[dict[str, Any]], modelo: str) -> str:
        """Genera una respuesta breve en español para la interfaz Streamlit."""
        llm = self._obtener_modelo(modelo, json_mode=False)
        muestra = resultado[:20]
        prompt = (
            "Responde brevemente en español y de forma clara a la pregunta del usuario "
            "basándote ÚNICAMENTE en los resultados devueltos por MongoDB.\n"
            f"Pregunta: {pregunta}\n"
            f"Consulta ejecutada: {consulta}\n"
            f"Resultados ({len(resultado)} filas, mostrando hasta 20): "
            f"{json.dumps(muestra, ensure_ascii=False)}"
        )
        resp = llm.invoke([HumanMessage(content=prompt)])
        return resp.content if isinstance(resp.content, str) else str(resp.content)
