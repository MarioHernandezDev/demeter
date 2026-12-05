# Plan · Zona «toda la parcela»

**Problema.** Muchas parcelas son enteras de árboles, de cultivo o de invernadero. Hoy, para decirlo, hay que
crear una zona y volver a dibujar a mano el contorno que ya se dibujó al crear la parcela:

- En «Editar finca» (3D) la tarjeta de zona pone un cuadrado de 20 × 20 m (`LADO_ZONA_M`,
  `nuevo()` en `demeter/state/editar_finca.py`) que luego hay que ajustar.
- En el editor 2D (`assets/gemelo/elementos.jsx`, capa `zonas`) se traza el polígono punto a punto.

**Idea.** Un botón «Toda la parcela» que crea la zona del tipo elegido con el contorno de la parcela tal cual.
Sin modo nuevo ni dato nuevo en la API: es una zona normal cuyo anillo es una copia de `boundary`
(la API ya la acepta: `PUT …/zonas` solo comprueba que cae en la caja de la parcela).

**Estética.** Se reutiliza lo que ya hay: en el 3D, el mismo botón mini que «Pasar todos los árboles a…»
(`pn-btn pn-btn--linea pn-btn--mini ef-todos`); en el 2D, un `em-dock__btn` más en el dock de la capa.
Nada de colores ni componentes nuevos.

---

### Fase 1 · «Toda la parcela» en Editar finca (3D) ✅

- `EditarFincaState.zona_entera()`: con una tarjeta `zone:*` elegida, añade
  `{"type": "zone", "subtype": sub, "id": None, "geometry": <copia de boundary>, "crop": cultivo_por_defecto(...)}`
  con `_cambiar` (entra en deshacer).
- Si ya hay una zona igual a la parcela (mismo anillo), no duplicar: `rx.toast.info("La parcela entera ya es una zona")`.
- En `pages/editar_finca.py`, `_grupo("Plantación")`: el botón aparece cuando la tarjeta elegida es de zona,
  junto al de «Pasar todos los árboles…». Texto: «Toda la parcela es <tipo>».

Commit: `feat(editar-finca): zona de toda la parcela sin redibujar el contorno`

### Fase 2 · Lo mismo en el editor 2D ✅

- `elementos.jsx`: en la capa `zonas`, botón «Toda la parcela» en el dock (sin tecla nueva si no hace falta).
  Hace `crear({ type: "Polygon", coordinates: [contorno] })` con el `contorno` que ya recibe por props.
  Desactivado si `contorno.length < 3`.
- Subtipo: el que esté elegido en la capa, como al dibujar.

Commit: `feat(gemelo): botón «Toda la parcela» en la capa Zonas`

### Fase 3 · Que no se desfase al editar el perímetro ✅

- Si se cambia el perímetro (fase 11 del plan del editor), las zonas cuyo anillo era el contorno viejo
  pasan al nuevo; las demás se quedan como están (ya avisa de lo que queda fuera).
- Comparar anillos con tolerancia (~1 cm), no por igualdad exacta de floats.

Commit: `fix(editar-finca): la zona de toda la parcela sigue al perímetro`

### Fase 4 · Pruebas y docs ✅

- Tests: `zona_entera` crea una zona con el anillo de la parcela; no duplica; el `PUT …/zonas` la acepta;
  el cambio de perímetro la arrastra.
- `docs/plan-editor-finca.md` fase 9c: una línea que apunte a este plan. Guía de Demetreo si menciona dibujar zonas.

Commit: `test: zona de toda la parcela`

---

**Fuera de alcance:** mezclar tipos en una misma zona, o «el resto de la parcela» (parcela menos las zonas ya
dibujadas). Si se pide, sería una fase aparte con resta de polígonos.
