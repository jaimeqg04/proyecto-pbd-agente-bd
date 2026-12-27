# Parte MongoDB e Interfaz Streamlit

Documentación rápida para levantar y probar la parte de **MongoDB (`AgenteMongo`)** y el **asistente web en Streamlit (`app.py`)**.

## Requisitos previos
- Python 3.11+ (probado en Python 3.14)
- Docker Desktop (para ejecutar MongoDB 7)
- Ollama instalado con los modelos descargados:
  ```powershell
  ollama pull qwen2.5-coder
  ollama pull llama3
  ollama pull mistral
  ```

## 1. Preparar entorno Python
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Crea tu archivo `.env` a partir de `.env.example` (los valores por defecto coinciden con `docker-compose.yml`):
```powershell
Copy-Item .env.example .env
```

## 2. Levantar MongoDB y cargar datos
```powershell
docker compose up -d
python cargar_mongo.py
```

### Decisiones de modelado aplicadas
- **Modelo documental (3 colecciones):** `clientes` (40 docs), `productos` (20 docs) y `pedidos` (200 docs con sus 518 `lineas` embebidas como array).
- **Fechas:** almacenadas como texto ISO `"AAAA-MM-DD"`, compatible con JSON estándar en pipelines generados por LLMs.
- **Seguridad:** `cargar_mongo.py` crea el usuario `lector` con rol `read` (solo lectura) sobre la base de datos `tienda`. `AgenteMongo` se conecta únicamente con dicho usuario y bloquea además etapas de escritura (`$out`, `$merge`).

## 3. Ejecutar evaluación automática (30 preguntas)
```powershell
python -m comun.evaluar agente_mongo:AgenteMongo ollama:qwen2.5-coder
python -m comun.evaluar agente_mongo:AgenteMongo ollama:llama3
python -m comun.evaluar agente_mongo:AgenteMongo ollama:mistral
```

### Resultados obtenidos en MongoDB
| Modelo | Fácil | Media | Difícil | Total | Precisión |
|---|---:|---:|---:|---:|---:|
| `ollama:qwen2.5-coder` | 10/10 | 10/10 | 6/10 | **26/30** | **86.7%** |
| `ollama:llama3` | 8/10 | 7/10 | 2/10 | **17/30** | **56.7%** |
| `ollama:mistral` | 8/10 | 7/10 | 0/10 | **15/30** | **50.0%** |

## 4. Lanzar la interfaz del asistente (Streamlit)
```powershell
streamlit run app.py
```
- **Pestaña 1 (Asistente interactivo):** consultas en lenguaje natural sobre MongoDB (y automáticamente sobre PostgreSQL + modo *"Comparar ambas"* en cuanto se añada `agente_postgres.py` con la clase `AgentePostgres`).
- **Pestaña 2 (Resultados de evaluación):** carga automáticamente todos los ficheros `resultados_*.csv` de la carpeta y muestra métricas, gráfico comparativo y detalle filtrable de aciertos y fallos.
