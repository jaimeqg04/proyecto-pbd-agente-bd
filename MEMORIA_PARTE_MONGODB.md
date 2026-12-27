# Memoria del Proyecto — Parte MongoDB e Interfaz del Asistente

> **Nota:** Este documento recoge de forma estructurada toda la parte correspondiente a **MongoDB**, el agente **`AgenteMongo` con LangChain**, la **evaluación sobre 3 modelos locales** y la **interfaz web en Streamlit (`app.py`)**, listo para integrarse en la memoria conjunta junto con la parte de PostgreSQL y la comparativa global.

---

## 1. Introducción, objetivos y entorno de ejecución

El objetivo de esta parte del proyecto es diseñar, implementar y evaluar un **asistente de consultas en lenguaje natural sobre una base de datos NoSQL documental (MongoDB)** utilizando **LangChain** y modelos de lenguaje (LLMs), cumpliendo el contrato común definido con el resto del equipo (`comun/interfaz.py` y `comun/evaluar.py`) y construyendo además la **interfaz gráfica del asistente en Streamlit** común a ambas bases de datos (PostgreSQL y MongoDB).

### 1.1. Selección de modelos y justificación
Aunque la arquitectura común (`comun/llm.py`) mantiene compatibilidad directa con la **API de OpenAI** mediante `langchain-openai` y la variable `OPENAI_API_KEY`, para la evaluación completa se decidió trabajar con **tres modelos open-source ejecutados 100% en local mediante Ollama**:

1. **`ollama:llama3`** (8B parámetros, modelo generalista de Meta).
2. **`ollama:mistral`** (7B parámetros, modelo generalista de Mistral AI).
3. **`ollama:qwen2.5-coder`** (7B parámetros, modelo especializado en código y lenguajes de consulta de Alibaba).

Esta decisión se justifica por tres motivos técnicos y prácticos:
- **Privacidad de datos:** en un entorno empresarial real, conectar una base de datos interna a modelos locales evita enviar esquemas, nombres de clientes o consultas a servidores externos.
- **Coste cero y reproducibilidad:** cualquier miembro del equipo o evaluador puede repetir las pruebas sin costes de API ni cuotas.
- **Riqueza comparativa:** incluir `qwen2.5-coder` (7B, mismo tamaño en memoria que `llama3` y `mistral`) permite medir de forma controlada la diferencia entre **modelos generalistas pequeños** y un **modelo especializado en código** del mismo orden de tamaño.

### 1.2. Entorno hardware y software utilizado
- **Sistema operativo:** Windows (PowerShell).
- **Hardware:** 16 GB de RAM y GPU NVIDIA GeForce RTX 3050 Laptop (4 GB VRAM). Al pesar los modelos entre 4.4 y 4.7 GB, Ollama reparte las capas entre GPU y CPU (~46–60% GPU), haciendo viable la ejecución local de las 90 evaluaciones (30 preguntas × 3 modelos).
- **Stack software:** Python 3.14, LangChain (`langchain`, `langchain-ollama`, `langchain-openai`), PyMongo (`pymongo`), Streamlit (`streamlit`), Docker Desktop con imagen oficial `mongo:7` y Ollama `0.40.25`.

---

## 2. Infraestructura y diseño de la base de datos en MongoDB

### 2.1. Despliegue reproducible con Docker
Para garantizar un entorno limpio y reproducible en cualquier máquina, MongoDB 7 se despliega mediante Docker Compose (`docker-compose.yml`) exponiendo el puerto estándar `27017` con volumen persistente (`mongo_data`) y autenticación activada desde el arranque (`MONGO_INITDB_ROOT_USERNAME` / `MONGO_INITDB_ROOT_PASSWORD`).

### 2.2. Decisión de modelado documental (3 colecciones frente a 4 tablas)
Los datos comunes de la tienda constan de 4 ficheros JSON: `clientes.json` (40 registros), `productos.json` (20 registros), `pedidos.json` (200 registros) y `lineas_pedido.json` (518 registros).

