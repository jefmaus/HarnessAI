#!/usr/bin/env python3
"""
Elige los agentes de IA del proyecto, instala sus adaptadores y activa los hooks de git.

Uso:
    python harness/scripts/setup-agents.py                                       (pregunta en la terminal)
    python harness/scripts/setup-agents.py --principal claude --adicionales codex,gemini
    python harness/scripts/setup-agents.py --ninguno                             (modo agnóstico: solo hooks)

Agentes: claude, codex, opencode, gemini y antigravity.
Se puede volver a ejecutar: agrega lo que falte y nunca borra lo que ya tengas.
Repítelo después de cada git clone: la activación de los hooks no viaja con el repositorio.
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import stat
import subprocess
import sys
from pathlib import Path

sys.dont_write_bytecode = True  # no crear __pycache__ dentro de harness/scripts
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _comun as c  # noqa: E402

ETIQUETA = "SETUP-AGENTS"
AGENTES = ("claude", "codex", "opencode", "gemini", "antigravity")
# Reglas por agente. Viven aquí para no dejar carpetas de plantillas en el proyecto:
# solo se escribe en disco lo del agente que elijas.
PLANTILLAS = {
    "claude": """\
{
  "permissions": {
    "ask": [
      "Bash(git commit *)"
    ],
    "deny": [
      "Bash(git push *)",
      "Bash(git -c *)",
      "Bash(git config *)",
      "Bash(git merge *)",
      "Bash(git rebase *)",
      "Bash(git revert *)",
      "Bash(git cherry-pick *)",
      "Edit(./harness/specs/done/**)",
      "Edit(./harness/.githooks/**)",
      "Edit(./harness/scripts/**)"
    ],
    "allow": [
      "Bash(python harness/scripts/status.py)",
      "Bash(python3 harness/scripts/status.py)",
      "Bash(python harness/scripts/verify.py *)",
      "Bash(python3 harness/scripts/verify.py *)",
      "Bash(python harness/scripts/adr.py *)",
      "Bash(python3 harness/scripts/adr.py *)",
      "Bash(python harness/scripts/new-spec.py *)",
      "Bash(python3 harness/scripts/new-spec.py *)",
      "Bash(python harness/scripts/deactivate-spec.py)",
      "Bash(python3 harness/scripts/deactivate-spec.py)"
    ]
  }
}
""",
    "codex": """\
# HarnessAI: reglas de comandos para Codex.
# Codex carga las reglas de .codex/rules/ solo si marcas como confiable la carpeta .codex/ del proyecto.

prefix_rule(
    pattern = ["git", "commit"],
    decision = "prompt",
    justification = "HarnessAI: los commits los confirma el usuario en su terminal.",
)

prefix_rule(
    pattern = ["git", "push"],
    decision = "forbidden",
    justification = "HarnessAI: el push lo hace el usuario.",
)

prefix_rule(
    pattern = ["git", "-c"],
    decision = "forbidden",
    justification = "HarnessAI: no se cambia la configuración de git, que podría desactivar los hooks.",
)

prefix_rule(
    pattern = ["git", "config"],
    decision = "forbidden",
    justification = "HarnessAI: no se cambia la configuración de git, que podría desactivar los hooks.",
)

prefix_rule(
    pattern = ["git", "merge"],
    decision = "forbidden",
    justification = "HarnessAI: las operaciones de historial las hace el usuario.",
)

prefix_rule(
    pattern = ["git", "rebase"],
    decision = "forbidden",
    justification = "HarnessAI: las operaciones de historial las hace el usuario.",
)

prefix_rule(
    pattern = ["git", "revert"],
    decision = "forbidden",
    justification = "HarnessAI: las operaciones de historial las hace el usuario.",
)

prefix_rule(
    pattern = ["git", "cherry-pick"],
    decision = "forbidden",
    justification = "HarnessAI: las operaciones de historial las hace el usuario.",
)
""",
    "opencode": """\
{
  "$schema": "https://opencode.ai/config.json",
  "permission": {
    "bash": {
      "git commit": "ask",
      "git commit *": "ask",
      "git push": "deny",
      "git push *": "deny",
      "git -c *": "deny",
      "git config *": "deny",
      "git merge *": "deny",
      "git rebase *": "deny",
      "git revert *": "deny",
      "git cherry-pick *": "deny"
    },
    "edit": {
      "harness/specs/done/*": "deny",
      "harness/.githooks/*": "deny",
      "harness/scripts/*": "deny"
    }
  }
}
""",
    "gemini": """\
{
  "context": {
    "fileName": ["AGENTS.md", "GEMINI.md"]
  }
}
""",
    "gemini-usuario": """\
