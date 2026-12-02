"""Catálogo de lo que se puede añadir a una finca (editor de fincas, fase 4, #142).

Un solo sitio con cada elemento: categoría, nombre, descripción, dibujito (SVG) y el tipo y subtipo con
que se guarda en la API. ``activo`` dice si «Editar finca» ya sabe colocarlo; los demás se ven con la fase
que los trae (riego y agua: fase 5; sensores: fase 6; construcciones: fase 3b, #147). Los colores salen de
``PALETA`` en ``assets/gemelo/modelos3d.js``, para que el dibujito y el 3D se parezcan.
"""

from __future__ import annotations

from demeter.services import sensores_catalogo

CATEGORIAS = ("Plantación", "Riego", "Agua", "Sensores", "Construcciones")

# Como PALETA en assets/gemelo/modelos3d.js
COPA = {"aguacate": "#2f6b2a", "mango": "#3f8a2e", "chirimoya": "#5f9a3a", "olivo": "#7d9468", "almendro": "#8fae5a",
        "cítricos": "#3c7f34"}
TRONCO, ARISTA, AGUA, DEPOSITO, POSTE = "#7a5a3c", "#9aa5a8", "#3d86a8", "#d9dedc", "#56626a"
TUBERIA = {"principal": "#2f6f91", "lateral": "#5aa7c9"}
ZONA = {"arboles": "#6fcf5a", "cultivo": "#e0b84a", "invernadero": "#bcd7e6"}  # como TIPOS_ZONA


def _svg(cuerpo: str) -> str:
    return (f'<svg viewBox="0 0 40 40" width="40" height="40" fill="none" stroke-linecap="round" '
            f'stroke-linejoin="round" aria-hidden="true">{cuerpo}</svg>')


def icono_arbol(copa: str) -> str:
    return _svg(f'<path d="M20 25v10" stroke="{TRONCO}" stroke-width="3"/>'
                f'<circle cx="20" cy="17" r="11" fill="{copa}"/><circle cx="16" cy="13" r="3.5" fill="#fff" opacity=".18"/>')


def icono_zona(color: str) -> str:
    return _svg(f'<rect x="5" y="7" width="30" height="26" rx="3" fill="{color}" fill-opacity=".35" stroke="{color}" '
                f'stroke-width="2" stroke-dasharray="4 3"/>')


def icono_tuberia(color: str, grosor: float) -> str:
    return _svg(f'<path d="M4 28c8 0 8-16 16-16s8 16 16 16" stroke="{color}" stroke-width="{grosor}"/>')


def icono_deposito() -> str:
    return _svg(f'<rect x="8" y="9" width="24" height="24" rx="4" fill="{DEPOSITO}" stroke="{ARISTA}" stroke-width="2"/>'
                f'<path d="M10 22h20v8a3 3 0 0 1-3 3H13a3 3 0 0 1-3-3z" fill="{AGUA}"/>')


def icono_sensor(color: str) -> str:
    return _svg(f'<path d="M20 18v17" stroke="{POSTE}" stroke-width="2.5"/>'
                f'<circle cx="20" cy="12" r="7" fill="{color}"/><path d="M13 35h14" stroke="{POSTE}" stroke-width="2"/>')


def icono_invernadero(tipo: str) -> str:
    techo = {"multitunel": "M5 18q7.5-10 15 0q7.5-10 15 0", "raspa": "M5 18l15-10 15 10", "plano": "M5 13h30"}[tipo]
    return _svg(f'<path d="{techo}V33H5z" fill="#f4f7f6" stroke="{ARISTA}" stroke-width="2"/>'
                f'<path d="M12 20v13M20 20v13M28 20v13" stroke="{ARISTA}" stroke-width="1.2"/>')


def icono_muro() -> str:
    return _svg('<path d="M4 14h32v18H4z" fill="#dbd1bd" stroke="#a8977a" stroke-width="2"/>'
                '<path d="M4 23h32M14 14v9M26 14v9M9 23v9M20 23v9M31 23v9" stroke="#a8977a" stroke-width="1.5"/>')


def icono_camino() -> str:
    return _svg('<path d="M12 36 17 4M28 36 23 4" stroke="#b9a37f" stroke-width="2"/>'
                '<path d="M20 31v-4M20 21v-4M20 11V8" stroke="#e8dcc4" stroke-width="2"/>')


def _el(clave: str, categoria: str, nombre: str, descripcion: str, icono: str, tipo_api: str, subtipo: str,
        activo: bool, fase: str = "") -> dict:
    return {"clave": clave, "categoria": categoria, "nombre": nombre, "descripcion": descripcion, "icono": icono,
            "tipo_api": tipo_api, "subtipo": subtipo, "activo": activo, "fase": fase}


INVERNADEROS = {"multitunel": "Multitúnel", "raspa": "Raspa y amagado", "plano": "Plano (parral)"}

ELEMENTOS: list[dict] = [
    *[_el(f"tree:{c}", "Plantación", c.capitalize(), "Un árbol donde toques", icono_arbol(color), "tree", c, True)
      for c, color in COPA.items()],
    _el("zone:arboles", "Plantación", "Zona de árboles", "Frutales: aguacate, mango, olivo…", icono_zona(ZONA["arboles"]),
        "zone", "arboles", True),
    _el("zone:cultivo", "Plantación", "Zona de cultivo", "Hortícola al aire libre", icono_zona(ZONA["cultivo"]),
        "zone", "cultivo", True),
    _el("zone:invernadero", "Plantación", "Zona bajo plástico", "Cultivo de invernadero", icono_zona(ZONA["invernadero"]),
        "zone", "invernadero", True),
    _el("pipe:principal", "Riego", "Tubería principal", "La que sale del depósito o la red",
        icono_tuberia(TUBERIA["principal"], 4.5), "pipe", "principal", False, "Fase 5"),
    _el("pipe:lateral", "Riego", "Manguera lateral", "Goteo a lo largo de una fila", icono_tuberia(TUBERIA["lateral"], 2.5),
        "pipe", "lateral", False, "Fase 5"),
    _el("tank", "Agua", "Depósito o balsa", "Agua guardada para regar", icono_deposito(), "tank", "", False, "Fase 5"),
    *[_el(f"sensor:{t}", "Sensores", d["nombre"], d["para"], icono_sensor(d["color"]), "sensor", t, False, "Fase 6")
      for t, d in sensores_catalogo.CATALOGO.items()],
    *[_el(f"greenhouse:{t}", "Construcciones", f"Invernadero {n.lower()}", "Estructura con su tipo y altura",
          icono_invernadero(t), "greenhouse", t, False, "Fase 3b") for t, n in INVERNADEROS.items()],
    _el("wall", "Construcciones", "Muro", "Muro de bancal o de linde", icono_muro(), "wall", "", False, "Fase 3b"),
    _el("path", "Construcciones", "Camino", "Paso de tierra o de hormigón", icono_camino(), "path", "", False, "Fase 3b"),
]

POR_CLAVE: dict[str, dict] = {e["clave"]: e for e in ELEMENTOS}