Siguiendo las reglas comunes (`README.md`), en MongoDB se optó por un **modelo documental con 3 colecciones**, embebiendo las líneas de pedido dentro de cada documento de `pedidos`:

| Colección | Documentos | Estructura de documento |
|---|---:|---|
| `clientes` | 40 | `{ id, nombre, ciudad, fecha_alta }` |
| `productos` | 20 | `{ id, nombre, categoria, precio, stock }` |
| `pedidos` | 200 | `{ id, cliente_id, fecha, estado, lineas: [ { id, producto_id, cantidad, precio_unitario }, ... ] }` |

**Ejemplo real de documento en `pedidos`:**
```json
{
  "id": 1,
  "cliente_id": 20,
  "fecha": "2025-11-24",
  "estado": "entregado",
  "lineas": [
    { "id": 1, "producto_id": 5, "cantidad": 1, "precio_unitario": 442 },
    { "id": 2, "producto_id": 12, "cantidad": 3, "precio_unitario": 559 }
  ]
}
```

**Justificación del modelado:**
1. **Patrón idiomático de MongoDB (composición 1-a-pocos):** cada pedido contiene entre 1 y 4 líneas que dependen existencialmente del pedido y casi siempre se consultan junto a él. Embeberlas refleja las buenas prácticas reales de diseño NoSQL documental y enriquece la comparación posterior con el modelo relacional normalizado de PostgreSQL.
2. **Reducción de cruces (`$lookup`):** al tener `lineas` embebidas en `pedidos`, más de la mitad de las consultas medias y difíciles (importes por pedido, por cliente, por mes o por ciudad) eliminan un `$lookup` adicional, reduciendo la longitud de los pipelines que debe generar el LLM.
3. **Conservación de `clientes` y `productos` como colecciones separadas:** evita duplicar datos maestros y mantiene intactas las entidades necesarias para consultas sin pedidos asociados (clientes que nunca han comprado y productos nunca pedidos).

### 2.3. Decisiones sobre tipos de datos, identificadores e índices
- **Fechas en formato texto ISO `"AAAA-MM-DD"`:** se mantuvieron como cadenas ISO tal como llegan en los ficheros fuente. Esta decisión es clave en un agente Text-to-MQL basado en JSON: el estándar JSON **no admite sintaxis `ISODate(...)` ni `new Date(...)`**. Mantener `"AAAA-MM-DD"` permite filtrar rangos/meses con `$regex` o `$gte`/`$lte` y extraer el número de mes entero mediante `{"$toInt": {"$substr": ["$fecha", 5, 2]}}` usando JSON estrictamente válido.
- **Campo `id` numérico e `_id` automático (`ObjectId`):** se conservó el campo `id` entero de los JSON y se dejó el `_id` automático (`ObjectId`) de MongoDB. Esto asegura total compatibilidad con el evaluador común (`comun/evaluar.py`), que ignora automáticamente `_id` únicamente cuando es `ObjectId` o `NoneType`.
- **Índices creados (`cargar_mongo.py`):**
  - `clientes`: índice único en `id`; índice en `ciudad`.
  - `productos`: índice único en `id`; índices en `categoria` y `nombre`.
  - `pedidos`: índice único en `id`; índices en `cliente_id`, `estado`, `fecha` y en el campo multiclave `lineas.producto_id`.

### 2.4. Seguridad: usuario de solo lectura
Un riesgo fundamental al conectar un LLM con una base de datos es que genere o ejecute operaciones destructivas o de escritura. Para garantizar la seguridad en profundidad se aplicaron **dos capas independientes**:
1. **A nivel de base de datos:** el script `cargar_mongo.py` crea el usuario `lector` sobre la base de datos `tienda` con el único rol `{"role": "read", "db": "tienda"}`. `AgenteMongo` se conecta exclusivamente con `MONGO_URI_READONLY` (nunca con el usuario administrador). Se verificó automáticamente que `insert_one`, `update_one`, `delete_one` y `drop` lanzan `OperationFailure` con dicho usuario.
2. **A nivel de aplicación:** antes de enviar cualquier pipeline a MongoDB, `AgenteMongo` valida las etapas y rechaza explícitamente etapas con efectos secundarios o administrativas (`$out`, `$merge`, `$currentOp`, `$listLocalSessions`).

