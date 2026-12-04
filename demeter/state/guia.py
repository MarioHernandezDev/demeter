"""Guía de Demetreo con foco: «Editar finca» y cada paso del asistente de parcela nueva.

Cada pantalla (o paso del asistente) tiene su guía en ``GUIAS``. Cada paso lleva un ``foco``: el
``data-foco`` de lo que explica; ``guia.js`` lo ilumina, oscurece el resto y lleva el bocadillo a su lado
(sin foco, o si no está en pantalla, el bocadillo se queda abajo a la izquierda). Sale sola la primera vez
que se ve cada guía (se recuerda en el navegador), se repite con el botón «?» y «Omitir» la apaga en todas.
"""

from __future__ import annotations

import reflex as rx

TODAS = "*"  # en ``vistas``: «Omitir», no sacar ninguna sola

_P = dict[str, str]


def _p(titulo: str, texto: str, foco: str = "", animo: str = "ok") -> _P:
    return {"titulo": titulo, "texto": texto, "foco": foco, "animo": animo}


GUIAS: dict[str, list[_P]] = {
    # ---- asistente de parcela nueva (/parcelas/nueva): una por paso (PASOS)
    "datos": [
        _p("Hola, soy Demetreo", "Te acompaño a crear la parcela. Son seis pasos; aquí ves en cuál estás.", "pasos"),
        _p("Nombre y sitio", "Ponle un nombre que reconozcas y el municipio o paraje: con él centro el mapa.", "nombre"),
        _p("Qué cultivas", "Elige el cultivo principal. Luego puedes poner árboles de otros.", "cultivo"),
        _p("El agua", "Si riegas desde un depósito o una balsa, dímelo; es opcional.", "agua"),
        _p("Seguimos", "Con nombre y sitio, «Siguiente» pasa a marcar el borde.", "acciones"),
    ],
    "como": [
        _p("Cómo marcar el borde", "Sobre el mapa tocas cada esquina en la foto aérea. Si no se ve bien, "
           "«Manualmente» te deja escribir las medidas.", "como"),
    ],
    "contorno": [
        _p("El mapa", "Toca en cada esquina siguiendo la linde y cierra tocando el primer punto. "
           "Luego puedes arrastrar los puntos para afinar.", "mapa"),
        _p("Cómo va", "Aquí ves la superficie y si el borde ya vale.", "datos"),
        _p("Atajos", "Intro cierra, Ctrl Z deshace y Supr quita el punto elegido.", "atajos"),
        _p("Crear", "Cuando esté listo, crea la parcela (o guarda el borde nuevo).", "acciones", "alerta"),
    ],
    "bancales": [
        _p("Las capas", "Aquí pones lo que hay en la finca, por capas: bancales, zonas, árboles y sensores.", "capas"),
        _p("Los bancales", "«Detectar» busca los muros con el relieve; si no acierta, dibújalos a mano.", "detectar"),
        _p("El mapa", "Lo que eliges en cada capa se pone tocando el mapa.", "mapa"),
        _p("Árboles", "En «Árboles» eliges el cultivo y los pones de uno en uno o rellenando una zona.", "capa-arboles"),
        _p("En 3D", "Este botón enseña cómo queda en 3D mientras lo pones.", "capa-3d"),
        _p("Guardar", "«Guardar y ver en 3D» lo guarda y pasa al gemelo. Si no tiene bancales, «Saltar».",
           "acciones", "alerta"),
    ],
    "gemelo": [
        _p("Tu gemelo digital", "Tu finca en 3D con el relieve real. Arrastra para girar y usa la rueda para acercarte.",
           "mapa"),
        _p("Las cotas", "Toca un bancal para elegirlo y súbelo o bájalo con ↑ ↓ si no coincide con la realidad.", "datos"),
        _p("Terminar", "Si cambias cotas, guárdalas; luego «Terminar».", "acciones", "alerta"),
    ],
    "listo": [
        _p("¡Hecho!", "La parcela ya está en tus parcelas. Con «Equipar tu finca» pones árboles, riego, "
           "sensores e invernaderos sobre el 3D.", "acciones"),
    ],
    # ---- «Editar finca» (/parcelas/finca)
    "finca": [
        _p("Hola, soy Demetreo", "Esta es tu finca en 3D, con su relieve. Arrástrala para girarla y usa la rueda "
           "(o pellizca) para acercarte.", "mapa"),
        _p("Plantación", "Elige un árbol o una zona y toca el terreno donde va (si la finca entera es de un tipo, "
           "«Toda la parcela es de…»). Tocar algo ya puesto lo elige para «Mover», «Borrar» o «Soltar».", "Plantación"),
        _p("El riego", "Las tuberías se trazan tocando punto a punto y se cierran con «Terminar línea». "
           "Si empiezan cerca de un depósito, se enganchan a él.", "Riego"),
        _p("El agua", "Pon los depósitos y balsas de donde sale el riego.", "Agua"),
        _p("Los sensores", "Ponlos donde estarán en el campo, o pulsa «Recomendar dónde ponerlos». Al guardar reciben "
           "su código y verás cómo conectarlos.", "Sensores"),
        _p("Construcciones", "Invernaderos (con su tipo y altura), muros de bancal y caminos. Si pisan árboles, "
           "te aviso.", "Construcciones"),
        _p("Guardar", "Nada se guarda hasta pulsar «Guardar»; «Deshacer» vuelve atrás. Esta guía sale otra vez con "
           "el botón «?».", "pie", "alerta"),
    ],
}

