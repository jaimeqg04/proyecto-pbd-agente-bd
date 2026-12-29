# Memoria del Proyecto — Parte PostgreSQL

## 1. Objetivo y entorno

Diseñar y evaluar un asistente que traduzca preguntas en español a SQL y las ejecute sobre PostgreSQL, usando LangChain y modelos de lenguaje, con el mismo contrato que la parte de MongoDB (`comun/interfaz.py` y `comun/evaluar.py`).

Se evaluaron tres modelos locales con Ollama, a temperatura 0: `llama3`, `mistral` y `qwen2.5-coder`. Usar modelos locales evita enviar datos a servidores externos y no tiene coste de API. El entorno es Windows, Python, LangChain, `psycopg` y PostgreSQL. Las pruebas se hicieron con PostgreSQL levantado con Docker (`postgres:17`).

## 2. Base de datos

### 2.1. Modelo relacional
| Tabla | Filas | Columnas | Claves |
|---|---:|---|---|
| `clientes` | 40 | id, nombre, ciudad, fecha_alta | PK id |
| `productos` | 20 | id, nombre, categoria, precio, stock | PK id |
| `pedidos` | 200 | id, cliente_id, fecha, estado | PK id, FK cliente_id |
| `lineas_pedido` | 518 | id, pedido_id, producto_id, cantidad, precio_unitario | PK id, FK pedido_id y producto_id |

El modelo está normalizado: las líneas de pedido tienen tabla propia, mientras que en MongoDB van embebidas en cada pedido. Las fechas son de tipo `date` y `estado` tiene una restricción `CHECK` con los cuatro valores posibles. Los datos son inventados y se generan con `generar_datos.py`.

### 2.2. Seguridad
- El agente se conecta con el usuario `lector`, que solo tiene permiso `SELECT` sobre las tablas.
- Las consultas se ejecutan en una transacción de solo lectura.
- `prepare=True` impide enviar varias sentencias a la vez.
- Las consultas de `lector` se cortan a los 10 segundos (`statement_timeout`).

## 3. Agente `AgentePostgres`

```mermaid
flowchart TD
    A["Pregunta en español"] --> B["Prompt con esquema y reglas"]
    B --> C["LLM genera SQL"]
    C --> D["Extracción de la consulta"]
    D --> E["Ejecución como lector"]
    E --> F{"¿Error de PostgreSQL?"}
    F -- "Sí (máximo 3 intentos)" --> G["Se devuelve el error al modelo"]
    G --> C
    F -- "No" --> H["Respuesta: consulta, resultado, tiempo, error"]
```

El esquema (columnas, tipos, claves y restricciones) se lee de la propia base al arrancar. Es una cadena de LangChain con un bucle propio de autocorrección; no se usa el agente SQL con herramientas (`SQLDatabaseToolkit`).

## 4. Evaluación

30 preguntas (10 fáciles, 10 medias y 10 difíciles). Una respuesta es correcta si las filas obtenidas coinciden con las esperadas, aunque la consulta sea distinta.

### 4.1. Resultados finales
| Modelo | Fácil | Media | Difícil | Total | Precisión | Tiempo medio |
|---|---:|---:|---:|---:|---:|---:|
| `qwen2.5-coder` | 10/10 | 10/10 | 10/10 | **30/30** | 100 % | 3,1 s |
| `llama3` | 9/10 | 10/10 | 8/10 | **27/30** | 90 % | 3,5 s |
| `mistral` | 8/10 | 7/10 | 7/10 | **22/30** | 73,3 % | 12,2 s |

### 4.2. Evolución del prompt
| Versión | `llama3` | `mistral` |
|---|---:|---:|
| 1. Instrucciones iniciales | 27/30 | 23/30 |
| 2. Con 7 reglas nuevas | 27/30 | 25/30 |
| 3. Con 2 reglas cambiadas (final) | 27/30 | 22/30 |

Añadir reglas corrigió algunos fallos y provocó otros. El total de `llama3` no cambió, aunque sí las preguntas que fallaba.

### 4.3. Fallos en la versión final
- **`llama3`:** filtró por el texto `'categoria'` en lugar del valor pedido (P4), no agrupó por pedido antes de calcular la media (P26) y dejó un paréntesis sin cerrar (P29).
- **`mistral`:** escribió `categoría` con tilde pese a la regla en contra (P13, P22), devolvió listas cuando se pedía un número (P8, P29) y añadió filtros de fechas que nadie había pedido (P18, P30).

Muchos fallos no producen error: la consulta se ejecuta y devuelve un resultado equivocado.

## 5. Limitaciones
- Las reglas del prompt se ajustaron mirando los fallos de estas mismas 30 preguntas, así que los resultados son optimistas. El 100 % no garantiza que acierte preguntas nuevas.
- La comparación con MongoDB no es del todo equivalente: los prompts y la estrategia de reintentos son distintos.
- Los datos son pocos e inventados, con un esquema sencillo.

## 6. Conclusiones
`qwen2.5-coder`, especializado en código, obtuvo el mejor resultado. `llama3` fue más preciso que `mistral` en todas las versiones del prompt. Para un uso real conviene mostrar la consulta generada, mantener el acceso de solo lectura y evaluar con preguntas no usadas durante el ajuste.