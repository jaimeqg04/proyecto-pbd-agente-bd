# Acceso a bases de datos desde LLMs

Asistente que responde preguntas en lenguaje natural consultando PostgreSQL y MongoDB.

## Puesta en marcha

Requisitos: Python 3.11 o superior, Docker Desktop y Ollama.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
ollama pull llama3
ollama pull mistral
ollama pull qwen2.5-coder
docker compose up -d --wait
python cargar_postgres.py
python cargar_mongo.py
streamlit run app.py
```

Más detalle: [PostgreSQL](README_POSTGRES.md) y [MongoDB e interfaz](README_MONGO.md).

## Estructura
- `datos/`: datos comunes de la tienda
- `preguntas.json`: 30 preguntas con sus respuestas esperadas
- `comun/`: interfaz, carga de modelos y evaluador
- `agente_postgres.py`, `agente_mongo.py`: los dos agentes
- `cargar_postgres.py`, `cargar_mongo.py`: carga de datos
- `app.py`: interfaz web en Streamlit
- `MEMORIA_PROYECTO_PBD.pdf`: memoria final conjunta del proyecto
- `MEMORIA_PARTE_POSTGRESQL.md`, `MEMORIA_PARTE_MONGODB.md`: memorias técnicas por motor
- `captures/`: capturas de la interfaz web