---

## 3. Arquitectura del agente `AgenteMongo` con LangChain

### 3.1. Integración con la interfaz común y diferencia frente a SQL
El agente se implementó en `agente_mongo.py` mediante la clase `AgenteMongo`, respetando exactamente el protocolo definido en `comun/interfaz.py` (`preguntar(texto: str, modelo: str) -> Respuesta`) y cargando todos los LLMs mediante `comun.llm.cargar_modelo(modelo)` (temperatura `0`).

A diferencia de PostgreSQL —donde LangChain proporciona herramientas específicas maduras como `SQLDatabaseToolkit`—, **no existe un agente oficial equivalente de Text-to-MQL para Aggregation Pipelines en LangChain**. Por ello se diseñó una arquitectura propia estructurada sobre `langchain_core.messages` (`SystemMessage`, `HumanMessage`, `AIMessage`) y `PyMongo`.

### 3.2. Flujo de funcionamiento de `AgenteMongo`

```mermaid
flowchart TD
    A["Pregunta en español"] --> B["Introspección dinámica del esquema (en __init__)"]
    B --> C["Prompt del sistema + historial de intento"]
    C --> D["Invocación LLM (Ollama format=json, num_predict=350)"]
    D --> E["Streaming con detector de bucles y timeout (55s)"]
    E --> F["Extracción y validación JSON + bloqueo $out/$merge"]
    F --> G["Ejecución en MongoDB (usuario solo lectura, maxTimeMS=10s)"]
    G --> H{"¿Error, 0 filas o valores anidados?"}
    H -- "Sí (reintentos < 2)" --> I["Añadir feedback exacto al historial y reintentar"]
    I --> D
    H -- "No (o sin reintentos)" --> J["Devolver Respuesta(consulta, resultado, tiempo, error)"]
```

Los componentes clave del diseño son:

1. **Introspección dinámica del esquema:** al inicializar el agente, inspecciona en vivo las colecciones de MongoDB, obtiene el número de documentos, un documento de ejemplo (sin `_id`) y los **valores distintos reales** de los campos categóricos con baja cardinalidad (`clientes.ciudad`, `productos.categoria`, `pedidos.estado`). Esto permite al modelo respetar tildes y mayúsculas exactas (`"Cáceres"`, `"Informática"`, `"entregado"`) sin codificar datos a mano.
2. **Contrato único basado en Aggregation Pipeline:** en lugar de mezclar `find`, `count_documents`, `distinct` y `aggregate`, el LLM responde siempre con un único objeto JSON:
   ```json
   {"coleccion": "<nombre_coleccion>", "pipeline": [ ... ]}
   ```
   Cualquier consulta de lectura (desde un conteo simple hasta un cruce de 3 colecciones con ordenación y límite) puede expresarse como pipeline de agregación, simplificando el parseo y reduciendo errores en modelos de 7B–8B.
3. **Prompt técnico sin fuga de datos (*zero data leakage*):** el prompt del sistema explica las relaciones del esquema, reglas generales del lenguaje MQL (`$unwind` solo cuando se usan campos de `lineas`, preservación de campos con `$first` tras `$group`, proyección de la clave agrupada desde `"$_id"`, anti-joins con `$lookup` + `$size: 0`, patrón `$push: "$$ROOT"` para comparaciones contra una media global, y proyección plana con `_id: 0`) junto con **3 ejemplos genéricos completamente distintos a las 30 preguntas de `preguntas.json`** (verificado automáticamente con 0 coincidencias).
4. **Bucle de autocorrección (máximo 2 reintentos):** si un intento falla por JSON inválido, error de MongoDB (`PyMongoError`), devuelve 0 documentos o devuelve campos con arrays/subdocumentos anidados (como un `$addToSet` sin `$size`), el agente añade el error real al historial conversacional y solicita una corrección al LLM (hasta 2 reintentos por pregunta).

