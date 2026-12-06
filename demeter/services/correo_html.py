"""Plantillas de los correos de Demeter, con el diseño de la app.

Cada función devuelve un :class:`Plantilla` con el asunto, el texto plano (para quien no ve HTML y como
alternativa) y el HTML. Los colores salen de ``demeter/theme.py``, así que si el equipo cambia la paleta,
los correos la siguen.

Un correo no es una web: los clientes (Gmail, Outlook…) ignoran casi todo el CSS moderno. Por eso el
HTML usa tablas, estilos en línea, el logo (el aguacate de la barra de la app, ``assets/marca/logo-negro.png``)
como PNG incrustado (``cid:logo``) y tipografías del sistema
(las de la app no se descargan en un correo). El texto va siempre escapado: un nombre de finca o de
usuario con ``<`` no puede romper el diseño ni colar HTML.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from html import escape

from demeter.theme import COLORES


_C = COLORES
_SANS = "system-ui,-apple-system,'Segoe UI',Roboto,Helvetica,Arial,sans-serif"
_SERIF = "'Instrument Serif',Georgia,'Times New Roman',serif"
_MONO = "ui-monospace,'SFMono-Regular',Menlo,Consolas,'Courier New',monospace"
_BLANCO = "#fbfcfb"

# (etiqueta, color del punto, color del texto) de cada tipo de alerta.
_ESTADOS = {
    "LOW": ("Bajo", _C["acento"], _C["acento"]),
    "HIGH": ("Alto", _C["acento"], _C["acento"]),
    "OFFLINE": ("Sin señal", _C["sin_senal"], _C["tinta_suave"]),
}


@dataclass(frozen=True)
class Plantilla:
    asunto: str
    texto: str
    html: str


@dataclass(frozen=True)
class AlertaCorreo:
    """Una alerta tal como se cuenta en el correo."""

    sensor: str  # nombre legible: «Bancal 3»
    sensor_id: str  # «h001»
    tipo: str  # LOW | HIGH | OFFLINE
    mensaje: str  # «19 % por debajo del umbral (25 %)»


def url_publica() -> str:
    return os.environ.get("DEMETER_PUBLIC_URL", "http://localhost:3000").rstrip("/")


def _e(texto: object) -> str:
    return escape(str(texto), quote=True)


# ---------------------------------------------------------------- piezas

def _boton(texto: str, url: str) -> str:
    # Botón «a prueba de Outlook»: una celda con fondo y un enlace dentro.
    return (
        f'<table role="presentation" cellspacing="0" cellpadding="0" border="0" style="margin:26px 0 6px">'
        f'<tr><td bgcolor="{_C["acento"]}" style="background:{_C["acento"]};border-radius:999px">'
        f'<a href="{_e(url)}" style="display:inline-block;padding:13px 26px;font:600 15px {_SANS};'
        f'color:#ffffff;text-decoration:none">{_e(texto)}</a></td></tr></table>'
    )


def _parrafo(texto: str, suave: bool = False) -> str:
    color = _C["tinta_suave"] if suave else _C["tinta"]
    return f'<p style="margin:0 0 14px;font:400 16px/1.55 {_SANS};color:{color}">{texto}</p>'


def _enlace_alternativo(url: str) -> str:
    return (
        f'<p style="margin:18px 0 0;font:400 12.5px/1.5 {_SANS};color:{_C["tinta_suave"]}">'
        f'Si el botón no funciona, copia este enlace en el navegador:<br>'
        f'<a href="{_e(url)}" style="color:{_C["acento"]};word-break:break-all">{_e(url)}</a></p>'
    )


_LEMA = "Sensores de parcela en tiempo real para la Costa Tropical."
_FIRMA = "El equipo de Demeter"


def _marco(preheader: str, titulo: str, cuerpo: str, pie: str, etiqueta: str = "Demeter · riego y sensores") -> str:
    """El cascarón común: fondo de papel, cabecera con el logo, tarjeta y pie.

    ``etiqueta`` es la línea pequeña sobre el título: dice de qué trata cada tipo de correo."""
    return f"""<!doctype html>
