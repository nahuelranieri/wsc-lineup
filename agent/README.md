# agent/ — sonda de Fase 0

Sólo `probe.py`. Python 3 (stdlib) y el binario `adb`. Nada más.

## Correr el selftest (no necesita teléfono)

```bash
python3 agent/probe.py selftest
```

18 chequeos sobre frames sintéticos: detecta negro uniforme, no confunde imagen real con
negro, acepta `RGBA_8888` / `RGBX_8888` / `RGB_565`, rechaza frames truncados o con
formato desconocido, valida las seis ramas del veredicto y analiza un 1080x2400 en ~200 ms.
Si esto pasa, cualquier falla posterior es del teléfono o del cable, no del código.

## Dónde correrlo

El teléfono tiene que estar enchufado a **la máquina donde corrés el script**. Ese es
el requisito, no hay forma de saltearlo.

**Opción A — tu PC con el teléfono por USB (lo previsto).**
Instalar platform-tools (Windows/macOS/Linux, sin admin, es un zip), habilitar
Depuración USB en el teléfono y verificar con `adb devices`. En Windows suele
andar con el driver genérico; si el teléfono no aparece, es el driver del fabricante.

**Opción B — tpad-server por USB.** Hoy **no funciona sin sudo**: el usuario `hermes`
no está en el grupo `plugdev` y no hay reglas udev de Android en `/etc/udev/rules.d/`,
así que el nodo `/dev/bus/usb/...` le queda inaccesible. Se arregla con una regla udev
o `chmod` al nodo, y las dos cosas piden root.

**Opción C — tpad-server por Wi-Fi (sin sudo, la más cómoda).** Android 11+ tiene
Depuración inalámbrica: en el teléfono, Opciones de desarrollador → Depuración
inalámbrica → "Emparejar dispositivo con código", y en el server:

```bash
adb pair <ip-del-telefono>:<puerto-de-emparejamiento>   # pide el código de 6 dígitos
adb connect <ip-del-telefono>:<puerto-de-conexion>
adb devices
```

Ventaja: el server queda como plano de ejecución y no depende de tener la PC prendida.
Costo: hay que re-emparejar cuando el teléfono se reinicia o cambia de red, y la
latencia es mayor que USB (aceptable para un ciclo de segundos).
Ojo: WiFi debugging **no** esquiva FLAG_SECURE, sólo cambia el cable por la red.

## Uso

```bash
python3 agent/probe.py check                  # sonda completa
python3 agent/probe.py check --json           # todo en JSON, para procesar
python3 agent/probe.py check --any-app        # medir lo que esté en pantalla
python3 agent/probe.py check --no-restore     # no relanzar el juego al final
python3 agent/probe.py analyze build/shot.raw # analizar un frame suelto
python3 agent/probe.py apk                    # bajar el APK instalado
```

`check` manda un HOME al teléfono para capturar el launcher como control, y después
relanza el juego. Es inofensivo, pero es un cambio de estado: si el juego tiene una
pantalla a medio hacer, se pierde. `--no-launcher` evita el HOME (y entonces el
veredicto no puede distinguir "ventana censurada" de "pantalla apagada").

Códigos de salida: `0` capturable, `1` no capturable o inconcluso, `2` problema de
dispositivo/adb, `3` el juego no está en primer plano.

## Frames

Se guardan en `build/frame_<tag>.raw` (crudos, es lo que analiza el script) y en
`build/frame_<tag>.png` si la máquina tiene PIL — sólo para mirarlos. `build/` está
ignorado por git.

Formato crudo de `screencap`: `uint32 LE` ancho, alto, formato, y después los píxeles.
Por eso no hace falta decodificar PNG ni instalar dependencias.
