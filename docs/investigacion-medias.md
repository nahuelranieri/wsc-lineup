# Cómo se calculan las tres medias: estado de la investigación

Fecha: 2026-12-03. Todo lo de acá está etiquetado por fuerza de evidencia.

## CONFIRMADO — medición 1 (2026-12-03)

Alineación 4-3-3 de la captura, ratings leídos por visión, valores que muestra el juego:
**def 65 · med 67 · ataque 65**.

| línea | jugadores | promedio | predicho (redondeo) | mostrado |
|---|---|---|---|---|
| defensa | 65, 65, 65, 65 (+ PO 66) | 65.00 | 65 | 65 |
| mediocampo | 66, 68, 66 | 66.67 | 67 | 67 |
| ataque | 62, 66, 66 | 64.67 | 65 | 65 |

Coincide en las tres. Consecuencias:

1. **Cada media es el promedio de los ratings de los slots de esa línea.**
2. **Redondea al entero más cercano, no trunca** (64.67 → 65, un truncado habría dado 64).
3. **El mediocampo no aporta a la defensa ni al ataque** en el número mostrado: si
   aportara, la defensa habría salido por encima de 65. La afirmación de Reddit sobre
   que "el mediocampo contribuye a ambos" queda descartada a nivel de estos tres
   números (podría afectar el simulador del partido, que es otra cosa).

Queda abierto, por orden de importancia para el optimizador:

- **Penalización por jugar fuera de posición** (lo que hace que la mejor alineación no
  sea simplemente "los once mejores").
- **Si el arquero entra en el promedio de la defensa** (65 da igual con 4 defensores de
  65 que con 4 de 65 y un PO de 66).
- **Regla exacta en el .5** (un promedio 65.50 puede mostrarse como 65 o 66).

## CONFIRMADO — medición 2 (2026-12-03): penalización por posición

Tres manipulaciones sobre la misma alineación, valores que mostró el juego:

| # | cambio | defensa | medio | ataque |
|---|---|---|---|---|
| 1 | Menéndez (62, delantero) al slot de Corda (65, defensor) → Corda al ataque | 62 | 67 | 62 |
| 2 | Menéndez al slot de Kabalin (66, medio) → Kabalin al ataque | 65 | 62 | 63 |
| 3 | Borrell (60, defensor) al arco | 56 | 67 | 65 |

Con un modelo de **penalización plana P** para cualquier jugador de campo fuera de su
posición, y **PG** para un no-arquero en el arco:

```
exp1: def = (65·3 + (62-P))/4     medio = (66+68+66)/3   at = (66+66+(65-P))/3
exp2: def = (65·4)/4              medio = (68+66+(62-P))/3   at = (66+66+(66-P))/3
exp3: def = (65·4 + (60-PG))/5    medio = (66+68+66)/3   at = (62+66+66)/3
```

Buscando qué P reproduce los tres números observados en los experimentos 1 y 2, **el
único entero que encaja es P = 10**. Con P = 10 las dos predicciones salen exactas:

- exp1 → (62, 67, 62) y el juego dijo (62, 67, 62)
- exp2 → (65, 62, 63) y el juego dijo (65, 62, 63)

Es decir: **jugar fuera de posición cuesta 10 puntos de rating efectivo**, y el castigo
parece plano, no escalado por distancia (delantero a defensa y delantero a medio costaron
lo mismo). Un 75 fuera de puesto rinde 65 — menos que un 68 natural.

El experimento 3 prueba además que **el arquero sí entra en el promedio de la defensa**:
si no contara, la defensa habría quedado en 65 y quedó en 56. Con el arco incluido, la
penalización del no-arquero cae en un rango de 38 a 42 puntos (el promedio sobre 5 slots
pierde resolución); falta una medición más para fijarla.

## Modelo actual del juego

```
rating_efectivo(jugador, slot) = OVR - P( posiciones_naturales(jugador), slot )
   P = 0   si el slot es una de sus posiciones naturales
   P = 10  si es jugador de campo en un slot de otra posición
   P ≈ 40  si no es arquero y va al arco (rango 38-42)

media_linea = round( promedio de rating_efectivo de los slots de esa línea )
   defensa incluye al arco; medio y ataque no.
```

La optimización, entonces, es un **problema de asignación**: matriz de costos
jugador × slot, maximizar la suma (o el criterio que se elija) de las tres medias. Nada
de búsqueda a ciegas.



## Lo que se verificó (evidencia directa)

