#!/usr/bin/env python3
"""
Crea una spec nueva en harness/specs/backlog/ a partir de la plantilla única.

El agente lo ejecuta solo DESPUÉS de que el usuario aprobó en el chat el objetivo,
los criterios, lo que queda fuera y las tareas. Luego completa el archivo con eso.

Uso:
    python harness/scripts/new-spec.py <slug> [--titulo "Nombre descriptivo"]

El archivo se llama AAAA-MM-DD-<slug>.md con la fecha de hoy. El slug va en
kebab-case: minúsculas, dígitos y guiones (ej. registro-usuarios).
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

sys.dont_write_bytecode = True  # no crear __pycache__ dentro de harness/scripts
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _comun as c  # noqa: E402

ETIQUETA = "NEW-SPEC"
SLUG = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


def main(argv=None) -> int:
    c.configurar_consola()
    parser = argparse.ArgumentParser(prog="new-spec.py", description="Crea una spec en backlog/ desde la plantilla.")
    parser.add_argument("slug", help="nombre corto en kebab-case (ej. registro-usuarios)")
    parser.add_argument("--titulo", "--title", dest="titulo", default="", help="título de la historia")
    args = parser.parse_args(argv)

    slug = args.slug.strip().lower()
    if not SLUG.match(slug):
        c.fallar(ETIQUETA, f"el slug '{args.slug}' no es válido. Usa kebab-case: minúsculas, dígitos y guiones.")
    if not c.PLANTILLA.is_file():
        c.fallar(ETIQUETA, f"no existe la plantilla {c.rel(c.PLANTILLA)}.")

    nombre = f"{c.hoy()}-{slug}"
    for carpeta in (c.BACKLOG_DIR, c.ACTIVE_DIR, c.DONE_DIR):
        existente = carpeta / f"{nombre}.md"
        if existente.exists():
            c.fallar(ETIQUETA, f"ya existe {c.rel(existente)}. Usa otro slug.")
    for carpeta in (c.BACKLOG_DIR, c.ACTIVE_DIR, c.DONE_DIR):
        for otra in c.specs_en(carpeta):
            if c.NOMBRE_SPEC.match(otra.stem) and otra.stem[11:] == slug:
                print(f"⚠️ [{ETIQUETA}] Ya hay otra spec con el mismo slug: {c.rel(otra)}")

    texto, salto = c.leer_texto(c.PLANTILLA)
    titulo = args.titulo.strip()
    if titulo:
        lineas = texto.split("\n")
        for i, linea in enumerate(lineas):
            if linea.startswith("# "):
                lineas[i] = f"# {titulo}"
                break
        texto = "\n".join(lineas)

    c.BACKLOG_DIR.mkdir(parents=True, exist_ok=True)
    destino = c.BACKLOG_DIR / f"{nombre}.md"
    c.escribir_texto(destino, texto, salto)
    print(f"✅ [{ETIQUETA}] Spec creada: {c.rel(destino)}")
    print("   Complétala con lo aprobado en el chat: objetivo, criterios, fuera de alcance, contexto y tareas.")
    print("   Después, el usuario la commitea y la activa en su terminal:")
    print(f"   python harness/scripts/activate-spec.py {nombre}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
