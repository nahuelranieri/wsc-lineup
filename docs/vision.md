# Capa de visión

Primer prototipo funcionando sobre una captura real de la pantalla "Gestión de Equipo"
(2340x1080, Galaxy S22). Sin tesseract, sin modelos, sin dependencias fuera de PIL.

## Cómo ancla

El número del badge es **texto blanco (luma ≥ 200) con fondo casi negro (≤ 45 en los tres
canales)**. Esa combinación no aparece en ningún otro texto de la pantalla: los títulos
están sobre verde, los nombres sobre verde oscuro o gris, los importes sobre azul. Así que
"blanco rodeado de negro" sirve de firma y no hace falta detectar el círculo ni el borde
plateado, que es lo que primero intenté y fallaba (el badge mide ~60 px, no 34, y el
borde blanco parte el disco en componentes que no pasaban el filtro de forma).

## Cómo lee

1. Componentes conexas del mapa blanco, filtradas por tamaño de dígito (16-34 px de alto).
2. Agrupación en números por proximidad horizontal (gap ≤ 9 px) y solapamiento vertical.
3. Cada glifo se normaliza a 10x16 y se compara contra plantillas guardadas
   (`agent/templates/digits.json`) por distancia de Hamming.
4. El texto resultante se filtra: 2 dígitos y valor 30-99 = rating.

## Resultado en la primera prueba

21 de 22 badges leídos, y los 21 coinciden exactamente con la lectura a ojo de la captura.
El que falta (Olguin, 60) está cortado por el borde inferior del panel: el "6" no forma
componente completa.

## Límites conocidos

- **Plantillas de una sola captura.** Sirven para este build, esta resolución y esta
  escala de fuente. Si una actualización cambia la tipografía, hay que rehacerlas con
  `vision.py templates` y volver a etiquetar los grupos (es un comando, con la hoja de
  glifos como guía).
- **Sin coordenadas fijas.** La cancha es una perspectiva 3D y los badges se mueven con
  la formación, así que todo se detecta por apariencia. Es más robusto, y también más
  lento (~0.6 s por pantalla).
- **Falta leer las posiciones.** Las etiquetas (DC, MO, MC, LI, LD, FI, ED, DF, PO) son
  letras oscuras sobre óvalo lavanda: otra tanda de plantillas, misma maquinaria.
- **Falta leer las tres medias del equipo.** Están en otra pantalla, que todavía no vi.
