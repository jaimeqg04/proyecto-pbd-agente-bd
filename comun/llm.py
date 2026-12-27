"""Mismo acceso a todos los modelos, con temperatura 0."""
from dotenv import load_dotenv
from langchain.chat_models import init_chat_model

load_dotenv()


def cargar_modelo(modelo: str):
    """modelo = 'proveedor:nombre', p. ej. 'ollama:llama3' u 'openai:gpt-4o-mini'."""
    return init_chat_model(modelo, temperature=0)
