# Parte PostgreSQL

## Requisitos
- Python 3.11 o superior
- Docker Desktop abierto (no hace falta instalar PostgreSQL)
- Ollama con los modelos:

```powershell
ollama pull llama3
ollama pull mistral
ollama pull qwen2.5-coder
```

## 1. Entorno Python
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

## 2. Configurar `.env`
```powershell
Copy-Item .env.example .env
```
Los valores del ejemplo sirven para una prueba local. Si ya tienes un `.env`, no lo
sobrescribas: añade las líneas `PG_` de `.env.example`.

## 3. Levantar PostgreSQL y cargar los datos
```powershell
docker compose up -d --wait postgres
python cargar_postgres.py
```
Debe mostrar 40 clientes, 20 productos, 200 pedidos, 518 líneas y `Listo`.

## 4. Preguntar, evaluar y usar la interfaz
```powershell
python agente_postgres.py ollama:qwen2.5-coder
python -m comun.evaluar agente_postgres:AgentePostgres ollama:qwen2.5-coder
python -m comun.evaluar agente_postgres:AgentePostgres ollama:llama3
python -m comun.evaluar agente_postgres:AgentePostgres ollama:mistral
streamlit run app.py
```
Cada evaluación sobrescribe el CSV del mismo agente y modelo.

## Problemas habituales
| Mensaje | Qué revisar |
|---|---|
| `KeyError: 'PG_LECTOR_PASSWORD'` | Falta la variable en `.env` |
| `password authentication failed` | `PG_PORT` apunta a otro PostgreSQL, o la contraseña se cambió después de crear el contenedor |
| `connection refused` | El contenedor está parado (`docker compose ps`) |
| `port is already allocated` | Cambia `PG_PORT` en `.env` |
| `WinError 10061` en todas las preguntas | Ollama no está en marcha |

La contraseña de `postgres` solo se aplica al crear el contenedor por primera vez. Para
empezar de cero: `docker compose down -v` (borra también los datos de MongoDB).