### 3.3. Evolución iterativa (v1 → v2) y mitigación del bucle en Mistral
Siguiendo el desarrollo iterativo planificado, se realizaron dos mejoras importantes tras la primera batería de pruebas:

- **Paso de v1 a v2 (`24/30` → `26/30` en `qwen2.5-coder`):** en la primera versión, `qwen2.5-coder` obtuvo `24/30`, fallando las preguntas P13 y P26 por errores de sintaxis JSON al anidar `$round`, y P29 por devolver el array de clientes distintos en vez de su cardinalidad (`$size`). Al activar el modo JSON estructurado de Ollama (`format="json"`, manteniendo intacto `temperature=0`), reforzar las reglas generales de `$group` en el prompt y añadir la detección de arrays anidados en el bucle de reintento, la precisión subió a **`26/30` (`100%` en fáciles y medias)**.
- **Problema detectado en `mistral` y solución aplicada:** durante la evaluación de `mistral` (7B) con `temperature=0` y `format="json"`, el modelo entró en un **bucle degenerativo infinito de dígitos repetidos** (`"345678901234567890..."`) en la pregunta 16 al intentar escribir una subconsulta estilo SQL dentro de `$in`. Para resolverlo sin comprometer la equidad entre modelos, se limitó la longitud máxima de generación (`num_predict=350`, más del doble del pipeline válido más largo del benchmark) y se consumió la respuesta por streaming con un **detector temprano de patrones repetitivos** y un **timeout de 55 segundos por intento**.

---

## 4. Evaluación en MongoDB: resultados y análisis de errores

Todas las pruebas se ejecutaron con el evaluador común (`python -m comun.evaluar agente_mongo:AgenteMongo <modelo>`) sobre las 30 preguntas de `preguntas.json` (10 fáciles, 10 medias, 10 difíciles), evaluando **precisión por ejecución** (*Execution Accuracy*).

### 4.1. Tabla comparativa de resultados

| Modelo (Ollama local) | Fácil (10) | Media (10) | Difícil (10) | **Total (30)** | **Precisión** | Tiempo medio / preg. | Tiempo total |
|---|---:|---:|---:|---:|---:|---:|---:|
| **`ollama:qwen2.5-coder`** (7B, código) | **10/10** (100%) | **10/10** (100%) | **6/10** (60%) | **26/30** | **86.7%** | **37.5 s** | 18.7 min |
| **`ollama:llama3`** (8B, generalista) | 8/10 (80%) | 7/10 (70%) | 2/10 (20%) | 17/30 | 56.7% | 55.4 s | 27.7 min |
| **`ollama:mistral`** (7B, generalista) | 8/10 (80%) | 7/10 (70%) | 0/10 (0%) | 15/30 | 50.0% | 75.4 s | 37.7 min |

### 4.2. Tiempos medios por nivel de dificultad y tipología de fallos

| Modelo | Tiempo fácil | Tiempo media | Tiempo difícil | Aciertos | Fallos lógicos (sin error BD) | Errores de ejecución / timeout |
|---|---:|---:|---:|---:|---:|---:|
| **`ollama:qwen2.5-coder`** | 16.4 s | 24.3 s | 71.7 s | 26 | 3 (P27, P28, P30) | 1 (P26) |
| **`ollama:llama3`** | 25.3 s | 42.6 s | 98.5 s | 17 | 10 (P7, P8, P17–19, P23–24, P26–28) | 3 (P21, P29, P30) |
| **`ollama:mistral`** | 15.3 s | 59.8 s | 151.0 s | 15 | 4 (P7, P10, P19, P23) | 11 (P16, P18, P21–22, P24–30) |

### 4.3. Análisis manual de los fallos reales (revisión de los CSVs)

Se revisaron manualmente todos los fallos registrados en los tres CSVs para confirmar que **ninguno corresponde a un falso negativo del evaluador ni a errores de carga**, sino a fallos genuinos de generación de consultas por parte de los modelos:

