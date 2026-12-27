"""Uso: python -m comun.evaluar modulo:Clase proveedor:modelo"""
import csv
import importlib
import json
import sys
import time
from collections import Counter
from decimal import Decimal
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent


def valor(v):
    if isinstance(v, (int, float, Decimal)):
        return f"{float(v):.2f}"
    return str(v)


def fila(f):
    if isinstance(f, dict):
        # Se ignora el _id automático de MongoDB
        f = [v for k, v in f.items() if not (k == "_id" and type(v).__name__ in ("ObjectId", "NoneType"))]
    # No importan ni los nombres ni el orden de las columnas
    return tuple(sorted(valor(v) for v in f))


def coincide(obtenido, esperado, ordenado):
    a = [fila(f) for f in obtenido]
    b = [fila(f) for f in esperado]
    return a == b if ordenado else Counter(a) == Counter(b)


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    ruta, modelo = sys.argv[1:]
    modulo, clase = ruta.split(":")
    agente = getattr(importlib.import_module(modulo), clase)()
    preguntas = json.loads((RAIZ / "preguntas.json").read_text(encoding="utf-8"))

    filas, aciertos = [], Counter()
    totales = Counter(p["nivel"] for p in preguntas)
    for p in preguntas:
        inicio = time.perf_counter()
        try:
            r = agente.preguntar(p["pregunta"], modelo)
            consulta, error = r.consulta, r.error
            ok = not error and coincide(r.resultado, p["esperado"], p["ordenado"])
        except Exception as e:
            consulta, error, ok = "", str(e), False
        tiempo = time.perf_counter() - inicio
        aciertos[p["nivel"]] += ok
        filas.append([p["id"], p["nivel"], p["pregunta"], ok, round(tiempo, 2), consulta, error or ""])
        print(f"{p['id']:>2} {'OK ' if ok else 'MAL'} {tiempo:5.1f}s {p['pregunta']}")

    salida = f"resultados_{clase}_{modelo.replace(':', '-').replace('/', '-')}.csv"
    with open(salida, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["id", "nivel", "pregunta", "correcta", "segundos", "consulta", "error"])
        w.writerows(filas)

    for nivel, total in totales.items():
        print(f"{nivel}: {aciertos[nivel]}/{total}")
    print(f"TOTAL: {sum(aciertos.values())}/{len(preguntas)} -> {salida}")


if __name__ == "__main__":
    main()
