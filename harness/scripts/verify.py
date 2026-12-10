#!/usr/bin/env python3
"""
Verificación determinista de los módulos de harness/config.json: lint, build y tests.

Uso:
    python harness/scripts/verify.py                  # todos los módulos
    python harness/scripts/verify.py backend          # un módulo
    python harness/scripts/verify.py --changed        # solo los módulos con cambios
    python harness/scripts/verify.py --staged         # solo los módulos con cambios en staging (hook)
    python harness/scripts/verify.py --file RUTA      # un solo archivo de test (ciclo TDD)

Opciones:
    --lineas N     líneas que se muestran cuando un paso falla (por defecto 30)
    --detalle      muestra la salida completa de cada comando
    --timeout S    segundos máximos por comando (por defecto 900)

La salida es resumida para no llenar el contexto del agente: una línea por módulo
si todo pasa y, si algo falla, solo las últimas líneas del paso que falló.
Códigos de salida: 0 todo pasa, 1 algo falló, 2 error de uso o de configuración.
"""
from __future__ import annotations

import argparse
import os
import re
import signal
import subprocess
import sys
import time
from pathlib import Path

sys.dont_write_bytecode = True  # no crear __pycache__ dentro de harness/scripts
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _comun as c  # noqa: E402

ETIQUETA = "VERIFY"
PASOS = (("lint", "lint"), ("build", "build"), ("test", "tests"))
_ANSI = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")


# ---------------------------------------------------------------------------
# Ejecución de comandos
# ---------------------------------------------------------------------------

def _matar(proceso: subprocess.Popen) -> None:
    """Termina el comando y los procesos que haya lanzado (el shell no basta)."""
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(proceso.pid)], capture_output=True)
        else:
            os.killpg(proceso.pid, signal.SIGKILL)
    except (OSError, ProcessLookupError):
        try:
            proceso.kill()
        except OSError:
            pass


