#!/usr/bin/env python3
"""
Escáner determinista de secretos en el staging de git (lo ejecuta el hook pre-commit).

- Revisa solo archivos agregados, copiados o modificados. Los borrados se permiten a
  propósito: retirar un secreto del repositorio debe poder commitearse.
- Por nombre: .env y sus variantes (salvo .env.example, .sample, .template, .dist),
  claves y certificados, y pares de claves SSH. Las claves públicas (*.pub) se permiten.
- Por contenido: solo las líneas añadidas, contra patrones de alta señal (claves privadas,
  AWS, GitHub, Slack, Anthropic, OpenAI y Google). Sin detección por entropía, para
  evitar falsos positivos.
- Nunca imprime el secreto: solo el archivo y el tipo de patrón.

Uso:
    python harness/scripts/secret-scan.py
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

sys.dont_write_bytecode = True  # no crear __pycache__ dentro de harness/scripts
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _comun as c  # noqa: E402

ETIQUETA = "SECRET-SCAN"

PATRONES_NOMBRE = [
    (re.compile(r"(?:^|/)\.env(?:$|\.(?!(?:example|sample|template|dist)$))", re.IGNORECASE),
     "archivo .env o variante de entorno"),
    (re.compile(r"\.(?:pem|key|p12|pfx|jks|keystore)$", re.IGNORECASE),
     "archivo de clave o certificado"),
    (re.compile(r"(?:^|/)id_(?:rsa|dsa|ecdsa|ed25519)$"),
     "par de claves SSH"),
]

PATRONES_CONTENIDO = [
    (re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----"), "una clave privada"),
    (re.compile(r"AKIA[0-9A-Z]{16}"), "una access key de AWS"),
    (re.compile(r"gh[opsur]_[A-Za-z0-9]{36}"), "un token de GitHub"),
    (re.compile(r"github_pat_[A-Za-z0-9_]{22,}"), "un token fine-grained de GitHub"),
    (re.compile(r"xox[baprs]-[A-Za-z0-9-]{10,}"), "un token de Slack"),
    (re.compile(r"sk-ant-[A-Za-z0-9_\-]{20,}"), "una clave de API de Anthropic"),
    (re.compile(r"(?<![A-Za-z0-9])sk-(?!ant-)(?:proj-|svcacct-|admin-)?[A-Za-z0-9_\-]{20,}"), "una clave de API de OpenAI"),
    (re.compile(r"AIza[0-9A-Za-z_\-]{35}"), "una clave de API de Google"),
]


def _git_o_fallar(*args: str) -> str:
    resultado = c.git(*args)
    if resultado.returncode != 0:
        c.fallar(ETIQUETA, f"'git {' '.join(args)}' falló: {resultado.stderr.strip()}")
    return resultado.stdout


def archivos_staging() -> list:
    salida = _git_o_fallar("diff", "--cached", "--name-only", "--no-renames", "--diff-filter=ACM", "-z")
    return [r for r in salida.split("\0") if r]


def lineas_agregadas():
    """(archivo, línea) por cada línea añadida en el staging."""
    salida = _git_o_fallar("diff", "--cached", "-U0", "--no-renames", "--diff-filter=ACM")
    actual = None
    for linea in salida.splitlines():
        if linea.startswith("+++ "):
            actual = linea[6:] if linea.startswith("+++ b/") else None
            continue
        if linea.startswith("+") and not linea.startswith("+++"):
            yield actual or "<desconocido>", linea[1:]


def buscar() -> list:
    hallazgos = []
    for ruta in archivos_staging():
        for patron, tipo in PATRONES_NOMBRE:
            if patron.search(ruta):
                hallazgos.append(f"  - nombre: '{ruta}' ({tipo})")
    vistos = set()
    for ruta, linea in lineas_agregadas():
        for patron, tipo in PATRONES_CONTENIDO:
            if patron.search(linea) and (ruta, tipo) not in vistos:
                vistos.add((ruta, tipo))
                hallazgos.append(f"  - contenido: '{ruta}' contiene {tipo}")
    return hallazgos


def main(argv=None) -> int:
    c.configurar_consola()
    hallazgos = buscar()
    if hallazgos:
        print(f"❌ [{ETIQUETA}] Posibles credenciales en el staging:")
        for hallazgo in hallazgos:
            print(hallazgo)
        print("   Sácalo del commit (git restore --staged <archivo>) y quita el secreto del archivo.")
        print("   Los borrados no se revisan: retirar un secreto ya commiteado sí está permitido.")
        return 1
    print(f"✅ [{ETIQUETA}] Sin secretos en el staging.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
