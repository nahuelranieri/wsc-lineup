# Plan y estado

## El problema

World Soccer Champs muestra, para una alineación dada, tres medias: defensa,
mediocampo y ataque. El ciclo manual es: cambiar alineación → volver → tocar un botón →
leer tres números. El objetivo es automatizar ese ciclo para buscar la mejor alineación
del plantel, y que valga la pena (una búsqueda a mano son cientos de combinaciones).

Dos incógnitas mandan sobre el diseño, y ninguna se puede resolver leyendo documentación:

1. **¿Se puede capturar la pantalla?** Si hay FLAG_SECURE, la vía adb muere. → Fase 0.
2. **¿Cómo se combinan las medias?** Si cada línea depende solo de sus jugadores
   (y el ataque es promedio y no suma), el problema tiene solución exacta y barata.
   Si hay acoplamiento, hace falta búsqueda heurística. → Fase 2.

## Fases

### Fase 0 — sonda (en curso)

Objetivo: saber si esto es viable antes de escribir lógica.

- [x] Identificar el juego y su paquete (`com.monkeyibrow.worldsoccerchamps`, a confirmar).
- [x] Instalar adb sin root en tpad-server (platform-tools 37.0.3, `~/.hermes/tools/`).
- [x] Escribir la sonda de FLAG_SECURE con captura cruda y control contra el launcher
      (`agent/probe.py`), con selftest que corre sin teléfono.
- [ ] Correr la sonda con el teléfono enchufado y el juego en pantalla.
- [ ] **Criterio de aceptación:** veredicto `capturable` o `FLAG_SECURE probable`
      con evidencia (frames guardados), no una impresión.
- [ ] Cronometrar un ciclo completo a mano: poner alineación → volver → botón → leer.
      De ese número sale cuántas evaluaciones por hora tenemos.
- [ ] Contar jugadores del plantel y formaciones disponibles.

### Fase 1 — un evaluador confiable

`evaluar(alineación) -> {def, mid, atk}` medido de verdad.

- Navegación con verificación de pantalla antes de cada tap (nunca a ciegas).
- Rutina de recuperación: si el estado no coincide, volver a una pantalla conocida.
- Lectura de los tres números: recorte fijo + OCR con whitelist de dígitos, leído
  dos veces y descartado si no coincide.
- **Criterio de aceptación:** 30 evaluaciones seguidas sin desincronizarse, con los
  valores iguales a los que se ven a ojo.

### Fase 2 — el test de separabilidad (la que decide todo)

Se cambia **un solo jugador** y se mide el delta de cada media. Tres escenarios:

- Cada media depende solo de su línea → el problema se resuelve exacto: optimizar
  por línea y enumerar formaciones (son pocas).
- Hay acoplamiento por posición natural o química → hill climbing con swaps y varios
  reinicios, con presupuesto de evaluaciones.
- Las medias no son monótonas (un jugador mejor empeora la media) → hay que revisar
  si lo que se lee es un promedio con reglas raras, y ahí el APK pasa a ser la vía corta.

### Fase 3 — webapp

UI + historial + cola en tpad-server; agente en la PC con el USB, conectado hacia
afuera por WebSocket. Un teléfono atiende un pedido a la vez: cola con un solo worker.

## Decisiones tomadas

| decisión | motivo |
|---|---|
| adb + captura, sin APK propio | MediaProjection pide consentimiento por sesión: no da un bot siempre prendido igual, y depurar OCR en el teléfono es caro |
| backend junto al USB | un server remoto no puede hablar con el teléfono; se resuelve con agente saliente por WebSocket |
| frame crudo, no PNG | `screencap` sin `-p` da píxeles listos para analizar: cero dependencias, ~200 ms por frame |
| capturar el launcher como control | distingue "ventana censurada" de "pantalla apagada", gratis y sin ambigüedad |
| medir antes de descompilar | 20-30 evaluaciones empíricas cuestan minutos; el reversing de IL2CPP cuesta horas |

## Preguntas abiertas (para el usuario)

1. ¿Qué es "ideal"? ¿Maximizar def+mid+atk, priorizar ataque, o maximizar el mínimo?
   El algoritmo cambia según la respuesta.
2. ¿La PC puede quedar prendida con el teléfono enchufado mientras corre la búsqueda?
3. ¿Es solo para vos o para varios? Con varios hace falta más de un teléfono.
4. ¿El server va público con dominio o alcanza Tailscale (ya andando)?

## Riesgos

- **FLAG_SECURE** — se resuelve en Fase 0; si aparece, el plan B es emulador o assets.
- **Deriva de UI** — una actualización del juego mueve botones y rompe la navegación.
  Mitigación: verificación de pantalla en cada paso, y templates versionados por build.
- **Medias repetidas** — si dos alineaciones distintas dan el mismo número, el juego
  puede estar redondeando; hay que decidir si se busca el óptimo del número o el de
  la probabilidad de ganar. Son cosas distintas.
- **Términos del juego** — automatizar y descompilar suele estar prohibido por el EULA.
  Uso personal, riesgo práctico bajo, sin redistribuir nada.
