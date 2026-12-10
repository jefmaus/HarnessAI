#!/usr/bin/env python3
"""
Estado del proyecto en pocas líneas: spec activa y sus tareas, último check, cambios
sin commitear, rama, módulos, hooks y avisos de integridad.

El agente lo ejecuta al iniciar cada sesión en lugar de leer varios archivos, y sirve
para retomar el trabajo aunque se cambie de agente. También es útil para el usuario.

Uso:
    python harness/scripts/status.py
"""
from __future__ import annotations

import datetime as _dt
import os
import sys
from pathlib import Path

sys.dont_write_bytecode = True  # no crear __pycache__ dentro de harness/scripts
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _comun as c  # noqa: E402

MAX_ARCHIVOS = 5


def _hace(fecha_iso: str) -> str:
    try:
        momento = _dt.datetime.fromisoformat(fecha_iso)
    except (TypeError, ValueError):
        return str(fecha_iso)
    segundos = (c.ahora() - momento).total_seconds()
    if segundos < 60:
        return "hace segundos"
    if segundos < 3600:
        return f"hace {int(segundos // 60)} min"
    if segundos < 86400:
        return f"hace {int(segundos // 3600)} h"
    return f"el {momento.date().isoformat()}"


def linea_spec(avisos: list) -> str:
    try:
        activa = c.spec_activa()
    except c.ErrorIntegridad as e:
        avisos.append(f"⚠️ {e}")
        return "⚠️ estado inválido (ver avisos)"
    en_backlog = len(c.specs_en(c.BACKLOG_DIR))
    if activa is None:
        return f"ninguna · backlog: {en_backlog}"
    texto = c.leer_texto(activa)[0]
    lista = c.tareas(texto)
    hechas = sum(1 for t in lista if t["estado"] == "x")
    en_curso = next((t for t in lista if t["estado"] == "-"), None)
    siguiente = next((t for t in lista if t["estado"] == " "), None)
    if en_curso:
        detalle = f"en curso: {en_curso['texto']}"
    elif siguiente:
        detalle = f"siguiente: {siguiente['texto']}"
    elif lista:
        detalle = "todas completas: falta el cierre (finish-feature.py)"
    else:
        detalle = "sin tareas"
    if lista and not c.fecha_tareas_aprobadas(texto):
        avisos.append("⚠️ La spec activa no tiene 'Tareas aprobadas': no se activó con activate-spec.py.")
    return f"{activa.stem} · {hechas}/{len(lista)} tareas · {detalle}"


def linea_check() -> str:
    estado = c.leer_estado("ultimo-check.json")
    if not estado:
        return "sin datos (python harness/scripts/verify.py)"
    cuando = _hace(estado.get("fecha", ""))
    if estado.get("ok"):
        if estado.get("alcance") == "archivo":
            alcance = estado.get("archivo", "un archivo")
        else:
            alcance = ", ".join(estado.get("modulos", [])) or "sin módulos"
        return f"✅ OK {cuando} ({alcance})"
    return f"❌ falló {estado.get('fallo') or 'la verificación'} {cuando}"


def linea_cambios() -> str:
    cambios = c.archivos_cambiados()
    if not cambios:
        return "ninguno"
    visibles = ", ".join(cambios[:MAX_ARCHIVOS])
    resto = len(cambios) - MAX_ARCHIVOS
    return f"{len(cambios)} archivo(s): {visibles}" + (f" (+{resto} más)" if resto > 0 else "")


def linea_rama() -> str:
    rama = c.git("rev-parse", "--abbrev-ref", "HEAD").stdout.strip()
    if not rama or rama == "HEAD":
        simbolica = c.git("symbolic-ref", "--short", "-q", "HEAD").stdout.strip()
        return simbolica or "HEAD desacoplado"
    return rama


