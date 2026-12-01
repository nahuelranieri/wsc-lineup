# Plan B: leer la fórmula del APK en vez de medirla

Sólo tiene sentido si el test de separabilidad (Fase 2) sale ambiguo, o si FLAG_SECURE
bloquea la captura. Medir empíricamente es más barato: 20-30 evaluaciones cuestan minutos,
mientras que el reversing de Unity IL2CPP cuesta horas.

## Paso 0 — el APK correcto

No de un espejo: del teléfono, así coincide con tu versión y tu partida.

```bash
python3 agent/probe.py apk --out build/apk
# equivalente a:
#   adb shell pm path com.monkeyibrow.worldsoccerchamps
#   adb pull <ruta>/base.apk
```

## Paso 1 — identificar el motor (define todo lo demás)

```bash
python3 -c "import zipfile,sys; z=zipfile.ZipFile(sys.argv[1]); print('\n'.join(z.namelist()))" \
  build/apk/base.apk | grep -E "libil2cpp|libunity|Managed/|\.pck|libflutter|assets/"
```

| lo que aparece | motor | costo |
|---|---|---|
| `lib/*/libil2cpp.so` + `assets/bin/Data/Managed/Metadata/global-metadata.dat` | Unity IL2CPP | 2-4 h hasta el dump; la lógica real cuesta más |
| `assets/bin/Data/Managed/*.dll` | Unity Mono | ~30 min, los DLL se leen casi como fuente |
| `lib/*/libflutter.so` | Flutter | el juego no está acá; cambia el enfoque |
| `assets/*.pck` | Godot | se puede desempaquetar con gdsdecomp |

## Paso 2 — antes del código, los assets

Este juego soporta datapacks con CSV. Si los ratings del plantel son **datos** y no
código, se leen del `assets/`, sin descompilar nada:

```bash
adb exec-out run-as com.monkeyibrow.worldsoccerchamps ls -R files/ 2>/dev/null | head -50
```

- `run-as` sólo funciona en builds debug; si falla, se mira dentro del APK.
- Buscar CSV/JSON con nombres de jugadores, `overall`, `rating`, `defense`.

## Paso 3 — según la rama

**Mono:** `ilspycmd` o dnSpy sobre los DLL. Buscar `Calculate*`, `Get*Rating`,
`TeamStrength`, `LineupStrength`, y constantes raras (divisiones por 11, promedios).

**IL2CPP:**

1. `Il2CppDumper` sobre `global-metadata.dat` + `libil2cpp.so` → `dump.cs` con clases,
   métodos y offsets. **Da estructura y nombres, no cuerpos de código.**
2. Para la lógica real: Ghidra sobre el `.so` usando los símbolos del dump (ARM64,
   paciencia), o **Frida** enganchando la función en runtime y mirando qué valores
   entran y salen. Frida es mucho más rápido para identificar cómo se calcula la media.
3. Chequeo barato sin descompilar: `strings libil2cpp.so | grep -i midfield` para ver
   si los nombres sobrevivieron.

## Costo de herramientas

En tpad-server hay adb (instalado sin root en `~/.hermes/tools/platform-tools`), `curl`,
`python3` y Node. **No hay java, unzip, dotnet ni ghidra** — verificado. Se instalan
sin sudo (~700 MB), pero con 3.7 GB de RAM Ghidra va a ir lento: mejor descomprimir en
la PC y traer sólo los archivos que interesan.

## Lo que hay que encontrar

- El método que arma el rating de una línea a partir de los jugadores de esa línea.
- Si usa promedio, suma, o pesos distintos por posición.
- Si la posición natural del jugador entra en la cuenta (esto define el test de separabilidad).
- Si el portero juega un rol aparte en la defensa.
