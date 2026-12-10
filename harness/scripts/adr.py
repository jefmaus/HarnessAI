#!/usr/bin/env python3
"""
Memoria técnica del proyecto en harness/adr.md: agregar, listar y ver entradas.

Cada entrada tiene un formato fijo, así que el archivo funciona como índice (títulos)
y detalle (cuerpo) a la vez, y nunca hace falta leerlo completo.

Uso:
    python harness/scripts/adr.py agregar "Título" "Contexto" "Decisión"
    python harness/scripts/adr.py indice
    python harness/scripts/adr.py ver <texto>

Se guarda: decisiones de arquitectura, trampas de dependencias y soluciones no triviales.
No se guarda: diffs, tareas rutinarias ni bitácoras de conversación.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

sys.dont_write_bytecode = True  # no crear __pycache__ dentro de harness/scripts
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _comun as c  # noqa: E402

ETIQUETA = "ADR"
ENCABEZADO = (
    "# Memoria técnica (ADR)\n\n"
    "Decisiones de arquitectura, trampas de dependencias y soluciones a errores no triviales.\n"
    "No se guardan diffs, tareas rutinarias ni bitácoras de conversación.\n"
)
USO = (
    "Uso:\n"
    '  python harness/scripts/adr.py agregar "Título" "Contexto" "Decisión"\n'
    "  python harness/scripts/adr.py indice\n"
    "  python harness/scripts/adr.py ver <texto>"
)


def _una_linea(valor: str) -> str:
    return re.sub(r"\s+", " ", valor).strip()


def entradas(texto: str) -> list:
    """Lista de (título sin '## ', líneas del cuerpo)."""
    resultado = []
    for linea in texto.split("\n"):
        if linea.startswith("## "):
            resultado.append((linea[3:].strip(), []))
        elif resultado:
            resultado[-1][1].append(linea)
    limpias = []
    for titulo, cuerpo in resultado:
        while cuerpo and not cuerpo[-1].strip():
            cuerpo.pop()
        limpias.append((titulo, cuerpo))
    return limpias


def _leer():
    if not c.ADR_FILE.exists():
        return "", "\n"
    return c.leer_texto(c.ADR_FILE)


def agregar(titulo: str, contexto: str, decision: str) -> int:
    titulo, contexto, decision = _una_linea(titulo), _una_linea(contexto), _una_linea(decision)
    if not (titulo and contexto and decision):
        c.fallar(ETIQUETA, "el título, el contexto y la decisión son obligatorios.")
    texto, salto = _leer()
    if not texto.strip():
        texto = ENCABEZADO
    for existente, _ in entradas(texto):
        nombre = existente.split("·", 1)[-1]
        if c.normalizar(nombre) == c.normalizar(titulo):
            c.fallar(ETIQUETA, f"ya existe una entrada con ese título: «{existente}». Usa otro título.")
    fecha = c.hoy()
    entrada = f"## {fecha} · {titulo}\nContexto: {contexto}\nDecisión: {decision}\n"
    c.escribir_texto(c.ADR_FILE, texto.rstrip("\n") + "\n\n" + entrada, salto)
    print(f"✅ [{ETIQUETA}] Entrada agregada: {fecha} · {titulo}")
    return 0


def indice() -> int:
    lista = entradas(_leer()[0])
    if not lista:
        print("(adr.md no tiene entradas todavía)")
        return 0
    for titulo, _ in lista:
        print(titulo)
    return 0


def ver(busqueda: str) -> int:
    buscado = c.normalizar(busqueda)
    if not buscado:
        c.fallar(ETIQUETA, "indica qué buscar: python harness/scripts/adr.py ver <texto>")
    lista = entradas(_leer()[0])
    coincidencias = [e for e in lista if buscado in c.normalizar(e[0])]
    if not coincidencias:
        coincidencias = [e for e in lista if buscado in c.normalizar(" ".join([e[0]] + e[1]))]
    if not coincidencias:
        print(f"No hay entradas que coincidan con «{busqueda}».")
        return 1
    for i, (titulo, cuerpo) in enumerate(coincidencias):
        if i:
            print()
        print(f"## {titulo}")
        for linea in cuerpo:
            print(linea)
    return 0


def main(argv=None) -> int:
    c.configurar_consola()
    argv = sys.argv[1:] if argv is None else argv
    if not argv:
        print(USO)
        return 1
    accion = c.normalizar(argv[0])
    if accion == "agregar" and len(argv) == 4:
        return agregar(argv[1], argv[2], argv[3])
    if accion == "indice" and len(argv) == 1:
        return indice()
    if accion == "ver" and len(argv) >= 2:
        return ver(" ".join(argv[1:]))
    print(USO)
    return 1


if __name__ == "__main__":
    sys.exit(main())