def correr(comando: str, cwd: Path, timeout: int, capturar: bool):
    """Devuelve (código o None, salida, segundos, problema o None)."""
    entorno = dict(os.environ)
    entorno.setdefault("NO_COLOR", "1")
    opciones = {"shell": True, "cwd": str(cwd), "env": entorno}
    if capturar:
        opciones.update(stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if os.name == "nt":
        opciones["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        opciones["start_new_session"] = True
    inicio = time.monotonic()
    try:
        proceso = subprocess.Popen(comando, **opciones)
    except OSError as e:
        return None, str(e), 0.0, "no se pudo ejecutar"
    try:
        datos, _ = proceso.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        _matar(proceso)
        datos, _ = proceso.communicate()
        return None, _texto(datos), time.monotonic() - inicio, f"superó el límite de {timeout} s"
    except KeyboardInterrupt:
        _matar(proceso)
        raise
    return proceso.returncode, _texto(datos), time.monotonic() - inicio, None


def _texto(datos) -> str:
    if not datos:
        return ""
    return datos.decode("utf-8", errors="replace") if isinstance(datos, bytes) else str(datos)


def cola(salida: str, cantidad: int):
    """Últimas líneas útiles de la salida, sin colores ANSI ni barras de progreso."""
    lineas = []
    for linea in salida.replace("\r\n", "\n").split("\n"):
        lineas.append(_ANSI.sub("", linea.split("\r")[-1]).rstrip())
    while lineas and not lineas[-1].strip():
        lineas.pop()
    return lineas[-cantidad:], len(lineas) > cantidad


def _lista(partes: list) -> str:
    if len(partes) <= 1:
        return "".join(partes)
    return ", ".join(partes[:-1]) + " y " + partes[-1]


def _reportar_fallo(nombre: str, que: str, motivo: str, segundos: float, comando: str, salida: str, args) -> None:
    print(f"❌ {nombre}: falló {que} ({motivo}, {segundos:.1f} s)")
    print(f"   Comando: {comando}")
    if args.detalle:
        return
    lineas, cortado = cola(salida, args.lineas)
    if not lineas:
        print("   (el comando no imprimió nada)")
        return
    print(f"   Últimas {len(lineas)} líneas:" if cortado else "   Salida:")
    for linea in lineas:
        print(linea)


# ---------------------------------------------------------------------------
# Verificación
# ---------------------------------------------------------------------------

def verificar_modulo(modulo: dict, args):
    """Corre lint, build y tests de un módulo. Devuelve (ok, descripción del fallo o None)."""
    hechos, total = [], 0.0
    omite_tests = modulo["strategy"] == "none"
    for clave, nombre_paso in PASOS:
        comando = modulo["commands"][clave]
        if clave == "test" and omite_tests:
            continue
        if not comando:
            continue
        if args.detalle:
            print(f"── {modulo['name']} · {nombre_paso}: {comando}", flush=True)
        codigo, salida, segundos, problema = correr(comando, modulo["dir"], args.timeout, capturar=not args.detalle)
        total += segundos
        if problema or codigo != 0:
            _reportar_fallo(modulo["name"], nombre_paso, problema or f"código {codigo}", segundos, comando, salida, args)
            return False, f"{modulo['name']}: {nombre_paso}"
        hechos.append(nombre_paso)
    nota_tests = "; tests omitidos (estrategia none)" if omite_tests else ""
    if not hechos:
        print(f"⚠️ {modulo['name']}: sin comandos de verificación en config.json{nota_tests}")
        return True, None
    print(f"✅ {modulo['name']}: {_lista(hechos)} OK{nota_tests} ({total:.1f} s)")
    return True, None


def verificar_archivo(ruta_arg: str, lista: list, args):
    """Corre commands.test_file de un módulo para un solo archivo de test."""
    candidata = Path(ruta_arg)
    if not candidata.is_absolute():
        candidata = Path.cwd() / candidata
        if not candidata.exists():
            candidata = c.ROOT_DIR / ruta_arg
    candidata = candidata.resolve()
    if not candidata.is_file():
        c.fallar(ETIQUETA, f"no existe el archivo '{ruta_arg}'.", 2)
    try:
        relativa = candidata.relative_to(c.ROOT_DIR.resolve()).as_posix()
    except ValueError:
        c.fallar(ETIQUETA, f"'{ruta_arg}' está fuera del repositorio.", 2)
    modulo = c.modulo_de(relativa, lista)
    if modulo is None:
        c.fallar(ETIQUETA, f"'{relativa}' no pertenece a ningún módulo de config.json.", 2)
    if modulo["strategy"] == "none":
        c.fallar(ETIQUETA, f"el módulo '{modulo['name']}' no tiene tests (estrategia none).", 2)
    plantilla = modulo["commands"]["test_file"]
    if not plantilla:
        c.fallar(
            ETIQUETA,
            f"el módulo '{modulo['name']}' no define commands.test_file en config.json.\n"
            f"   Para correr todos sus tests: python harness/scripts/verify.py {modulo['name']}",
            2,
        )
    interna = relativa[len(modulo["path"]) + 1:] if modulo["path"] else relativa
    argumento = f'"{interna}"' if " " in interna else interna
    comando = plantilla.replace("{file}", argumento)
    codigo, salida, segundos, problema = correr(comando, modulo["dir"], args.timeout, capturar=not args.detalle)
    if problema or codigo != 0:
        _reportar_fallo(modulo["name"], interna, problema or f"código {codigo}", segundos, comando, salida, args)
        return modulo, False, f"{modulo['name']}: {interna}"
    print(f"✅ {modulo['name']}: {interna} OK ({segundos:.1f} s)")
    return modulo, True, None


def _parsear(argv):
    parser = argparse.ArgumentParser(
        prog="verify.py", description="Lint, build y tests de los módulos de harness/config.json, con salida resumida."
    )
    parser.add_argument("modulo", nargs="?", help="nombre de un módulo (opcional)")
    parser.add_argument("--changed", action="store_true", help="solo los módulos con archivos cambiados")
    parser.add_argument("--staged", action="store_true", help="solo los módulos con archivos en staging")
    parser.add_argument("--file", metavar="RUTA", help="corre un solo archivo de test con commands.test_file")
    parser.add_argument("--lineas", type=int, default=30, help="líneas a mostrar cuando algo falla (30)")
    parser.add_argument("--detalle", action="store_true", help="muestra la salida completa de cada comando")
    parser.add_argument("--timeout", type=int, default=900, help="segundos máximos por comando (900)")
    args = parser.parse_args(argv)
    if sum(bool(x) for x in (args.modulo, args.changed, args.staged, args.file)) > 1:
        c.fallar(ETIQUETA, "usa solo una opción a la vez: un módulo, --changed, --staged o --file.", 2)
    if args.lineas < 1 or args.timeout < 1:
        c.fallar(ETIQUETA, "--lineas y --timeout deben ser mayores que cero.", 2)
    return args


def main(argv=None) -> int:
    c.configurar_consola()
    args = _parsear(argv)
    try:
        config = c.cargar_config()
        if not c.esta_configurado(config):
            en_staging = c.archivos_en_staging()
            if en_staging and all(c.es_archivo_del_arnes(r) for r in en_staging):
                print("ℹ️ [VERIFY] Arnés sin configurar: el commit solo toca archivos del arnés, se permite.")
                return 0
            print("⚠️ [VERIFY] El arnés no está configurado. Configúralo con el agente siguiendo harness/flujos/setup.md.")
            return 1
        lista = c.modulos(config)
    except c.ErrorConfig as e:
        c.fallar(ETIQUETA, f"config.json: {e}", 2)
    if not lista:
        c.fallar(ETIQUETA, "config.json no tiene módulos registrados.", 2)

    if args.file:
        modulo, ok, fallo = verificar_archivo(args.file, lista, args)
        c.guardar_estado("ultimo-check.json", {
            "fecha": c.ahora().isoformat(), "ok": ok, "alcance": "archivo",
            "modulos": [modulo["name"]], "archivo": args.file, "fallo": fallo,
        })
        return 0 if ok else 1

    if args.modulo:
        objetivo = [m for m in lista if m["name"].lower() == args.modulo.lower()]
        if not objetivo:
            nombres = ", ".join(m["name"] for m in lista)
            c.fallar(ETIQUETA, f"no existe el módulo '{args.modulo}'. Módulos: {nombres}", 2)
        alcance = "modulo"
    elif args.changed or args.staged:
        rutas = c.archivos_en_staging() if args.staged else c.archivos_cambiados()
        objetivo = []
        for ruta in rutas:
            modulo = c.modulo_de(ruta, lista)
            if modulo is not None and modulo not in objetivo:
                objetivo.append(modulo)
        if not objetivo:
            print("✅ verify: no hay cambios en los módulos configurados.")
            return 0
        alcance = "staging" if args.staged else "cambios"
    else:
        objetivo, alcance = lista, "todos"

    ok, fallo = True, None
    for modulo in objetivo:
        ok, fallo = verificar_modulo(modulo, args)
        if not ok:
            break
    c.guardar_estado("ultimo-check.json", {
        "fecha": c.ahora().isoformat(), "ok": ok, "alcance": alcance,
        "modulos": [m["name"] for m in objetivo], "fallo": fallo,
    })
    if not ok:
        print("🚫 Verificación detenida: corrige ese paso antes de continuar.")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
