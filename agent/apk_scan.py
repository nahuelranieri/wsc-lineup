#!/usr/bin/env python3
"""
wsc-lineup - radiografia del APK.

Busca en el APK lo que nos ahorraria medir a mano: la tabla de penalizaciones por
posicion (si existe como dato), los nombres de posiciones del juego (DC, ED, EI, MO,
MC, DF, LI, LD, PO) y cualquier archivo de datos con ratings o adaptabilidad.

El juego es Cocos2d-x, asi que hay tres lugares donde puede estar:
  lib/<abi>/libcocos2d*.so   -> logica en C++ (strings sobreviven si no esta ofuscado)
  assets/**/*.json|plist|csv -> datos planos
  assets/src/*.js|lua        -> logica en script (si es el sabor JS o Lua)

Uso:
  python3 agent/apk_scan.py [apk]            # autodetecta build/apk/*.apk
  python3 agent/apk_scan.py --extract out/   # ademas descomprime assets/
  python3 agent/apk_scan.py --selftest       # valida el scanner con un APK sintetico
"""

from __future__ import annotations

import glob
import json
import os
import re
import sys
import zipfile

KEYWORDS = [
    "adaptability", "penalty", "position", "positions", "lineup", "formation",
    "defence", "defense", "midfield", "attack", "rating", "overall", "ovr",
    "goalkeeper", "keeper", "familiarity", "out of position",
]
# etiquetas cortas de posicion del juego, como palabras sueltas
POS_TOKENS = ["DC", "ED", "EI", "MO", "MC", "DF", "LI", "LD", "PO", "MD", "MI", "SD"]
TEXT_EXT = {".json", ".plist", ".csv", ".txt", ".xml", ".lua", ".js", ".dat", ".dbbin", ".bin"}
STR_RE = re.compile(rb"[\x20-\x7e]{5,80}")


def strings_of(data: bytes, limit: int = 4_000_000) -> list[str]:
    return [m.group().decode("ascii", "replace") for m in STR_RE.finditer(data[:limit])]


def scan_so(z: zipfile.ZipFile, name: str) -> dict:
    info = z.getinfo(name)
    raw = z.read(name)
    strs = strings_of(raw)
    hits = {}
    for s in strs:
        low = s.lower()
        for kw in KEYWORDS:
            if kw in low:
                hits.setdefault(kw, []).append(s[:120])
        for tok in POS_TOKENS:
            if s.strip() == tok:
                hits.setdefault("pos_token:" + tok, []).append(s[:120])
    return {"name": name, "size": info.file_size, "n_strings": len(strs),
            "hits": {k: v[:6] for k, v in hits.items()}}


def scan_text_asset(z: zipfile.ZipFile, name: str) -> dict | None:
    info = z.getinfo(name)
    if info.file_size > 8_000_000:
        return None
    try:
        txt = z.read(name).decode("utf-8", "replace")
    except Exception:
        return None
    found = []
    for line in txt.splitlines():
        low = line.lower()
        if any(k in low for k in ("po", "df", "mo", "dc", "ed", "ei", "penalt", "adapt")):
            if any(k in low for k in KEYWORDS) or re.search(r"\b(DC|ED|EI|MO|MC|DF|LI|LD|PO)\b", line):
                found.append(line.strip()[:160])
        if len(found) >= 8:
            break
    return {"name": name, "size": info.file_size, "lines": found} if found else None


