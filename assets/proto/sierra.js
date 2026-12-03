// Portada · primera visita de la sesión: las crestas de la sierra se dibujan en líneas (de la del fondo
// hacia delante, con una punta que brilla) y después entra la foto. Con «reducir movimiento», en visitas
// siguientes o si algo falla, no hace nada: el SVG está oculto por CSS y la foto sale como siempre.
const svg = document.querySelector(".sierra");
const primeraVez = () => {
  try {
    if (sessionStorage.getItem("portada:sierra")) return false;
    sessionStorage.setItem("portada:sierra", "1");
  } catch { /* sin sessionStorage: se dibuja, como en una primera visita */ }
  return true;
};

if (svg && !matchMedia("(prefers-reduced-motion: reduce)").matches && primeraVez()) {
  const EASE = "cubic-bezier(.23, 1, .32, 1)"; // --ease de proto.css
  const anims = [];
  // fill "backwards": cada pieza espera en su primer fotograma; al acabar manda otra vez el CSS
  const anima = (el, frames, o) => anims.push(el.animate(frames, { easing: EASE, fill: "backwards", ...o }));

  const puntas = svg.querySelector(".sierra__puntas");
  svg.querySelectorAll(".sierra__trazos path").forEach((p, i) => {
    const t = { delay: i * 90, duration: 1100 };
    anima(p, [{ strokeDashoffset: 1 }, { strokeDashoffset: 0 }], t);
    // la punta es un trozo corto del mismo trazo que va delante y se apaga al llegar
    const punta = puntas.appendChild(p.cloneNode());
    anima(punta, [{ strokeDashoffset: .012, opacity: 1 }, { opacity: 1, offset: .75 }, { strokeDashoffset: -.988, opacity: 0 }],
      { ...t, fill: "both" });
  });
  // la foto entra enfocándose (las dos capas igual, para que la montaña recortada siga encajando)
  svg.parentNode.querySelectorAll(":scope > img").forEach((n) =>
    anima(n, [{ opacity: 0, transform: "scale(1.04)", filter: "blur(6px)" }, { opacity: 1, transform: "none", filter: "none" }],
      { delay: 1200, duration: 1100 }));
  // el nombre sube desde detrás de la sierra: la capa recortada de delante lo tapa mientras sube;
  // la copia que va delante de la montaña solo aparece al llegar
  // 120 % de su propia altura: lo justo para quedar bajo la cresta, en escritorio y en móvil
  const sube = [{ transform: "translateY(120%)" }, { transform: "none" }], t = { delay: 1650, duration: 1000 };
  // (oculto hasta que empieza a subir: antes la foto aún es transparente y se le vería debajo)
  anima(svg.parentNode.querySelector(".scene__word:not(.scene__word--over)"), [{ ...sube[0], opacity: 0 }, { opacity: 1, offset: .12 }, sube[1]], t);
  anima(svg.parentNode.querySelector(".scene__word--over"), [{ ...sube[0], opacity: 0 }, { opacity: 0, offset: .6 }, { ...sube[1], opacity: 1 }], t);
  // las líneas se quedan un momento tenues sobre la foto, como un plano encima, y se van
  anima(svg, [{ opacity: 1 }, { opacity: .2, offset: .35 }, { opacity: .2, offset: .7 }, { opacity: 0 }], { delay: 1300, duration: 1300 });

  // Empieza cuando se quita la pantalla del aguacate (carga.js pone dm-listo); si no llega, a los 8 s.
  anims.forEach((a) => a.pause());
  const raiz = document.documentElement;
  let ido = false;
  const empieza = () => { if (!ido) { ido = true; anims.forEach((a) => a.play()); } };
  if (raiz.classList.contains("dm-listo")) empieza();
  else {
    const mira = new MutationObserver(() => { if (raiz.classList.contains("dm-listo")) { mira.disconnect(); empieza(); } });
    mira.observe(raiz, { attributes: true, attributeFilter: ["class"] });
    setTimeout(() => { mira.disconnect(); empieza(); }, 8000);
  }
}
