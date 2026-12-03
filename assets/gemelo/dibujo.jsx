// Ayudas comunes para dibujar en el mapa (contorno, muros, zonas, filas de árboles):
//
// * useAutoPan: mientras se dibuja, al llevar el ratón cerca del borde del mapa este se desplaza
//   solo hacia ese lado, para seguir dibujando una finca que no cabe en la pantalla. Arrastrar el
//   mapa y la rueda siguen funcionando como siempre.
// * AvisoDibujo: banda arriba del mapa que deja claro si se puede dibujar: «Acércate» (con botón)
//   cuando se está demasiado lejos, o «Dibujando…» con lo que se puede hacer. Además marca el mapa
//   con un borde verde mientras hay un trazo a medias.
import { useEffect, useState } from "react";
import { createPortal } from "react-dom";
import { empuje } from "./empuje.js";

export const ZOOM_DIBUJO = 15.5; // como ZOOM_DIBUJO en demeter/state/parcela_nueva.py
export function useAutoPan(mapa, activo) {
  useEffect(() => {
    if (!mapa || !activo) return undefined;
    const lienzo = mapa.getCanvasContainer();
    const visible = mapa.getContainer().parentElement || lienzo;
    let vector = [0, 0];
    let pulsado = false;
    let pedido = 0;
    const paso = () => {
      pedido = 0;
      if (pulsado || (!vector[0] && !vector[1])) return;
      mapa.panBy(vector, { duration: 0 });
      pedido = requestAnimationFrame(paso);
    };
    const mover = (e) => {
      const r = visible.getBoundingClientRect();
      vector = empuje(e.clientX - r.left, e.clientY - r.top, r.width, r.height);
      if ((vector[0] || vector[1]) && !pedido) pedido = requestAnimationFrame(paso);
    };
    const parar = () => { vector = [0, 0]; };
    const abajo = () => { pulsado = true; };
    const arriba = () => { pulsado = false; };
    lienzo.addEventListener("mousemove", mover);
    lienzo.addEventListener("mouseleave", parar);
    lienzo.addEventListener("mousedown", abajo); // arrastrando ya se mueve a mano
    window.addEventListener("mouseup", arriba);
    return () => {
      cancelAnimationFrame(pedido);
      lienzo.removeEventListener("mousemove", mover);
      lienzo.removeEventListener("mouseleave", parar);
      lienzo.removeEventListener("mousedown", abajo);
      window.removeEventListener("mouseup", arriba);
    };
  }, [mapa, activo]);
}

function useZoom(mapa) {
  const [zoom, setZoom] = useState(() => (mapa ? mapa.getZoom() : 20));
  useEffect(() => {
    if (!mapa) return undefined;
    const f = () => setZoom(mapa.getZoom());
    f();
    mapa.on("zoomend", f);
    return () => mapa.off("zoomend", f);
  }, [mapa]);
  return zoom;
}

/** ``modo``: true si la herramienta elegida dibuja; ``trazando``: si hay un trazo a medias. */
export function AvisoDibujo({ mapa, modo, trazando, que = "", fin = "Intro o doble clic para terminar · Esc cancela" }) {
  const zoom = useZoom(mapa);
  const lejos = modo && zoom < ZOOM_DIBUJO;
  useAutoPan(mapa, modo && trazando);
  useEffect(() => {
    if (!mapa) return undefined;
    const c = mapa.getContainer();
    c.classList.toggle("gm-dibujando", Boolean(modo && trazando));
    c.classList.toggle("gm-modo-dibujo", Boolean(modo));
    return () => { c.classList.remove("gm-dibujando"); c.classList.remove("gm-modo-dibujo"); };
  }, [mapa, modo, trazando]);
  if (!modo || !mapa) return null;
  const caja = mapa.getContainer().parentElement || mapa.getContainer();
  if (lejos) {
    return createPortal(
      <div className="gm-aviso gm-aviso--lejos" role="status">
        <span>Estás muy lejos para dibujar con precisión.</span>
        <button type="button" onClick={() => mapa.easeTo({ zoom: 17.5, duration: 600 })}>Acercar aquí</button>
      </div>, caja,
    );
  }
  return createPortal(
    <div className={`gm-aviso${trazando ? " gm-aviso--activo" : ""}`} role="status">
      <span className="gm-aviso__punto" aria-hidden="true" />
      {trazando
        ? <span><b>Dibujando{que ? ` ${que}` : ""}.</b> Arrastra el mapa<span className="gm-aviso__raton"> o lleva el ratón al borde</span> para moverte. {fin}</span>
        : <span><b>Modo dibujo.</b> Toca el mapa para empezar{que ? ` ${que}` : ""}.</span>}
    </div>, caja,
  );
}
