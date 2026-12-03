#!/usr/bin/env python3
"""
wsc-lineup - capa de vision.

Prototipo: detectar los badges de jugador (disco negro + borde blanco + numero blanco)
en la pantalla de Gestion de Equipo y leer el rating de cada uno, sin tesseract.

Anclaje: el numero del badge es texto blanco (luma >= 200) con fondo casi negro
(0,13,0) alrededor. Esa combinacion no aparece en ningun otro texto de la pantalla
(los titulos y nombres estan sobre verde, gris o azul), asi que sirve de firma.

Los digitos se reconocen por plantillas sacadas de la propia imagen: el juego usa una
sola fuente para los ratings, alcanza con agrupar glifos parecidos y etiquetar cada
grupo una vez.

Uso:
  python3 agent/vision.py numbers <imagen.png>          detecta y agrupa numeros de badge
  python3 agent/vision.py sheet   <imagen.png> <salida> hoja de glifos por grupo
"""

from __future__ import annotations

import json
import sys
from collections import deque

from PIL import Image, ImageDraw

WHITE = 200        # un pixel de digito
BLACK_RING = 45    # el fondo alrededor del digito del badge es casi negro
GLYPH_W, GLYPH_H = 10, 16
RESAMPLE_NEAREST = getattr(Image, "NEAREST", 0)
RESAMPLE_BILINEAR = getattr(Image, "BILINEAR", 2)


# --- utilidades --------------------------------------------------------------


def luma(img: Image.Image) -> list[int]:
    return list(img.convert("L").tobytes())


def components(bits: bytearray, w: int, h: int) -> list[dict]:
    """Componentes conexas (4-vecinos) sobre un mapa binario."""
    seen = bytearray(len(bits))
    out = []
    for start in range(len(bits)):
        if not bits[start] or seen[start]:
            continue
        q = deque([start])
        seen[start] = 1
        area = 0
        x0 = x1 = start % w
        y0 = y1 = start // w
        while q:
            j = q.popleft()
            area += 1
            x = j % w
            y = j // w
            if x < x0: x0 = x
            elif x > x1: x1 = x
            if y < y0: y0 = y
            elif y > y1: y1 = y
            for n, ok in ((j - 1, x > 0), (j + 1, x < w - 1), (j - w, y > 0), (j + w, y < h - 1)):
                if ok and bits[n] and not seen[n]:
                    seen[n] = 1
                    q.append(n)
        out.append({"area": area, "bbox": (x0, y0, x1, y1),
                    "w": x1 - x0 + 1, "h": y1 - y0 + 1})
    return out


def ring_is_black(img: Image.Image, box: tuple[int, int, int, int], pad: int = 5) -> bool:
    """Los pixeles alrededor del recorte son casi negros (firma del badge)."""
    x0, y0, x1, y1 = box
    W, H = img.size
    samples = 0
    dark = 0
    for x in range(max(0, x0 - pad), min(W, x1 + pad + 1), 2):
        for y in (max(0, y0 - pad), min(H - 1, y1 + pad)):
            r, g, b = img.getpixel((x, y))
            samples += 1
            dark += (r <= BLACK_RING and g <= BLACK_RING and b <= BLACK_RING)
    for y in range(max(0, y0 - pad), min(H, y1 + pad + 1), 2):
        for x in (max(0, x0 - pad), min(W - 1, x1 + pad)):
            r, g, b = img.getpixel((x, y))
            samples += 1
            dark += (r <= BLACK_RING and g <= BLACK_RING and b <= BLACK_RING)
    return samples > 0 and dark / samples >= 0.75


# --- numeros de badge --------------------------------------------------------


def find_glyph_boxes(img: Image.Image) -> list[dict]:
    """Componentes blancos con forma de digito y fondo negro alrededor."""
    L = luma(img)
    bits = bytearray(1 if v >= WHITE else 0 for v in L)
    out = []
    for c in components(bits, img.width, img.height):
        if not (16 <= c["h"] <= 34 and 4 <= c["w"] <= 32 and c["area"] >= 45):
            continue
        if not ring_is_black(img, c["bbox"]):
            continue
        out.append(c)
    return out


