#!/usr/bin/env python3
"""
wsc-lineup - Fase 0: sonda de pantalla.

Responde tres preguntas antes de escribir una linea de logica de optimizacion:

  1. El telefono habla con adb? (y con que version de Android / resolucion)
  2. `screencap` devuelve la imagen real del juego, o un PNG negro?
     -> si es negro, el juego usa FLAG_SECURE y toda la via adb muere.
  3. El flag FLAG_SECURE (0x2000) aparece declarado en la ventana del juego?

Solo stdlib de Python 3 + el binario `adb`. No necesita root, ni pip, ni el APK.

Subcomandos:
  selftest          valida el analizador de frames con imagenes sinteticas (no toca adb)
  check             corre la sonda completa contra el telefono conectado
  analyze <file>    analiza un frame crudo ya capturado (.raw)
  apk               saca el APK instalado del telefono (paso siguiente del plan)

Ejemplos:
  python3 agent/probe.py selftest
  python3 agent/probe.py check
  python3 agent/probe.py check --pkg com.otro.paquete --no-restore
  adb exec-out screencap > build/shot.raw && python3 agent/probe.py analyze build/shot.raw
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import time

# --- constantes del proyecto -------------------------------------------------

# World Soccer Champs (Monkey I-Brow Studios). Confirmado en dispositivo el 2026-12-03:
# SM-S901E (Galaxy S22), Android 16 / SDK 36, 1080x2340, juego en landscape (2340x1080),
# actividad org.cocos2dx.cpp.AppActivity -> motor Cocos2d-x, NO Unity.
DEFAULT_PKG = "com.monkeyibrow.worldsoccerchamps"

FLAG_SECURE = 0x00002000
DARK = 8            # canal RGB <= 8 cuenta como "negro"
SECURE_FRAC = 0.97  # un frame capturado de una ventana segura es ~100% negro
VISIBLE_FRAC = 0.60  # por debajo de esto hay imagen real

RAW_FORMATS = {1: ("RGBA_8888", 4), 2: ("RGBX_8888", 4), 3: ("RGB_888", 3), 4: ("RGB_565", 2)}

ADB_CANDIDATES = [
    os.environ.get("ADB"),
    shutil.which("adb"),
    os.path.expanduser("~/.hermes/tools/platform-tools/adb"),
    os.path.expanduser("~/platform-tools/adb"),
    "/usr/local/platform-tools/adb",
    "/opt/platform-tools/adb",
]


# --- adb ---------------------------------------------------------------------


def find_adb() -> str:
    for c in ADB_CANDIDATES:
        if c and os.access(c, os.X_OK):
            return c
    sys.exit(
        "No encontre el binario `adb`.\n"
        "  - Se instala sin root bajando platform-tools:\n"
        "    https://developer.android.com/tools/releases/platform-tools\n"
        "  - O defini ADB=/ruta/al/adb\n"
        "  - En Debian/Ubuntu con sudo: apt install adb"
    )


def run_text(cmd: list[str], timeout: int = 60) -> tuple[int, str, str]:
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    return p.returncode, (p.stdout or ""), (p.stderr or "")


def run_bytes(cmd: list[str], timeout: int = 120) -> tuple[int, bytes]:
    p = subprocess.run(cmd, capture_output=True, timeout=timeout)
    return p.returncode, (p.stdout or b"")


def adb_shell(adb: str, serial: str | None, *args: str, timeout: int = 60) -> tuple[int, str, str]:
    cmd = [adb] + (["-s", serial] if serial else []) + ["shell", *args]
    rc, out, err = run_text(cmd, timeout=timeout)
    return rc, out.strip(), err.strip()


# --- frames crudos -----------------------------------------------------------


def parse_raw(buf: bytes, step_target: int = 250_000) -> dict:
    """Analiza un frame crudo de `screencap` (sin -p).

    Layout: uint32 LE width, uint32 LE height, uint32 LE format, pixeles.
    Devuelve estadisticas: fraccion de pixeles negros, luma media, color modal.
    """
    if len(buf) < 12:
        raise ValueError(f"frame demasiado corto: {len(buf)} bytes (minimo 12 de header)")

    w, h, fmt = struct.unpack("<III", buf[:12])
    if fmt not in RAW_FORMATS:
        raise ValueError(f"formato de pixel desconocido: {fmt} (esperaba {list(RAW_FORMATS)})")
    name, bpp = RAW_FORMATS[fmt]
    if w == 0 or h == 0 or w > 20000 or h > 20000:
        raise ValueError(f"dimensiones absurdas: {w}x{h} (header corrupto o screenrecord?)")

    expected = w * h * bpp
    pix = buf[12:]
    if len(pix) < expected:
        raise ValueError(f"frame truncado: {len(pix)} de {expected} bytes de pixeles ({w}x{h} {name})")
    pix = pix[:expected]

    total = w * h
    step = max(1, total // step_target)
    counts: dict[int, int] = {}
    dark = 0
    luma_sum = 0
    n = 0

    for i in range(0, total, step):
        o = i * bpp
        if bpp == 4:
            r, g, b = pix[o], pix[o + 1], pix[o + 2]
        elif bpp == 3:
            r, g, b = pix[o], pix[o + 1], pix[o + 2]
        else:  # RGB_565
            v = pix[o] | (pix[o + 1] << 8)
            r = ((v >> 11) & 0x1F) * 255 // 31
            g = ((v >> 5) & 0x3F) * 255 // 63
            b = (v & 0x1F) * 255 // 31
        if r <= DARK and g <= DARK and b <= DARK:
            dark += 1
        luma_sum += (r * 299 + g * 587 + b * 114) // 1000
        key = (r << 16) | (g << 8) | b
        counts[key] = counts.get(key, 0) + 1
        n += 1

    modal_key, modal_n = max(counts.items(), key=lambda kv: kv[1])
    return {
        "width": w,
        "height": h,
        "pixel_format": name,
        "sampled_pixels": n,
        "dark_fraction": round(dark / n, 4),
        "mean_luma": round(luma_sum / n, 2),
        "modal_color": "#%06x" % modal_key,
        "modal_fraction": round(modal_n / n, 4),
        "distinct_colors": len(counts),
    }


def capture_raw(adb: str, serial: str | None, attempts: int = 3) -> bytes:
    """Captura con reintentos: `screencap` devuelve rc=255 y 0 bytes de vez en cuando
    (pantalla bloqueandose, SurfaceFlinger ocupado, transicion de actividad)."""
    cmd = [adb] + (["-s", serial] if serial else []) + ["exec-out", "screencap"]
    last = (0, 0)
    for i in range(attempts):
        rc, data = run_bytes(cmd)
        if rc == 0 and data and len(data) > 12:
            return data
        last = (rc, len(data or b""))
        if i < attempts - 1:
            time.sleep(0.8)
    raise RuntimeError(
        f"`adb exec-out screencap` fallo {attempts} veces (ultimo: rc={last[0]}, {last[1]} bytes). "
        "Suele ser pantalla apagada/bloqueada, o el telefono ocupado en una transicion.")


def maybe_png(raw_path: str, stats: dict) -> str | None:
    """Convierte el frame a PNG si hay PIL. Solo para que el humano lo mire."""
    try:
        from PIL import Image  # type: ignore
    except Exception:
        return None
    try:
        w, h = stats["width"], stats["height"]
        bpp = RAW_FORMATS[[k for k, v in RAW_FORMATS.items() if v[0] == stats["pixel_format"]][0]][1]
        with open(raw_path, "rb") as f:
            buf = f.read()
        img = Image.frombytes("RGBA" if bpp == 4 else "RGB", (w, h), buf[12:12 + w * h * bpp])
        out = raw_path[:-4] + ".png"
        img.save(out)
        return out
    except Exception:
        return None


# --- dumpsys -----------------------------------------------------------------


def focused_window(adb: str, serial: str | None) -> str | None:
    rc, out, _ = adb_shell(adb, serial, "dumpsys", "window", timeout=90)
    if rc != 0:
        return None
    for pat in (r"mCurrentFocus=Window\{[0-9a-f]+\s+u0\s+([^\s}]+)",
                r"mFocusedApp=ActivityRecord\{[0-9a-f]+\s+u0\s+([^\s}]+)"):
        m = re.search(pat, out)
        if m:
            return m.group(1)
    return None


def secure_windows(adb: str, serial: str | None) -> list[dict]:
    """Busca FLAG_SECURE en las ventanas. Devuelve lo que encuentre, con evidencia.

    Dos sintaxis segun version de Android:
      - flags por nombre: aparece el token SECURE en `fl=...`
      - flags en hex:      `fl=0x...` con el bit 0x2000 encendido
    """
    rc, out, _ = adb_shell(adb, serial, "dumpsys", "window", timeout=90)
    if rc != 0:
        return []
    found = []
    current = "?"
    for line in out.splitlines():
        s = line.strip()
        if s.startswith("Window #"):
            current = s[:110]
        hexm = re.search(r"fl=0x([0-9a-fA-F]+)", s)
        name_hit = re.search(r"fl=.*\bSECURE\b", s)
        if (hexm and int(hexm.group(1), 16) & FLAG_SECURE) or name_hit:
            found.append({"window": current, "evidence": s[:160]})
    return found


# --- subcomandos -------------------------------------------------------------


def decide(game: dict | None, launcher: dict | None) -> tuple[str, str]:
    """Veredicto a partir de los dos frames. Puro, sin adb: se puede testear."""
    if not game:
        return "inconcluso", "no hay captura del juego"
    if game["dark_fraction"] >= SECURE_FRAC:
        if launcher and launcher["dark_fraction"] <= VISIBLE_FRAC:
            return "FLAG_SECURE probable", (
                f"el juego dio {game['dark_fraction']*100:.1f}% negro y el launcher "
                f"{launcher['dark_fraction']*100:.1f}%: la ventana del juego se esta censurando")
        if launcher and launcher["dark_fraction"] >= SECURE_FRAC:
            return "pantalla apagada o bloqueada", (
                "las dos capturas salieron negras: desbloquea el telefono y repeti")
        return "juego negro, sin control", (
            "falta la captura del launcher para descartar que la pantalla este apagada")
    if game["dark_fraction"] <= VISIBLE_FRAC:
        return "capturable", (
            f"el juego se capturo con imagen real ({game['dark_fraction']*100:.1f}% negro, "
            f"{game['distinct_colors']} colores): la via adb es viable")
    return "inconcluso", (
        f"fraccion negra intermedia ({game['dark_fraction']*100:.1f}%): pantalla de carga o negro parcial?")


def cmd_check(args) -> int:
    adb = find_adb()
    print(f"adb: {adb}")
    rc, out, err = run_text([adb, "version"])
    print("   " + (out.splitlines()[0] if out else err.splitlines()[0] if err else "sin version"))

    rc, out, err = run_text([adb, "devices", "-l"])
    lines = [l for l in out.splitlines()[1:] if l.strip() and "daemon" not in l.lower()]
    if not lines:
        print("\nNo hay ningun dispositivo conectado.")
        print("Checklist en el telefono:")
        print("  1. Ajustes > Acerca del telefono > tocar 'Numero de compilacion' 7 veces (opciones de desarrollador)")
        print("  2. Ajustes > Sistema > Opciones de desarrollador > Depuracion USB: ON")
        print("  3. Enchufar por USB y elegir 'Transferencia de archivos' (no 'solo carga')")
        print("  4. Aceptar el dialogo 'Permitir depuracion USB?' con la huella de esta PC")
        print("  5. Verificar con: adb devices")
        return 2

    serial = args.serial or None
    for l in lines:
        parts = l.split()
        if args.serial and parts[0] != args.serial:
            continue
        if len(parts) >= 2 and parts[1] == "device":
            serial = parts[0]
            print(f"   dispositivo: {' '.join(parts)}")
            break
        if len(parts) >= 2 and parts[1] == "unauthorized":
            print(f"\nDispositivo {parts[0]} sin autorizar: acepta el dialogo en la pantalla del telefono.")
            return 2
        if len(parts) >= 2 and parts[1] == "offline":
            print(f"\nDispositivo {parts[0]} offline: reconecta el cable / `adb kill-server`.")
            return 2
    if not serial:
        print("\nNingun dispositivo en estado 'device'.")
        return 2

    # datos basicos del equipo
    info = {}
    for prop in ("ro.product.model", "ro.build.version.release", "ro.build.version.sdk"):
        _, val, _ = adb_shell(adb, serial, "getprop", prop)
        info[prop] = val
    _, size, _ = adb_shell(adb, serial, "wm", "size")
    _, density, _ = adb_shell(adb, serial, "wm", "density")
    pkg = args.pkg or DEFAULT_PKG
    _, pkgs, _ = adb_shell(adb, serial, "pm", "list", "packages")
    installed = any(l.strip() == f"package:{pkg}" for l in pkgs.splitlines())

    print("\n--- dispositivo ---")
    print(f"  modelo    : {info.get('ro.product.model', '?')}")
    print(f"  android   : {info.get('ro.build.version.release', '?')} (SDK {info.get('ro.build.version.sdk', '?')})")
    print(f"  pantalla  : {size.replace(chr(10), ' ')}  {density.replace(chr(10), ' ')}")
    print(f"  paquete   : {pkg} -> {'instalado' if installed else 'NO instalado (revisa el nombre)'}")

    # chequeo estatico
    sec = secure_windows(adb, serial)
    print("\n--- FLAG_SECURE declarado en dumpsys (informativo) ---")
    if sec:
        for w in sec[:12]:
            print(f"  ! {w['window']}")
            print(f"      {w['evidence']}")
    else:
        print("  no aparece el bit 0x2000 ni el token SECURE en ninguna ventana")
        print("  (ojo: varias versiones de Android no lo imprimen; no es prueba de nada por si solo)")

    # chequeo empirico
    focus = focused_window(adb, serial)
    print(f"\n--- ventana en foco: {focus or 'no determinada'} ---")
    if focus and not focus.startswith(pkg) and not args.any_app:
        print(f"  El juego no esta en primer plano. Abri {pkg} en el telefono y volve a correr.")
        print("  (o usa --any-app para medir lo que este en pantalla ahora)")
        return 3

    os.makedirs("build", exist_ok=True)
    shots = {}

    def shot(tag: str) -> dict | None:
        try:
            raw = capture_raw(adb, serial)
        except Exception as e:
            print(f"  [{tag}] fallo la captura: {e}")
            return None
        path = os.path.join("build", f"frame_{tag}.raw")
        with open(path, "wb") as f:
            f.write(raw)
        try:
            st = parse_raw(raw)
        except ValueError as e:
            print(f"  [{tag}] frame ilegible: {e}")
            return None
        png = maybe_png(path, st)
        st["file"] = path
        st["png"] = png
        print(f"  [{tag}] {st['width']}x{st['height']} {st['pixel_format']}  "
              f"negro={st['dark_fraction']*100:.1f}%  luma={st['mean_luma']}  "
              f"color modal={st['modal_color']} ({st['modal_fraction']*100:.1f}%)")
        if png:
            print(f"        -> {png}")
        return st

    print("\n--- captura con el juego en pantalla ---")
    time.sleep(0.6)
    shots["game"] = shot("game")

    if not args.no_launcher:
        print("\n--- captura del launcher (control: pantalla sabida NO segura) ---")
        adb_shell(adb, serial, "input", "keyevent", "KEYCODE_HOME")
        time.sleep(args.settle)
        shots["launcher"] = shot("launcher")
        if not args.no_restore and installed:
            adb_shell(adb, serial, "monkey", "-p", pkg, "-c", "android.intent.category.LAUNCHER", "1")
            print("  (juego relanzado)")

    g, l = shots.get("game"), shots.get("launcher")
    verdict, why = decide(g, l)

    print("\n=== VEREDICTO ===")
    print(f"  {verdict}")
    print(f"  {why}")
    if verdict == "FLAG_SECURE probable":
        print("\n  Siguiente paso: la via adb para leer la pantalla no sirve tal cual.")
        print("  Opciones, en orden de costo: (1) emulador de Android en la PC, con root y captura")
        print("  directa; (2) telefono rooteado + captura a nivel de SurfaceFlinger; (3) Frida para")
        print("  leer el estado del juego en memoria en vez de la pantalla. Ver docs/flag-secure.md.")

    if args.json:
        print("\n--- json ---")
        print(json.dumps({"verdict": verdict, "why": why, "device": info, "screen": size.strip(),
                          "package": pkg, "installed": installed, "focus": focus,
                          "secure_windows": sec, "shots": shots}, indent=2, ensure_ascii=False))
    return 0 if verdict == "capturable" else 1


def cmd_analyze(args) -> int:
    with open(args.file, "rb") as f:
        buf = f.read()
    try:
        st = parse_raw(buf)
    except ValueError as e:
        print(f"no pude leer {args.file}: {e}")
        return 2
    st["file"] = args.file
    st["png"] = maybe_png(args.file, st)
    print(json.dumps(st, indent=2, ensure_ascii=False))
    if st["dark_fraction"] >= SECURE_FRAC:
        print("\n-> frame practicamente negro: ventana con FLAG_SECURE o pantalla apagada")
    return 0


def cmd_apk(args) -> int:
    adb = find_adb()
    rc, out, err = run_text([adb, "devices", "-l"])
    serial = args.serial
    if not serial:
        for l in out.splitlines()[1:]:
            p = l.split()
            if len(p) >= 2 and p[1] == "device":
                serial = p[0]
                break
    if not serial:
        print("no hay dispositivo en estado 'device' (corre primero `probe.py check`)")
        return 2

    pkg = args.pkg or DEFAULT_PKG
    _, paths, _ = adb_shell(adb, serial, "pm", "path", pkg)
    apks = [l.strip().removeprefix("package:") for l in paths.splitlines() if l.strip()]
    if not apks:
        print(f"{pkg} no esta instalado (o el nombre del paquete es otro)")
        return 2
    os.makedirs(args.out, exist_ok=True)
    for i, remote in enumerate(apks):
        local = os.path.join(args.out, f"{pkg}-{i}-{os.path.basename(remote)}")
        print(f"pull {remote} -> {local}")
        rc, o, e = run_text([adb, "-s", serial, "pull", remote, local], timeout=600)
        if rc != 0:
            print(f"  fallo: {e or o}")
    print("\nlisto. Siguiente: identificar el motor (ver docs/decompilar-apk.md)")
    return 0


def cmd_selftest(args) -> int:
    """Valida el analizador con frames sinteticos. No necesita telefono ni adb."""
    fails = []

    def frame(w, h, pixel_fn, fmt=1):
        bpp = RAW_FORMATS[fmt][1]
        body = bytearray()
        for y in range(h):
            for x in range(w):
                px = pixel_fn(x, y)
                if bpp == 4:
                    body += bytes((px[0], px[1], px[2], 255))
                elif bpp == 3:
                    body += bytes(px)
                else:
                    v = (px[0] >> 3) << 11 | (px[1] >> 2) << 5 | (px[2] >> 3)
                    body += struct.pack("<H", v)
        return struct.pack("<III", w, h, fmt) + bytes(body)

    def check(name, cond, detail=""):
        print(f"  [{'PASS' if cond else 'FAIL'}] {name}{(' - ' + detail) if detail and not cond else ''}")
        if not cond:
            fails.append(name)

    print("selftest del analizador de frames")

    st = parse_raw(frame(64, 64, lambda x, y: (0, 0, 0)))
    check("frame negro uniforme se detecta como negro", st["dark_fraction"] == 1.0,
          f"dark={st['dark_fraction']}")

    st = parse_raw(frame(64, 64, lambda x, y: ((x * 4) % 256, (y * 4) % 256, 128)))
    check("frame con imagen no se marca como negro", st["dark_fraction"] < 0.05,
          f"dark={st['dark_fraction']}")
    check("frame con imagen reporta muchos colores", st["distinct_colors"] > 100,
          f"colors={st['distinct_colors']}")
    check("dimensiones y formato correctos",
          (st["width"], st["height"], st["pixel_format"]) == (64, 64, "RGBA_8888"))

    st = parse_raw(frame(64, 64, lambda x, y: (0, 0, 0), fmt=2))
    check("acepta RGBX_8888", st["pixel_format"] == "RGBX_8888" and st["dark_fraction"] == 1.0)

    st = parse_raw(frame(32, 32, lambda x, y: (0, 0, 0), fmt=4))
    check("acepta RGB_565", st["pixel_format"] == "RGB_565" and st["dark_fraction"] == 1.0)

    st = parse_raw(frame(64, 64, lambda x, y: (2, 2, 2)))
    check("casi-negro cuenta como negro (2,2,2)", st["dark_fraction"] == 1.0)

    st = parse_raw(frame(64, 64, lambda x, y: (40, 40, 40)))
    check("gris oscuro NO cuenta como negro (40,40,40)", st["dark_fraction"] == 0.0)

    for name, bad in (("header vacio", b""),
                      ("formato desconocido", struct.pack("<III", 4, 4, 9) + b"\x00" * 64),
                      ("frame truncado", struct.pack("<III", 64, 64, 1) + b"\x00" * 100)):
        try:
            parse_raw(bad)
            check(f"rechaza {name}", False, "no levanto excepcion")
        except ValueError:
            check(f"rechaza {name}", True)

    # logica de veredicto (lo que el humano va a leer)
    black = {"dark_fraction": 1.0, "distinct_colors": 1}
    visible = {"dark_fraction": 0.10, "distinct_colors": 500}
    mid = {"dark_fraction": 0.80, "distinct_colors": 40}
    check("juego negro + launcher visible -> FLAG_SECURE probable",
          decide(black, visible)[0] == "FLAG_SECURE probable")
    check("juego con imagen -> capturable", decide(visible, visible)[0] == "capturable")
    check("las dos negras -> pantalla apagada o bloqueada",
          decide(black, black)[0] == "pantalla apagada o bloqueada")
    check("juego negro sin control -> pide el control",
          decide(black, None)[0] == "juego negro, sin control")
    check("negro intermedio -> inconcluso", decide(mid, visible)[0] == "inconcluso")
    check("sin captura del juego -> inconcluso", decide(None, visible)[0] == "inconcluso")

    # un frame real de 1080x2400 tiene que analizarse rapido
    big = frame(1080, 2400, lambda x, y: ((x + y) % 256, (x * 2) % 256, 90))
    t0 = time.time()
    st = parse_raw(big)
    dt = time.time() - t0
    check("1080x2400 analizado en < 2s", dt < 2.0, f"{dt:.2f}s")
    print(f"  (1080x2400: {st['sampled_pixels']} pixeles muestreados en {dt*1000:.0f} ms)")

    print(f"\n{'TODO OK' if not fails else 'FALLOS: ' + ', '.join(fails)}")
    return 0 if not fails else 1


def main() -> int:
    ap = argparse.ArgumentParser(description="wsc-lineup fase 0: sonda de pantalla / FLAG_SECURE")
    sub = ap.add_subparsers(dest="cmd", required=True)

    c = sub.add_parser("check", help="sonda completa contra el telefono conectado")
    c.add_argument("--pkg", help=f"paquete del juego (default {DEFAULT_PKG})")
    c.add_argument("--serial", help="serial de adb si hay varios dispositivos")
    c.add_argument("--settle", type=float, default=1.5, help="segundos de espera tras HOME")
    c.add_argument("--no-launcher", action="store_true", help="no captura la pantalla de control")
    c.add_argument("--no-restore", action="store_true", help="no relanzar el juego al final")
    c.add_argument("--any-app", action="store_true", help="medir lo que este en pantalla, sin exigir el juego")
    c.add_argument("--json", action="store_true", help="volcar todo como JSON")
    c.set_defaults(func=cmd_check)

    a = sub.add_parser("analyze", help="analizar un frame crudo ya capturado")
    a.add_argument("file")
    a.set_defaults(func=cmd_analyze)

    k = sub.add_parser("apk", help="sacar el APK instalado del telefono")
    k.add_argument("--pkg", help=f"paquete (default {DEFAULT_PKG})")
    k.add_argument("--serial")
    k.add_argument("--out", default="build/apk", help="carpeta destino")
    k.set_defaults(func=cmd_apk)

    s = sub.add_parser("selftest", help="validar el analizador sin telefono")
    s.set_defaults(func=cmd_selftest)

    args = ap.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
