"""Agente de mentira para probar el evaluador sin base de datos ni modelo."""
from comun.interfaz import Respuesta


class AgenteEjemplo:
    def preguntar(self, texto: str, modelo: str) -> Respuesta:
        if texto == "¿Cuántos clientes hay?":
            return Respuesta(consulta="(ejemplo)", resultado=[{"total": 40}])
        return Respuesta(error="sin implementar")