1. **`ollama:qwen2.5-coder` (4 fallos, todos de nivel difícil):**
   - **P26 (importe medio por pedido):** intentó dividir el total entre `{"$size": "$$ROOT"}` (error de ejecución: `$$ROOT` es un objeto, no un array) en vez de agrupar en dos fases (primero por pedido y luego media global).
   - **P27 (productos con precio superior a la media):** calculó bien la media en `$group`, pero no preservó los documentos con `$push: "$$ROOT"` e intentó hacer un `$lookup` incorrecto sobre la propia colección.
   - **P28 (gasto total por ciudad):** construyó el pipeline entero correctamente, pero en el `$project` final escribió `"ciudad": 1` en vez de `"ciudad": "$_id"`, omitiendo la columna de la ciudad.
   - **P30 (pedido de mayor importe):** olvidó preservar `cliente_id` con `$first` durante el `$group` por pedido, haciendo que el `$lookup` posterior con `clientes` no encontrara correspondencias.

2. **`ollama:llama3` (13 fallos: 2 fáciles, 3 medias, 8 difíciles):**
   - **Proyección excesiva (P7):** devolvió `nombre`, `precio` y `categoria` cuando solo se pedía el precio del producto más caro.
   - **Alucinación de identificadores (P17):** para contar unidades pedidas de `"Teclado"`, en vez de hacer `$lookup` con `productos`, se inventó el filtro `lineas.producto_id == 12` (el ID real de Teclado es `3`).
   - **Dificultad en anti-joins (P18 y P19):** hizo `$unwind` tras `$lookup` (lo que descarta precisamente los documentos con array vacío) o introdujo un `$group` intermedio que eliminó el campo `pedidos`.
   - **Formato de mes incorrecto (P24):** agrupó por `"$substr": ["$fecha", 0, 7]` (`"2025-01"`) en lugar del número de mes entero (`1`–`12`).
   - **Confusión con el esquema embebido (P29):** intentó ejecutar un `$lookup` hacia `"from": "pedidos.lineas"` como si fuera una colección independiente en vez de un array embebido.

3. **`ollama:mistral` (15 fallos: 2 fáciles, 3 medias, 10 difíciles):**
   - **Proyección excesiva y omisión de conteo (P7 y P10):** devolvió `nombre` y `precio` en P7, y en P10 filtró correctamente marzo de 2025 pero olvidó añadir `$count`/`$group`.
   - **Alucinación semántica en anti-join (P19):** para buscar productos nunca pedidos generó `categoria: {"$nin": ["Audio", "Hogar", "Oficina"]}` (sin consultar `pedidos`).
   - **Falta de `$lookup` de nombre (P23):** obtuvo correctamente el producto más vendido por `producto_id`, pero devolvió su ID numérico (`15`) en lugar de cruzar con `productos` para obtener `"Tostadora"`.
   - **Colapso en consultas difíciles (0/10):** en 9 de las 10 preguntas difíciles (con 4–7 etapas encadenadas de `$unwind`, `$lookup`, `$group` y `$project`), Mistral agotó el tiempo máximo de generación (55 s por intento) o entró en bucles repetitivos bajo la restricción JSON.

### 4.4. Conclusiones específicas de la parte MongoDB
1. **La especialización del modelo importa más que el tamaño:** con prácticamente el mismo peso en disco (~4.7 GB) y siendo además **más rápido** (37.5 s frente a 55.4 s y 75.4 s, al disparar muchos menos reintentos), `qwen2.5-coder` supera en **+30 puntos porcentuales** a `llama3` y en **+36.7 puntos** a `mistral`.
2. **El cuello de botella en MQL son las operaciones multietapa con pérdida de contexto:** todos los modelos rindieron muy bien en filtros simples, conteos y agrupaciones de una colección (80–100% en fáciles), pero en MongoDB encadenar `$group` + `$lookup` + subconsultas sobre agregados globales exige recordar exactamente qué campos sobreviven tras cada etapa del pipeline, donde los modelos generalistas de 7B–8B se degradan rápidamente.
3. **El modelado documental embebido facilita notablemente el Text-to-MQL:** embeber `lineas` dentro de `pedidos` permitió que incluso `llama3` y `mistral` resolvieran consultas de importes totales (P20) y `qwen2.5-coder` acertara el 100% de las preguntas medias (10/10), incluidos los dos anti-joins.