# HarnessAI: políticas de comandos para Gemini CLI.
# Gemini CLI ignora hoy las políticas a nivel de proyecto, así que van en tu carpeta de usuario
# y aplican a todos tus proyectos. Si las quieres, guarda este archivo como:
#     ~/.gemini/policies/harness.toml

[[rule]]
toolName = "run_shell_command"
commandPrefix = "git commit"
decision = "ask_user"
priority = 100

[[rule]]
toolName = "run_shell_command"
commandPrefix = ["git push", "git -c", "git config", "git merge", "git rebase", "git revert", "git cherry-pick"]
decision = "deny"
priority = 100
denyMessage = "HarnessAI: estas operaciones de git las hace el usuario."
""",
    "antigravity-usuario": """\
{
  "permissions": {
    "ask": ["command(git commit)"],
    "deny": [
      "command(git push)",
      "command(git -c)",
      "command(git config)",
      "command(git merge)",
      "command(git rebase)",
      "command(git revert)",
      "command(git cherry-pick)"
    ]
  }
}
""",
}


# ---------------------------------------------------------------------------
# Archivos
# ---------------------------------------------------------------------------

def fusionar(base: dict, extra: dict) -> list:
    """Agrega a 'base' lo que falte de 'extra' sin pisar valores existentes. Devuelve los conflictos."""
    conflictos = []

    def _fusionar(destino, origen, ruta):
        for clave, valor in origen.items():
            if clave not in destino:
                destino[clave] = copy.deepcopy(valor)
            elif isinstance(destino[clave], dict) and isinstance(valor, dict):
                _fusionar(destino[clave], valor, ruta + [clave])
            elif isinstance(destino[clave], list) and isinstance(valor, list):
                for elemento in valor:
                    if elemento not in destino[clave]:
                        destino[clave].append(copy.deepcopy(elemento))
            elif destino[clave] != valor:
                conflictos.append(".".join(ruta + [clave]))

    _fusionar(base, extra, [])
    return conflictos


def _escribir_json(destino: Path, datos: dict) -> None:
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(json.dumps(datos, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def instalar_json(destino: Path, plantilla: str, preparar=None) -> list:
    extra = json.loads(PLANTILLAS[plantilla])
    if not destino.exists():
        _escribir_json(destino, extra)
        return [f"✅ {c.rel(destino)} creado."]
    try:
        actual = json.loads(destino.read_text(encoding="utf-8-sig"))
    except ValueError:
        actual = None
    if not isinstance(actual, dict):
        return [
            f"⚠️ {c.rel(destino)} no es JSON válido (¿tiene comentarios?) y no se modificó.",
            "   Agrega a mano estas reglas:",
            PLANTILLAS[plantilla],
        ]
    if preparar:
        preparar(actual)
    antes = json.dumps(actual, sort_keys=True)
    conflictos = fusionar(actual, extra)
    if json.dumps(actual, sort_keys=True) == antes:
        mensajes = [f"✅ {c.rel(destino)} ya tenía las reglas del arnés."]
    else:
        _escribir_json(destino, actual)
        mensajes = [f"✅ {c.rel(destino)}: reglas del arnés agregadas, se conservaron las tuyas."]
    for conflicto in conflictos:
        mensajes.append(f"   ⚠️ '{conflicto}' ya tenía otro valor; se respetó el tuyo.")
    return mensajes


def instalar_archivo(destino: Path, plantilla: str) -> list:
    contenido = PLANTILLAS[plantilla] + "\n"
    if not destino.exists():
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_text(contenido, encoding="utf-8")
        return [f"✅ {c.rel(destino)} creado."]
    if destino.read_text(encoding="utf-8") == contenido:
        return [f"✅ {c.rel(destino)} ya estaba instalado."]
    return [f"⚠️ {c.rel(destino)} ya existe con otro contenido y no se modificó. Reglas del arnés:", PLANTILLAS[plantilla]]


def _si(pregunta: str) -> bool:
    try:
        return c.normalizar(input(pregunta)) in c.RESPUESTAS_SI
    except EOFError:
        return False


# ---------------------------------------------------------------------------
# Agentes
# ---------------------------------------------------------------------------

def instalar_claude(interactivo: bool) -> list:
    mensajes = instalar_json(c.ROOT_DIR / ".claude" / "settings.json", "claude")
    for ruta in (c.ROOT_DIR / "CLAUDE.md", c.ROOT_DIR / ".claude" / "CLAUDE.md"):
        if not ruta.exists():
            continue
        texto, salto = c.leer_texto(ruta)
        if "@AGENTS.md" in texto:
            mensajes.append(f"✅ {c.rel(ruta)} ya importa AGENTS.md.")
        elif interactivo and _si(f"Existe {c.rel(ruta)} y Claude Code lo lee en lugar de AGENTS.md. ¿Agrego la línea @AGENTS.md al final? (s/n) "):
            c.escribir_texto(ruta, texto.rstrip("\n") + "\n\n@AGENTS.md\n", salto)
            mensajes.append(f"✅ {c.rel(ruta)} ahora importa AGENTS.md.")
        else:
            mensajes.append(
                f"⚠️ Existe {c.rel(ruta)}: Claude Code lo lee en lugar de AGENTS.md. "
                "Agrégale la línea @AGENTS.md para que cargue las instrucciones del arnés."
            )
    return mensajes


def instalar_codex(interactivo: bool) -> list:
    mensajes = instalar_archivo(c.ROOT_DIR / ".codex" / "rules" / "harness.rules", "codex")
    mensajes.append("   Codex lee AGENTS.md por su cuenta. Para que cargue estas reglas, marca como confiable la carpeta .codex/ del proyecto.")
    return mensajes


def instalar_opencode(interactivo: bool) -> list:
    if (c.ROOT_DIR / "opencode.jsonc").exists() and not (c.ROOT_DIR / "opencode.json").exists():
        return [
            "⚠️ El proyecto usa opencode.jsonc y no se modificó.",
            "   Agrega a mano estas reglas:",
            PLANTILLAS["opencode"],
        ]
    mensajes = instalar_json(c.ROOT_DIR / "opencode.json", "opencode")
    mensajes.append("   OpenCode lee AGENTS.md por su cuenta.")
    return mensajes


def _archivos_de_contexto_como_lista(datos: dict) -> None:
    contexto = datos.get("context")
    if isinstance(contexto, dict) and isinstance(contexto.get("fileName"), str):
        contexto["fileName"] = [contexto["fileName"]]


def instalar_gemini(interactivo: bool) -> list:
    mensajes = instalar_json(
        c.ROOT_DIR / ".gemini" / "settings.json", "gemini",
        preparar=_archivos_de_contexto_como_lista,
    )
    mensajes.append("   Gemini CLI solo acepta permisos a nivel de usuario. Si los quieres, guarda esto en ~/.gemini/policies/harness.toml:")
    mensajes.append(PLANTILLAS["gemini-usuario"])
    return mensajes


def instalar_antigravity(interactivo: bool) -> list:
    return [
        "✅ Antigravity lee AGENTS.md por su cuenta: no necesita archivos en el proyecto.",
        "   Sus permisos solo existen a nivel de usuario. Si los quieres, agrega esto en",
        "   ~/.gemini/antigravity-cli/settings.json (CLI) o en la configuración de permisos de la app:",
        PLANTILLAS["antigravity-usuario"],
    ]


INSTALADORES = {
    "claude": instalar_claude,
    "codex": instalar_codex,
    "opencode": instalar_opencode,
    "gemini": instalar_gemini,
    "antigravity": instalar_antigravity,
}


# ---------------------------------------------------------------------------
# Hooks y configuración
# ---------------------------------------------------------------------------

def activar_hooks():
    resultado = c.git("config", "core.hooksPath", c.HOOKS_PATH)
    if resultado.returncode != 0:
        return [f"❌ No se pudieron activar los hooks: {resultado.stderr.strip()}"], False
    if os.name != "nt":
        for hook in (c.ROOT_DIR / c.HOOKS_PATH).iterdir():
            if hook.is_file():
                hook.chmod(hook.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return [f"✅ Hooks activos: core.hooksPath = {c.HOOKS_PATH}"], True


def guardar_agentes(principal, adicionales: list) -> list:
    try:
        datos = c.cargar_config()
    except c.ErrorConfig:
        if c.CONFIG_FILE.exists():
            return ["⚠️ harness/config.json no es válido: no se guardó la elección de agentes."]
        datos = {"configured": False, "modules": []}
    datos["agents"] = {"principal": principal, "adicionales": adicionales}
    _escribir_json(c.CONFIG_FILE, datos)
    return []


def _validar(nombres: list) -> list:
    desconocidos = [n for n in nombres if n not in AGENTES]
    if desconocidos:
        c.fallar(ETIQUETA, f"agente desconocido: {', '.join(desconocidos)}. Opciones: {', '.join(AGENTES)}.", 2)
    return nombres


def _lista(texto: str) -> list:
    return [c.normalizar(n) for n in (texto or "").replace(" ", ",").split(",") if n.strip()]


def preguntar_agentes():
    print(f"Agentes disponibles: {', '.join(AGENTES)}")
    for _ in range(3):
        principal = c.normalizar(input("¿Agente principal? (nombre, o 'ninguno' para el modo agnóstico): "))
        if principal in ("", "ninguno", "none"):
            return None, []
        if principal in AGENTES:
            break
        print(f"   '{principal}' no es una opción. Opciones: {', '.join(AGENTES)}.")
    else:
        c.fallar(ETIQUETA, "no se eligió un agente válido.", 2)
    for _ in range(3):
        adicionales = _lista(input("¿Agentes adicionales? (separados por coma, o Enter si ninguno): "))
        invalidos = [n for n in adicionales if n not in AGENTES]
        if not invalidos:
            return principal, adicionales
        print(f"   No son opciones: {', '.join(invalidos)}.")
    c.fallar(ETIQUETA, "no se eligieron agentes adicionales válidos.", 2)


def main(argv=None) -> int:
    c.configurar_consola()
    parser = argparse.ArgumentParser(prog="setup-agents.py", description="Adaptadores por agente y activación de los hooks.")
    parser.add_argument("--principal", help=f"agente principal ({', '.join(AGENTES)})")
    parser.add_argument("--adicionales", default="", help="agentes adicionales, separados por coma")
    parser.add_argument("--ninguno", action="store_true", help="modo agnóstico: solo AGENTS.md y los hooks")
    args = parser.parse_args(argv)

    if not c.es_repo_git():
        c.fallar(ETIQUETA, "ejecútalo dentro de un repositorio git, desde su raíz.", 2)

    interactivo = False
    if args.ninguno:
        principal, adicionales = None, []
    elif args.principal or args.adicionales:
        if not args.principal:
            c.fallar(ETIQUETA, "indica también --principal.", 2)
        principal = _validar([c.normalizar(args.principal)])[0]
        adicionales = _validar(_lista(args.adicionales))
    elif sys.stdin.isatty():
        interactivo = True
        principal, adicionales = preguntar_agentes()
    else:
        c.fallar(ETIQUETA, "sin terminal interactiva: usa --principal y --adicionales, o --ninguno.", 2)

    seleccion = []
    for agente in ([principal] if principal else []) + adicionales:
        if agente not in seleccion:
            seleccion.append(agente)
    adicionales = [a for a in seleccion if a != principal]

    for agente in seleccion:
        print(f"── {agente} ──")
        for mensaje in INSTALADORES[agente](interactivo):
            print(mensaje)
    print("── git ──")
    mensajes, ok = activar_hooks()
    for mensaje in mensajes + guardar_agentes(principal, adicionales):
        print(mensaje)
    if not seleccion:
        print("ℹ️ Modo agnóstico: cualquier agente que lea AGENTS.md funciona; la protección la dan los hooks.")
    print()
    subprocess.run([sys.executable, str(c.SCRIPTS_DIR / "status.py")], cwd=str(c.ROOT_DIR))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
