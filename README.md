# wsc-lineup

Optimizador de alineación para **World Soccer Champs** (Android, Monkey I-Brow Studios).

La idea: el juego es una caja negra que devuelve tres números por alineación
(defensa, mediocampo, ataque). Si podemos evaluar alineaciones de forma automática
y confiable, podemos buscar la mejor para el plantel que tengas, en vez de probar a mano.

- Plano de control (UI, historial, cola de trabajos): este server.
- Plano de ejecución (adb + el teléfono por USB): la PC donde está enchufado el teléfono.

Estado: **fase de medición**. La captura y la lectura de ratings ya funcionan; todavía
no hay lógica de optimización, ni webapp, ni base de datos. Resumen del avance y de lo
que falta en `docs/estado-2026-12-30.md`.

## Estructura

```
agent/probe.py        sonda de Fase 0: dispositivo, FLAG_SECURE, captura y análisis de frames
agent/vision.py       capa de visión: detecta badges de jugador y lee sus ratings
agent/templates/      plantillas de dígitos (una por forma de glifo observada)
agent/README.md       cómo correr la sonda en tu PC
docs/flag-secure.md   qué es FLAG_SECURE, cómo se confirma, qué hacer si aparece
docs/vision.md        cómo se detectan y leen los números de la pantalla
docs/decompilar-apk.md  plan B: leer la fórmula del APK en vez de medirla
docs/plan.md          fases, criterios de aceptación y preguntas abiertas
build/                frames capturados y APKs (ignorado por git)
```

## Arranque rápido

Requiere Python 3 (solo stdlib) y `adb` en el PATH o en `ADB=/ruta/adb`.

```bash
python3 agent/probe.py selftest   # valida el analizador, no necesita teléfono
python3 agent/probe.py check      # sonda completa con el juego en pantalla
python3 agent/probe.py apk        # saca el APK instalado (paso siguiente)
```

`selftest` es lo primero que hay que correr en una máquina nueva: si pasa, el
análisis de frames funciona y cualquier falla posterior es del teléfono, no del código.

## Qué decidimos y por qué

Ver `docs/plan.md`. Resumen:

- **adb sobre emulador o root.** Sin root, sin APK propio, sin tocar la partida.
  El emulador queda como plan B porque hay que loguear la cuenta ahí.
- **La webapp no puede hostearse remota y hablarle al teléfono.** El backend que
  ejecuta adb tiene que correr en la misma máquina que tiene el USB. La UI puede
  vivir en este server y el agente conectarse hacia afuera por WebSocket.
- **Medir antes de optimizar.** El test de separabilidad (¿la defensa depende solo
  de los defensores?) decide si el problema se resuelve exacto o hay que buscar.

## Licencia / uso

Uso personal. Automatizar y descompilar suele estar prohibido por el EULA del juego;
el riesgo práctico en un juego offline es bajo, pero no redistribuir código ni assets.