---

## 5. Interfaz web del asistente en Streamlit (`app.py`)

Para cumplir con el requisito de construir un asistente utilizable por un usuario final y facilitar la demostración conjunta del proyecto, se implementó una aplicación web en **Streamlit** (`app.py`) dividida en dos pestañas:

### 5.1. Panel lateral de configuración
- **Selector de base de datos:** arranca con **MongoDB** listo y detecta automáticamente el archivo `agente_postgres.py` (`AgentePostgres`). En cuanto se integra el agente de PostgreSQL, habilita sin cambios de código las opciones **PostgreSQL** y **Comparar ambas** (ejecución lado a lado de la misma pregunta en las dos bases de datos).
- **Selector de modelo LLM:** permite elegir entre `ollama:qwen2.5-coder`, `ollama:llama3`, `ollama:mistral`, muestra `openai:gpt-4o-mini` si existe `OPENAI_API_KEY` en `.env`, e incluye un campo libre (`proveedor:nombre`).
- **Respuesta redactada opcional:** casilla desactivable que invoca `explicar_resultado(...)` (limitada a 200 tokens) para añadir una respuesta breve en lenguaje natural sobre los datos devueltos.
- **Indicador de estado en vivo:** confirma visualmente que MongoDB está conectado con usuario de solo lectura y muestra el estado de PostgreSQL.
- **5 preguntas originales de demostración:** accesos rápidos con preguntas distintas a las de `preguntas.json` para demostrar generalización real en directo.

### 5.2. Pestañas de la aplicación
1. **Asistente interactivo:** interfaz conversacional (`st.chat_message` / `st.chat_input`) que muestra el historial, los resultados en tabla interactiva (`st.dataframe`), el tiempo de respuesta (con temporizador de respaldo por si un agente no informa `Respuesta.tiempo`) y un bloque desplegable con el pipeline MongoDB o la consulta SQL formateados con indentación legible.
2. **Resultados de evaluación:** escanea automáticamente todos los ficheros `resultados_*.csv` de la carpeta (tanto de `AgenteMongo` como de `AgentePostgres` al integrarse) y genera tarjetas de métricas, tabla comparativa por dificultad, gráfico de barras de precisión y un explorador filtrable para inspeccionar cada pregunta, consulta y error.

### 5.3. Capturas recomendadas para insertar en la memoria final
Al maquetar el documento final (Word / PDF), se recomienda incluir **3 capturas** de `streamlit run app.py`:
1. **Captura 1:** Pestaña *Asistente interactivo* respondiendo una pregunta con tabla de resultados y el desplegable *"Pipeline MongoDB generado"* abierto.
2. **Captura 2:** Pestaña *Resultados de evaluación* mostrando las métricas de los 3 modelos, la tabla resumen y el gráfico de barras de precisión.
3. **Captura 3 (tras integrar con PostgreSQL):** Modo *"Comparar ambas"* ejecutando una misma pregunta en paralelo sobre MongoDB y PostgreSQL.

---

## 6. Huecos pendientes para el cierre conjunto con tu compañero
*(Borrar esta sección al entregar la memoria final)*

1. Integrar `agente_postgres.py` en la misma carpeta y tomar la **Captura 3** en Streamlit (modo *"Comparar ambas"*).
2. Unir los 3 CSVs de MongoDB con los 3 CSVs de PostgreSQL para añadir la **sección de comparativa global (SQL vs. MongoDB)** y las **conclusiones conjuntas**.
3. Eliminar el archivo provisional `ejemplo_agente.py` antes de la entrega final.