_VACIO = {"titulo": "", "texto": "", "foco": "", "animo": "ok"}


class GuiaState(rx.State):
    """Qué guía está abierta y en qué paso; ``vistas``: las ya vistas (o ``TODAS`` tras «Omitir»)."""

    guia: str = ""
    paso: int = -1  # −1: cerrada
    vistas: str = rx.LocalStorage("", name="demeter_guias")

    def _pasos(self) -> list[_P]:
        return GUIAS.get(self.guia, [])

    @rx.var
    def actual(self) -> dict[str, str]:
        pasos = self._pasos()
        n = len(pasos)
        g = pasos[self.paso] if 0 <= self.paso < n else _VACIO
        return {**g, "etiqueta": f"Guía · {self.paso + 1} de {n}", "ultimo": "si" if self.paso == n - 1 else ""}

    @rx.var
    def puntos(self) -> list[str]:
        return ["is-activo" if i == self.paso else "" for i in range(len(self._pasos()))]

    @rx.event
    def al_ver(self, clave: str):
        """Al llegar a una pantalla o paso: su guía sale sola si no se ha visto (ni se omitieron todas)."""
        vistas = self.vistas.split(",")
        if clave in GUIAS and TODAS not in vistas and clave not in vistas:
            self.guia, self.paso = clave, 0
        elif self.paso >= 0 and self.guia != clave:
            self.paso = -1  # la de otro paso no se queda abierta

    @rx.event
    def empezar(self, clave: str):
        """El botón «?»: la guía de esta pantalla desde el principio, cuantas veces se quiera."""
        if clave in GUIAS:
            self.guia, self.paso = clave, 0

    @rx.event
    def siguiente(self):
        if self.paso >= len(self._pasos()) - 1:
            self.terminar()
        else:
            self.paso += 1

    @rx.event
    def anterior(self):
        self.paso = max(0, self.paso - 1)

    @rx.event
    def terminar(self):
        vistas = [v for v in self.vistas.split(",") if v]
        if self.guia and self.guia not in vistas:
            vistas.append(self.guia)
        self.paso, self.vistas = -1, ",".join(vistas)

    @rx.event
    def omitir(self):
        """«Omitir»: se cierra y ya no sale sola en ninguna pantalla (el «?» sigue abriéndola)."""
        self.paso, self.vistas = -1, TODAS