<html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="color-scheme" content="light"><title>{_e(titulo)}</title></head>
<body style="margin:0;padding:0;background:{_C["papel"]}">
<div style="display:none;max-height:0;overflow:hidden;opacity:0;font-size:1px;line-height:1px">{_e(preheader)}</div>
<table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0" bgcolor="{_C["papel"]}" style="background:{_C["papel"]}">
<tr><td align="center" style="padding:28px 14px">
 <table role="presentation" width="560" cellspacing="0" cellpadding="0" border="0" style="width:100%;max-width:560px">
  <tr><td style="padding:0 6px 16px">
   <table role="presentation" cellspacing="0" cellpadding="0" border="0"><tr>
    <td style="vertical-align:middle"><img src="cid:logo" width="28" height="40" alt="" style="display:block;border:0"></td>
    <td style="vertical-align:middle;padding-left:10px;font:400 28px/1 {_SERIF};color:{_C["tinta"]};letter-spacing:.2px">Demeter</td>
   </tr></table>
  </td></tr>
  <tr><td bgcolor="{_BLANCO}" style="background:{_BLANCO};border:1px solid #d3d8d6;border-radius:18px;padding:34px 34px 30px">
   <div style="font:500 11.5px {_MONO};letter-spacing:1.6px;text-transform:uppercase;color:{_C["acento"]};margin:0 0 10px">{_e(etiqueta)}</div>
   <h1 style="margin:0 0 18px;font:400 30px/1.15 {_SERIF};color:{_C["tinta"]}">{_e(titulo)}</h1>
   {cuerpo}
  </td></tr>
  <tr><td style="padding:18px 10px 0;font:400 12.5px/1.6 {_SANS};color:{_C["tinta_suave"]};text-align:center">{pie}<br>
   <span style="font:400 15px/1.5 {_SERIF};color:{_C["tinta"]}">{_e(_LEMA)}</span></td></tr>
 </table>
