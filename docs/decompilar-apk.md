# Plan B: leer los datos del APK

**Motor confirmado el 2026-12-03: Cocos2d-x, no Unity.** La ventana en foco es
`com.monkeyibrow.worldsoccerchamps/org.cocos2dx.cpp.AppActivity`. Eso invalida todo el
plan B anterior (Il2CppDumper, Mono, Ghidra sobre IL2CPP) y en general lo abarata: los
juegos Cocos2d-x suelen llevar los datos en `assets/` como plist/JSON/CSV, y la lógica
en JS o Lua en vez de binario nativo.

Sólo vale la pena si el test de separabilidad (Fase 2) sale ambiguo. Medir 20-30
alineaciones cuesta minutos; esto cuesta horas.

## Paso 0 — el APK del teléfono (no de un espejo)

```bash
python3 agent/probe.py apk --out build/apk
```

## Paso 1 — qué sabor de Cocos2d-x

Hay tres, y cada uno se trabaja distinto:

```bash
python3 -c "import zipfile,sys;z=zipfile.ZipFile(sys.argv[1]);print('\n'.join(n for n in z.namelist() if n.startswith(('lib/','assets/'))))" \
  build/apk/*.apk | head -60
```

| lo que aparece | sabor | qué hacer |
|---|---|---|
| `lib/*/libcocos2djs.so` + `assets/src/*.js` + `project.json` | Cocos2d-x JS | el más fácil: leer el JS (paso 3) |
| `lib/*/libcocos2dlua.so` + `assets/src/*.lua` | Cocos2d-x Lua | decompilar con unluac/luadec |
| `lib/*/libcocos2dcpp.so` | Cocos2d-x C++ | el más duro: strings y Ghidra |

Ojo: la actividad se llama `cpp.AppActivity` en los tres casos, porque es la clase de
arranque de la plantilla. El nombre de la actividad **no** dice el sabor: hay que mirar
las librerías.

## Paso 2 — assets antes que código

Muchos juegos de fútbol llevan la tabla de jugadores y sus ratings como datos, no como
lógica. Buscar en `assets/`:

- `.plist`, `.json`, `.csv`, `.xml` con nombres de jugadores, `overall`, `rating`, `skill`
- `project.json` (Cocos2d-x JS): dice versión y si el código está cifrado
- datapacks: el juego soporta CSV, así que puede haber un paquete de datos aparte

Este es el atajo que puede ahorrarnos el OCR entero: si los ratings del plantel son
datos legibles, la alineación óptima se calcula offline y el teléfono sólo se usa para
verificar la mejor encontrada.

## Paso 3 — según el sabor

**JS (`libcocos2djs.so`):** `assets/src/*.js` suele estar en texto plano o minificado.
Si `project.json` trae `"encrypted": true`, el cifrado típico es XXTEA y la clave está
embebida como string en `libcocos2djs.so` — sale con `strings`. Si los archivos son
`.jsc`, es bytecode de SpiderMonkey: desensamblable, pero es la rama larga.

**Lua:** los `.lua` suelen estar compilados con luac (5.1 o 5.3). `unluac` (Java) o
`luadec` los devuelven a fuente legible. Mirá la firma del bytecode (`\x1bLua` + versión)
para elegir la herramienta.

**C++:** `strings libcocos2dcpp.so | grep -iE "midfield|defense|attack|rating|lineup"`.
Los nombres de métodos sobreviven si no está ofuscado. Después Ghidra sobre ARM64: es
la vía de mayor esfuerzo y la última que probaría.

## Paso 4 — si los ratings vienen del servidor

Señal de alarma: si el juego necesita red para mostrarte las tres medias, o si los
números cambian de una sesión a otra sin tocar la alineación. Ahí ni los assets ni el
código dan la fórmula, y la única vía es medir empíricamente (que es lo que ya hacemos).

## Qué hay que encontrar

- El método que calcula el rating de una línea a partir de sus jugadores.
- Si usa promedio, suma, o pesos distintos por posición.
- Si la posición natural del jugador entra en la cuenta (esto define el test de separabilidad).
- Si el portero pesa aparte en la defensa.

## Herramientas en tpad-server

Hay adb (sin sudo), `curl`, `python3`, Node, `jq` y `gh`. **No hay java, unzip, dotnet,
ghidra ni binutils** — verificado. `unzip` se reemplaza con el módulo `zipfile` de
Python; para `strings` alcanza un one-liner de Python. Java sólo hace falta si el sabor
resulta Lua y querés `unluac`.