- **Los datapacks son cosméticos.** Descargué un datapack real de la comunidad
  (`Brazil-2014-WSC-DataPack`, 21 MB, 5.363 archivos) y revisé sus CSV: `players.csv`
  son 67.931 filas de `id,nombre` y nada más; `clubs.csv`, `competitions.csv` y
  `unbundled_clubs.csv` igual. No hay atributos, ni ratings, ni posiciones. La
  documentación oficial (monkeyibrowstudios.com, v83 a v87) sólo ofrece nombres, logos,
  competiciones y publicidad. **La fórmula no está en los datapacks.**
- **El motor es Cocos2d-x** (`org.cocos2dx.cpp.AppActivity`), no Unity, así que el plan
  de reversing es JS/Lua/C++ (ver `decompilar-apk.md`).
- **Podemos leer los ratings individuales de una captura**: 21 de 22 badges
  (`vision.py`, ver `vision.md`).

## Lo que dice la comunidad (sin confirmar)

- Reddit, comentario más votado del hilo "What is more important: overall rating or
  specific stats?" (u/Acrobatic_Lion_6661, 18 puntos): *"Rating is always better bc it
  adds up to the average of your attack rating defence rating and midfield rating;
  playing him out of position would simply decrease rating"*.
  → hipótesis: **cada media es el promedio de los jugadores asignados a esa línea**, y
  jugar fuera de posición baja el rating efectivo del jugador.
- Reddit, hilo "about midfield": *"the most important stats are attack and defense; the
  midfield contributes a little to both (I think)"*. → sugiere que el mediocampo
  pondera en las dos puntas, pero el autor dice "I think": no es dato.
- Guía en español (wscthedefinitiveguide.blogspot.com): el entrenamiento sube la
  valoración mejorando velocidad, pase, disparo, entradas y resistencia. Es decir, el
  OVR del jugador sale de atributos internos que la captura no muestra.
- NamuWiki (en.namu.wiki): describe el juego, la economía y los wonderkids; **no**
  documenta la fórmula de las tres medias.

Ninguna de estas fuentes es oficial ni está medida. Sirven como hipótesis, no como base.

## El test que decide: una sola captura

Con la alineación 4-3-3 de la captura que ya tenemos, cada hipótesis predice números
distintos. Los ratings leídos son:

```
DEF   Corda 65 | Orellana 65 | Tarón 65 | Torrent 65        PO  Monetti 66
MED   Kabalin 66 | Hoyos 68 | Ozuna 66
ATA   Menéndez 62 | Parini 66 | González 66
```

| hipótesis | defensa | mediocampo | ataque |
|---|---|---|---|
| H1: promedio de la línea | 65.0 → **65** | 66.67 → **67** | 64.67 → **65** |
| H2: defensa incluye al arquero | 65.2 → **65** | 67 | 65 |
| H3: truncar en vez de redondear | 65 | 66.67 → **66** | 64.67 → **64** |
| H4: suma de la línea | 260 | 200 | 194 |

Entonces:
- Si la pantalla dice **65 / 67 / 65**, es promedio redondeado y la fórmula queda
  prácticamente identificada con una sola medición.
- Si dice **65 / 66 / 64**, es promedio truncado.
- Si dice números tipo 260, es suma (improbable: ninguna interfaz muestra eso).
- Si no coincide con ninguna, hay pesos por posición o algo más (química, forma, estado).

Con H1/H2 la defensa no distingue si el arquero entra en el promedio (65 en ambos).
Eso se resuelve después con un cambio controlado: reemplazar al arquero por uno de
rating muy distinto y volver a leer.

## Qué falta después de eso

1. **Penalización por posición.** Poner un delantero de defensor y medir cuánto baja.
   Eso da el factor de castigo, que es lo que hace que la alineación óptima no sea
   simplemente "los once mejores".
2. **Formaciones disponibles** y qué línea alimenta cada slot en cada una.
3. **Objetivo**: maximizar def+med+ata, priorizar ataque, o maximizar el mínimo.

## Fuentes

- Reddit r/worldsoccerchampsgame: hilos 1k91vrx (overall vs stats) y 1sj9q0h (about midfield)
- Documentación oficial de datapacks: monkeyibrowstudios.com/worldsoccerchamps-dp-instructions/v87/instructions.html
- Datapack de ejemplo: github.com/lautaroemorales04-code/Brazil-2014-WSC-DataPack
- Guía en español: wscthedefinitiveguide.blogspot.com
- NamuWiki: en.namu.wiki/w/World Soccer Champs