def group_numbers(glyphs: list[dict]) -> list[dict]:
    """Junta glifos contiguos en el mismo renglon (rating de 1-3 digitos)."""
    glyphs = sorted(glyphs, key=lambda c: (c["bbox"][1], c["bbox"][0]))
    used = [False] * len(glyphs)
    groups = []
    for i, a in enumerate(glyphs):
        if used[i]:
            continue
        ax0, ay0, ax1, ay1 = a["bbox"]
        members = [a]
        used[i] = True
        changed = True
        while changed:
            changed = False
            for j, b in enumerate(glyphs):
                if used[j]:
                    continue
                bx0, by0, bx1, by1 = b["bbox"]
                overlap = min(ay1, by1) - max(ay0, by0)
                if overlap < 0.6 * min(a["h"], b["h"]):
                    continue
                gap = max(bx0 - ax1, ax0 - bx1)
                if gap <= 9:
                    members.append(b)
                    used[j] = True
                    ax0 = min(ax0, bx0); ay0 = min(ay0, by0)
                    ax1 = max(ax1, bx1); ay1 = max(ay1, by1)
                    changed = True
        members.sort(key=lambda c: c["bbox"][0])
        groups.append({"bbox": (ax0, ay0, ax1, ay1), "glyphs": members})
    return groups


def glyph_images(img: Image.Image, group: dict) -> list[Image.Image]:
    out = []
    for g in group["glyphs"]:
        x0, y0, x1, y1 = g["bbox"]
        out.append(img.crop((x0, y0, x1 + 1, y1 + 1))
                   .resize((GLYPH_W, GLYPH_H), RESAMPLE_BILINEAR))
    return out


def fingerprint(g: Image.Image) -> str:
    px = list(g.convert("L").tobytes())
    return "".join("1" if v >= 128 else "0" for v in px)


def add_to_cluster(fp: str, groups: list[dict], tol: int = 16) -> int:
    best, bestd = None, 999
    for i, g in enumerate(groups):
        d = sum(1 for x, y in zip(fp, g["rep"]) if x != y)
        if d < bestd:
            best, bestd = i, d
    if best is not None and bestd <= tol:
        groups[best]["members"].append(fp)
        return best
    groups.append({"rep": fp, "members": [fp]})
    return len(groups) - 1