</td></tr></table></body></html>"""


_PIE_CUENTA = "Has recibido este correo porque se usó esta dirección en Demeter."


def _firma() -> str:
    return (f'<p style="margin:22px 0 0;font:400 16px/1.5 {_SANS};color:{_C["tinta"]}">Un saludo,<br>'
            f'<span style="font:400 20px/1.4 {_SERIF}">{_e(_FIRMA)}</span></p>')


def _plantilla_cuenta(asunto: str, titulo: str, saludo: str, parrafos: list[str], boton: str, url: str,
                      nota: str, etiqueta: str = "Tu cuenta de Demeter") -> Plantilla:
    cuerpo = _parrafo(_e(saludo))
    cuerpo += "".join(_parrafo(_e(p)) for p in parrafos)
    cuerpo += _boton(boton, url) + _enlace_alternativo(url)
    cuerpo += _parrafo(_e(nota), suave=True).replace("margin:0 0 14px", "margin:22px 0 0") + _firma()
    texto = "\n\n".join([saludo, *parrafos, f"{boton}: {url}", nota, f"Un saludo,\n{_FIRMA}"]) + "\n"
    return Plantilla(asunto, texto, _marco(parrafos[0], titulo, cuerpo, _e(_PIE_CUENTA), etiqueta))


# ---------------------------------------------------------------- correos de cuenta

def verificacion(username: str, url: str) -> Plantilla:
    return _plantilla_cuenta(
        "Verifica tu correo en Demeter", "Activa tu cuenta", f"Hola {username},",
        ["Te damos la bienvenida a Demeter. Para activar tu cuenta, confirma que este correo es tuyo "
         "(el enlace vale 48 horas)."],
        "Verificar mi correo", url, "Si no has sido tú, ignora este mensaje: no se activará nada.",
        "Bienvenida · verifica tu correo")


def cambio_correo(username: str, url: str) -> Plantilla:
    return _plantilla_cuenta(
        "Confirma tu nuevo correo en Demeter", "Confirma tu nuevo correo", f"Hola {username},",
        ["Has pedido cambiar el correo de tu cuenta de Demeter a este. Para confirmarlo, abre el enlace "
         "(vale 48 horas)."],
        "Confirmar el cambio", url, "Si no has sido tú, ignora este mensaje: tu correo actual no cambia.",
        "Tu cuenta · cambio de correo")


def restablecer(username: str, url: str) -> Plantilla:
    return _plantilla_cuenta(
        "Restablece tu contraseña de Demeter", "Elige una contraseña nueva", f"Hola {username},",
        ["Alguien (esperamos que tú) ha pedido restablecer tu contraseña. El enlace vale 1 hora y solo "
         "sirve una vez; al usarlo se cerrarán tus otras sesiones."],
        "Cambiar mi contraseña", url, "Si no lo has pedido tú, ignora este mensaje: tu contraseña sigue igual.",
        "Seguridad · contraseña")


def prueba(url: str) -> Plantilla:
    return _plantilla_cuenta(
        "Prueba de correo de Demeter", "El correo funciona", "Hola,",
        ["Si lees esto, Demeter puede enviar correos desde esta cuenta. Así se verán los avisos de tus "
         "fincas y los enlaces de cuenta."],
        "Abrir Demeter", url, "Es solo una prueba: no tienes que hacer nada.",
        "Prueba · configuración del correo")


# ---------------------------------------------------------------- avisos de sensores

def _fila_alerta(a: AlertaCorreo) -> str:
    etiqueta, punto, texto = _ESTADOS.get(a.tipo, _ESTADOS["OFFLINE"])
    return (
        f'<tr><td style="padding:11px 0;border-top:1px solid #dde1df">'
        f'<table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0"><tr>'
        f'<td width="14" style="vertical-align:top;padding-top:6px"><div style="width:9px;height:9px;'
        f'border-radius:50%;background:{punto}"></div></td>'
        f'<td style="font:400 15px/1.45 {_SANS};color:{_C["tinta"]}">'
        f'<strong style="font-weight:600">{_e(a.sensor)}</strong> '
        f'<span style="font:500 11px {_MONO};letter-spacing:1px;text-transform:uppercase;color:{texto}">'
        f'· {etiqueta}</span><br><span style="color:{_C["tinta_suave"]}">{_e(a.mensaje)}</span></td>'
        f'</tr></table></td></tr>'
    )


_CONSEJO = {
    "LOW": "Un valor bajo: mira el panel de la finca para ver desde cuándo y si hace falta actuar (por ejemplo, regar).",
    "HIGH": "Un valor alto: comprueba en el panel si sigue subiendo y revisa la zona del sensor.",
    "OFFLINE": "Un sensor sin señal: revisa su batería y la cobertura; hasta que vuelva a enviar datos no se puede vigilar.",
}


def _consejos(tipos: set[str]) -> list[str]:
    """Una línea de ayuda por cada tipo de aviso presente, siempre en el mismo orden."""
    return [_CONSEJO[t] for t in ("LOW", "HIGH", "OFFLINE") if t in tipos]


def avisos(parcelas: dict[str, list[AlertaCorreo]], url: str | None = None) -> Plantilla:
    """Un correo con las alertas nuevas, agrupadas por finca. ``parcelas``: nombre → alertas."""
    url = url or url_publica()
    total = sum(len(v) for v in parcelas.values())
    if total == 0:
        raise ValueError("No hay alertas que contar")
    if len(parcelas) == 1:
        (nombre, lista), = parcelas.items()
        asunto = (f"Demeter: {lista[0].sensor} en {nombre} necesita atención" if total == 1
                  else f"Demeter: {total} avisos en {nombre}")
    else:
        asunto = f"Demeter: {total} avisos en {len(parcelas)} fincas"
    titulo = "Un sensor necesita atención" if total == 1 else f"{total} sensores necesitan atención"

    intro = ("Esto es lo último que ha detectado Demeter en tus fincas:" if len(parcelas) > 1
             else "Esto es lo último que ha detectado Demeter en tu finca:")
    cuerpo = _parrafo(intro)
    texto = [intro, ""]
    for nombre, lista in parcelas.items():
        cuerpo += (f'<div style="margin:20px 0 4px;font:500 12px {_MONO};letter-spacing:1.4px;'
                   f'text-transform:uppercase;color:{_C["tinta_suave"]}">{_e(nombre)}</div>'
                   f'<table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0">'
                   + "".join(_fila_alerta(a) for a in lista) + "</table>")
        texto.append(nombre.upper())
        texto += [f"  - {a.sensor} [{_ESTADOS.get(a.tipo, _ESTADOS['OFFLINE'])[0]}]: {a.mensaje}" for a in lista]
        texto.append("")
    consejos = _consejos({a.tipo for lista in parcelas.values() for a in lista})
    if consejos:
        cuerpo += (f'<div style="margin:20px 0 0;padding:14px 16px;border-radius:12px;background:{_C["papel"]}">'
                   + "".join(_parrafo(_e(c), suave=True).replace("margin:0 0 14px", "margin:0 0 6px") for c in consejos)
                   + "</div>")
        texto += ["Qué hacer:", *[f"  - {c}" for c in consejos], ""]
    cuerpo += _boton("Abrir el panel", url) + _enlace_alternativo(url) + _firma()
    texto += [f"Abrir el panel: {url}", "", f"Un saludo,\n{_FIRMA}"]
    pie = "Los avisos llegan a los administradores y técnicos de Demeter con el correo verificado."
    etiqueta = "Aviso de sensor" if total == 1 else "Avisos de tus fincas"
    html = _marco(asunto.removeprefix("Demeter: "), titulo, cuerpo, _e(pie), etiqueta)
    return Plantilla(asunto, "\n".join(texto) + "\n", html)
