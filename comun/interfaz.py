from dataclasses import dataclass, field
from typing import Protocol


@dataclass
class Respuesta:
    consulta: str = ""                             # SQL o pipeline generado
    resultado: list = field(default_factory=list)  # lista de filas (listas, tuplas o dicts)
    tiempo: float = 0.0                            # segundos
    error: str | None = None


class Agente(Protocol):
    def preguntar(self, texto: str, modelo: str) -> Respuesta: ...
