# FLAG_SECURE: cómo confirmarlo y qué implica

## Qué es

`FLAG_SECURE` (bit `0x2000` en los window flags de Android) es una marca que una app
pone en su ventana para que el sistema **no la deje capturar**. Cuando está activa:

- `adb exec-out screencap` devuelve un frame negro uniforme (o transparente según versión).
- La captura nativa del teléfono (power + volumen abajo) sale negra o el sistema avisa
  que no se puede tomar.
- Grabadora de pantalla, `screenrecord` y los dedos de Chrome tampoco la ven.

Las apps de banca la usan a propósito. Un juego no tiene motivo real para usarla,
pero algunos la ponen igual — y si la tiene, **toda la vía adb para leer la pantalla
se cae**, incluidas las tres medias que queremos leer.

## Test 1 — el de 10 segundos, sin instalar nada

Abrí el juego en la pantalla de la alineación y sacá una captura nativa
(power + volumen abajo en casi todos los Android; en Samsung, palma de la mano o
el botón del borde).

- Si en la galería **se ve la pantalla del juego**: no hay FLAG_SECURE en esa ventana.
  Listo, no hace falta nada más para descartarlo.
- Si sale **negra**, o el teléfono muestra un aviso del tipo "no se puede capturar
  la pantalla", es FLAG_SECURE. Ir a la sección "si aparece".
- Si sale un marco gris con el logo de la app: también es censura de la ventana.

Este test es suficiente para decidir. Los dos siguientes agregan números y evidencia
para dejarlo registrado.

## Test 2 — la sonda, con números

Dónde correrla: en la máquina que tiene el teléfono enchufado (o por Wi-Fi desde
tpad-server). Ver `agent/README.md`, que cubre las tres opciones y la que hoy no
funciona sin sudo.

```bash
python3 agent/probe.py check
```

Hace tres cosas:

1. Verifica que haya un dispositivo autorizado y reporta modelo, versión de Android,
   resolución y si el paquete está instalado.
2. Lee `dumpsys window` buscando el bit `0x2000` o el token `SECURE` en las ventanas.
   **Esto es informativo, no concluyente:** varias versiones de Android no imprimen
   los flags con nombre, así que su ausencia no prueba nada.
3. Captura un frame crudo de `screencap` con el juego en pantalla, después manda HOME,
   captura el launcher como **control** y compara. Relanza el juego al final
   (`--no-restore` para evitarlo).

Por qué el control importa: un frame negro puede significar FLAG_SECURE *o* una
pantalla apagada / bloqueada / una pantalla de carga. El launcher es una pantalla
que sabés que no está protegida. Si el juego da 100% negro y el launcher no, la
censura es del juego. Si los dos dan negro, el problema es el teléfono, no el juego.

Salidas posibles:

| veredicto | qué significa | qué sigue |
|---|---|---|
| `capturable` | el juego se capturó con imagen real | seguir con Fase 0: cronometrar el ciclo |
| `FLAG_SECURE probable` | juego negro + launcher visible | plan B (abajo) |
| `pantalla apagada o bloqueada` | las dos capturas negras | desbloquear y repetir |
| `juego negro, sin control` | falta la captura de control | correr sin `--no-launcher` |

Los frames quedan en `build/frame_*.raw`, y en `.png` si la máquina tiene PIL, para
que los mires con tus propios ojos. Un frame también se puede analizar suelto:

```bash
adb exec-out screencap > build/shot.raw
python3 agent/probe.py analyze build/shot.raw
```

Detalle técnico: se usa `screencap` sin `-p` a propósito. Devuelve los píxeles crudos
con un header de 12 bytes (ancho, alto, formato, `uint32` LE cada uno), así que no hace
falta decodificar PNG ni instalar nada. El analizador muestrea hasta ~250k píxeles y
tarda ~200 ms en un frame 1080x2400.

## Test 3 — evidencia estática (opcional)

Si querés el detalle de qué ventana lo declara:

```bash
adb shell dumpsys window | grep -i -E "fl=0x|SECURE" | head -40
```

En Android viejo los flags salen en hex (`fl=0x2000`); en Android nuevo salen por
nombre en la lista de `fl=`. Buscar `SECURE` en la línea de la ventana del juego.

## Si aparece FLAG_SECURE

La captura de pantalla por adb no es viable, pero el objetivo (leer defensa,
mediocampo y ataque) sigue siendo alcanzable. Opciones, de menor a mayor costo:

1. **Emulador de Android en la PC** (LDPlayer, MuMu, Android Studio AVD). Ahí mandás
   vos: root disponible, `screencap` sin restricciones, latencia casi cero. Costo:
   hay que loguear la cuenta del juego adentro del emulador y algunos juegos detectan
   o se comportan raro en emulador. Riesgo: usar cuenta secundaria primero.
2. **Teléfono rooteado.** Captura a nivel de `SurfaceFlinger` (saltándose el flag) o
   lectura directa de memoria. El más potente y el de mayor fricción: rootear borra
   datos en muchos equipos y el juego puede no arrancar con SafetyNet/Play Integrity.
3. **Leer el estado sin mirar la pantalla.** El juego es Unity: con **Frida** en un
   build depurable se engancha el método que arma la alineación y se leen las tres
   medias directamente del objeto, sin capturar nada. Requiere root o un APK parcheado,
   y hay que encontrar el método (ver `decompilar-apk.md`).
4. **Cambiar de estrategia: no leer la pantalla.** Si el plantel y los ratings están
   en un archivo de guardado o en un datapack CSV dentro del APK, se puede trabajar
   offline: extraer los datos una vez y calcular la alineación óptima sin tocar el juego.
   Es la opción más limpia, y por eso el punto "revisar assets" del plan B vale la pena
   antes de cualquier reversing.

Lo que **no** hay que hacer: intentar "arreglarlo" con `screenrecord`, con la
grabadora del fabricante o con capturas del mirroring (scrcpy). Todas esas vías pasan
por la misma API del sistema y devuelven lo mismo: negro.