def scan(img: Image.Image):
    groups = group_numbers(find_glyph_boxes(img))
    clusters: list[dict] = []
    rows = []
    for i, g in enumerate(sorted(groups, key=lambda g: (g["bbox"][1] // 60, g["bbox"][0]))):
        imgs = glyph_images(img, g)
        ids = [add_to_cluster(fingerprint(x), clusters) for x in imgs]
        rows.append({"i": i, "bbox": g["bbox"], "glyphs": len(imgs), "clusters": ids})
    return rows, clusters


def load_templates(path: str) -> list[dict]:
    with open(path) as f:
        return json.load(f)


def decode_number(imgs: list[Image.Image], templates: list[dict]) -> tuple[str, float]:
    """Devuelve (texto, distancia media). '?' si algun glifo no matchea."""
    text = ""
    dists = []
    for g in imgs:
        fp = fingerprint(g)
        best, bestd = None, 10 ** 9
        for t in templates:
            d = sum(1 for a, b in zip(fp, t["fp"]) if a != b)
            if d < bestd:
                best, bestd = t["digit"], d
        if best is None or bestd > 40:
            text += "?"
        else:
            text += best
        dists.append(bestd)
    return text, (sum(dists) / len(dists) if dists else 999)


def cmd_read(path: str, tpl_path: str, only_ratings: bool = False) -> int:
    img = Image.open(path).convert("RGB")
    templates = load_templates(tpl_path)
    rows, _ = scan(img)
    ok = bad = 0
    kept = []
    print(f"leyendo {path} con {len(templates)} plantillas")
    for r in sorted(rows, key=lambda r: (r["bbox"][1], r["bbox"][0])):
        box = tuple(r["bbox"])
        crop = img.crop(box)
        # re-extraer los glifos de este numero con la misma maquinaria
        L = luma(crop)
        bits = bytearray(1 if v >= WHITE else 0 for v in L)
        comps = [c for c in components(bits, crop.width, crop.height)
                 if 16 <= c["h"] <= 34 and 4 <= c["w"] <= 32 and c["area"] >= 45]
        comps.sort(key=lambda c: c["bbox"][0])
        imgs = [crop.crop((c["bbox"][0], c["bbox"][1], c["bbox"][2] + 1, c["bbox"][3] + 1))
                .resize((GLYPH_W, GLYPH_H), RESAMPLE_BILINEAR) for c in comps]
        text, dist = decode_number(imgs, templates)
        if only_ratings and not (len(text) == 2 and text.isdigit() and 30 <= int(text) <= 99):
            continue
        flat = "?" in text
        bad += flat
        ok += not flat
        x0, y0, x1, y1 = box
        kept.append({"bbox": list(box), "text": text, "dist": round(dist, 1)})
        print(f"  ({x0:4d},{y0:4d}) {x1-x0+1:3d}x{y1-y0+1:2d}  ->  {text:>4s}   dist={dist:4.1f}")
    print(f"\n{ok} numeros decodificados, {bad} con algun glifo desconocido")
    if only_ratings:
        print(json.dumps(kept))
    return 0


def cmd_templates(path: str, out: str, ids: str, digits: str) -> int:
    """Guarda como plantillas los grupos indicados, con el digito que les asigno a ojo."""
    img = Image.open(path).convert("RGB")
    _, clusters = scan(img)
    id_list = [int(x) for x in ids.split(",")]
    dig_list = digits.split(",")
    if len(id_list) != len(dig_list):
        print("ids y digits deben tener el mismo largo")
        return 2
    tpls = []
    for cid, d in zip(id_list, dig_list):
        if cid >= len(clusters):
            print(f"grupo {cid} no existe")
            return 2
        tpls.append({"digit": d, "fp": clusters[cid]["rep"], "n": len(clusters[cid]["members"])})
    with open(out, "w") as f:
        json.dump(tpls, f, indent=1)
    print(f"guardadas {len(tpls)} plantillas en {out}: " +
          ", ".join(f"{t['digit']}({t['n']})" for t in tpls))
    return 0


def cmd_numbers(path: str) -> int:
    img = Image.open(path).convert("RGB")
    rows, clusters = scan(img)
    print(f"{len(rows)} numeros detectados en {path} ({img.width}x{img.height})")
    for r in rows:
        x0, y0, x1, y1 = r["bbox"]
        print(f"  {r['i']:3d} ({x0:4d},{y0:4d}) {x1-x0+1:3d}x{y1-y0+1:2d}  glifos={r['glyphs']} grupos={r['clusters']}")
    print(f"\n{len(clusters)} grupos de glifos distintos")
    print(json.dumps(rows))
    return 0


def cmd_sheet(path: str, out: str) -> int:
    img = Image.open(path).convert("RGB")
    rows, clusters = scan(img)
    cell = 90
    cols = min(8, max(1, len(clusters)))
    rows_n = (len(clusters) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * cell, rows_n * cell + 24), (28, 28, 34))
    draw = ImageDraw.Draw(sheet)
    for idx, g in enumerate(clusters):
        x = (idx % cols) * cell
        y = (idx // cols) * cell + 24
        rep = Image.frombytes("L", (GLYPH_W, GLYPH_H),
                              bytes(255 if c == "1" else 0 for c in g["rep"])).convert("RGB")
        sheet.paste(rep.resize((GLYPH_W * 6, GLYPH_H * 6), RESAMPLE_NEAREST), (x + 12, y + 6))
        draw.text((x + 4, y + 2), f"#{idx}", fill=(255, 220, 80))
        draw.text((x + 4, y + 62), f"x{len(g['members'])}", fill=(150, 220, 255))
    sheet.save(out)
    print(f"hoja: {out} ({len(clusters)} grupos, {len(rows)} numeros)")
    return 0


def main() -> int:
    if len(sys.argv) < 3:
        print(__doc__)
        return 2
    cmd = sys.argv[1]
    if cmd == "numbers":
        return cmd_numbers(sys.argv[2])
    if cmd == "sheet":
        return cmd_sheet(sys.argv[2], sys.argv[3])
    if cmd == "templates":
        # templates <img> <out.json> <ids 8,9,...> <digitos 6,2,...>
        return cmd_templates(sys.argv[2], sys.argv[3], sys.argv[4], sys.argv[5])
    if cmd == "read":
        tpl = "agent/templates/digits.json"
        rest = [a for a in sys.argv[3:] if not a.startswith("--")]
        if rest:
            tpl = rest[0]
        return cmd_read(sys.argv[2], tpl, "--ratings" in sys.argv)
    print(f"comando desconocido: {cmd}")
    return 2


if __name__ == "__main__":
    sys.exit(main())