def scan(apk: str, extract: str | None = None) -> int:
    print(f"APK: {apk}  ({os.path.getsize(apk)/1e6:.1f} MB)")
    with zipfile.ZipFile(apk) as z:
        names = z.namelist()
        libs = [n for n in names if n.startswith("lib/") and n.endswith(".so")]
        assets = [n for n in names if n.startswith("assets/") and not n.endswith("/")]
        print(f"\nentradas: {len(names)} | librerias: {len(libs)} | assets: {len(assets)}")

        print("\n--- librerias nativas ---")
        for n in libs:
            print(f"  {z.getinfo(n).file_size/1e6:7.2f} MB  {n}")

        by_ext: dict[str, list[str]] = {}
        for n in assets:
            by_ext.setdefault(os.path.splitext(n)[1].lower() or "(sin ext)", []).append(n)
        print("\n--- assets por extension ---")
        for ext, lst in sorted(by_ext.items(), key=lambda kv: -len(kv[1])):
            print(f"  {len(lst):5d}  {ext:10s}  ej: {lst[0][:70]}")

        print("\n--- sabor de Cocos2d-x ---")
        sabor = "C++ (libcocos2dcpp)" if any("libcocos2dcpp" in n for n in libs) else None
        if any("libcocos2djs" in n for n in libs):
            sabor = "JS (libcocos2djs)"
        if any("libcocos2dlua" in n for n in libs):
            sabor = "Lua (libcocos2dlua)"
        print("  " + (sabor or "no identificado por nombre de libreria"))
        if "assets/project.json" in names:
            try:
                pj = json.loads(z.read("assets/project.json").decode("utf-8", "replace"))
                print(f"  project.json: version={pj.get('engine_version')} encrypted={pj.get('encrypted')}")
            except Exception as e:
                print(f"  project.json ilegible: {e}")

        print("\n--- strings interesantes en las librerias ---")
        for n in libs:
            if z.getinfo(n).file_size > 60_000_000:
                print(f"  {n}: demasiado grande, se omite")
                continue
            r = scan_so(z, n)
            print(f"  {n}: {r['n_strings']} strings, {len(r['hits'])} claves con hits")
            for k, v in list(r["hits"].items())[:14]:
                print(f"      {k}: {v[:3]}")

        print("\n--- assets de texto con pinta de datos ---")
        cand = [n for n in assets if os.path.splitext(n)[1].lower() in TEXT_EXT]
        print(f"  revisando {len(cand)} archivos")
        for n in cand[:400]:
            r = scan_text_asset(z, n)
            if r:
                print(f"  * {r['name']} ({r['size']/1024:.0f} KB)")
                for line in r["lines"][:4]:
                    print(f"      {line}")

        if extract:
            os.makedirs(extract, exist_ok=True)
            for n in assets:
                target = os.path.join(extract, n)
                os.makedirs(os.path.dirname(target), exist_ok=True)
                with z.open(n) as src, open(target, "wb") as dst:
                    dst.write(src.read())
            print(f"\nassets extraidos en {extract}/")
    return 0


def selftest() -> int:
    """Construye un APK sintetico con un .so y un asset y verifica que el scanner los vea."""
    import io
    tmp = "build/selftest.apk"
    os.makedirs("build", exist_ok=True)

    so_blob = b"\x00\x01\x02" + b"penaltyTable\x00adaptability\x00DC\x00ED\x00midfieldRatingX\x00" + b"\x00" * 64
    plist = json.dumps({"positions": ["DC", "ED"], "penalty": {"DC->ED": 14}, "rating": 65}).encode()

    with zipfile.ZipFile(tmp, "w") as z:
        z.writestr("lib/arm64-v8a/libcocos2dcpp.so", so_blob)
        z.writestr("assets/project.json", json.dumps({"engine_version": "3.17", "encrypted": False}))
        z.writestr("assets/data/positions.json", plist)
        z.writestr("assets/res/font.ttf", b"\x00" * 32)

    print("=== selftest: APK sintetico ===")
    rc = scan(tmp, extract="build/selftest_extract")
    ok = rc == 0 and os.path.exists("build/selftest_extract/assets/data/positions.json")
    print(f"\nselftest {'OK' if ok else 'FALLO'}: assets extraidos "
          f"{'si' if ok else 'no'}")
    return 0 if ok else 1


def main() -> int:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if "--selftest" in sys.argv:
        return selftest()
    apk = args[0] if args else None
    if not apk:
        found = sorted(glob.glob("build/apk/*.apk"))
        if not found:
            print("no encontre APKs en build/apk/. Corre primero: python3 agent/probe.py apk")
            return 2
        apk = found[0]
    extract = None
    if "--extract" in sys.argv:
        i = sys.argv.index("--extract")
        extract = sys.argv[i + 1] if len(sys.argv) > i + 1 else "build/apk_assets"
    return scan(apk, extract)


if __name__ == "__main__":
    sys.exit(main())
