"""Fichas ampliadas del catálogo de cultivos: categoría, calendario, enfermedades y plagas, y compañeros.

Es información de **consulta**, en código y no en la base de datos, para que valga en cualquier instalación
(también en una base ya migrada). Se une al cultivo por su nombre. Los rangos de aviso y el Kc siguen en
``crops`` / ``crop_ranges`` (``demeter/db/cultivos_datos.py``).

**AVISO: todo es ORIENTATIVO.** Son datos de conocimiento general para una finca del sur de España; ningún
agrónomo los ha validado. Las fechas varían con el clima, la variedad y la altitud. Las enfermedades dicen
con qué condiciones suelen aparecer y qué mirar, no son un diagnóstico ni una receta de tratamiento.

Formato de los meses: ``"3-5"`` es de marzo a mayo; vale dar la vuelta al año (``"11-2"``: de noviembre a
febrero) y juntar tramos con comas (``"3-4,9-10"``). Vacío, sin dato.
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass

# Agua de referencia: evapotranspiración (ET0) de un día normal de primavera o verano en el sur de España.
# Con el Kc del cultivo da una estimación orientativa de cuánta agua pide (``agua_orientativa``).
ET0_MM_DIA = 4.0
PRECIO_AGUA_M3 = 0.60  # €/m³, el mismo que usa el panel de economía (``datos_finca_vista.PRECIO_AGUA_M3``)

MESES = ("ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic")

# clave -> (emoji, nombre). El orden es el de las pestañas de la pantalla.
CATEGORIAS: dict[str, tuple[str, str]] = {
    "subtropical": ("🥑", "Subtropicales"),
    "citrico": ("🍋", "Cítricos"),
    "olivo_vid": ("🫒", "Olivo y vid"),
    "frutal": ("🍑", "Frutales"),
    "seco": ("🌰", "Frutos secos"),
    "rojo": ("🫐", "Frutos rojos"),
    "fruto": ("🍅", "Hortalizas de fruto"),
    "hoja": ("🥬", "Hortalizas de hoja"),
    "col": ("🥦", "Coles"),
    "raiz": ("🥕", "Raíz, bulbo y tallo"),
    "leguminosa": ("🫘", "Leguminosas"),
    "cereal": ("🌾", "Cereales y forrajes"),
    "industrial": ("🌻", "Industriales"),
    "aromatica": ("🌿", "Aromáticas"),
}


@dataclass(frozen=True)
class Enfermedad:
    """Una enfermedad o plaga: con qué se favorece y qué conviene hacer."""

    icono: str
    nombre: str
    tipo: str  # hongo, plaga o bacteria
    favorece: str
    consejo: str


ENFERMEDADES: dict[str, Enfermedad] = {
    "mildiu": Enfermedad("🍄", "Mildiu", "hongo", "Humedad ambiente alta (más del 85 %) con 10-25 ºC",
                         "Ventila, evita mojar las hojas y riega por goteo."),
    "oidio": Enfermedad("🍄", "Oídio", "hongo", "Tiempo seco y templado (20-30 ºC) con noches húmedas",
                        "Mejora la aireación y revisa las hojas jóvenes."),
    "botritis": Enfermedad("🍄", "Botritis (moho gris)", "hongo", "Más del 90 % de humedad ambiente con 15-22 ºC",
                           "Ventila, quita lo podrido y no dejes agua en la fruta."),
    "roya": Enfermedad("🍄", "Roya", "hongo", "Hojas mojadas muchas horas con 15-25 ºC",
                       "Retira las hojas enfermas y evita el riego por aspersión."),
    "antracnosis": Enfermedad("🍄", "Antracnosis", "hongo", "Calor húmedo (20-28 ºC y más del 85 % de humedad)",
                              "Poda para airear y retira la fruta afectada."),
    "phytophthora": Enfermedad("🍄", "Podredumbre de raíz (Phytophthora)", "hongo",
                               "Suelo encharcado o con mucha humedad durante días",
                               "Mejora el drenaje y no riegues si el suelo ya está húmedo."),
    "fusarium": Enfermedad("🍄", "Fusarium (marchitez)", "hongo", "Suelo cálido (25-30 ºC) y cultivo repetido en el mismo sitio",
                           "Rota el cultivo y arranca las plantas marchitas."),
    "alternaria": Enfermedad("🍄", "Alternaria", "hongo", "20-30 ºC con rocío o hojas húmedas",
                             "Evita el exceso de abono nitrogenado y limpia los restos."),
    "repilo": Enfermedad("🍄", "Repilo", "hongo", "Otoño y primavera húmedos (10-20 ºC)",
                         "Poda para dar aire y vigila las manchas en las hojas."),
    "moniliosis": Enfermedad("🍄", "Moniliosis", "hongo", "Primaveras lluviosas (15-25 ºC) durante la floración",
                             "Retira flores y frutos momificados."),
    "tizon": Enfermedad("🍄", "Tizón", "hongo", "Humedad ambiente superior al 90 % con 10-25 ºC",
                        "Evita mojar las hojas y vigila tras las lluvias."),
    "sclerotinia": Enfermedad("🍄", "Esclerotinia", "hongo", "Ambiente fresco y muy húmedo (10-20 ºC)",
                              "Rota el cultivo y no plantes demasiado denso."),
    "pulgon": Enfermedad("🐛", "Pulgón", "plaga", "Brotes tiernos y tiempo templado (15-25 ºC)",
                         "Mira el envés de las hojas y favorece a las mariquitas."),
    "mosca_blanca": Enfermedad("🐛", "Mosca blanca", "plaga", "Calor (20-30 ºC), sobre todo en invernadero",
                               "Usa trampas cromáticas amarillas y ventila."),
    "arana_roja": Enfermedad("🐛", "Araña roja", "plaga", "Calor y ambiente seco (más de 28 ºC y menos del 50 % de humedad)",
                             "Sube la humedad ambiente y revisa el envés de las hojas."),
    "trips": Enfermedad("🐛", "Trips", "plaga", "Tiempo seco y cálido (20-30 ºC)",
                        "Trampas azules y vigilar las flores."),
    "minador": Enfermedad("🐛", "Minador de hojas", "plaga", "Temperaturas suaves o cálidas (20-30 ºC)",
                          "Retira las hojas con galerías y usa trampas."),
    "tuta": Enfermedad("🐛", "Polilla del tomate (Tuta absoluta)", "plaga", "Calor (20-30 ºC) en invernadero o aire libre",
                       "Trampas de feromonas y revisar hojas y frutos."),
    "mosca_fruta": Enfermedad("🐛", "Mosca de la fruta", "plaga", "Fruta madura y calor (20-30 ºC)",
                              "Trampas y recoger pronto la fruta caída."),
    "mosca_olivo": Enfermedad("🐛", "Mosca del olivo", "plaga", "Verano y otoño suaves y húmedos (20-30 ºC)",
                              "Trampas y vigilar el momento de la cosecha."),
    "cochinilla": Enfermedad("🐛", "Cochinilla", "plaga", "Ambiente templado y sombra (20-28 ºC)",
                             "Poda para dar luz y vigila la melaza en las hojas."),
    "carpocapsa": Enfermedad("🐛", "Carpocapsa", "plaga", "Primavera y verano templados (15-28 ºC)",
                             "Trampas de feromonas y retirar la fruta con gusano."),
    "polilla_racimo": Enfermedad("🐛", "Polilla del racimo", "plaga", "Primavera templada y humedad media",
                                 "Trampas de feromonas y revisar los racimos."),
    "taladro": Enfermedad("🐛", "Taladro", "plaga", "Verano cálido (22-30 ºC)",
                          "Revisa los tallos y destruye los restos de la cosecha."),
    "nematodos": Enfermedad("🐛", "Nematodos", "plaga", "Suelo cálido, ligero y arenoso",
                            "Rota el cultivo y planta variedades resistentes."),
    "babosas": Enfermedad("🐛", "Babosas y caracoles", "plaga", "Humedad ambiente y del suelo altas",
                          "Riega por la mañana y retira refugios cerca de las plantas."),
    "gorgojo": Enfermedad("🐛", "Gorgojos", "plaga", "Grano almacenado con calor y humedad",
                          "Seca bien el grano y limpia el almacén."),
    "fuego_bacteriano": Enfermedad("🦠", "Fuego bacteriano", "bacteria", "Floración con humedad y 18-28 ºC",
                                   "Poda lo afectado bien por debajo y desinfecta las tijeras."),
    "bacteriosis": Enfermedad("🦠", "Bacteriosis (mancha bacteriana)", "bacteria", "Calor húmedo y salpicaduras de riego",
                              "Riega por goteo, desinfecta las herramientas y usa semilla sana."),
}

# nombre | emoji | categoría | siembra o plantación | cosecha | enfermedades | compañeros | mejor lejos de
# Los compañeros son asociaciones que suelen citarse en agricultura ecológica; son una pista, no una regla.
_TABLA = """
Aguacate|🥑|subtropical|3-5|11-4|phytophthora antracnosis arana_roja|Mango,Chirimoya|—
Mango|🥭|subtropical|4-6|8-10|antracnosis oidio mosca_fruta|Aguacate,Papaya|—
Chirimoya|🍈|subtropical|3-5|10-12|cochinilla antracnosis mosca_fruta|Aguacate|—
Papaya|🍈|subtropical|4-6|9-12|oidio arana_roja pulgon|Mango,Maracuyá|—
Guayaba|🍐|subtropical|4-6|8-11|mosca_fruta antracnosis cochinilla|Papaya|—
Lichi|🍒|subtropical|4-6|6-8|antracnosis arana_roja|Mango|—
Níspero|🍑|subtropical|10-11|4-5|moniliosis pulgon mosca_fruta|Limonero|—
Caqui|🍊|subtropical|12-2|10-12|oidio cochinilla mosca_fruta|Granado|—
Platanera|🍌|subtropical|4-6|1-12|nematodos trips arana_roja|Papaya|—
Chumbera|🌵|subtropical|3-5|8-10|cochinilla|Higuera|—
Palmera datilera|🌴|subtropical|3-5|9-11|cochinilla|Granado|—
Maracuyá|🍈|subtropical|3-5|8-11|fusarium mosca_fruta|Papaya|—
Pitaya|🐉|subtropical|4-6|7-10|cochinilla botritis|Chumbera|—
Feijoa|🍈|subtropical|2-4|10-12|mosca_fruta cochinilla|Kiwi|—
Macadamia|🌰|subtropical|3-5|10-2|phytophthora antracnosis|Aguacate|—
Limonero|🍋|citrico|3-5|10-5|minador cochinilla phytophthora|Naranjo,Mandarino|—
Naranjo|🍊|citrico|3-5|11-5|minador pulgon cochinilla|Limonero,Mandarino|—
Mandarino|🍊|citrico|3-5|10-1|minador mosca_fruta pulgon|Naranjo,Limonero|—
Pomelo|🍊|citrico|3-5|11-3|minador cochinilla|Naranjo|—
Lima|🍋|citrico|3-5|6-11|minador cochinilla|Limonero|—
Olivo|🫒|olivo_vid|11-3|10-12|repilo mosca_olivo cochinilla|Romero,Lavanda|—
Vid|🍇|olivo_vid|12-3|8-10|mildiu oidio botritis polilla_racimo|Romero|Nogal
Higuera|🍈|frutal|12-2|7-10|roya cochinilla|Chumbera,Granado|—
Granado|🍎|frutal|12-3|9-11|pulgon cochinilla|Higuera|—
Kiwi|🥝|frutal|1-3|10-11|botritis cochinilla|Feijoa|—
Melocotonero|🍑|frutal|11-2|5-9|moniliosis pulgon mosca_fruta oidio|Ajo|Nogal
Albaricoquero|🍑|frutal|11-2|5-7|moniliosis pulgon|Ajo|—
Ciruelo|🍑|frutal|11-2|6-9|moniliosis pulgon|Ajo|—
Cerezo|🍒|frutal|11-2|5-7|moniliosis pulgon mosca_fruta|Ajo|—
Manzano|🍎|frutal|11-2|8-11|carpocapsa pulgon fuego_bacteriano|Ajo,Lavanda|—
Peral|🍐|frutal|11-2|7-10|carpocapsa fuego_bacteriano pulgon|Ajo,Lavanda|—
Membrillo|🍐|frutal|11-2|10-11|fuego_bacteriano carpocapsa|—|—
Almendro|🌰|seco|11-2|8-10|moniliosis pulgon|Romero|—
Nogal|🌰|seco|11-2|9-10|carpocapsa pulgon|—|Vid,Melocotonero
Avellano|🌰|seco|11-2|8-10|pulgon oidio|—|—
Pistachero|🌰|seco|11-2|8-10|alternaria cochinilla|—|—
Castaño|🌰|seco|11-2|9-11|phytophthora|—|—
Algarrobo|🫘|seco|11-2|8-10|oidio|Olivo|—
Arándano|🫐|rojo|10-2|4-7|botritis fusarium|—|—
Frambuesa|🍓|rojo|11-2|5-8|botritis arana_roja|—|—
Fresa|🍓|rojo|9-11|2-5|botritis oidio arana_roja trips|Ajo,Lechuga|Col
Tomate|🍅|fruto|2-5|6-10|tizon tuta mosca_blanca oidio|Albahaca,Zanahoria,Ajo|Patata,Hinojo,Col
Pimiento|🫑|fruto|2-5|6-10|trips pulgon bacteriosis|Albahaca,Cebolla|Hinojo
Pepino|🥒|fruto|3-6|5-9|oidio mildiu mosca_blanca|Judía verde,Lechuga|Patata
Calabacín|🥒|fruto|3-7|5-10|oidio mosca_blanca pulgon|Maíz,Judía verde|Patata
Berenjena|🍆|fruto|2-5|6-10|arana_roja mosca_blanca trips|Judía verde|Hinojo
Melón|🍈|fruto|3-5|6-9|oidio mildiu mosca_blanca|Maíz|Patata
Sandía|🍉|fruto|3-5|6-9|oidio fusarium mosca_blanca|Maíz|Patata
Calabaza|🎃|fruto|3-6|8-11|oidio mildiu|Maíz,Judía verde|Patata
Guindilla|🌶️|fruto|2-5|7-11|trips pulgon bacteriosis|Albahaca|Hinojo
Lechuga|🥬|hoja|9-4|11-6|mildiu botritis babosas pulgon|Zanahoria,Rábano,Fresa|Apio
Espinaca|🥬|hoja|9-2|11-4|mildiu minador|Fresa,Haba|Remolacha
Acelga|🥬|hoja|2-9|4-12|minador mildiu pulgon|Cebolla,Judía verde|Espinaca
Rúcula|🥬|hoja|9-4|10-6|babosas pulgon|Lechuga|—
Escarola|🥬|hoja|7-9|10-3|babosas botritis|Puerro|—
Apio|🥬|hoja|3-6|7-11|sclerotinia minador|Puerro,Tomate|Lechuga
Canónigo|🥬|hoja|8-10|11-3|mildiu babosas|—|—
Brócoli|🥦|col|7-9|10-3|mildiu pulgon babosas|Apio,Cebolla|Fresa,Tomate
Coliflor|🥦|col|7-9|11-3|mildiu pulgon babosas|Apio,Cebolla|Fresa,Tomate
Col|🥬|col|7-9|11-4|mildiu pulgon babosas|Apio,Cebolla|Fresa,Tomate
Col rizada|🥬|col|7-9|11-4|pulgon mildiu|Apio|Tomate
Coles de Bruselas|🥬|col|5-7|11-2|pulgon mildiu|Apio|Fresa
Lombarda|🥬|col|7-9|11-3|pulgon mildiu|Apio|Fresa
Nabo|🥬|col|8-10|11-2|pulgon babosas|Guisante|—
Rábano|🥬|col|1-12|1-12|pulgon babosas|Lechuga,Zanahoria|—
Patata|🥔|raiz|1-3|5-7|tizon alternaria nematodos|Judía verde,Maíz|Tomate,Calabaza
Cebolla|🧅|raiz|9-11|5-7|mildiu botritis|Zanahoria,Lechuga,Tomate|Guisante,Haba
Ajo|🧄|raiz|10-12|5-7|roya fusarium|Fresa,Tomate,Zanahoria|Guisante,Haba
Zanahoria|🥕|raiz|2-6|6-11|alternaria oidio nematodos|Cebolla,Puerro,Tomate|Hinojo
Remolacha|🍠|raiz|2-5|6-10|roya mildiu|Cebolla,Lechuga|Espinaca
Puerro|🧅|raiz|2-5|10-3|roya trips|Zanahoria,Apio|Judía verde
Boniato|🍠|raiz|4-6|9-11|nematodos fusarium|—|—
Espárrago|🌱|raiz|2-4|2-5|fusarium roya|Tomate,Perejil|Cebolla
Alcachofa|🌿|raiz|7-10|11-4|pulgon mildiu|—|—
Hinojo|🌿|raiz|7-9|11-3|pulgon|—|Tomate,Pimiento
Judía verde|🫛|leguminosa|3-7|5-10|roya botritis arana_roja|Maíz,Zanahoria,Patata|Cebolla,Ajo
Haba|🫛|leguminosa|10-12|3-5|pulgon roya|Espinaca|Ajo,Cebolla
Guisante|🫛|leguminosa|10-2|3-5|oidio pulgon|Zanahoria,Nabo|Cebolla,Ajo
Garbanzo|🫘|leguminosa|11-2|6-7|fusarium alternaria|—|—
Lenteja|🫘|leguminosa|11-2|6-7|fusarium pulgon|—|—
Alfalfa|🌱|leguminosa|9-11|4-10|pulgon fusarium|—|—
Trigo|🌾|cereal|10-12|6-7|roya oidio gorgojo|—|—
Cebada|🌾|cereal|10-12|5-6|roya oidio|—|—
Avena|🌾|cereal|10-12|6-7|roya|—|—
Arroz|🌾|cereal|4-5|9-10|taladro|—|—
Sorgo|🌾|cereal|4-6|9-10|pulgon|—|—
Maíz|🌽|cereal|4-6|8-10|taladro roya|Judía verde,Calabaza,Calabacín|—
Caña de azúcar|🎋|industrial|3-5|12-4|taladro|—|—
Girasol|🌻|industrial|3-5|8-9|mildiu alternaria|—|—
Algodón|☁️|industrial|4-5|9-11|arana_roja trips|—|—
Remolacha azucarera|🍠|industrial|2-4|8-11|mildiu roya|—|—
Albahaca|🌿|aromatica|4-6|6-10|botritis mildiu|Tomate,Pimiento|—
Romero|🌿|aromatica|3-5|1-12|oidio|Olivo,Vid|—
Tomillo|🌿|aromatica|3-5|5-9|botritis|Romero|—
Orégano|🌿|aromatica|3-5|5-9|roya|Tomate|—
Menta|🌿|aromatica|3-5|5-10|roya|Col|—
Perejil|🌿|aromatica|2-9|1-12|mildiu|Espárrago,Tomate|—
Cilantro|🌿|aromatica|9-3|11-5|oidio|—|Hinojo
Lavanda|💜|aromatica|3-5|6-8|oidio|Olivo,Manzano|—
Salvia|🌿|aromatica|3-5|5-9|oidio|Romero|—
Manzanilla|🌼|aromatica|9-11|3-6|oidio|—|—
"""


@dataclass(frozen=True)
class Ficha:
    nombre: str
    icono: str
    categoria: str
    siembra: tuple[int, ...]  # los meses (1-12)
    cosecha: tuple[int, ...]
    enfermedades: tuple[str, ...]
    companeros: tuple[str, ...]
    evitar: tuple[str, ...]


def clave(texto: str) -> str:
    """Minúsculas y sin tildes: «Maíz» y «maiz» son lo mismo."""
    base = unicodedata.normalize("NFD", texto or "")
    return "".join(c for c in base if not unicodedata.combining(c)).lower().strip()


def meses(texto: str) -> tuple[int, ...]:
    """``"11-2"`` → (11, 12, 1, 2); ``"3-4,9-10"`` → (3, 4, 9, 10); vacío → ()."""
    salida: list[int] = []
    for tramo in (texto or "").split(","):
        tramo = tramo.strip()
        if not tramo or tramo == "—":
            continue
        a, _, b = tramo.partition("-")
        inicio, fin = int(a), int(b or a)
        mes = inicio
        while True:
            if mes not in salida:
                salida.append(mes)
            if mes == fin:
                break
            mes = mes % 12 + 1
    return tuple(salida)


def _lista(texto: str, separador: str) -> tuple[str, ...]:
    return tuple(x.strip() for x in texto.split(separador) if x.strip() and x.strip() != "—")


def _leer() -> dict[str, Ficha]:
    fichas: dict[str, Ficha] = {}
    for linea in _TABLA.strip().splitlines():
        nombre, icono, cat, siembra, cosecha, enf, comp, evitar = linea.split("|")
        fichas[clave(nombre)] = Ficha(
            nombre, icono, cat, meses(siembra), meses(cosecha), _lista(enf, " "), _lista(comp, ","), _lista(evitar, ","),
        )
    return fichas


FICHAS: dict[str, Ficha] = _leer()


def ficha(nombre: str) -> Ficha | None:
    return FICHAS.get(clave(nombre))


def agua_orientativa(kc: float | None) -> dict[str, float] | None:
    """Agua que pide un cultivo en un día normal: ``Kc × ET0``. ``None`` si no hay Kc.

    Devuelve litros por m² y día (1 mm = 1 L/m²), m³ por hectárea y día (1 mm = 10 m³/ha) y el coste de ese
    agua por hectárea y día con ``PRECIO_AGUA_M3``. Es una pista para comparar cultivos, no un plan de riego.
    """
    if not kc:
        return None
    mm = kc * ET0_MM_DIA
    return {"l_m2": round(mm, 1), "m3_ha": round(mm * 10, 1), "euros_ha": round(mm * 10 * PRECIO_AGUA_M3, 1)}