def linea_modulos(avisos: list) -> str:
    try:
        config = c.cargar_config()
        if not c.esta_configurado(config):
            avisos.append("⚠️ Arnés sin configurar: sigue harness/flujos/setup.md con el agente.")
            return "—"
        lista = c.modulos(config)
    except c.ErrorConfig as e:
        avisos.append(f"⚠️ config.json: {e}")
        return "—"
    if not lista:
        return "ninguno registrado"
    partes = []
    for modulo in lista:
        detalle = f"tests: {modulo['strategy']}" if modulo["strategy"] in c.CON_TESTS else "sin tests"
        partes.append(f"{modulo['name']} ({detalle})")
    return " · ".join(partes)


def linea_agentes() -> str:
    try:
        agentes = c.cargar_config().get("agents")
    except c.ErrorConfig:
        return "—"
    if not isinstance(agentes, dict):
        return "sin elegir (setup-agents.py)"
    principal = agentes.get("principal")
    adicionales = [a for a in agentes.get("adicionales") or [] if a != principal]
    if not principal:
        return "modo agnóstico (solo AGENTS.md y hooks)"
    return " · ".join([f"{principal} (principal)"] + adicionales)


def linea_hooks() -> str:
    valor = c.git("config", "--get", "core.hooksPath").stdout.strip().replace("\\", "/").rstrip("/")
    if valor != c.HOOKS_PATH:
        return "⚠️ inactivos: el usuario debe ejecutar python harness/scripts/setup-agents.py"
    carpeta = c.ROOT_DIR / c.HOOKS_PATH
    if not carpeta.is_dir():
        return f"⚠️ falta la carpeta {c.HOOKS_PATH}"
    if os.name != "nt":
        sin_permiso = sorted(p.name for p in carpeta.iterdir() if p.is_file() and not os.access(p, os.X_OK))
        if sin_permiso:
            return f"⚠️ sin permiso de ejecución ({', '.join(sin_permiso)}): chmod +x {c.HOOKS_PATH}/*"
    return "✅ activos"


def commits_sin_confirmar(limite: int = 200) -> list:
    """Commits sin 'Spec:' ni 'Cambio-Menor:' posteriores al primer commit que sí los tiene."""
    resultado = c.git("log", "--no-merges", f"-n{limite}", "--format=%h%x1f%(trailers:only,unfold)%x1e")
    if resultado.returncode != 0:
        return []
    registros = []
    for bloque in resultado.stdout.split("\x1e"):
        bloque = bloque.strip("\n")
        if not bloque:
            continue
        corto, _, trailers = bloque.partition("\x1f")
        confirmado = any(l.startswith(("Spec:", "Cambio-Menor:")) for l in trailers.splitlines())
        registros.append((corto.strip(), confirmado))
    indices = [i for i, (_, confirmado) in enumerate(registros) if confirmado]
    if not indices:
        return []
    return [corto for corto, confirmado in registros[:max(indices)] if not confirmado]


def main(argv=None) -> int:
    c.configurar_consola()
    avisos = []
    if not c.es_repo_git():
        print("⚠️ Esta carpeta no es un repositorio git: el arnés necesita git para funcionar.")
        return 1
    filas = [
        ("Spec activa", linea_spec(avisos)),
        ("Último check", linea_check()),
        ("Sin commit", linea_cambios()),
        ("Rama", linea_rama()),
        ("Módulos", linea_modulos(avisos)),
        ("Agentes", linea_agentes()),
        ("Hooks", linea_hooks()),
    ]
    sin_confirmar = commits_sin_confirmar()
    if sin_confirmar:
        avisos.append(
            f"⚠️ {len(sin_confirmar)} commit(s) sin confirmación del arnés (¿se saltaron los hooks?): "
            + ", ".join(sin_confirmar[:MAX_ARCHIVOS])
        )
    for etiqueta, valor in filas:
        print(f"{etiqueta + ':':<14}{valor}")
    for aviso in avisos:
        print(aviso)
    return 0


if __name__ == "__main__":
    sys.exit(main())
