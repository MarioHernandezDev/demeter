# Plan B de la demo: que nada dependa de internet ni de un solo portátil (ET, issue #10)

Tres niveles. Si falla uno, se pasa al siguiente **sin explicarlo**: el jurado solo ve que la demo sigue.

## Nivel 1 · Docker en el portátil (lo normal)

Todo dentro de un contenedor: la app y la base de datos de demo; el simulador, si se pide.

```bash
docker compose --profile simulador up --build   # el día antes, con internet: descarga y compila (unos minutos)
docker compose --profile simulador up           # el día de la final: arranca en segundos, sin internet
```

- Web en <http://localhost:3000>, API en `/api` y documentación en `/docs`.
- Con `--profile simulador` el simulador arranca en modo rápido (un día en 24 minutos), así el panel se mueve. Si la demo
  usa la app del móvil, arrancar sin él (`docker compose up`) para que no se mezclen las lecturas.
- Para empezar de cero (borra la base de datos de la demo): `docker compose down -v`.
- Sin internet, el clima de Open-Meteo y la ortofoto del IGN no llegan: el riego dice «esperar» y
  el mapa sale sin foto de satélite. **Ensayar la demo así al menos una vez.**

## Nivel 2 · Segundo portátil

El mismo `docker compose up` ya hecho en un segundo portátil, con la sesión iniciada y las pestañas
del guion abiertas. Cable HDMI y adaptador USB-C a mano.

## Nivel 3 · Vídeo de respaldo (3 minutos)

Si fallan los dos portátiles, se pone el vídeo y se narra encima con el mismo guion.

**Cómo grabarlo** (el día antes, con todo funcionando):

1. Pantalla a 1920×1080, modo claro, barra del navegador oculta (pantalla completa).
2. Grabar con OBS (o la grabación de pantalla del sistema) a 30 fps, **sin audio** (se narra en directo).
3. Seguir el guion de [guion.md](guion.md) en versión corta: portada (20 s) → Parcelas y guía de
   Demetreo (40 s) → panel y gemelo 3D (40 s) → riego programado (20 s) → «Datos de la finca» y chatbot (40 s)
   → alerta en vivo (20 s).
4. Guardarlo en el portátil **y** en un USB como `demeter-demo.mp4`, y probar que se abre sin internet.

## Lista de comprobación del día de la final

- [ ] Portátil cargado y cargador en la mochila.
- [ ] `docker compose up` probado **sin wifi** esa mañana.
- [ ] Contraseña de `admin` apuntada en papel (no en el portátil del proyector).
- [ ] Simulador corriendo y «En vivo» parpadeando antes de salir a presentar.
- [ ] Vídeo `demeter-demo.mp4` abierto y pausado en el segundo 0.
- [ ] Notificaciones del sistema y del móvil desactivadas.
- [ ] Quién lleva el teclado y quién habla, decidido; quién se encarga del plan B, también.
