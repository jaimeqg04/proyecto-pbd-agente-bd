# Parte común: Agente SQL (PostgreSQL) y agente MongoDB

## Instalación (PowerShell)

    python -m venv .venv
    .\.venv\Scripts\Activate.ps1
    pip install -r requirements.txt
    python -m comun.evaluar ejemplo_agente:AgenteEjemplo ollama:llama3

La última orden prueba el evaluador sin base de datos ni modelo: debe dar TOTAL: 1/30.

## Modelos

- OpenAI: crea un fichero `.env` con `OPENAI_API_KEY=...` (no lo subas a Git). El uso de la API se paga.
- Llama 3 y Mistral: instala Ollama y ejecuta `ollama pull llama3` y `ollama pull mistral`.

Usad los dos exactamente los mismos modelos.

## Datos (carpeta datos/)

| Fichero | Campos |
|---|---|
| clientes.json | id, nombre, ciudad, fecha_alta |
| productos.json | id, nombre, categoria, precio, stock |
| pedidos.json | id, cliente_id, fecha, estado |
| lineas_pedido.json | id, pedido_id, producto_id, cantidad, precio_unitario |

Las fechas son texto AAAA-MM-DD. Cada uno hace su propia carga. En MongoDB se pueden
usar 4 colecciones o meter las líneas dentro de cada pedido; hay que anotar la decisión en la memoria.

## Lo que entrega cada uno

Una clase con `preguntar(texto, modelo) -> Respuesta` (ver comun/interfaz.py):

    from comun.interfaz import Respuesta
    from comun.llm import cargar_modelo

    class AgenteMongo:
        def preguntar(self, texto, modelo):
            llm = cargar_modelo(modelo)
            ...
            return Respuesta(consulta=pipeline, resultado=documentos)

Se evalúa con `python -m comun.evaluar agente_mongo:AgenteMongo ollama:llama3`.

## Reglas para comparar bien

- No pongáis las preguntas de preguntas.json como ejemplos en el prompt.
- El agente debe conectarse con un usuario de solo lectura.
- En MongoDB, devolved solo los campos que pide la pregunta (`$project` con `_id: 0`).
- No cambiéis datos ni preguntas por separado.
- El evaluador compara resultados, no el texto de la consulta. Revisad a mano los fallos en el CSV.

## Para qué sirve cada archivo

| Archivo | Para qué sirve | ¿Provisional? |
|---|---|---|
| README.md | Instrucciones y reglas comunes | No |
| requirements.txt | Librerías de Python que hay que instalar. Cada uno añadirá el controlador de su base de datos | No, se irá ampliando |
| .gitignore | Evita subir a Git las claves, el entorno virtual y los resultados | No |
| datos/clientes.json, productos.json, pedidos.json, lineas_pedido.json | Datos de la tienda que se cargan en cada base de datos. Son inventados | No |
| preguntas.json | Las 30 preguntas de prueba con sus respuestas esperadas | No |
| comun/__init__.py | Vacío. Marca `comun` como paquete de Python | No |
| comun/interfaz.py | Define `Respuesta` y el método `preguntar` que deben cumplir los dos agentes | No |
| comun/llm.py | Carga el modelo elegido con temperatura 0 | No |
| comun/evaluar.py | Lanza las preguntas contra un agente, comprueba los resultados y genera el CSV | No |
| ejemplo_agente.py | Agente de mentira para probar la instalación y el evaluador | **Sí**: se puede borrar cuando funcionen los agentes reales |
| generar_datos.py | Script que creó los datos y las respuestas esperadas. Solo se relanza si decidís cambiarlos | No hace falta para ejecutar; conservadlo para explicar de dónde salen los datos |
| resultados_*.csv | Los crea el evaluador en cada ejecución | **Sí**: se sobrescriben al repetir con el mismo agente y modelo |
