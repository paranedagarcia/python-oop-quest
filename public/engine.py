import abc
from abc import ABC, abstractmethod
import ast
import asyncio
import collections
import contextlib
import copy
import dataclasses
from dataclasses import dataclass, field
from decimal import Decimal, ROUND_HALF_UP
import functools
import html
import io
import json
import math
import sys
import traceback

try:
    from pyodide.ffi import create_proxy
    from pyscript import window

    _IN_PYSCRIPT = True
except ImportError:
    create_proxy = None
    window = None
    _IN_PYSCRIPT = False

LEVEL_GOAL = 1000
GAME_MAX_SCORE = float(LEVEL_GOAL * 3)
MAX_TOTAL_SCORE = 3000.0
GRADE_EXIGENCIA = 0.50
ERROR_PENALTY = 25
HINT_PENALTY = 35
STREAK_TARGET = 5
LEVEL_NAMES = {
    1: "Novato",
    2: "Líder",
    3: "Campeón",
}

_PROXIES = []
_SESSION_RUNTIME = {}


# ---------- Clases base auxiliares provistas para ciertos retos ----------
class Personaje:
    """Clase base para el reto de herencia y super()."""

    def __init__(self, nombre, hp):
        self.nombre = nombre
        self.hp = hp


class Animal:
    """Clase base para el reto de sobreescritura de métodos."""

    def __init__(self, nombre):
        self.nombre = nombre

    def sonido(self):
        return "..."


class Base:
    """Clase raíz para herencia múltiple cooperativa con super()."""

    def calcular(self, x):
        return x


class TipoFuego:
    """Clase producto de fuego para el patrón Factory."""

    def __init__(self, nombre):
        self.nombre = nombre
        self.elemento = "Fuego"


class TipoAgua:
    """Clase producto de agua para el patrón Factory."""

    def __init__(self, nombre):
        self.nombre = nombre
        self.elemento = "Agua"


def _env_personaje():
    return {"Personaje": Personaje}


def _env_animal():
    return {"Animal": Animal}


def _env_base_cooperativa():
    return {"Base": Base}


def _env_fabrica():
    return {"TipoFuego": TipoFuego, "TipoAgua": TipoAgua}


# ---------- Funciones de prueba unitaria para los retos de código ----------
def _test_criatura_basica(ns):
    cls = ns.get("Criatura")
    if not isinstance(cls, type):
        raise ValueError("Debes definir la clase `Criatura(nombre, tipo)`.")
    c1 = cls("Pyro", "Fuego")
    c2 = cls("Aqua", "Agua")
    return [
        ("Criatura('Pyro', 'Fuego').nombre", "'Pyro'", repr(getattr(c1, "nombre", None)), getattr(c1, "nombre", None) == "Pyro"),
        ("Criatura('Pyro', 'Fuego').tipo", "'Fuego'", repr(getattr(c1, "tipo", None)), getattr(c1, "tipo", None) == "Fuego"),
        ("Criatura('Aqua', 'Agua').tipo", "'Agua'", repr(getattr(c2, "tipo", None)), getattr(c2, "tipo", None) == "Agua"),
    ]


def _test_pocion(ns):
    cls = ns.get("Pocion")
    if not isinstance(cls, type):
        raise ValueError("Debes definir la clase `Pocion(nombre, curacion=20)`.")
    p1 = cls("Poción Simple")
    p2 = cls("Superpoción", 50)
    return [
        ("Pocion('Poción Simple').nombre", "'Poción Simple'", repr(getattr(p1, "nombre", None)), getattr(p1, "nombre", None) == "Poción Simple"),
        ("Pocion('Poción Simple').curacion", "20", repr(getattr(p1, "curacion", None)), getattr(p1, "curacion", None) == 20),
        ("Pocion('Superpoción', 50).curacion", "50", repr(getattr(p2, "curacion", None)), getattr(p2, "curacion", None) == 50),
    ]


def _test_saludador(ns):
    cls = ns.get("Saludador")
    if not isinstance(cls, type):
        raise ValueError("Debes definir la clase `Saludador(nombre)`.")
    s1 = cls("Ash")
    s2 = cls("Misty")
    r1 = s1.saludar()
    r2 = s2.saludar()
    return [
        ("Saludador('Ash').saludar()", "'¡Hola, soy Ash!'", repr(r1), r1 == "¡Hola, soy Ash!"),
        ("Saludador('Misty').saludar()", "'¡Hola, soy Misty!'", repr(r2), r2 == "¡Hola, soy Misty!"),
    ]


def _test_mascota_nivel(ns):
    cls = ns.get("Mascota")
    if not isinstance(cls, type):
        raise ValueError("Debes definir la clase `Mascota(nombre, nivel=1)`.")
    m = cls("Chispita")
    n1 = m.nivel
    res1 = m.subir_nivel()
    n2 = m.nivel
    res2 = m.subir_nivel()
    n3 = m.nivel
    return [
        ("Mascota('Chispita').nivel inicial", "1", repr(n1), n1 == 1),
        ("Primer subir_nivel()", "2", repr(res1), res1 == 2 and n2 == 2),
        ("Segundo subir_nivel()", "3", repr(res2), res2 == 3 and n3 == 3),
    ]


def _test_capsula(ns):
    cls = ns.get("Capsula")
    if not isinstance(cls, type):
        raise ValueError("Debes definir la clase `Capsula(color)`.")
    c1 = cls("Rojo")
    c2 = cls("Azul")
    mat_cls = getattr(cls, "material", None)
    return [
        ("Capsula.material (atributo de clase)", "'Metal'", repr(mat_cls), mat_cls == "Metal"),
        ("Capsula('Rojo').material", "'Metal'", repr(c1.material), c1.material == "Metal"),
        ("Capsula('Rojo').color", "'Rojo'", repr(c1.color), c1.color == "Rojo"),
        ("Capsula('Azul').color", "'Azul'", repr(c2.color), c2.color == "Azul"),
    ]


def _test_luchador_dano(ns):
    cls = ns.get("Luchador")
    if not isinstance(cls, type):
        raise ValueError("Debes definir la clase `Luchador(hp)`.")
    l1 = cls(50)
    l1.recibir_dano(20)
    hp1 = l1.hp
    l1.recibir_dano(100)
    hp2 = l1.hp
    return [
        ("Luchador(50) tras recibir_dano(20)", "30", repr(hp1), hp1 == 30),
        ("Luchador(30) tras recibir_dano(100) (mín 0)", "0", repr(hp2), hp2 == 0),
    ]


def _test_combatiente_debilitado(ns):
    cls = ns.get("Combatiente")
    if not isinstance(cls, type):
        raise ValueError("Debes definir la clase `Combatiente(hp)`.")
    c1 = cls(15)
    c2 = cls(0)
    c3 = cls(-5)
    return [
        ("Combatiente(15).esta_debilitado()", "False", repr(c1.esta_debilitado()), c1.esta_debilitado() is False),
        ("Combatiente(0).esta_debilitado()", "True", repr(c2.esta_debilitado()), c2.esta_debilitado() is True),
        ("Combatiente(-5).esta_debilitado()", "True", repr(c3.esta_debilitado()), c3.esta_debilitado() is True),
    ]


def _test_medalla_str(ns):
    cls = ns.get("Medalla")
    if not isinstance(cls, type):
        raise ValueError("Debes definir la clase `Medalla(nombre, ciudad)`.")
    m = cls("Roca", "Plateada")
    txt = str(m)
    return [
        ("str(Medalla('Roca', 'Plateada'))", "'Medalla Roca (Plateada)'", repr(txt), txt == "Medalla Roca (Plateada)"),
    ]


def _test_mochila(ns):
    cls = ns.get("Mochila")
    if not isinstance(cls, type):
        raise ValueError("Debes definir la clase `Mochila()`.")
    m1 = cls()
    m2 = cls()
    m1.agregar("Poción")
    m1.agregar("Cuerda")
    return [
        ("m1 con 2 objetos -> m1.cantidad()", "2", repr(m1.cantidad()), m1.cantidad() == 2),
        ("m2 independiente -> m2.cantidad()", "0", repr(m2.cantidad()), m2.cantidad() == 0),
        ("m1.objetos is not m2.objetos", "True", repr(m1.objetos is not m2.objetos), m1.objetos is not m2.objetos),
    ]


def _test_entrenador_contador(ns):
    cls = ns.get("Entrenador")
    if not isinstance(cls, type):
        raise ValueError("Debes definir la clase `Entrenador(nombre)`.")
    inicial = getattr(cls, "total", None)
    e1 = cls("Rojo")
    e2 = cls("Azul")
    final = getattr(cls, "total", None)
    return [
        ("Entrenador.total inicial", "0", repr(inicial), isinstance(inicial, int)),
        ("tras crear 2 instancias, aumento en total", "+2", repr(final - inicial if isinstance(inicial, int) and isinstance(final, int) else None), final == inicial + 2),
        ("e1.nombre == 'Rojo' y e2.nombre == 'Azul'", "True", repr(e1.nombre == "Rojo" and e2.nombre == "Azul"), e1.nombre == "Rojo" and e2.nombre == "Azul"),
    ]


def _test_monstruo_atacar(ns):
    cls = ns.get("Monstruo")
    if not isinstance(cls, type):
        raise ValueError("Debes definir la clase `Monstruo(nombre, hp, ataque)`.")
    a = cls("Spark", 60, 25)
    b = cls("Leaf", 40, 15)
    a.atacar(b)
    hp_1 = b.hp
    a.atacar(b)
    hp_2 = b.hp
    return [
        ("Leaf(40) tras 1 golpe de ataque 25", "15", repr(hp_1), hp_1 == 15),
        ("Leaf(15) tras 2º golpe (mín 0)", "0", repr(hp_2), hp_2 == 0),
    ]


def _test_circulo(ns):
    cls = ns.get("Circulo")
    if not isinstance(cls, type):
        raise ValueError("Debes definir la clase `Circulo(radio)`.")
    c1 = cls(2)
    c2 = cls(3)
    a1 = c1.area()
    a2 = c2.area()
    return [
        ("Circulo(2).area()", f"{math.pi * 4:.4f}", f"{float(a1):.4f}", math.isclose(float(a1), math.pi * 4, rel_tol=1e-4)),
        ("Circulo(3).area()", f"{math.pi * 9:.4f}", f"{float(a2):.4f}", math.isclose(float(a2), math.pi * 9, rel_tol=1e-4)),
    ]


def _test_sanable(ns):
    cls = ns.get("Sanable")
    if not isinstance(cls, type):
        raise ValueError("Debes definir la clase `Sanable(hp, hp_max)`.")
    s = cls(40, 100)
    s.curar(25)
    hp1 = s.hp
    s.curar(80)
    hp2 = s.hp
    return [
        ("Sanable(40, 100).curar(25)", "65", repr(hp1), hp1 == 65),
        ("Sanable(65, 100).curar(80) (tope hp_max)", "100", repr(hp2), hp2 == 100),
    ]


def _test_criatura_exp(ns):
    cls = ns.get("CriaturaExp")
    if not isinstance(cls, type):
        raise ValueError("Debes definir la clase `CriaturaExp(nombre, exp=0)`.")
    c = cls("Volt")
    n_ini = c.nivel()
    c.ganar_exp(150)
    n_desp = c.nivel()
    c.ganar_exp(100)
    n_fin = c.nivel()
    return [
        ("exp=0 -> nivel()", "1", repr(n_ini), n_ini == 1),
        ("ganar_exp(150) -> nivel()", "2", repr(n_desp), n_desp == 2),
        ("ganar_exp(100) -> nivel()", "3", repr(n_fin), n_fin == 3),
    ]


def _test_rectangulo_prop(ns):
    cls = ns.get("Rectangulo")
    if not isinstance(cls, type):
        raise ValueError("Debes definir la clase `Rectangulo(ancho, alto)`.")
    r = cls(4, 5)
    is_a = isinstance(getattr(cls, "area", None), property)
    is_p = isinstance(getattr(cls, "perimetro", None), property)
    a1, p1 = r.area, r.perimetro
    r.ancho = 8
    a2 = r.area
    return [
        ("isinstance(Rectangulo.area, property)", "True", repr(is_a), is_a),
        ("isinstance(Rectangulo.perimetro, property)", "True", repr(is_p), is_p),
        ("Rectangulo(4, 5).area / perimetro", "(20, 18)", repr((a1, p1)), (a1, p1) == (20, 18)),
        ("tras r.ancho = 8 -> r.area", "40", repr(a2), a2 == 40),
    ]


def _test_termometro(ns):
    cls = ns.get("Termometro")
    if not isinstance(cls, type):
        raise ValueError("Debes definir la clase `Termometro(celsius)`.")
    is_prop = isinstance(getattr(cls, "celsius", None), property)
    t = cls(25.0)
    t.celsius = -10.0
    v1 = t.celsius
    err_setter = False
    try:
        t.celsius = -300.0
    except ValueError:
        err_setter = True
    err_init = False
    try:
        cls(-280.0)
    except ValueError:
        err_init = True
    return [
        ("isinstance(Termometro.celsius, property)", "True", repr(is_prop), is_prop),
        ("t.celsius = -10.0 -> t.celsius", "-10.0", repr(v1), v1 == -10.0),
        ("t.celsius = -300 lanza ValueError", "ValueError", "ValueError" if err_setter else "Sin error", err_setter),
        ("Termometro(-280) lanza ValueError", "ValueError", "ValueError" if err_init else "Sin error", err_init),
    ]


def _test_desde_texto(ns):
    cls = ns.get("Criatura")
    if not isinstance(cls, type):
        raise ValueError("Debes definir la clase `Criatura(nombre, nivel)`.")
    c = cls.desde_texto("Pyro:15")
    is_inst = isinstance(c, cls)
    return [
        ("isinstance(Criatura.desde_texto('Pyro:15'), Criatura)", "True", repr(is_inst), is_inst),
        ("c.nombre", "'Pyro'", repr(getattr(c, "nombre", None)), getattr(c, "nombre", None) == "Pyro"),
        ("c.nivel (int)", "15", repr(getattr(c, "nivel", None)), type(getattr(c, "nivel", None)) is int and c.nivel == 15),
    ]


def _test_calculadora_dano(ns):
    cls = ns.get("CalculadoraDano")
    if not isinstance(cls, type):
        raise ValueError("Debes definir la clase `CalculadoraDano`.")
    r1 = cls.efectividad("Fuego", "Planta")
    r2 = cls.efectividad("Agua", "Planta")
    r3 = cls.efectividad("Normal", "Roca")
    return [
        ("efectividad('Fuego', 'Planta')", "2.0", repr(r1), r1 == 2.0),
        ("efectividad('Agua', 'Planta')", "0.5", repr(r2), r2 == 0.5),
        ("efectividad('Normal', 'Roca')", "1.0", repr(r3), r3 == 1.0),
    ]


def _test_mago_super(ns):
    cls = ns.get("Mago")
    if not isinstance(cls, type):
        raise ValueError("Debes definir la subclase `Mago(Personaje)`.")
    is_sub = issubclass(cls, Personaje)
    m = cls("Merlín", 120, 80)
    return [
        ("issubclass(Mago, Personaje)", "True", repr(is_sub), is_sub),
        ("(m.nombre, m.hp, m.mana)", "('Merlín', 120, 80)", repr((m.nombre, m.hp, m.mana)), (m.nombre, m.hp, m.mana) == ("Merlín", 120, 80)),
    ]


def _test_animal_sonido(ns):
    perro = ns.get("Perro")
    gato = ns.get("Gato")
    if not isinstance(perro, type) or not isinstance(gato, type):
        raise ValueError("Debes definir las subclases `Perro(Animal)` y `Gato(Animal)`.")
    p = perro("Rex")
    g = gato("Luna")
    return [
        ("issubclass(Perro, Animal) y issubclass(Gato, Animal)", "True", repr(issubclass(perro, Animal) and issubclass(gato, Animal)), issubclass(perro, Animal) and issubclass(gato, Animal)),
        ("Perro('Rex').sonido()", "'Guau'", repr(p.sonido()), p.sonido() == "Guau"),
        ("Gato('Luna').sonido()", "'Miau'", repr(g.sonido()), g.sonido() == "Miau"),
    ]


def _test_ejecutar_turno(ns):
    fn = ns.get("ejecutar_turno")
    if not callable(fn):
        raise ValueError("Debes definir la función `ejecutar_turno(unidades)`.")

    class Espadachin:
        def atacar(self):
            return 18

    class Arquero:
        def atacar(self):
            return 12

    class Torreta:
        def atacar(self):
            return 30

    t1 = fn([Espadachin(), Arquero(), Torreta()])
    t2 = fn([])
    return [
        ("ejecutar_turno([Espadachin(18), Arquero(12), Torreta(30)])", "60", repr(t1), t1 == 60),
        ("ejecutar_turno([])", "0", repr(t2), t2 == 0),
    ]


def _test_composicion_guerrero(ns):
    cls_a = ns.get("Ataque")
    cls_g = ns.get("Guerrero")
    if not isinstance(cls_a, type) or not isinstance(cls_g, type):
        raise ValueError("Debes definir las clases `Ataque` y `Guerrero`.")
    a = cls_a("Llamarada", 90)
    g = cls_g("Kael", a)
    res = g.usar_ataque()
    return [
        ("g.ataque is a", "True", repr(g.ataque is a), g.ataque is a),
        ("Guerrero('Kael', Ataque('Llamarada', 90)).usar_ataque()", "'Kael usa Llamarada (90)'", repr(res), res == "Kael usa Llamarada (90)"),
    ]


def _test_equipo_len_contains(ns):
    cls = ns.get("Equipo")
    if not isinstance(cls, type):
        raise ValueError("Debes definir la clase `Equipo(miembros)`.")
    eq = cls(["Pyro", "Aqua", "Volt"])
    return [
        ("len(Equipo(['Pyro', 'Aqua', 'Volt']))", "3", repr(len(eq)), len(eq) == 3),
        ("'Aqua' in eq", "True", repr("Aqua" in eq), ("Aqua" in eq) is True),
        ("'Geo' in eq", "False", repr("Geo" in eq), ("Geo" in eq) is False),
    ]


def _test_carta_eq_lt(ns):
    cls = ns.get("Carta")
    if not isinstance(cls, type):
        raise ValueError("Debes definir la clase `Carta(nombre, poder)`.")
    c1 = cls("Rayo", 40)
    c2 = cls("Fuego", 90)
    c3 = cls("Hielo", 40)
    orden = [c.nombre for c in sorted([c2, c1])]
    return [
        ("Carta('Rayo', 40) < Carta('Fuego', 90)", "True", repr(c1 < c2), (c1 < c2) is True),
        ("Carta('Rayo', 40) == Carta('Hielo', 40)", "True", repr(c1 == c3), (c1 == c3) is True),
        ("sorted([c2, c1]) por poder ascendente", "['Rayo', 'Fuego']", repr(orden), orden == ["Rayo", "Fuego"]),
    ]


def _test_energia_add_eq(ns):
    cls = ns.get("Energia")
    if not isinstance(cls, type):
        raise ValueError("Debes definir la clase `Energia(puntos)`.")
    e1 = cls(30)
    e2 = cls(45)
    suma = e1 + e2
    return [
        ("isinstance(Energia(30) + Energia(45), Energia)", "True", repr(isinstance(suma, cls)), isinstance(suma, cls)),
        ("(Energia(30) + Energia(45)) == Energia(75)", "True", repr(suma == cls(75)), suma == cls(75)),
        ("Energia(30) == Energia(99)", "False", repr(e1 == cls(99)), (e1 == cls(99)) is False),
    ]


def _test_billetera_excepcion(ns):
    err_cls = ns.get("SaldoInsuficienteError")
    bil_cls = ns.get("Billetera")
    if not isinstance(err_cls, type) or not issubclass(err_cls, Exception):
        raise ValueError("Debes definir `SaldoInsuficienteError(Exception)`.")
    if not isinstance(bil_cls, type):
        raise ValueError("Debes definir la clase `Billetera(monedas)`.")
    b = bil_cls(100)
    b.gastar(35)
    m1 = b.monedas
    raised = False
    try:
        b.gastar(80)
    except err_cls:
        raised = True
    return [
        ("issubclass(SaldoInsuficienteError, Exception)", "True", repr(issubclass(err_cls, Exception)), issubclass(err_cls, Exception)),
        ("Billetera(100).gastar(35) -> monedas", "65", repr(m1), m1 == 65),
        ("gastar(80) lanza SaldoInsuficienteError", "SaldoInsuficienteError", "SaldoInsuficienteError" if raised else "Sin excepción", raised),
    ]


def _test_punto_repr(ns):
    cls = ns.get("Punto")
    if not isinstance(cls, type):
        raise ValueError("Debes definir la clase `Punto(x, y)`.")
    p = cls(3, -2)
    return [
        ("repr(Punto(3, -2))", "'Punto(x=3, y=-2)'", repr(repr(p)), repr(p) == "Punto(x=3, y=-2)"),
    ]


def _test_cofre_privado(ns):
    cls = ns.get("Cofre")
    if not isinstance(cls, type):
        raise ValueError("Debes definir la clase `Cofre(clave, tesoro)`.")
    c = cls("sol123", "Amuleto Dorado")
    has_plain = hasattr(c, "clave") or hasattr(c, "tesoro")
    r_bad = c.abrir("otra")
    r_ok = c.abrir("sol123")
    return [
        ("Atributos encapsulados (no públicos .clave/.tesoro)", "False", repr(has_plain), has_plain is False),
        ("abrir('otra')", "None", repr(r_bad), r_bad is None),
        ("abrir('sol123')", "'Amuleto Dorado'", repr(r_ok), r_ok == "Amuleto Dorado"),
    ]


def _test_figura_abc(ns):
    fig = ns.get("Figura")
    cua = ns.get("Cuadrado")
    if not isinstance(fig, type) or not isinstance(cua, type):
        raise ValueError("Debes definir `Figura(ABC)` y `Cuadrado(Figura)`.")
    cannot_init = False
    try:
        fig()
    except TypeError:
        cannot_init = True
    sq = cua(6)
    return [
        ("issubclass(Figura, ABC)", "True", repr(issubclass(fig, ABC)), issubclass(fig, ABC)),
        ("Figura() lanza TypeError (abstracta)", "TypeError", "TypeError" if cannot_init else "Instanciable", cannot_init),
        ("issubclass(Cuadrado, Figura) y Cuadrado(6).area()", "36", repr(sq.area()), issubclass(cua, fig) and sq.area() == 36),
    ]


def _test_mixin_etiqueta(ns):
    mix = ns.get("EtiquetaMixin")
    item_cls = ns.get("Item")
    if not isinstance(mix, type) or not isinstance(item_cls, type):
        raise ValueError("Debes definir `EtiquetaMixin` e `Item(EtiquetaMixin)`.")
    it = item_cls("Poción Máxima")
    lbl = it.etiqueta()
    return [
        ("issubclass(Item, EtiquetaMixin)", "True", repr(issubclass(item_cls, mix)), issubclass(item_cls, mix)),
        ("Item('Poción Máxima').etiqueta()", "'[Item] Poción Máxima'", repr(lbl), lbl == "[Item] Poción Máxima"),
    ]


def _test_herencia_cooperativa(ns):
    pipe_cls = ns.get("Pipeline")
    s10 = ns.get("Suma10")
    dup = ns.get("Duplica")
    if not all(isinstance(c, type) for c in (pipe_cls, s10, dup)):
        raise ValueError("Debes definir `Suma10(Base)`, `Duplica(Base)` y `Pipeline(Suma10, Duplica)`.")
    res = pipe_cls().calcular(5)
    mro_names = [c.__name__ for c in pipe_cls.__mro__[:4]]
    return [
        ("Pipeline.__mro__[:4]", "['Pipeline', 'Suma10', 'Duplica', 'Base']", repr(mro_names), mro_names == ["Pipeline", "Suma10", "Duplica", "Base"]),
        ("Pipeline().calcular(5)", "20", repr(res), res == 20),
    ]


def _test_dataclass_estadistica(ns):
    cls = ns.get("Estadistica")
    if not isinstance(cls, type):
        raise ValueError("Debes definir la dataclass `Estadistica`.")
    e = cls(75, 55)
    err_neg = False
    try:
        cls(-1, 50)
    except ValueError:
        err_neg = True
    frozen = False
    try:
        e.ataque = 99
    except Exception:
        frozen = True
    return [
        ("dataclasses.is_dataclass(Estadistica)", "True", repr(dataclasses.is_dataclass(cls)), dataclasses.is_dataclass(cls)),
        ("Estadistica(75, 55).total()", "130", repr(e.total()), e.total() == 130),
        ("Estadistica(-1, 50) lanza ValueError", "ValueError", "ValueError" if err_neg else "Sin error", err_neg),
        ("Inmutable (frozen=True)", "Error", "Error" if frozen else "Mutable", frozen),
    ]


def _test_pokedex_entry(ns):
    cls = ns.get("PokedexEntry")
    if not isinstance(cls, type):
        raise ValueError("Debes definir la dataclass `PokedexEntry`.")
    e1 = cls(80, "Volt")
    e2 = cls(120, "Draco")
    e1.habilidades.append("Chispa")
    return [
        ("dataclasses.is_dataclass(PokedexEntry)", "True", repr(dataclasses.is_dataclass(cls)), dataclasses.is_dataclass(cls)),
        ("PokedexEntry(80, 'Volt') < PokedexEntry(120, 'Draco')", "True", repr(e1 < e2), (e1 < e2) is True),
        ("default_factory independiente (e2.habilidades == [])", "[]", repr(e2.habilidades), e2.habilidades == []),
    ]


def _test_slots_coordenada(ns):
    cls = ns.get("Coordenada")
    if not isinstance(cls, type):
        raise ValueError("Debes definir la clase `Coordenada`.")
    has_slots = "__slots__" in cls.__dict__
    c = cls(10, 20)
    no_extra = False
    try:
        c.z = 30
    except AttributeError:
        no_extra = True
    return [
        ("'__slots__' definido en Coordenada", "True", repr(has_slots), has_slots),
        ("(c.x, c.y)", "(10, 20)", repr((c.x, c.y)), (c.x, c.y) == (10, 20)),
        ("c.z = 30 lanza AttributeError", "AttributeError", "AttributeError" if no_extra else "Permitido", no_extra),
    ]


def _test_cuenta_regresiva(ns):
    cls = ns.get("CuentaRegresiva")
    if not isinstance(cls, type):
        raise ValueError("Debes definir la clase iteradora `CuentaRegresiva(inicio)`.")
    it = cls(3)
    is_iter = iter(it) is it
    vals = list(it)
    vals0 = list(cls(0))
    return [
        ("iter(it) is it", "True", repr(is_iter), is_iter),
        ("list(CuentaRegresiva(3))", "[3, 2, 1]", repr(vals), vals == [3, 2, 1]),
        ("list(CuentaRegresiva(0))", "[]", repr(vals0), vals0 == []),
    ]


def _test_multiplicador_call(ns):
    cls = ns.get("Multiplicador")
    if not isinstance(cls, type):
        raise ValueError("Debes definir la clase `Multiplicador(factor)`.")
    m = cls(4)
    r1 = m(5)
    r2 = m(3)
    return [
        ("callable(Multiplicador(4))", "True", repr(callable(m)), callable(m)),
        ("m(5) y m(3)", "(20, 12)", repr((r1, r2)), (r1, r2) == (20, 12)),
        ("m.llamadas", "2", repr(m.llamadas), m.llamadas == 2),
    ]


def _test_descriptor_positivo(ns):
    desc_cls = ns.get("Positivo")
    mon_cls = ns.get("MonstruoStats")
    if not isinstance(desc_cls, type) or not isinstance(mon_cls, type):
        raise ValueError("Debes definir el descriptor `Positivo` y la clase `MonstruoStats`.")
    m1 = mon_cls(50)
    m2 = mon_cls(90)
    err_zero = False
    try:
        m1.ataque = 0
    except ValueError:
        err_zero = True
    return [
        ("m1.ataque y m2.ataque independientes", "(50, 90)", repr((m1.ataque, m2.ataque)), (m1.ataque, m2.ataque) == (50, 90)),
        ("m1.ataque = 0 lanza ValueError", "ValueError", "ValueError" if err_zero else "Permitido", err_zero),
    ]


def _test_zona_entrenamiento(ns):
    cls = ns.get("ZonaEntrenamiento")
    if not isinstance(cls, type):
        raise ValueError("Debes definir el context manager `ZonaEntrenamiento(entrenador)`.")
    z = cls("Brock")
    estado_antes = z.activo
    with z as ref:
        estado_dentro = ref.activo
        mismo_obj = ref is z
    estado_despues = z.activo
    return [
        ("activo antes de with", "False", repr(estado_antes), estado_antes is False),
        ("activo dentro de with (y retorna self)", "(True, True)", repr((estado_dentro, mismo_obj)), estado_dentro is True and mismo_obj),
        ("activo después de with", "False", repr(estado_despues), estado_despues is False),
    ]


def _test_singleton(ns):
    cls = ns.get("ConfigArena")
    if not isinstance(cls, type):
        raise ValueError("Debes definir la clase Singleton `ConfigArena`.")
    a = cls()
    b = cls()
    a.modo = "Torneo"
    return [
        ("ConfigArena() is ConfigArena()", "True", repr(a is b), a is b),
        ("estado compartido (b.modo == 'Torneo')", "'Torneo'", repr(getattr(b, "modo", None)), getattr(b, "modo", None) == "Torneo"),
    ]


def _test_factory(ns):
    cls = ns.get("FabricaCriaturas")
    if not isinstance(cls, type):
        raise ValueError("Debes definir la clase `FabricaCriaturas`.")
    f = cls()
    c1 = f.crear("fuego", "Ignis")
    c2 = f.crear("agua", "Nereida")
    err = False
    try:
        f.crear("hielo", "Glacio")
    except ValueError:
        err = True
    return [
        ("isinstance(crear('fuego', 'Ignis'), TipoFuego)", "True", repr(isinstance(c1, TipoFuego)), isinstance(c1, TipoFuego) and c1.nombre == "Ignis"),
        ("isinstance(crear('agua', 'Nereida'), TipoAgua)", "True", repr(isinstance(c2, TipoAgua)), isinstance(c2, TipoAgua) and c2.nombre == "Nereida"),
        ("tipo desconocido lanza ValueError", "ValueError", "ValueError" if err else "Sin error", err),
    ]


def _test_strategy(ns):
    en = ns.get("EstrategiaNormal")
    ec = ns.get("EstrategiaCritica")
    cb = ns.get("Combate")
    if not all(isinstance(c, type) for c in (en, ec, cb)):
        raise ValueError("Debes definir `EstrategiaNormal`, `EstrategiaCritica` y `Combate(estrategia)`.")
    comb = cb(en())
    d1 = comb.atacar(40)
    comb.estrategia = ec()
    d2 = comb.atacar(40)
    return [
        ("Combate(EstrategiaNormal()).atacar(40)", "40", repr(d1), d1 == 40),
        ("Tras cambiar a EstrategiaCritica -> atacar(40)", "80", repr(d2), d2 == 80),
    ]


def _test_observer(ns):
    cls = ns.get("EmisorEventos")
    if not isinstance(cls, type):
        raise ValueError("Debes definir la clase `EmisorEventos`.")
    em = cls()
    log1 = []
    log2 = []
    em.suscribir(lambda x: log1.append(x))
    em.suscribir(lambda x: log2.append(x * 2))
    em.emitir(10)
    em.emitir(5)
    return [
        ("suscriptor 1 recibe eventos", "[10, 5]", repr(log1), log1 == [10, 5]),
        ("suscriptor 2 recibe eventos", "[20, 10]", repr(log2), log2 == [20, 10]),
    ]


# ---------- Banco de 60 retos de POO en Python (20 por nivel) ----------
CHALLENGES = [
    # ===== NIVEL 1: ENTRENADOR NOVATO (6 MCQ + 14 Código) =====
    {
        "id": "n1_01",
        "level": 1,
        "kind": "mcq",
        "points": 50,
        "title": "El parámetro self",
        "prompt": "En un método de instancia como <code>def atacar(self):</code>, ¿qué representa <code>self</code>?",
        "options": [
            "Una palabra clave reservada obligatoria del compilador.",
            "La referencia a la instancia concreta sobre la que se invoca el método.",
            "La clase padre de la jerarquía de herencia.",
            "Un diccionario global compartido por todos los módulos.",
        ],
        "answer_index": 1,
        "hint": "Piensa qué pasa automáticamente como primer argumento cuando invocas un método directamente sobre un objeto ya creado.",
        "explanation": "<code>self</code> apunta a la instancia receptora del método, permitiendo leer y modificar sus atributos.",
    },
    {
        "id": "n1_02",
        "level": 1,
        "kind": "code",
        "eval_mode": "tests",
        "points": 100,
        "title": "Tu primera clase y __init__",
        "prompt": "Define una clase <code>Criatura</code> cuyo constructor <code>__init__(self, nombre, tipo)</code> guarde los atributos <code>self.nombre</code> y <code>self.tipo</code>.",
        "solution": (
            "class Criatura:\n"
            "    def __init__(self, nombre, tipo):\n"
            "        self.nombre = nombre\n"
            "        self.tipo = tipo"
        ),
        "starter": (
            "class Criatura:\n"
            "    def __init__(self, nombre, tipo):\n"
            "        self.nombre = ___\n"
            "        self.tipo = ___\n"
        ),
        "test_fn": _test_criatura_basica,
        "hint": "Dentro del constructor, vincula cada dato recibido como parámetro a un atributo perteneciente a la instancia usando la referencia al propio objeto.",
        "explanation": "El método inicializador <code>__init__</code> configura los atributos propios de cada nueva instancia.",
    },
    {
        "id": "n1_03",
        "level": 1,
        "kind": "code",
        "eval_mode": "tests",
        "points": 100,
        "title": "Valores por defecto en el constructor",
        "prompt": "Crea la clase <code>Pocion</code> con <code>__init__(self, nombre, curacion=20)</code> que guarde <code>self.nombre</code> y <code>self.curacion</code>.",
        "solution": (
            "class Pocion:\n"
            "    def __init__(self, nombre, curacion=20):\n"
            "        self.nombre = nombre\n"
            "        self.curacion = curacion"
        ),
        "starter": (
            "class Pocion:\n"
            "    def __init__(self, nombre, curacion=20):\n"
            "        ...\n"
        ),
        "test_fn": _test_pocion,
        "hint": "Recuerda cómo se declaran valores por defecto en la firma de un método en Python y asegúrate de almacenar ambos parámetros en la instancia.",
        "explanation": "Los parámetros por defecto en <code>__init__</code> permiten crear objetos con valores iniciales opcionales.",
    },
    {
        "id": "n1_04",
        "level": 1,
        "kind": "mcq",
        "points": 50,
        "title": "Comportamiento de __init__",
        "prompt": "¿Cuándo se ejecuta <code>__init__</code> y qué debe devolver?",
        "options": [
            "Se ejecuta al instanciar la clase y debe devolver <code>self</code>.",
            "Se ejecuta solo si se llama manualmente y devuelve un diccionario.",
            "Se ejecuta automáticamente tras crear la instancia y siempre debe devolver <code>None</code>.",
            "Se ejecuta una única vez al definir el bloque <code>class</code>.",
        ],
        "answer_index": 2,
        "hint": "Analiza la diferencia entre crear la instancia e inicializarla, y piensa qué ocurre si el inicializador intenta devolver un valor distinto del vacío.",
        "explanation": "<code>__init__</code> inicializa el objeto recién creado y no retorna ningún valor (<code>None</code>).",
    },
    {
        "id": "n1_05",
        "level": 1,
        "kind": "code",
        "eval_mode": "tests",
        "points": 100,
        "title": "Primer método de instancia",
        "prompt": "Define la clase <code>Saludador(nombre)</code> con un método <code>saludar(self)</code> que retorne <code>f\"¡Hola, soy {self.nombre}!\"</code>.",
        "solution": (
            "class Saludador:\n"
            "    def __init__(self, nombre):\n"
            "        self.nombre = nombre\n\n"
            "    def saludar(self):\n"
            "        return f'¡Hola, soy {self.nombre}!'"
        ),
        "starter": (
            "class Saludador:\n"
            "    def __init__(self, nombre):\n"
            "        self.nombre = nombre\n\n"
            "    def saludar(self):\n"
            "        return ___\n"
        ),
        "test_fn": _test_saludador,
        "hint": "Un método de instancia puede leer los atributos guardados en <code>self</code> e interpolarlos dentro de una cadena formateada antes de devolverla.",
        "explanation": "Los métodos leen los atributos del objeto mediante <code>self</code>.",
    },
    {
        "id": "n1_06",
        "level": 1,
        "kind": "code",
        "eval_mode": "tests",
        "points": 100,
        "title": "Estado interno mutable",
        "prompt": "Define <code>Mascota(nombre, nivel=1)</code> con el método <code>subir_nivel(self)</code> que incremente <code>self.nivel</code> en <code>1</code> y devuelva el nuevo nivel.",
        "solution": (
            "class Mascota:\n"
            "    def __init__(self, nombre, nivel=1):\n"
            "        self.nombre = nombre\n"
            "        self.nivel = nivel\n\n"
            "    def subir_nivel(self):\n"
            "        self.nivel += 1\n"
            "        return self.nivel"
        ),
        "starter": (
            "class Mascota:\n"
            "    def __init__(self, nombre, nivel=1):\n"
            "        self.nombre = nombre\n"
            "        self.nivel = nivel\n\n"
            "    def subir_nivel(self):\n"
            "        ...\n"
        ),
        "test_fn": _test_mascota_nivel,
        "hint": "Para modificar el estado interno de un objeto, actualiza su atributo numérico en el método y devuelve el nuevo valor resultante.",
        "explanation": "Los métodos pueden actualizar el estado del propio objeto a lo largo de su ciclo de vida.",
    },
    {
        "id": "n1_07",
        "level": 1,
        "kind": "code",
        "eval_mode": "tests",
        "points": 100,
        "title": "Atributo de clase vs atributo de instancia",
        "prompt": "Define la clase <code>Capsula(color)</code> con un <strong>atributo de clase</strong> <code>material = \"Metal\"</code> y un atributo de instancia <code>self.color</code>.",
        "solution": (
            "class Capsula:\n"
            "    material = 'Metal'\n\n"
            "    def __init__(self, color):\n"
            "        self.color = color"
        ),
        "starter": (
            "class Capsula:\n"
            "    material = ___\n\n"
            "    def __init__(self, color):\n"
            "        self.color = color\n"
        ),
        "test_fn": _test_capsula,
        "hint": "Piensa en la diferencia de ubicación dentro de la clase entre un dato compartido por todas las instancias y uno propio de cada objeto.",
        "explanation": "Los atributos de clase se comparten entre todas las instancias salvo que se sombreen.",
    },
    {
        "id": "n1_08",
        "level": 1,
        "kind": "mcq",
        "points": 50,
        "title": "Sombreado de atributos de clase",
        "prompt": "Si <code>Capsula.material == \"Metal\"</code> y haces <code>c1 = Capsula(\"Rojo\"); c1.material = \"Titanio\"</code>, ¿qué vale <code>Capsula.material</code>?",
        "options": [
            "<code>\"Metal\"</code> (se creó un atributo de instancia solo en <code>c1</code>).",
            "<code>\"Titanio\"</code> (cambia en todas las instancias existentes).",
            "<code>None</code>.",
            "Lanza <code>AttributeError</code>.",
        ],
        "answer_index": 0,
        "hint": "Recuerda cómo funciona la asignación sobre un objeto: escribir un atributo en una instancia concreta no necesariamente altera el atributo compartido de la clase.",
        "explanation": "<code>c1.material = ...</code> sombra el atributo de clase solo para <code>c1</code>; para modificar el de la clase se usa <code>Capsula.material = ...</code>.",
    },
    {
        "id": "n1_09",
        "level": 1,
        "kind": "code",
        "eval_mode": "tests",
        "points": 100,
        "title": "Validar límites en un método",
        "prompt": "Define <code>Luchador(hp)</code> con un método <code>recibir_dano(self, dano)</code> que reste <code>dano</code> a <code>self.hp</code> sin permitir que baje de <code>0</code>.",
        "solution": (
            "class Luchador:\n"
            "    def __init__(self, hp):\n"
            "        self.hp = hp\n\n"
            "    def recibir_dano(self, dano):\n"
            "        self.hp = max(0, self.hp - dano)"
        ),
        "starter": (
            "class Luchador:\n"
            "    def __init__(self, hp):\n"
            "        self.hp = hp\n\n"
            "    def recibir_dano(self, dano):\n"
            "        self.hp = ___\n"
        ),
        "test_fn": _test_luchador_dano,
        "hint": "Tras restar el daño al atributo de vida, aplica un límite inferior para evitar que el valor quede por debajo de cero.",
        "explanation": "Proteger invariantes dentro de los métodos mantiene consistente el estado del objeto.",
    },
    {
        "id": "n1_10",
        "level": 1,
        "kind": "code",
        "eval_mode": "tests",
        "points": 100,
        "title": "Métodos booleanos de consulta",
        "prompt": "Define <code>Combatiente(hp)</code> con un método <code>esta_debilitado(self)</code> que retorne <code>True</code> cuando <code>self.hp &lt;= 0</code> y <code>False</code> en caso contrario.",
        "solution": (
            "class Combatiente:\n"
            "    def __init__(self, hp):\n"
            "        self.hp = hp\n\n"
            "    def esta_debilitado(self):\n"
            "        return self.hp <= 0"
        ),
        "starter": (
            "class Combatiente:\n"
            "    def __init__(self, hp):\n"
            "        self.hp = hp\n\n"
            "    def esta_debilitado(self):\n"
            "        return ___\n"
        ),
        "test_fn": _test_combatiente_debilitado,
        "hint": "Una expresión de comparación en Python ya produce directamente un booleano que puedes devolver desde el método.",
        "explanation": "Los métodos predicado encapsulan reglas de estado con nombres expresivos.",
    },
    {
        "id": "n1_11",
        "level": 1,
        "kind": "code",
        "eval_mode": "tests",
        "points": 100,
        "title": "Representación legible con __str__",
        "prompt": "Define <code>Medalla(nombre, ciudad)</code> e implementa <code>__str__(self)</code> para devolver <code>f\"Medalla {self.nombre} ({self.ciudad})\"</code>.",
        "solution": (
            "class Medalla:\n"
            "    def __init__(self, nombre, ciudad):\n"
            "        self.nombre = nombre\n"
            "        self.ciudad = ciudad\n\n"
            "    def __str__(self):\n"
            "        return f'Medalla {self.nombre} ({self.ciudad})'"
        ),
        "starter": (
            "class Medalla:\n"
            "    def __init__(self, nombre, ciudad):\n"
            "        self.nombre = nombre\n"
            "        self.ciudad = ciudad\n\n"
            "    def __str__(self):\n"
            "        return ___\n"
        ),
        "test_fn": _test_medalla_str,
        "hint": "Recuerda qué método especial invoca Python automáticamente cuando conviertes un objeto a texto legible o lo imprimes.",
        "explanation": "<code>__str__</code> define la representación amigable orientada al usuario final.",
    },
    {
        "id": "n1_12",
        "level": 1,
        "kind": "mcq",
        "points": 50,
        "title": "isinstance() vs type() ==",
        "prompt": "¿Por qué en Python se prefiere <code>isinstance(obj, Criatura)</code> frente a <code>type(obj) == Criatura</code>?",
        "options": [
            "Porque <code>type()</code> no funciona con clases definidas por el usuario.",
            "Porque <code>isinstance()</code> también retorna <code>True</code> para instancias de subclases de <code>Criatura</code>.",
            "Porque <code>isinstance()</code> convierte automáticamente el objeto.",
            "Son idénticos en todos los casos posibles.",
        ],
        "answer_index": 1,
        "hint": "Piensa en cómo se comporta cada comprobación cuando el objeto pertenece a una subclase que hereda de la clase consultada.",
        "explanation": "<code>isinstance()</code> respeta el polimorfismo y la jerarquía de herencia.",
    },
    {
        "id": "n1_13",
        "level": 1,
        "kind": "code",
        "eval_mode": "tests",
        "points": 100,
        "title": "Listas independientes por instancia",
        "prompt": "Define <code>Mochila()</code> que inicialice <code>self.objetos = []</code> dentro de <code>__init__</code>, con método <code>agregar(self, item)</code> y método <code>cantidad(self)</code> que retorne <code>len(self.objetos)</code>.",
        "solution": (
            "class Mochila:\n"
            "    def __init__(self):\n"
            "        self.objetos = []\n\n"
            "    def agregar(self, item):\n"
            "        self.objetos.append(item)\n\n"
            "    def cantidad(self):\n"
            "        return len(self.objetos)"
        ),
        "starter": (
            "class Mochila:\n"
            "    def __init__(self):\n"
            "        self.objetos = []\n\n"
            "    def agregar(self, item):\n"
            "        ...\n\n"
            "    def cantidad(self):\n"
            "        ...\n"
        ),
        "test_fn": _test_mochila,
        "hint": "Para evitar que varias instancias compartan la misma colección mutable, inicializa la lista dentro del constructor y usa los métodos estándar de listas.",
        "explanation": "Declarar colecciones mutables dentro de <code>__init__</code> evita que distintas instancias compartan la misma lista.",
    },
    {
        "id": "n1_14",
        "level": 1,
        "kind": "code",
        "eval_mode": "tests",
        "points": 100,
        "title": "Contador global de instancias",
        "prompt": "Define <code>Entrenador(nombre)</code> con un atributo de clase <code>total = 0</code> que aumente en <code>1</code> cada vez que se cree un entrenador.",
        "solution": (
            "class Entrenador:\n"
            "    total = 0\n\n"
            "    def __init__(self, nombre):\n"
            "        self.nombre = nombre\n"
            "        Entrenador.total += 1"
        ),
        "starter": (
            "class Entrenador:\n"
            "    total = 0\n\n"
            "    def __init__(self, nombre):\n"
            "        self.nombre = nombre\n"
            "        # Incrementa el contador de la clase\n"
        ),
        "test_fn": _test_entrenador_contador,
        "hint": "Para llevar un contador compartido entre todas las instancias, asegúrate de incrementar el atributo a nivel de la clase y no crear una copia local en la instancia.",
        "explanation": "Modificar <code>Clase.atributo</code> actualiza el estado compartido de toda la clase.",
    },
    {
        "id": "n1_15",
        "level": 1,
        "kind": "code",
        "eval_mode": "tests",
        "points": 100,
        "title": "Interacción entre dos objetos",
        "prompt": "Define <code>Monstruo(nombre, hp, ataque)</code> con método <code>atacar(self, objetivo)</code> que reduzca <code>objetivo.hp</code> en <code>self.ataque</code> (mínimo <code>0</code>).",
        "solution": (
            "class Monstruo:\n"
            "    def __init__(self, nombre, hp, ataque):\n"
            "        self.nombre = nombre\n"
            "        self.hp = hp\n"
            "        self.ataque = ataque\n\n"
            "    def atacar(self, objetivo):\n"
            "        objetivo.hp = max(0, objetivo.hp - self.ataque)"
        ),
        "starter": (
            "class Monstruo:\n"
            "    def __init__(self, nombre, hp, ataque):\n"
            "        self.nombre = nombre\n"
            "        self.hp = hp\n"
            "        self.ataque = ataque\n\n"
            "    def atacar(self, objetivo):\n"
            "        objetivo.hp = ___\n"
        ),
        "test_fn": _test_monstruo_atacar,
        "hint": "Un método puede recibir otro objeto como parámetro, consultar sus atributos y modificarlos respetando el tope mínimo permitido.",
        "explanation": "En POO los objetos colaboran pasándose referencias entre sí como argumentos.",
    },
    {
        "id": "n1_16",
        "level": 1,
        "kind": "mcq",
        "points": 50,
        "title": "Identidad de instancias (is)",
        "prompt": "Si defines una clase vacía <code>class Criatura: pass</code> y creas <code>a = Criatura(); b = Criatura()</code>, ¿qué evalúa <code>a is b</code>?",
        "options": [
            "<code>True</code>, porque ambas no tienen atributos.",
            "<code>True</code>, porque pertenecen a la misma clase.",
            "<code>False</code>, porque cada instanciación reserva un objeto distinto en memoria.",
            "Lanza <code>TypeError</code>.",
        ],
        "answer_index": 2,
        "hint": "Distingue entre pertenecer a la misma clase y ocupar exactamente la misma dirección de memoria; recuerda qué evalúa el operador de identidad.",
        "explanation": "Cada llamada a <code>Criatura()</code> crea una instancia nueva con identidad única.",
    },
    {
        "id": "n1_17",
        "level": 1,
        "kind": "code",
        "eval_mode": "tests",
        "points": 100,
        "title": "Cálculos con atributos y math",
        "prompt": "Define la clase <code>Circulo(radio)</code> con un método <code>area(self)</code> que retorne <code>math.pi * self.radio ** 2</code>.",
        "solution": (
            "class Circulo:\n"
            "    def __init__(self, radio):\n"
            "        self.radio = radio\n\n"
            "    def area(self):\n"
            "        return math.pi * self.radio ** 2"
        ),
        "starter": (
            "class Circulo:\n"
            "    def __init__(self, radio):\n"
            "        self.radio = radio\n\n"
            "    def area(self):\n"
            "        return ___\n"
        ),
        "test_fn": _test_circulo,
        "hint": "El módulo <code>math</code> ya está importado en el entorno; combínalo con el atributo del radio elevado al cuadrado dentro del método.",
        "explanation": "Los métodos pueden combinar sus atributos internos con utilidades de la biblioteca estándar.",
    },
    {
        "id": "n1_18",
        "level": 1,
        "kind": "code",
        "eval_mode": "tests",
        "points": 100,
        "title": "Curación con tope máximo",
        "prompt": "Define <code>Sanable(hp, hp_max)</code> con método <code>curar(self, puntos)</code> que aumente <code>self.hp</code> sin superar <code>self.hp_max</code>.",
        "solution": (
            "class Sanable:\n"
            "    def __init__(self, hp, hp_max):\n"
            "        self.hp = hp\n"
            "        self.hp_max = hp_max\n\n"
            "    def curar(self, puntos):\n"
            "        self.hp = min(self.hp_max, self.hp + puntos)"
        ),
        "starter": (
            "class Sanable:\n"
            "    def __init__(self, hp, hp_max):\n"
            "        self.hp = hp\n"
            "        self.hp_max = hp_max\n\n"
            "    def curar(self, puntos):\n"
            "        self.hp = ___\n"
        ),
        "test_fn": _test_sanable,
        "hint": "Al sumar los puntos de curación, aplica un límite superior usando el atributo de vida máxima para que el valor no se desborde.",
        "explanation": "<code>min()</code> garantiza que la salud nunca supere su máximo permitido.",
    },
    {
        "id": "n1_19",
        "level": 1,
        "kind": "mcq",
        "points": 50,
        "title": "Llamar a otro método desde self",
        "prompt": "Dentro de un método de una clase, ¿cómo se invoca otro método llamado <code>recalcular</code> perteneciente a la misma instancia?",
        "options": [
            "<code>recalcular()</code> sin prefijo.",
            "<code>this.recalcular()</code>.",
            "<code>self.recalcular()</code>.",
            "<code>super.recalcular()</code>.",
        ],
        "answer_index": 2,
        "hint": "En Python, las referencias a otros métodos o atributos de la misma instancia siempre requieren el prefijo explícito del primer parámetro del método.",
        "explanation": "<code>self.recalcular()</code> busca y ejecuta el método en el contexto de la instancia actual.",
    },
    {
        "id": "n1_20",
        "level": 1,
        "kind": "code",
        "eval_mode": "tests",
        "points": 100,
        "title": "Sistema de experiencia y nivel",
        "prompt": "Define <code>CriaturaExp(nombre, exp=0)</code> con método <code>ganar_exp(self, puntos)</code> que sume <code>puntos</code> a <code>self.exp</code>, y método <code>nivel(self)</code> que retorne <code>1 + (self.exp // 100)</code>.",
        "solution": (
            "class CriaturaExp:\n"
            "    def __init__(self, nombre, exp=0):\n"
            "        self.nombre = nombre\n"
            "        self.exp = exp\n\n"
            "    def ganar_exp(self, puntos):\n"
            "        self.exp += puntos\n\n"
            "    def nivel(self):\n"
            "        return 1 + (self.exp // 100)"
        ),
        "starter": (
            "class CriaturaExp:\n"
            "    def __init__(self, nombre, exp=0):\n"
            "        self.nombre = nombre\n"
            "        self.exp = exp\n\n"
            "    def ganar_exp(self, puntos):\n"
            "        ...\n\n"
            "    def nivel(self):\n"
            "        ...\n"
        ),
        "test_fn": _test_criatura_exp,
        "hint": "Acumula la experiencia en un atributo de instancia y deriva el nivel usando división entera por bloques de 100 puntos partiendo desde el nivel inicial.",
        "explanation": "Derivar propiedades como <code>nivel()</code> desde la experiencia evita estados desincronizados.",
    },

    # ===== NIVEL 2: LÍDER DE GIMNASIO (6 MCQ + 14 Código) =====
    {
        "id": "n2_01",
        "level": 2,
        "kind": "mcq",
        "points": 50,
        "title": "Name mangling en atributos privados",
        "prompt": "Dentro de <code>class Cofre:</code>, si defines <code>self.__oro = 50</code>, ¿a qué nombre lo transforma internamente Python?",
        "options": [
            "<code>_Cofre__oro</code>",
            "<code>__Cofre_oro</code>",
            "<code>private_oro</code>",
            "Lo elimina y solo permite acceder desde C.",
        ],
        "answer_index": 0,
        "hint": "Recuerda que Python transforma los identificadores con doble guion bajo inicial anteponiendo un prefijo basado en el nombre de la clase.",
        "explanation": "Los atributos con doble guion bajo inicial (sin doble final) se renombran a <code>_NombreClase__atributo</code> para evitar colisiones en subclases.",
    },
    {
        "id": "n2_02",
        "level": 2,
        "kind": "code",
        "eval_mode": "tests",
        "points": 100,
        "title": "Atributos calculados con @property",
        "prompt": "Crea la clase <code>Rectangulo(ancho, alto)</code> con <code>@property</code> llamadas <code>area</code> (<code>ancho * alto</code>) y <code>perimetro</code> (<code>2 * (ancho + alto)</code>).",
        "solution": (
            "class Rectangulo:\n"
            "    def __init__(self, ancho, alto):\n"
            "        self.ancho = ancho\n"
            "        self.alto = alto\n\n"
            "    @property\n"
            "    def area(self):\n"
            "        return self.ancho * self.alto\n\n"
            "    @property\n"
            "    def perimetro(self):\n"
            "        return 2 * (self.ancho + self.alto)"
        ),
        "starter": (
            "class Rectangulo:\n"
            "    def __init__(self, ancho, alto):\n"
            "        self.ancho = ancho\n"
            "        self.alto = alto\n\n"
            "    @property\n"
            "    def area(self):\n"
            "        ...\n"
        ),
        "test_fn": _test_rectangulo_prop,
        "hint": "El decorador de propiedades permite exponer métodos de cálculo como atributos de solo lectura sin necesidad de usar paréntesis al consultarlos.",
        "explanation": "<code>@property</code> permite exponer cálculos dinámicos con sintaxis limpia de atributo.",
    },
    {
        "id": "n2_03",
        "level": 2,
        "kind": "code",
        "eval_mode": "tests",
        "points": 100,
        "title": "Validación con @property y setter",
        "prompt": "Define <code>Termometro(celsius)</code> usando <code>@property</code> y <code>@celsius.setter</code> para guardar en <code>self._celsius</code> y lanzar <code>ValueError</code> si el valor es menor que <code>-273.15</code> (tanto al construir como al asignar).",
        "solution": (
            "class Termometro:\n"
            "    def __init__(self, celsius):\n"
            "        self.celsius = celsius\n\n"
            "    @property\n"
            "    def celsius(self):\n"
            "        return self._celsius\n\n"
            "    @celsius.setter\n"
            "    def celsius(self, valor):\n"
            "        if valor < -273.15:\n"
            "            raise ValueError('Temperatura bajo el cero absoluto')\n"
            "        self._celsius = valor"
        ),
        "starter": (
            "class Termometro:\n"
            "    def __init__(self, celsius):\n"
            "        self.celsius = celsius\n\n"
            "    @property\n"
            "    def celsius(self):\n"
            "        return self._celsius\n\n"
            "    @celsius.setter\n"
            "    def celsius(self, valor):\n"
            "        ...\n"
        ),
        "test_fn": _test_termometro,
        "hint": "Si asignas el valor inicial a través de la propiedad dentro del constructor, la validación definida en el setter se ejecutará automáticamente desde la creación.",
        "explanation": "Los setters de propiedades validan asignaciones sin cambiar la interfaz pública.",
    },
    {
        "id": "n2_04",
        "level": 2,
        "kind": "code",
        "eval_mode": "tests",
        "points": 100,
        "title": "Constructor alternativo con @classmethod",
        "prompt": "Define <code>Criatura(nombre, nivel)</code> con un método de clase <code>@classmethod desde_texto(cls, cadena)</code> que reciba algo como <code>\"Pyro:15\"</code> y devuelva <code>cls(nombre, int(nivel))</code>.",
        "solution": (
            "class Criatura:\n"
            "    def __init__(self, nombre, nivel):\n"
            "        self.nombre = nombre\n"
            "        self.nivel = nivel\n\n"
            "    @classmethod\n"
            "    def desde_texto(cls, cadena):\n"
            "        nombre, nivel = cadena.split(':')\n"
            "        return cls(nombre, int(nivel))"
        ),
        "starter": (
            "class Criatura:\n"
            "    def __init__(self, nombre, nivel):\n"
            "        self.nombre = nombre\n"
            "        self.nivel = nivel\n\n"
            "    @classmethod\n"
            "    def desde_texto(cls, cadena):\n"
            "        ...\n"
        ),
        "test_fn": _test_desde_texto,
        "hint": "Divide la cadena usando el separador, convierte el segmento numérico a entero y usa el primer parámetro del método de clase para instanciar.",
        "explanation": "<code>@classmethod</code> recibe la clase (<code>cls</code>) como primer parámetro, ideal para fábricas y constructores alternativos.",
    },
    {
        "id": "n2_05",
        "level": 2,
        "kind": "mcq",
        "points": 50,
        "title": "@classmethod vs @staticmethod",
        "prompt": "¿Cuál es la diferencia principal entre <code>@classmethod</code> y <code>@staticmethod</code>?",
        "options": [
            "<code>@classmethod</code> recibe automáticamente la clase (<code>cls</code>) como primer argumento; <code>@staticmethod</code> no recibe ni <code>self</code> ni <code>cls</code>.",
            "<code>@staticmethod</code> solo puede llamarse desde instancias y no desde la clase.",
            "<code>@classmethod</code> no puede usarse en subclases.",
            "<code>@staticmethod</code> modifica automáticamente los atributos de instancia.",
        ],
        "answer_index": 0,
        "hint": "Compara qué argumento implícito inyecta Python automáticamente en cada uno de estos dos decoradores al invocarlos.",
        "explanation": "<code>@classmethod</code> conoce la clase invocadora (<code>cls</code>), mientras <code>@staticmethod</code> es una función utilitaria agrupada en el namespace de la clase.",
    },
    {
        "id": "n2_06",
        "level": 2,
        "kind": "code",
        "eval_mode": "tests",
        "points": 100,
        "title": "Utilidad con @staticmethod",
        "prompt": "Define <code>CalculadoraDano</code> con un <code>@staticmethod</code> llamado <code>efectividad(tipo_ataque, tipo_defensa)</code> que devuelva <code>2.0</code> si es <code>(\"Fuego\", \"Planta\")</code>, <code>0.5</code> si es <code>(\"Agua\", \"Planta\")</code> y <code>1.0</code> en cualquier otro caso.",
        "solution": (
            "class CalculadoraDano:\n"
            "    @staticmethod\n"
            "    def efectividad(tipo_ataque, tipo_defensa):\n"
            "        if (tipo_ataque, tipo_defensa) == ('Fuego', 'Planta'):\n"
            "            return 2.0\n"
            "        if (tipo_ataque, tipo_defensa) == ('Agua', 'Planta'):\n"
            "            return 0.5\n"
            "        return 1.0"
        ),
        "starter": (
            "class CalculadoraDano:\n"
            "    @staticmethod\n"
            "    def efectividad(tipo_ataque, tipo_defensa):\n"
            "        ...\n"
        ),
        "test_fn": _test_calculadora_dano,
        "hint": "Un método estático se comporta como una función utilitaria agrupada en la clase: no recibe referencia de instancia ni de clase en su firma.",
        "explanation": "<code>@staticmethod</code> agrupa lógica pura relacionada conceptualmente con la clase.",
    },
    {
        "id": "n2_07",
        "level": 2,
        "kind": "code",
        "eval_mode": "tests",
        "points": 100,
        "title": "Herencia y super()",
        "prompt": "Se proporciona la clase base <code>Personaje(nombre, hp)</code>. Crea la subclase <code>Mago(Personaje)</code> con <code>__init__(self, nombre, hp, mana)</code> que llame a <code>super().__init__(nombre, hp)</code> y guarde <code>self.mana</code>.",
        "env_fn": _env_personaje,
        "solution": (
            "class Mago(Personaje):\n"
            "    def __init__(self, nombre, hp, mana):\n"
            "        super().__init__(nombre, hp)\n"
            "        self.mana = mana"
        ),
        "starter": (
            "class Mago(Personaje):\n"
            "    def __init__(self, nombre, hp, mana):\n"
            "        super().__init__(___, ___)\n"
            "        self.mana = mana\n"
        ),
        "test_fn": _test_mago_super,
        "hint": "En la subclase, delega la inicialización de los atributos heredados a la clase base con <code>super()</code> y luego guarda el atributo adicional.",
        "explanation": "<code>super()</code> reutiliza la inicialización de la clase padre sin duplicar código.",
    },
    {
        "id": "n2_08",
        "level": 2,
        "kind": "code",
        "eval_mode": "tests",
        "points": 100,
        "title": "Sobreescritura de métodos (override)",
        "prompt": "Se proporciona <code>Animal(nombre)</code> con método <code>sonido()</code>. Define dos subclases: <code>Perro(Animal)</code> cuyo <code>sonido()</code> retorne <code>\"Guau\"</code> y <code>Gato(Animal)</code> cuyo <code>sonido()</code> retorne <code>\"Miau\"</code>.",
        "env_fn": _env_animal,
        "solution": (
            "class Perro(Animal):\n"
            "    def sonido(self):\n"
            "        return 'Guau'\n\n"
            "class Gato(Animal):\n"
            "    def sonido(self):\n"
            "        return 'Miau'"
        ),
        "starter": (
            "class Perro(Animal):\n"
            "    def sonido(self):\n"
            "        return ___\n\n"
            "class Gato(Animal):\n"
            "    def sonido(self):\n"
            "        return ___\n"
        ),
        "test_fn": _test_animal_sonido,
        "hint": "Ambas subclases heredan automáticamente el constructor de la clase padre; solo necesitas redefinir el método de sonido en cada una.",
        "explanation": "Las subclases especializan el comportamiento heredado redefiniendo métodos con la misma firma.",
    },
    {
        "id": "n2_09",
        "level": 2,
        "kind": "mcq",
        "points": 50,
        "title": "Polimorfismo y Duck Typing",
        "prompt": "¿Qué expresa el principio de <strong>Duck Typing</strong> en Python?",
        "options": [
            "Que todas las clases deben heredar de una interfaz común explícita.",
            "Que importa los métodos/comportamiento que un objeto implementa más que su clase concreta.",
            "Que las variables no pueden cambiar de tipo durante la ejecución.",
            "Que solo las clases con <code>__init__</code> pueden pasarse a funciones.",
        ],
        "answer_index": 1,
        "hint": "Piensa en la conocida frase sobre reconocer un pato por cómo camina y suena, en lugar de revisar su árbol genealógico.",
        "explanation": "El duck typing permite polimorfismo flexible sin requerir una jerarquía común estricta.",
    },
    {
        "id": "n2_10",
        "level": 2,
        "kind": "code",
        "eval_mode": "tests",
        "points": 100,
        "title": "Polimorfismo en acción",
        "prompt": "Define la función <code>ejecutar_turno(unidades)</code> que reciba una lista de objetos distintos (cada uno con un método <code>.atacar()</code> que devuelve daño numérico) y retorne la suma total de daño.",
        "solution": (
            "def ejecutar_turno(unidades):\n"
            "    return sum(u.atacar() for u in unidades)"
        ),
        "starter": "def ejecutar_turno(unidades):\n    return sum(___)\n",
        "test_fn": _test_ejecutar_turno,
        "hint": "Aprovecha el polimorfismo: recorre la colección invocando el mismo método en cada unidad sin comprobar su tipo concreto, y acumula el total.",
        "explanation": "El código cliente trata uniformemente a cualquier objeto que cumpla el protocolo <code>.atacar()</code>.",
    },
    {
        "id": "n2_11",
        "level": 2,
        "kind": "code",
        "eval_mode": "tests",
        "points": 100,
        "title": "Composición de objetos",
        "prompt": "Define <code>Ataque(nombre, poder)</code> y <code>Guerrero(nombre, ataque)</code> (donde <code>ataque</code> es una instancia de <code>Ataque</code>) con método <code>usar_ataque(self)</code> que retorne <code>f\"{self.nombre} usa {self.ataque.nombre} ({self.ataque.poder})\"</code>.",
        "solution": (
            "class Ataque:\n"
            "    def __init__(self, nombre, poder):\n"
            "        self.nombre = nombre\n"
            "        self.poder = poder\n\n"
            "class Guerrero:\n"
            "    def __init__(self, nombre, ataque):\n"
            "        self.nombre = nombre\n"
            "        self.ataque = ataque\n\n"
            "    def usar_ataque(self):\n"
            "        return f'{self.nombre} usa {self.ataque.nombre} ({self.ataque.poder})'"
        ),
        "starter": (
            "class Ataque:\n"
            "    def __init__(self, nombre, poder):\n"
            "        ...\n\n"
            "class Guerrero:\n"
            "    def __init__(self, nombre, ataque):\n"
            "        ...\n\n"
            "    def usar_ataque(self):\n"
            "        ...\n"
        ),
        "test_fn": _test_composicion_guerrero,
        "hint": "Guarda el objeto recibido como atributo de la instancia compuesta y accede a sus propiedades internas mediante encadenamiento de atributos.",
        "explanation": "La composición modela relaciones <em>tiene un</em> delegando responsabilidades en objetos colaboradores.",
    },
    {
        "id": "n2_12",
        "level": 2,
        "kind": "code",
        "eval_mode": "tests",
        "points": 100,
        "title": "Contenedores con __len__ y __contains__",
        "prompt": "Define <code>Equipo(miembros)</code> guardando <code>self.miembros = list(miembros)</code>, e implementa <code>__len__(self)</code> y <code>__contains__(self, item)</code> para soportar <code>len(eq)</code> y <code>nombre in eq</code>.",
        "solution": (
            "class Equipo:\n"
            "    def __init__(self, miembros):\n"
            "        self.miembros = list(miembros)\n\n"
            "    def __len__(self):\n"
            "        return len(self.miembros)\n\n"
            "    def __contains__(self, item):\n"
            "        return item in self.miembros"
        ),
        "starter": (
            "class Equipo:\n"
            "    def __init__(self, miembros):\n"
            "        self.miembros = list(miembros)\n\n"
            "    def __len__(self):\n"
            "        ...\n\n"
            "    def __contains__(self, item):\n"
            "        ...\n"
        ),
        "test_fn": _test_equipo_len_contains,
        "hint": "Implementa los métodos especiales de tamaño y pertenencia delegando directamente sobre la lista interna de miembros.",
        "explanation": "Los métodos dunder de contenedor integran clases propias con funciones y operadores nativos.",
    },
    {
        "id": "n2_13",
        "level": 2,
        "kind": "mcq",
        "points": 50,
        "title": "Diferencia entre __repr__ y __str__",
        "prompt": "¿Cuál es la diferencia recomendada entre <code>__repr__</code> y <code>__str__</code>?",
        "options": [
            "<code>__repr__</code> busca ser una representación inequívoca para depuración/desarrolladores; <code>__str__</code> una salida amigable para usuarios.",
            "<code>__str__</code> se usa dentro de listas y <code>__repr__</code> en <code>print()</code>.",
            "<code>__repr__</code> solo puede devolver enteros.",
            "Si defines <code>__str__</code>, Python genera automáticamente un <code>__repr__</code> personalizado.",
        ],
        "answer_index": 0,
        "hint": "Piensa a qué audiencia está dirigida cada representación: una orientada a depuración y desarrollo, y otra a la presentación legible para el usuario final.",
        "explanation": "<code>__repr__</code> se orienta a desarrolladores e inspección en consola; <code>__str__</code> a presentación legible.",
    },
    {
        "id": "n2_14",
        "level": 2,
        "kind": "code",
        "eval_mode": "tests",
        "points": 100,
        "title": "Ordenamiento con __eq__ y __lt__",
        "prompt": "Define <code>Carta(nombre, poder)</code> implementando <code>__eq__(self, other)</code> (compara <code>poder</code>) y <code>__lt__(self, other)</code> (<code>self.poder &lt; other.poder</code>) para poder ordenar listas de cartas con <code>sorted()</code>.",
        "solution": (
            "class Carta:\n"
            "    def __init__(self, nombre, poder):\n"
            "        self.nombre = nombre\n"
            "        self.poder = poder\n\n"
            "    def __eq__(self, other):\n"
            "        return isinstance(other, Carta) and self.poder == other.poder\n\n"
            "    def __lt__(self, other):\n"
            "        return isinstance(other, Carta) and self.poder < other.poder"
        ),
        "starter": (
            "class Carta:\n"
            "    def __init__(self, nombre, poder):\n"
            "        self.nombre = nombre\n"
            "        self.poder = poder\n\n"
            "    def __eq__(self, other):\n"
            "        ...\n\n"
            "    def __lt__(self, other):\n"
            "        ...\n"
        ),
        "test_fn": _test_carta_eq_lt,
        "hint": "Implementa los métodos especiales de igualdad y comparación estricta comparando el atributo de poder; si el otro objeto no es compatible, puedes devolver <code>NotImplemented</code>.",
        "explanation": "<code>sorted()</code> utiliza el operador menor que (<code>__lt__</code>) para comparar objetos.",
    },
    {
        "id": "n2_15",
        "level": 2,
        "kind": "code",
        "eval_mode": "tests",
        "points": 100,
        "title": "Sobrecarga aritmética con __add__",
        "prompt": "Define <code>Energia(puntos)</code> implementando <code>__add__(self, other)</code> para devolver una nueva instancia <code>Energia(self.puntos + other.puntos)</code> y <code>__eq__(self, other)</code>.",
        "solution": (
            "class Energia:\n"
            "    def __init__(self, puntos):\n"
            "        self.puntos = puntos\n\n"
            "    def __add__(self, other):\n"
            "        return Energia(self.puntos + other.puntos)\n\n"
            "    def __eq__(self, other):\n"
            "        return isinstance(other, Energia) and self.puntos == other.puntos"
        ),
        "starter": (
            "class Energia:\n"
            "    def __init__(self, puntos):\n"
            "        self.puntos = puntos\n\n"
            "    def __add__(self, other):\n"
            "        ...\n\n"
            "    def __eq__(self, other):\n"
            "        ...\n"
        ),
        "test_fn": _test_energia_add_eq,
        "hint": "Al sobrecargar la suma, combina los valores de ambos operandos para construir y devolver una nueva instancia sin modificar las existentes.",
        "explanation": "La sobrecarga de operadores permite expresar combinaciones algebraicas de objetos de dominio.",
    },
    {
        "id": "n2_16",
        "level": 2,
        "kind": "code",
        "eval_mode": "tests",
        "points": 100,
        "title": "Excepciones personalizadas de dominio",
        "prompt": "Define la excepción <code>SaldoInsuficienteError(Exception)</code> y la clase <code>Billetera(monedas)</code> cuyo método <code>gastar(self, monto)</code> lance <code>SaldoInsuficienteError</code> si <code>monto &gt; self.monedas</code> o reste <code>monto</code> en caso contrario.",
        "solution": (
            "class SaldoInsuficienteError(Exception):\n"
            "    pass\n\n"
            "class Billetera:\n"
            "    def __init__(self, monedas):\n"
            "        self.monedas = monedas\n\n"
            "    def gastar(self, monto):\n"
            "        if monto > self.monedas:\n"
            "            raise SaldoInsuficienteError('Monedas insuficientes')\n"
            "        self.monedas -= monto"
        ),
        "starter": (
            "class SaldoInsuficienteError(Exception):\n"
            "    pass\n\n"
            "class Billetera:\n"
            "    def __init__(self, monedas):\n"
            "        self.monedas = monedas\n\n"
            "    def gastar(self, monto):\n"
            "        ...\n"
        ),
        "test_fn": _test_billetera_excepcion,
        "hint": "Crea una subclase sencilla de <code>Exception</code> y lánzala en el método cuando el monto solicitado supere los fondos disponibles antes de descontar.",
        "explanation": "Las excepciones propias comunican errores de negocio con claridad al código llamador.",
    },
    {
        "id": "n2_17",
        "level": 2,
        "kind": "mcq",
        "points": 50,
        "title": "Composición frente a herencia",
        "prompt": "¿Cuándo conviene preferir <strong>composición</strong> sobre <strong>herencia</strong> al diseñar clases?",
        "options": [
            "Cuando la relación entre conceptos es 'tiene un' o se desea intercambiar comportamientos sin acoplamiento rígido.",
            "Cuando ambas clases representan exactamente la misma entidad base.",
            "Siempre que se necesite usar <code>super()</code>.",
            "Nunca; la herencia siempre produce menos código y menos acoplamiento.",
        ],
        "answer_index": 0,
        "hint": "Contrasta las relaciones 'es un' frente a 'tiene un' y piensa cuál ofrece mayor flexibilidad para intercambiar piezas.",
        "explanation": "Favorecer la composición evita jerarquías frágiles y facilita reutilizar y probar componentes.",
    },
    {
        "id": "n2_18",
        "level": 2,
        "kind": "code",
        "eval_mode": "tests",
        "points": 100,
        "title": "Depuración clara con __repr__",
        "prompt": "Define <code>Punto(x, y)</code> implementando <code>__repr__(self)</code> para que <code>repr(Punto(3, -2))</code> devuelva exactamente <code>\"Punto(x=3, y=-2)\"</code>.",
        "solution": (
            "class Punto:\n"
            "    def __init__(self, x, y):\n"
            "        self.x = x\n"
            "        self.y = y\n\n"
            "    def __repr__(self):\n"
            "        return f'Punto(x={self.x!r}, y={self.y!r})'"
        ),
        "starter": (
            "class Punto:\n"
            "    def __init__(self, x, y):\n"
            "        self.x = x\n"
            "        self.y = y\n\n"
            "    def __repr__(self):\n"
            "        return ___\n"
        ),
        "test_fn": _test_punto_repr,
        "hint": "Construye una cadena formateada que muestre el nombre de la clase y sus atributos nombrados usando la representación fiel de cada valor.",
        "explanation": "Un buen <code>__repr__</code> reproduce una llamada válida para reconstruir el objeto.",
    },
    {
        "id": "n2_19",
        "level": 2,
        "kind": "mcq",
        "points": 50,
        "title": "isinstance() e issubclass()",
        "prompt": "Dadas <code>class Criatura: pass</code>, <code>class Dragon(Criatura): pass</code> y <code>d = Dragon()</code>, ¿qué devuelve <code>(isinstance(d, Criatura), issubclass(Dragon, Criatura))</code>?",
        "options": [
            "<code>(False, True)</code>",
            "<code>(True, False)</code>",
            "<code>(True, True)</code>",
            "<code>(False, False)</code>",
        ],
        "answer_index": 2,
        "hint": "Ten en cuenta que ambas funciones contemplan la jerarquía completa de herencia, no solo la clase directa, diferenciándose en si el primer argumento es instancia o clase.",
        "explanation": "Como <code>Dragon</code> hereda de <code>Criatura</code>, tanto la instancia como la subclase cumplen la relación.",
    },
    {
        "id": "n2_20",
        "level": 2,
        "kind": "code",
        "eval_mode": "tests",
        "points": 100,
        "title": "Encapsulación con atributos privados (__)",
        "prompt": "Define <code>Cofre(clave, tesoro)</code> guardando <code>self.__clave</code> y <code>self.__tesoro</code> (con doble guion bajo), y un método <code>abrir(self, intento)</code> que retorne el tesoro solo si <code>intento == self.__clave</code> (o <code>None</code> si falla).",
        "solution": (
            "class Cofre:\n"
            "    def __init__(self, clave, tesoro):\n"
            "        self.__clave = clave\n"
            "        self.__tesoro = tesoro\n\n"
            "    def abrir(self, intento):\n"
            "        if intento == self.__clave:\n"
            "            return self.__tesoro\n"
            "        return None"
        ),
        "starter": (
            "class Cofre:\n"
            "    def __init__(self, clave, tesoro):\n"
            "        self.__clave = ___\n"
            "        self.__tesoro = ___\n\n"
            "    def abrir(self, intento):\n"
            "        ...\n"
        ),
        "test_fn": _test_cofre_privado,
        "hint": "Utiliza atributos con doble guion bajo inicial para activar <em>name mangling</em> y verifica la clave recibida antes de devolver el tesoro o lanzar la excepción.",
        "explanation": "Ocultar los detalles internos obliga a interactuar mediante la interfaz controlada <code>abrir()</code>.",
    },

    # ===== NIVEL 3: CAMPEÓN POO (6 MCQ + 14 Código) =====
    {
        "id": "n3_01",
        "level": 3,
        "kind": "mcq",
        "points": 50,
        "title": "Clases base abstractas (abc.ABC)",
        "prompt": "¿Qué ocurre si una subclase hereda de una clase abstracta <code>Figura(ABC)</code> pero olvida implementar un método marcado con <code>@abstractmethod</code>?",
        "options": [
            "Python lanza <code>TypeError</code> al intentar instanciar la subclase.",
            "Python lanza <code>SyntaxError</code> al importar el archivo.",
            "La subclase se instancia normalmente y devuelve <code>None</code> al llamar el método.",
            "El método se hereda como atributo estático.",
        ],
        "answer_index": 0,
        "hint": "Piensa en qué momento comprueba Python si una subclase implementó todos los métodos obligatorios heredados de una clase abstracta.",
        "explanation": "<code>ABC</code> impide crear instancias concretas hasta que todos los métodos abstractos estén implementados.",
    },
    {
        "id": "n3_02",
        "level": 3,
        "kind": "code",
        "eval_mode": "tests",
        "points": 100,
        "title": "Implementar ABC y @abstractmethod",
        "prompt": "Define la clase abstracta <code>Figura(ABC)</code> con el <code>@abstractmethod</code> <code>area(self)</code>, y la subclase concreta <code>Cuadrado(Figura)</code> con <code>__init__(self, lado)</code> y su implementación de <code>area(self)</code>.",
        "solution": (
            "class Figura(ABC):\n"
            "    @abstractmethod\n"
            "    def area(self):\n"
            "        pass\n\n"
            "class Cuadrado(Figura):\n"
            "    def __init__(self, lado):\n"
            "        self.lado = lado\n\n"
            "    def area(self):\n"
            "        return self.lado * self.lado"
        ),
        "starter": (
            "from abc import ABC, abstractmethod\n\n"
            "class Figura(ABC):\n"
            "    @abstractmethod\n"
            "    def area(self):\n"
            "        pass\n\n"
            "class Cuadrado(Figura):\n"
            "    ...\n"
        ),
        "test_fn": _test_figura_abc,
        "hint": "Hereda la clase base desde <code>ABC</code>, marca el método obligatorio con el decorador abstracto y proporciona su implementación concreta en la subclase.",
        "explanation": "Las clases abstractas definen contratos formales verificados por Python.",
    },
    {
        "id": "n3_03",
        "level": 3,
        "kind": "code",
        "eval_mode": "tests",
        "points": 100,
        "title": "Diseño con Mixins",
        "prompt": "Define <code>EtiquetaMixin</code> con método <code>etiqueta(self)</code> que retorne <code>f\"[{type(self).__name__}] {self.nombre}\"</code>, y la clase <code>Item(EtiquetaMixin)</code> con <code>__init__(self, nombre)</code>.",
        "solution": (
            "class EtiquetaMixin:\n"
            "    def etiqueta(self):\n"
            "        return f'[{type(self).__name__}] {self.nombre}'\n\n"
            "class Item(EtiquetaMixin):\n"
            "    def __init__(self, nombre):\n"
            "        self.nombre = nombre"
        ),
        "starter": (
            "class EtiquetaMixin:\n"
            "    def etiqueta(self):\n"
            "        return f'[{type(self).__name__}] {self.nombre}'\n\n"
            "class Item(EtiquetaMixin):\n"
            "    ...\n"
        ),
        "test_fn": _test_mixin_etiqueta,
        "hint": "Recuerda que puedes consultar dinámicamente el nombre de la clase real de una instancia a través de su tipo en tiempo de ejecución.",
        "explanation": "Un mixin aporta capacidades reutilizables transversales sin construir jerarquías rígidas.",
    },
    {
        "id": "n3_04",
        "level": 3,
        "kind": "code",
        "eval_mode": "tests",
        "points": 100,
        "title": "Herencia múltiple cooperativa con super()",
        "prompt": "Se proporciona <code>Base</code> con <code>calcular(self, x)</code> retornando <code>x</code>. Define <code>Suma10(Base)</code> (retorna <code>super().calcular(x) + 10</code>), <code>Duplica(Base)</code> (retorna <code>super().calcular(x) * 2</code>) y <code>Pipeline(Suma10, Duplica)</code>.",
        "env_fn": _env_base_cooperativa,
        "solution": (
            "class Suma10(Base):\n"
            "    def calcular(self, x):\n"
            "        return super().calcular(x) + 10\n\n"
            "class Duplica(Base):\n"
            "    def calcular(self, x):\n"
            "        return super().calcular(x) * 2\n\n"
            "class Pipeline(Suma10, Duplica):\n"
            "    pass"
        ),
        "starter": (
            "class Suma10(Base):\n"
            "    def calcular(self, x):\n"
            "        return super().calcular(x) + 10\n\n"
            "class Duplica(Base):\n"
            "    ...\n\n"
            "class Pipeline(Suma10, Duplica):\n"
            "    pass\n"
        ),
        "test_fn": _test_herencia_cooperativa,
        "hint": "En herencia múltiple cooperativa, cada clase intermedia delega el cálculo al siguiente eslabón de la cadena usando <code>super()</code> y aplica su transformación sobre ese resultado.",
        "explanation": "<code>super()</code> delega en el siguiente eslabón del MRO, no necesariamente en el padre directo.",
    },
    {
        "id": "n3_05",
        "level": 3,
        "kind": "mcq",
        "points": 50,
        "title": "Orden de resolución de métodos (MRO)",
        "prompt": "Dada la jerarquía diamante <code>class A: pass</code>, <code>class B(A): pass</code>, <code>class C(A): pass</code>, <code>class D(B, C): pass</code>, ¿qué orden sigue la linealización C3 de <code>D</code>?",
        "options": [
            "<code>D -> B -> A -> C -> object</code>",
            "<code>D -> B -> C -> A -> object</code>",
            "<code>D -> C -> B -> A -> object</code>",
            "<code>D -> A -> B -> C -> object</code>",
        ],
        "answer_index": 1,
        "hint": "En la linealización C3, se respeta el orden local de padres y un ancestro común solo aparece después de todas las subclases que heredan de él.",
        "explanation": "El MRO C3 preserva el orden local de padres (<code>B</code> antes que <code>C</code>) y posterga el ancestro común <code>A</code>.",
    },
    {
        "id": "n3_06",
        "level": 3,
        "kind": "code",
        "eval_mode": "tests",
        "points": 100,
        "title": "Dataclass inmutable con __post_init__",
        "prompt": "Define <code>@dataclass(frozen=True) class Estadistica</code> con campos <code>ataque: int</code> y <code>defensa: int</code>, validando en <code>__post_init__(self)</code> (lanzar <code>ValueError</code> si alguno es <code>&lt; 0</code>) y un método <code>total(self)</code> que retorne <code>self.ataque + self.defensa</code>.",
        "solution": (
            "@dataclass(frozen=True)\n"
            "class Estadistica:\n"
            "    ataque: int\n"
            "    defensa: int\n\n"
            "    def __post_init__(self):\n"
            "        if self.ataque < 0 or self.defensa < 0:\n"
            "            raise ValueError('Las estadísticas no pueden ser negativas')\n\n"
            "    def total(self):\n"
            "        return self.ataque + self.defensa"
        ),
        "starter": (
            "from dataclasses import dataclass\n\n"
            "@dataclass(frozen=True)\n"
            "class Estadistica:\n"
            "    ataque: int\n"
            "    defensa: int\n\n"
            "    def __post_init__(self):\n"
            "        ...\n"
        ),
        "test_fn": _test_dataclass_estadistica,
        "hint": "El gancho post-inicialización de las dataclasses se ejecuta justo después del constructor autogenerado y es el lugar adecuado para validar invariantes.",
        "explanation": "<code>__post_init__</code> permite validar invariantes en dataclasses inmutables sin escribir el constructor manualmente.",
    },
    {
        "id": "n3_07",
        "level": 3,
        "kind": "code",
        "eval_mode": "tests",
        "points": 100,
        "title": "Dataclass ordenable y field(default_factory)",
        "prompt": "Define <code>@dataclass(order=True) class PokedexEntry</code> con campos <code>poder: int</code>, <code>nombre: str</code> y <code>habilidades: list = field(default_factory=list)</code>.",
        "solution": (
            "@dataclass(order=True)\n"
            "class PokedexEntry:\n"
            "    poder: int\n"
            "    nombre: str\n"
            "    habilidades: list = field(default_factory=list)"
        ),
        "starter": (
            "from dataclasses import dataclass, field\n\n"
            "@dataclass(order=True)\n"
            "class PokedexEntry:\n"
            "    poder: int\n"
            "    nombre: str\n"
            "    habilidades: list = ___\n"
        ),
        "test_fn": _test_pokedex_entry,
        "hint": "Cuando una dataclass necesita un valor por defecto mutable, usa una fábrica de valores por defecto del módulo <code>dataclasses</code> para que no se comparta entre instancias.",
        "explanation": "<code>order=True</code> genera <code>&lt;, &lt;=, &gt;, &gt;=</code> comparando campos en orden de declaración.",
    },
    {
        "id": "n3_08",
        "level": 3,
        "kind": "code",
        "eval_mode": "tests",
        "points": 100,
        "title": "Optimización con __slots__",
        "prompt": "Define <code>class Coordenada</code> declarando <code>__slots__ = (\"x\", \"y\")</code> y un <code>__init__(self, x, y)</code> que asigne ambos atributos.",
        "solution": (
            "class Coordenada:\n"
            "    __slots__ = ('x', 'y')\n\n"
            "    def __init__(self, x, y):\n"
            "        self.x = x\n"
            "        self.y = y"
        ),
        "starter": (
            "class Coordenada:\n"
            "    __slots__ = ___\n\n"
            "    def __init__(self, x, y):\n"
            "        self.x = x\n"
            "        self.y = y\n"
        ),
        "test_fn": _test_slots_coordenada,
        "hint": "Define en el cuerpo de la clase el atributo especial que restringe los nombres de atributos permitidos mediante una tupla de cadenas.",
        "explanation": "<code>__slots__</code> fija los atributos permitidos y evita crear un diccionario por instancia.",
    },
    {
        "id": "n3_09",
        "level": 3,
        "kind": "mcq",
        "points": 50,
        "title": "Efecto de __slots__",
        "prompt": "¿Cuál es el efecto principal de definir <code>__slots__</code> en una clase?",
        "options": [
            "Hace que la clase sea inmutable como una tupla.",
            "Elimina el diccionario dinámico por instancia (<code>__dict__</code>), reduciendo memoria y bloqueando atributos no declarados.",
            "Convierte todos los métodos en estáticos.",
            "Permite herencia múltiple sin MRO.",
        ],
        "answer_index": 1,
        "hint": "Piensa qué estructura interna deja de crearse por instancia cuando fijas de antemano los nombres de atributos permitidos y qué ocurre si intentas añadir uno nuevo.",
        "explanation": "<code>__slots__</code> optimiza memoria en clases con miles o millones de instancias pequeñas.",
    },
    {
        "id": "n3_10",
        "level": 3,
        "kind": "code",
        "eval_mode": "tests",
        "points": 100,
        "title": "Protocolo Iterador (__iter__ y __next__)",
        "prompt": "Define la clase iteradora <code>CuentaRegresiva(inicio)</code> con <code>__iter__(self)</code> (retorna <code>self</code>) y <code>__next__(self)</code> que devuelva desde <code>inicio</code> hasta <code>1</code> y luego lance <code>StopIteration</code>.",
        "solution": (
            "class CuentaRegresiva:\n"
            "    def __init__(self, inicio):\n"
            "        self.actual = inicio\n\n"
            "    def __iter__(self):\n"
            "        return self\n\n"
            "    def __next__(self):\n"
            "        if self.actual <= 0:\n"
            "            raise StopIteration\n"
            "        val = self.actual\n"
            "        self.actual -= 1\n"
            "        return val"
        ),
        "starter": (
            "class CuentaRegresiva:\n"
            "    def __init__(self, inicio):\n"
            "        self.actual = inicio\n\n"
            "    def __iter__(self):\n"
            "        return self\n\n"
            "    def __next__(self):\n"
            "        ...\n"
        ),
        "test_fn": _test_cuenta_regresiva,
        "hint": "Un iterador devuelve un valor en cada llamada a su método de avance, actualiza su estado interno y señaliza el fin de la secuencia lanzando la excepción de fin de iteración.",
        "explanation": "Cualquier objeto con <code>__iter__</code> y <code>__next__</code> funciona directamente en bucles <code>for</code> y <code>list()</code>.",
    },
    {
        "id": "n3_11",
        "level": 3,
        "kind": "code",
        "eval_mode": "tests",
        "points": 100,
        "title": "Objetos invocables con __call__",
        "prompt": "Define <code>Multiplicador(factor)</code> que guarde <code>self.factor</code> y <code>self.llamadas = 0</code>, e implemente <code>__call__(self, x)</code> incrementando <code>self.llamadas</code> y retornando <code>x * self.factor</code>.",
        "solution": (
            "class Multiplicador:\n"
            "    def __init__(self, factor):\n"
            "        self.factor = factor\n"
            "        self.llamadas = 0\n\n"
            "    def __call__(self, x):\n"
            "        self.llamadas += 1\n"
            "        return x * self.factor"
        ),
        "starter": (
            "class Multiplicador:\n"
            "    def __init__(self, factor):\n"
            "        self.factor = factor\n"
            "        self.llamadas = 0\n\n"
            "    def __call__(self, x):\n"
            "        ...\n"
        ),
        "test_fn": _test_multiplicador_call,
        "hint": "Existe un método especial que permite invocar una instancia con paréntesis como si fuera una función; actualiza allí el contador antes de retornar el cálculo.",
        "explanation": "<code>__call__</code> combina objetos con estado junto a sintaxis de función.",
    },
    {
        "id": "n3_12",
        "level": 3,
        "kind": "mcq",
        "points": 50,
        "title": "Protocolo Descriptor",
        "prompt": "¿Qué terna de métodos define el protocolo de <strong>Descriptor</strong> en Python?",
        "options": [
            "<code>__enter__</code>, <code>__exit__</code>, <code>__call__</code>",
            "<code>__get__</code>, <code>__set__</code>, <code>__delete__</code>",
            "<code>__iter__</code>, <code>__next__</code>, <code>__len__</code>",
            "<code>__new__</code>, <code>__init__</code>, <code>__del__</code>",
        ],
        "answer_index": 1,
        "hint": "Piensa en los tres métodos especiales asociados a leer, asignar y eliminar un atributo cuando una clase intercepta el acceso de otra.",
        "explanation": "Un descriptor intercepta la lectura, escritura o borrado de un atributo en una clase propietaria.",
    },
    {
        "id": "n3_13",
        "level": 3,
        "kind": "code",
        "eval_mode": "tests",
        "points": 100,
        "title": "Descriptor validador reutilizable",
        "prompt": "Define el descriptor <code>Positivo</code> (con <code>__set_name__(self, owner, name)</code> guardando <code>self.attr = '_' + name</code>, <code>__get__</code> usando <code>getattr</code> y <code>__set__</code> lanzando <code>ValueError</code> si <code>value &lt;= 0</code> antes de usar <code>setattr</code>) y úsalo en <code>class MonstruoStats</code> con <code>ataque = Positivo()</code> y <code>__init__(self, ataque)</code>.",
        "solution": (
            "class Positivo:\n"
            "    def __set_name__(self, owner, name):\n"
            "        self.attr = '_' + name\n\n"
            "    def __get__(self, instance, owner=None):\n"
            "        if instance is None:\n"
            "            return self\n"
            "        return getattr(instance, self.attr)\n\n"
            "    def __set__(self, instance, value):\n"
            "        if value <= 0:\n"
            "            raise ValueError('Debe ser positivo')\n"
            "        setattr(instance, self.attr, value)\n\n"
            "class MonstruoStats:\n"
            "    ataque = Positivo()\n\n"
            "    def __init__(self, ataque):\n"
            "        self.ataque = ataque"
        ),
        "starter": (
            "class Positivo:\n"
            "    def __set_name__(self, owner, name):\n"
            "        self.attr = '_' + name\n\n"
            "    def __get__(self, instance, owner=None):\n"
            "        if instance is None:\n"
            "            return self\n"
            "        return getattr(instance, self.attr)\n\n"
            "    def __set__(self, instance, value):\n"
            "        ...\n\n"
            "class MonstruoStats:\n"
            "    ataque = Positivo()\n\n"
            "    def __init__(self, ataque):\n"
            "        self.ataque = ataque\n"
        ),
        "test_fn": _test_descriptor_positivo,
        "hint": "En el método de asignación del descriptor, valida primero la restricción numérica lanzando la excepción adecuada y guarda el valor en el atributo interno de la instancia con <code>setattr</code>.",
        "explanation": "Los descriptores reutilizan reglas de validación en cualquier atributo de múltiples clases.",
    },
    {
        "id": "n3_14",
        "level": 3,
        "kind": "code",
        "eval_mode": "tests",
        "points": 100,
        "title": "Gestor de contexto (__enter__ / __exit__)",
        "prompt": "Define <code>ZonaEntrenamiento(entrenador)</code> con <code>self.activo = False</code> en <code>__init__</code>; en <code>__enter__</code> cambia <code>self.activo = True</code> y retorna <code>self</code>; en <code>__exit__(self, exc_type, exc_val, exc_tb)</code> cambia <code>self.activo = False</code>.",
        "solution": (
            "class ZonaEntrenamiento:\n"
            "    def __init__(self, entrenador):\n"
            "        self.entrenador = entrenador\n"
            "        self.activo = False\n\n"
            "    def __enter__(self):\n"
            "        self.activo = True\n"
            "        return self\n\n"
            "    def __exit__(self, exc_type, exc_val, exc_tb):\n"
            "        self.activo = False\n"
            "        return False"
        ),
        "starter": (
            "class ZonaEntrenamiento:\n"
            "    def __init__(self, entrenador):\n"
            "        self.entrenador = entrenador\n"
            "        self.activo = False\n\n"
            "    def __enter__(self):\n"
            "        ...\n\n"
            "    def __exit__(self, exc_type, exc_val, exc_tb):\n"
            "        ...\n"
        ),
        "test_fn": _test_zona_entrenamiento,
        "hint": "Un gestor de contexto activa el recurso devolviendo la propia instancia al entrar y garantiza restablecer el estado inactivo al salir del bloque.",
        "explanation": "Los gestores de contexto aseguran adquisición y liberación determinista de recursos o estados.",
    },
    {
        "id": "n3_15",
        "level": 3,
        "kind": "code",
        "eval_mode": "tests",
        "points": 100,
        "title": "Patrón Singleton con __new__",
        "prompt": "Define la clase Singleton <code>ConfigArena</code> sobrescribiendo <code>__new__(cls)</code> para que múltiples llamadas <code>ConfigArena()</code> devuelvan siempre exactamente la misma instancia.",
        "solution": (
            "class ConfigArena:\n"
            "    _instancia = None\n\n"
            "    def __new__(cls):\n"
            "        if cls._instancia is None:\n"
            "            cls._instancia = super().__new__(cls)\n"
            "        return cls._instancia"
        ),
        "starter": (
            "class ConfigArena:\n"
            "    _instancia = None\n\n"
            "    def __new__(cls):\n"
            "        if cls._instancia is None:\n"
            "            cls._instancia = ___\n"
            "        return cls._instancia\n"
        ),
        "test_fn": _test_singleton,
        "hint": "Sobrescribe el método encargado de crear físicamente el objeto para instanciarlo desde la clase base solo la primera vez y reutilizar esa referencia en llamadas posteriores.",
        "explanation": "<code>__new__</code> controla la creación física de la instancia antes de <code>__init__</code>.",
    },
    {
        "id": "n3_16",
        "level": 3,
        "kind": "mcq",
        "points": 50,
        "title": "__new__ vs __init__",
        "prompt": "¿Qué responsabilidad distingue a <code>__new__</code> de <code>__init__</code>?",
        "options": [
            "<code>__new__</code> crea y devuelve la nueva instancia (recibe <code>cls</code>); <code>__init__</code> solo inicializa esa instancia ya creada (recibe <code>self</code>).",
            "<code>__init__</code> se ejecuta antes que <code>__new__</code>.",
            "<code>__new__</code> solo existe en subclases de <code>list</code>.",
            "<code>__init__</code> puede reemplazar el objeto retornado por otro tipo distinto.",
        ],
        "answer_index": 0,
        "hint": "Distingue qué método recibe la clase para construir físicamente el objeto y cuál recibe la instancia ya creada únicamente para inicializar su estado.",
        "explanation": "<code>__new__</code> es el constructor real (fábrica de la instancia) y <code>__init__</code> su inicializador.",
    },
    {
        "id": "n3_17",
        "level": 3,
        "kind": "code",
        "eval_mode": "tests",
        "points": 100,
        "title": "Patrón Factory",
        "prompt": "Se proporcionan <code>TipoFuego(nombre)</code> y <code>TipoAgua(nombre)</code>. Define <code>FabricaCriaturas</code> con el método <code>crear(self, tipo, nombre)</code> que devuelva <code>TipoFuego(nombre)</code> si <code>tipo == \"fuego\"</code>, <code>TipoAgua(nombre)</code> si <code>tipo == \"agua\"</code>, o lance <code>ValueError</code> si el tipo es desconocido.",
        "env_fn": _env_fabrica,
        "solution": (
            "class FabricaCriaturas:\n"
            "    def crear(self, tipo, nombre):\n"
            "        if tipo == 'fuego':\n"
            "            return TipoFuego(nombre)\n"
            "        if tipo == 'agua':\n"
            "            return TipoAgua(nombre)\n"
            "        raise ValueError(f'Tipo desconocido: {tipo}')"
        ),
        "starter": (
            "class FabricaCriaturas:\n"
            "    def crear(self, tipo, nombre):\n"
            "        ...\n"
        ),
        "test_fn": _test_factory,
        "hint": "El método fábrica selecciona qué clase instanciar según el identificador recibido (con condicionales o un mapa de tipos) y lanza un error si el valor no es reconocido.",
        "explanation": "El patrón Factory desacopla la lógica de instanciación del código que consume los objetos.",
    },
    {
        "id": "n3_18",
        "level": 3,
        "kind": "code",
        "eval_mode": "tests",
        "points": 100,
        "title": "Patrón Strategy",
        "prompt": "Define <code>EstrategiaNormal</code> (con <code>calcular(self, base)</code> retornando <code>base</code>), <code>EstrategiaCritica</code> (retornando <code>base * 2</code>) y <code>Combate(estrategia)</code> que guarde <code>self.estrategia</code> y cuyo <code>atacar(self, base)</code> delegue en <code>self.estrategia.calcular(base)</code>.",
        "solution": (
            "class EstrategiaNormal:\n"
            "    def calcular(self, base):\n"
            "        return base\n\n"
            "class EstrategiaCritica:\n"
            "    def calcular(self, base):\n"
            "        return base * 2\n\n"
            "class Combate:\n"
            "    def __init__(self, estrategia):\n"
            "        self.estrategia = estrategia\n\n"
            "    def atacar(self, base):\n"
            "        return self.estrategia.calcular(base)"
        ),
        "starter": (
            "class EstrategiaNormal:\n"
            "    def calcular(self, base):\n"
            "        return base\n\n"
            "class EstrategiaCritica:\n"
            "    ...\n\n"
            "class Combate:\n"
            "    def __init__(self, estrategia):\n"
            "        self.estrategia = estrategia\n\n"
            "    def atacar(self, base):\n"
            "        ...\n"
        ),
        "test_fn": _test_strategy,
        "hint": "El contexto no debe implementar la fórmula de daño directamente, sino delegar el cálculo en el objeto estrategia almacenado en su atributo.",
        "explanation": "Strategy permite cambiar algoritmos dinámicamente en tiempo de ejecución intercambiando objetos estrategia.",
    },
    {
        "id": "n3_19",
        "level": 3,
        "kind": "mcq",
        "points": 50,
        "title": "Principio de Sustitución de Liskov (SOLID)",
        "prompt": "¿Qué establece el Principio de Sustitución de Liskov (LSP) en diseño orientado a objetos?",
        "options": [
            "Cada subclase debe tener al menos tres niveles de herencia.",
            "Cualquier subclase debe poder reemplazar a su clase base sin alterar la corrección del programa.",
            "Todos los atributos deben ser públicos para simplificar las subclases.",
            "Ninguna clase puede implementar más de dos métodos.",
        ],
        "answer_index": 1,
        "hint": "Piensa qué debe garantizar una subclase respecto al contrato de su clase padre para que el código cliente siga funcionando sin fallos al intercambiarlas.",
        "explanation": "Respetar LSP asegura polimorfismo seguro sin sorpresas en tiempo de ejecución.",
    },
    {
        "id": "n3_20",
        "level": 3,
        "kind": "code",
        "eval_mode": "tests",
        "points": 100,
        "title": "Patrón Observer (Suscriptores)",
        "prompt": "Define <code>EmisorEventos()</code> inicializando <code>self.suscriptores = []</code>, con <code>suscribir(self, callback)</code> que agregue la función y <code>emitir(self, dato)</code> que invoque cada callback pasándole <code>dato</code>.",
        "solution": (
            "class EmisorEventos:\n"
            "    def __init__(self):\n"
            "        self.suscriptores = []\n\n"
            "    def suscribir(self, callback):\n"
            "        self.suscriptores.append(callback)\n\n"
            "    def emitir(self, dato):\n"
            "        for cb in self.suscriptores:\n"
            "            cb(dato)"
        ),
        "starter": (
            "class EmisorEventos:\n"
            "    def __init__(self):\n"
            "        self.suscriptores = []\n\n"
            "    def suscribir(self, callback):\n"
            "        ...\n\n"
            "    def emitir(self, dato):\n"
            "        ...\n"
        ),
        "test_fn": _test_observer,
        "hint": "Mantén una lista de funciones suscritas y, al emitir un evento, recórrela invocando cada función registrada con el dato recibido.",
        "explanation": "El patrón Observer notifica cambios a múltiples escuchadores desacoplados.",
    },
]

CHALLENGE_BY_ID = {c["id"]: c for c in CHALLENGES}
LEVEL_CHALLENGES = {
    1: [c for c in CHALLENGES if c["level"] == 1],
    2: [c for c in CHALLENGES if c["level"] == 2],
    3: [c for c in CHALLENGES if c["level"] == 3],
}


# ---------- Evaluador AST seguro de código Python POO ----------
_FORBIDDEN_IMPORTS = {
    "os",
    "sys",
    "subprocess",
    "pathlib",
    "sqlite3",
    "shutil",
    "socket",
    "http",
    "urllib",
    "importlib",
    "builtins",
    "ctypes",
    "pickle",
    "gc",
    "inspect",
    "io",
}
_FORBIDDEN_CALLS = {
    "open",
    "__import__",
    "eval",
    "exec",
    "compile",
    "input",
    "breakpoint",
    "globals",
    "locals",
    "vars",
    "delattr",
}
_FORBIDDEN_ATTRS = {
    "__subclasses__",
    "__globals__",
    "__builtins__",
    "__code__",
    "__import__",
    "__loader__",
    "__spec__",
    "__mro__",
    "__bases__",
    "__dict__",
    "__class__",
}


def _safe_getattr(obj, name, *default):
    if not isinstance(name, str) or name.startswith("__"):
        raise ValueError(f"Acceso a atributo restringido en getattr(): {name!r}")
    return getattr(obj, name, *default)


def _safe_setattr(obj, name, value):
    if not isinstance(name, str) or name.startswith("__"):
        raise ValueError(f"Asignación a atributo restringido en setattr(): {name!r}")
    return setattr(obj, name, value)


def _validate_ast(code_str):
    tree = ast.parse(code_str, mode="exec")
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                mod = alias.name.split(".")[0]
                if mod in _FORBIDDEN_IMPORTS:
                    raise ValueError(f"Importación no permitida en el reto: {alias.name}")
        elif isinstance(node, ast.ImportFrom):
            if node.module:
                mod = node.module.split(".")[0]
                if mod in _FORBIDDEN_IMPORTS:
                    raise ValueError(f"Importación no permitida en el reto: {node.module}")
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            if node.func.id in _FORBIDDEN_CALLS:
                raise ValueError(f"Llamada no permitida en el reto: {node.func.id}()")
        elif isinstance(node, ast.Attribute):
            if node.attr in _FORBIDDEN_ATTRS:
                raise ValueError(f"Acceso a atributo restringido en el reto: {node.attr}")
    return tree


def _build_namespace(env_vars):
    ns = {
        "abc": abc,
        "ABC": ABC,
        "abstractmethod": abstractmethod,
        "dataclasses": dataclasses,
        "dataclass": dataclass,
        "field": field,
        "math": math,
        "functools": functools,
        "collections": collections,
        "copy": copy,
        "getattr": _safe_getattr,
        "setattr": _safe_setattr,
    }
    for k, v in env_vars.items():
        if isinstance(v, type):
            ns[k] = v
        else:
            ns[k] = copy.deepcopy(v)
    return ns


def _eval_python_tests(code_str, env_vars, test_fn):
    code_clean = code_str.strip()
    if not code_clean:
        raise ValueError("El código está vacío.")

    tree = _validate_ast(code_clean)
    ns = _build_namespace(env_vars)

    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        exec(compile(tree, "<reto>", "exec"), ns)
        rows = test_fn(ns)
    return rows, buf.getvalue()


def _format_var_preview(name, val):
    if val is Personaje:
        desc = "class Personaje(nombre, hp): guarda self.nombre y self.hp"
    elif val is Animal:
        desc = "class Animal(nombre): guarda self.nombre y define sonido() -> '...'"
    elif val is Base:
        desc = "class Base: define calcular(self, x) -> x"
    elif val is TipoFuego:
        desc = "class TipoFuego(nombre): guarda self.nombre y self.elemento = 'Fuego'"
    elif val is TipoAgua:
        desc = "class TipoAgua(nombre): guarda self.nombre y self.elemento = 'Agua'"
    elif isinstance(val, type):
        desc = f"class {val.__name__}"
    else:
        desc = repr(val)

    return {
        "name": name,
        "type_name": "class" if isinstance(val, type) else type(val).__name__,
        "repr_text": desc,
    }


def _render_tests_table_html(rows, include_actual=False):
    headers = ["Caso de prueba", "Esperado"]
    if include_actual:
        headers.extend(["Obtenido", "Estado"])
    thead = "".join(f'<th scope="col">{html.escape(h)}</th>' for h in headers)
    body_rows = []
    for label, exp_str, got_str, ok in rows:
        cells = f"<td><code>{html.escape(label)}</code></td><td><code>{html.escape(exp_str)}</code></td>"
        if include_actual:
            status_cls = "test-ok" if ok else "test-err"
            status_txt = "OK" if ok else "Fallo"
            cells += f"<td><code>{html.escape(got_str)}</code></td><td><span class='{status_cls}'>{status_txt}</span></td>"
        body_rows.append(f"<tr>{cells}</tr>")
    caption = "Resultados de evaluación POO" if include_actual else "Casos de prueba que debe superar tu diseño"
    return (
        f'<table class="df-table"><caption>{caption}</caption>'
        f"<thead><tr>{thead}</tr></thead>"
        f"<tbody>{''.join(body_rows)}</tbody></table>"
    )


def _serialize_challenge(ch, index_in_level, total_in_level, is_recovery=False):
    payload = {
        "id": ch["id"],
        "level": ch["level"],
        "level_name": LEVEL_NAMES[ch["level"]],
        "kind": ch["kind"],
        "points": ch["points"],
        "title": ch["title"],
        "prompt_html": ch["prompt"],
        "index_in_level": index_in_level,
        "total_in_level": total_in_level,
        "is_recovery": is_recovery,
    }
    if ch["kind"] == "mcq":
        payload["options"] = ch["options"]
    else:
        ds = ch["env_fn"]() if "env_fn" in ch else {}
        payload["starter"] = ch.get("starter", "")
        payload["eval_mode"] = "tests"
        payload["input_vars"] = [_format_var_preview(k, v) for k, v in ds.items()]
        rows, _ = _eval_python_tests(ch["solution"], ds, ch["test_fn"])
        payload["expected_preview_html"] = _render_tests_table_html(rows, include_actual=False)
    return payload


def _find_next_unseen_challenge(seen_ids, start_level):
    seen_set = set(seen_ids or ())
    from_lvl = max(1, min(3, int(start_level)))
    for lvl in range(from_lvl, 4):
        pool = LEVEL_CHALLENGES[lvl]
        for idx, ch in enumerate(pool):
            if ch["id"] not in seen_set:
                return lvl, idx, ch
    return None


def _pick_challenge_for_session(session_id, preserve_state=False):
    rt = _SESSION_RUNTIME.get(session_id)
    if not rt:
        return None
    if not preserve_state:
        rt["hint_used_current"] = False
        rt["solved_current"] = False
    session = rt["session"]
    lvl = int(session["nivel_actual"])
    seen_ids = rt.setdefault("seen_ids", [])

    if preserve_state:
        active_id = rt.get("active_challenge_id")
        if rt.get("exhausted") or active_id == "":
            return None
        if active_id and active_id in CHALLENGE_BY_ID:
            ch = CHALLENGE_BY_ID[active_id]
            ch_lvl = int(ch["level"])
            pool = LEVEL_CHALLENGES[ch_lvl]
            pos = next((i for i, item in enumerate(pool) if item["id"] == active_id), 0)
            if ch["id"] not in seen_ids:
                seen_ids.append(ch["id"])
            rt["cursors"][ch_lvl] = pos
            return _serialize_challenge(ch, pos + 1, len(pool), is_recovery=False)

    nxt = _find_next_unseen_challenge(seen_ids, lvl)
    if nxt is None:
        session["estado"] = "finalizado"
        rt["active_challenge_id"] = ""
        rt["exhausted"] = True
        return None

    next_lvl, next_idx, ch = nxt
    session["nivel_actual"] = next_lvl
    rt["cursors"][next_lvl] = next_idx
    rt["active_challenge_id"] = ch["id"]
    rt["exhausted"] = False
    if ch["id"] not in seen_ids:
        seen_ids.append(ch["id"])
    return _serialize_challenge(ch, next_idx + 1, len(LEVEL_CHALLENGES[next_lvl]), is_recovery=False)


# ---------- API expuesta a JavaScript ----------
def py_sync_session(session_json):
    session = json.loads(str(session_json))
    sid = session["id_sesion"]
    raw_rt = session.get("runtime_state") or {}
    if isinstance(raw_rt, str):
        try:
            raw_rt = json.loads(raw_rt)
        except Exception:
            raw_rt = {}
    raw_cursors = raw_rt.get("cursors") or {}
    raw_recovery = raw_rt.get("recovery") or {}
    cursors = {
        1: int(raw_cursors.get("1", raw_cursors.get(1, 0))),
        2: int(raw_cursors.get("2", raw_cursors.get(2, 0))),
        3: int(raw_cursors.get("3", raw_cursors.get(3, 0))),
    }
    recovery = {
        1: bool(raw_recovery.get("1", raw_recovery.get(1, False))),
        2: bool(raw_recovery.get("2", raw_recovery.get(2, False))),
        3: bool(raw_recovery.get("3", raw_recovery.get(3, False))),
    }
    clean_session = {k: v for k, v in session.items() if k not in ("runtime_state", "session_token")}
    lvl = int(clean_session.get("nivel_actual", 1))

    raw_seen = raw_rt.get("seen_ids")
    seen_ids = []
    seen_set = set()

    def _add_seen(cid):
        if isinstance(cid, str) and cid in CHALLENGE_BY_ID and cid not in seen_set:
            seen_set.add(cid)
            seen_ids.append(cid)

    if isinstance(raw_seen, list):
        for cid in raw_seen:
            _add_seen(cid)
    else:
        for l in (1, 2, 3):
            pool_l = LEVEL_CHALLENGES[l]
            if recovery[l]:
                for item in pool_l:
                    _add_seen(item["id"])
            elif l < lvl or cursors[l] > 0:
                limit = min(len(pool_l), cursors[l] + 1)
                for item in pool_l[:limit]:
                    _add_seen(item["id"])

    exhausted = bool(raw_rt.get("exhausted", False))
    raw_active = raw_rt.get("active_challenge_id")
    if exhausted and raw_active == "":
        active_id = ""
    elif isinstance(raw_active, str) and raw_active in CHALLENGE_BY_ID:
        active_id = raw_active
        _add_seen(active_id)
    else:
        nxt = _find_next_unseen_challenge(seen_ids, lvl)
        if nxt:
            active_id = nxt[2]["id"]
            _add_seen(active_id)
        else:
            active_id = ""

    solved_current = bool(raw_rt.get("solved_current", False))
    hint_used_current = bool(raw_rt.get("hint_used_current", False))
    streak_no_hint = int(raw_rt.get("streak_no_hint", 0))
    event_seq = int(clean_session.get("event_seq", 0))

    _SESSION_RUNTIME[sid] = {
        "session": clean_session,
        "cursors": cursors,
        "recovery": {1: False, 2: False, 3: False},
        "seen_ids": seen_ids,
        "active_challenge_id": active_id,
        "solved_current": solved_current,
        "hint_used_current": hint_used_current,
        "streak_no_hint": streak_no_hint,
        "exhausted": exhausted,
        "event_seq": event_seq,
    }
    challenge = None
    if clean_session.get("estado") not in ("completado", "tiempo_agotado", "finalizado"):
        challenge = _pick_challenge_for_session(sid, preserve_state=True)
    hint_html = ""
    if hint_used_current and challenge and challenge["id"] in CHALLENGE_BY_ID:
        hint_html = CHALLENGE_BY_ID[challenge["id"]]["hint"]
    return json.dumps(
        {
            "ok": True,
            "session": clean_session,
            "challenge": challenge,
            "solved_current": solved_current,
            "hint_used_current": hint_used_current,
            "hint_html": hint_html,
            "streak_no_hint": streak_no_hint,
            "event_seq": event_seq,
        }
    )


def py_start_session(session_json):
    return py_sync_session(session_json)


def py_use_hint(session_id, challenge_id):
    rt = _SESSION_RUNTIME.get(session_id)
    ch = CHALLENGE_BY_ID.get(challenge_id)
    if not rt or not ch:
        return json.dumps({"ok": False, "ignored": True, "hint_html": "Reto no encontrado."})

    session = rt["session"]
    if session.get("estado") in ("completado", "tiempo_agotado", "finalizado") or rt.get("solved_current") or rt.get("hint_used_current"):
        return json.dumps(
            {"ok": False, "ignored": True, "hint_html": "La pista ya fue solicitada o la sesión finalizó."}
        )
    if rt.get("active_challenge_id") and challenge_id != rt["active_challenge_id"]:
        return json.dumps({"ok": False, "ignored": True, "hint_html": "El reto no coincide con el reto activo."})

    prev_seq = int(rt.get("event_seq", 0))
    lvl = int(session["nivel_actual"])
    col = f"puntaje_n{lvl}"
    session[col] = max(0, int(session[col]) - HINT_PENALTY)
    session["puntaje"] = int(session["puntaje_n1"]) + int(session["puntaje_n2"]) + int(session["puntaje_n3"])
    session["pistas_usadas"] = int(session.get("pistas_usadas", 0)) + 1

    rt["hint_used_current"] = True
    rt["streak_no_hint"] = 0
    rt["event_seq"] = prev_seq + 1
    session["event_seq"] = rt["event_seq"]

    return json.dumps(
        {
            "ok": True,
            "hint_html": ch["hint"],
            "streak_no_hint": 0,
            "action": {
                "type": "hint",
                "challenge_id": ch["id"],
                "expected_seq": prev_seq,
            },
            "session": session,
        }
    )


def py_submit_answer(payload_json):
    data = json.loads(str(payload_json))
    session_id = data["session_id"]
    challenge_id = data["challenge_id"]
    answer = data["answer"]

    rt = _SESSION_RUNTIME.get(session_id)
    ch = CHALLENGE_BY_ID.get(challenge_id)
    if not rt or not ch:
        return json.dumps({"ok": False, "ignored": True, "correct": False, "feedback_html": "Sesión o reto inválido."})

    session = rt["session"]
    lvl = int(session["nivel_actual"])
    if session.get("estado") in ("completado", "tiempo_agotado", "finalizado"):
        return json.dumps({"ok": False, "ignored": True, "correct": False, "feedback_html": "La sesión ya finalizó."})
    if rt.get("solved_current"):
        return json.dumps(
            {
                "ok": False,
                "ignored": True,
                "correct": False,
                "feedback_html": "Este reto ya fue completado. Avanza al siguiente reto.",
            }
        )
    if rt.get("active_challenge_id") and challenge_id != rt["active_challenge_id"]:
        return json.dumps(
            {
                "ok": False,
                "ignored": True,
                "correct": False,
                "feedback_html": "El reto enviado no coincide con el reto activo.",
            }
        )
    if int(ch["level"]) != lvl:
        return json.dumps(
            {
                "ok": False,
                "ignored": True,
                "correct": False,
                "feedback_html": "El reto no corresponde al nivel actual.",
            }
        )

    col = f"puntaje_n{lvl}"
    current_lvl_pts = int(session[col])

    correct = False
    feedback_html = ""

    if ch["kind"] == "mcq":
        try:
            chosen = int(answer)
        except Exception:
            chosen = -1
        if chosen == ch["answer_index"]:
            correct = True
            feedback_html = (
                f"<strong>¡Correcto! (+{ch['points']} pts)</strong>"
                f"<p style='margin:0.35rem 0 0;'>{ch['explanation']}</p>"
            )
        else:
            correct = False
            feedback_html = (
                f"<strong>Respuesta incorrecta (−{ERROR_PENALTY} pts).</strong>"
                f"<p style='margin:0.35rem 0 0;'>Revisa los conceptos de POO o pide una pista.</p>"
            )
    else:
        ds = ch["env_fn"]() if "env_fn" in ch else {}
        try:
            rows, stdout_txt = _eval_python_tests(str(answer), ds, ch["test_fn"])
            all_ok = len(rows) > 0 and all(ok for _, _, _, ok in rows)
            table_html = _render_tests_table_html(rows, include_actual=True)
            stdout_block = (
                f"<pre>Salida impresa:\n{html.escape(stdout_txt.strip())}</pre>"
                if stdout_txt.strip()
                else ""
            )
            if all_ok:
                correct = True
                feedback_html = (
                    f"<strong>¡Excelente! Tu diseño POO pasó todas las pruebas (+{ch['points']} pts).</strong>"
                    f"<p style='margin:0.35rem 0 0;'>{ch['explanation']}</p>"
                    f"<div class='table-wrapper' style='margin-block-start:0.65rem;'>{table_html}</div>"
                    f"{stdout_block}"
                )
            else:
                correct = False
                feedback_html = (
                    f"<strong>Algunos casos de prueba fallaron (−{ERROR_PENALTY} pts).</strong>"
                    f"<div class='table-wrapper' style='margin-block-start:0.65rem;'>{table_html}</div>"
                    f"{stdout_block}"
                )
        except Exception:
            correct = False
            tb_line = traceback.format_exc().splitlines()[-1]
            feedback_html = (
                f"<strong>Error al ejecutar tu código (−{ERROR_PENALTY} pts).</strong>"
                f"<pre>{html.escape(tb_line)}</pre>"
            )

    if correct:
        session[col] = min(LEVEL_GOAL, current_lvl_pts + int(ch["points"]))
        session["aciertos"] = int(session["aciertos"]) + 1
        if rt.get("hint_used_current"):
            rt["streak_no_hint"] = 0
        else:
            rt["streak_no_hint"] = int(rt.get("streak_no_hint", 0)) + 1
    else:
        session[col] = max(0, current_lvl_pts - ERROR_PENALTY)
        session["errores"] = int(session["errores"]) + 1
        rt["streak_no_hint"] = 0

    streak_no_hint = int(rt["streak_no_hint"])
    streak_celebration = correct and streak_no_hint > 0 and (streak_no_hint % STREAK_TARGET == 0)

    session["puntaje"] = int(session["puntaje_n1"]) + int(session["puntaje_n2"]) + int(session["puntaje_n3"])

    level_up = False
    game_completed = False
    if correct and session[col] >= LEVEL_GOAL:
        if lvl < 3:
            session["nivel_actual"] = lvl + 1
            level_up = True
        else:
            session["estado"] = "completado"
            game_completed = True

    seen_ids = rt.setdefault("seen_ids", [])
    if ch["id"] not in seen_ids:
        seen_ids.append(ch["id"])

    prev_seq = int(rt.get("event_seq", 0))
    if correct:
        rt["solved_current"] = True
    rt["event_seq"] = prev_seq + 1
    session["event_seq"] = rt["event_seq"]

    return json.dumps(
        {
            "ok": True,
            "correct": correct,
            "feedback_html": feedback_html,
            "level_up": level_up,
            "game_completed": game_completed,
            "streak_no_hint": streak_no_hint,
            "streak_celebration": streak_celebration,
            "action": {
                "type": "answer_correct" if correct else "answer_wrong",
                "challenge_id": ch["id"],
                "expected_seq": prev_seq,
            },
            "session": session,
        }
    )


def py_next_challenge(session_id):
    rt = _SESSION_RUNTIME.get(session_id)
    if not rt:
        return json.dumps({"ok": False, "ignored": True, "challenge": None})
    session = rt["session"]
    if session.get("estado") in ("completado", "tiempo_agotado", "finalizado"):
        return json.dumps({"ok": False, "ignored": True, "challenge": None})
    seen_ids = rt.setdefault("seen_ids", [])
    active_id = rt.get("active_challenge_id")
    if active_id and active_id in CHALLENGE_BY_ID and active_id not in seen_ids:
        seen_ids.append(active_id)
    if not rt.get("solved_current"):
        rt["streak_no_hint"] = 0
    rt["solved_current"] = False
    rt["hint_used_current"] = False
    ch = _pick_challenge_for_session(session_id, preserve_state=False)
    streak = int(rt.get("streak_no_hint", 0))
    return json.dumps(
        {
            "ok": True,
            "exhausted": ch is None,
            "streak_no_hint": streak,
            "challenge": ch,
            "session": session,
        }
    )


def py_reset_runtime():
    _SESSION_RUNTIME.clear()
    return json.dumps({"ok": True})


def py_run_self_test():
    """Verifica los 60 retos POO con sus soluciones de referencia en el intérprete Python real."""
    results = []
    for ch in CHALLENGES:
        if ch["kind"] == "mcq":
            ok = 0 <= ch["answer_index"] < len(ch["options"]) and len(ch["options"]) == 4
            results.append({"id": ch["id"], "ok": ok, "msg": "" if ok else "Índice MCQ inválido"})
        else:
            try:
                ds = ch["env_fn"]() if "env_fn" in ch else {}
                rows, _ = _eval_python_tests(ch["solution"], ds, ch["test_fn"])
                ok = len(rows) > 0 and all(r[3] for r in rows)
                msg = "" if ok else f"Fallo en test: {rows}"
                results.append({"id": ch["id"], "ok": ok, "msg": msg})
            except Exception as exc:
                results.append({"id": ch["id"], "ok": False, "msg": str(exc)})
    passed = sum(1 for r in results if r["ok"])
    return json.dumps({"total": len(results), "passed": passed, "details": results})


def calcular_nota_chile(
    puntaje: float, puntaje_max: float = MAX_TOTAL_SCORE, exigencia: float = GRADE_EXIGENCIA
) -> float:
    """Calcula la nota en escala chilena (1.0 a 7.0) con redondeo estándar (ROUND_HALF_UP)."""
    if not (0 <= puntaje <= puntaje_max):
        raise ValueError(f"El puntaje debe estar entre 0 y {puntaje_max}")

    puntaje_corte = puntaje_max * exigencia

    if puntaje < puntaje_corte:
        nota = 1.0 + 3.0 * (puntaje / puntaje_corte)
    else:
        nota = 4.0 + 3.0 * ((puntaje - puntaje_corte) / (puntaje_max - puntaje_corte))

    return float(Decimal(str(nota)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))


def py_calcular_nota_chile(puntaje, puntaje_max=None, exigencia=None):
    max_ref = float(puntaje_max) if puntaje_max is not None else MAX_TOTAL_SCORE
    exig = float(exigencia) if exigencia is not None else GRADE_EXIGENCIA
    val = float(puntaje)
    clamped = max(0.0, min(max_ref, val))
    return f"{calcular_nota_chile(clamped, max_ref, exig):.1f}"


async def _bootstrap():
    for _name, _fn in [
        ("__pyStartSession", py_start_session),
        ("__pySyncSession", py_sync_session),
        ("__pyUseHint", py_use_hint),
        ("__pySubmitAnswer", py_submit_answer),
        ("__pyNextChallenge", py_next_challenge),
        ("__pyResetRuntime", py_reset_runtime),
        ("__pyRunSelfTest", py_run_self_test),
        ("__pyCalcularNotaChile", py_calcular_nota_chile),
    ]:
        _proxy = create_proxy(_fn)
        _PROXIES.append(_proxy)
        setattr(window, _name, _proxy)

    selftest = json.loads(py_run_self_test())
    window.__onPyReady(
        json.dumps(
            {
                "python": sys.version.split()[0],
                "hint_penalty": HINT_PENALTY,
                "error_penalty": ERROR_PENALTY,
                "selftest": {
                    "total": selftest["total"],
                    "passed": selftest["passed"],
                    "failed": [d for d in selftest["details"] if not d["ok"]],
                },
            }
        )
    )


if _IN_PYSCRIPT:
    asyncio.ensure_future(_bootstrap())


def _run_cli_verification():
    """Verificación completa en CPython: 60 retos POO, rachas, penalizaciones, niveles y AST."""
    assert len(CHALLENGES) == 60, f"Se esperaban 60 retos, hay {len(CHALLENGES)}"
    for lvl in (1, 2, 3):
        pool = LEVEL_CHALLENGES[lvl]
        assert len(pool) == 20, f"Nivel {lvl} tiene {len(pool)} retos en vez de 20"
        mcqs = [c for c in pool if c["kind"] == "mcq"]
        codes = [c for c in pool if c["kind"] == "code"]
        assert len(mcqs) == 6, f"Nivel {lvl} tiene {len(mcqs)} MCQ"
        assert len(codes) == 14, f"Nivel {lvl} tiene {len(codes)} retos de código"
        assert all(c["points"] == 50 for c in mcqs)
        assert all(c["points"] == 100 for c in codes)

    selftest = json.loads(py_run_self_test())
    failed = [d for d in selftest["details"] if not d["ok"]]
    assert selftest["passed"] == 60 and not failed, f"Fallaron retos: {failed}"

    for lvl in (1, 2, 3):
        for i, ch in enumerate(LEVEL_CHALLENGES[lvl], start=1):
            ser = _serialize_challenge(ch, i, 20)
            assert ser["id"] == ch["id"]

    sess = {
        "id_sesion": "oop-test-session",
        "jugador": "EntrenadorTest",
        "nivel_actual": 1,
        "puntaje": 0,
        "puntaje_n1": 0,
        "puntaje_n2": 0,
        "puntaje_n3": 0,
        "aciertos": 0,
        "errores": 0,
        "pistas_usadas": 0,
        "salidas_foco": 0,
        "estado": "en_progreso",
    }
    start = json.loads(py_start_session(json.dumps(sess)))
    assert start["challenge"]["id"] == "n1_01" and start["streak_no_hint"] == 0

    # Error en 0 pts no baja de 0 y mantiene racha en 0
    r_err = json.loads(py_submit_answer(json.dumps({"session_id": "oop-test-session", "challenge_id": "n1_01", "answer": "0"})))
    assert not r_err["correct"] and r_err["session"]["puntaje_n1"] == 0 and r_err["streak_no_hint"] == 0

    # 5 aciertos seguidos sin pistas -> racha 5 + streak_celebration=True
    for idx in range(5):
        ch = LEVEL_CHALLENGES[1][idx]
        ans = str(ch["answer_index"]) if ch["kind"] == "mcq" else ch["solution"]
        res = json.loads(py_submit_answer(json.dumps({"session_id": "oop-test-session", "challenge_id": ch["id"], "answer": ans})))
        assert res["correct"] is True
        assert res["streak_no_hint"] == idx + 1
        assert res["streak_celebration"] is (idx == 4)
        if idx < 4:
            py_next_challenge("oop-test-session")

    # Usar pista reinicia racha a 0 y penaliza -HINT_PENALTY
    py_next_challenge("oop-test-session")
    pts_before_hint = _SESSION_RUNTIME["oop-test-session"]["session"]["puntaje_n1"]
    r_hint = json.loads(py_use_hint("oop-test-session", "n1_06"))
    assert r_hint["streak_no_hint"] == 0
    assert r_hint["session"]["puntaje_n1"] == max(0, pts_before_hint - HINT_PENALTY)

    # Acertar el reto donde se usó pista mantiene la racha en 0
    r_after_hint = json.loads(py_submit_answer(json.dumps({"session_id": "oop-test-session", "challenge_id": "n1_06", "answer": CHALLENGE_BY_ID["n1_06"]["solution"]})))
    assert r_after_hint["correct"] and r_after_hint["streak_no_hint"] == 0 and r_after_hint["streak_celebration"] is False

    # Idempotencia: doble envío del mismo reto resuelto y doble pista deben rechazarse sin cambiar puntajes
    pts_locked = r_after_hint["session"]["puntaje_n1"]
    aciertos_locked = r_after_hint["session"]["aciertos"]
    r_dup = json.loads(py_submit_answer(json.dumps({"session_id": "oop-test-session", "challenge_id": "n1_06", "answer": CHALLENGE_BY_ID["n1_06"]["solution"]})))
    assert r_dup["ok"] is False and r_dup.get("ignored") is True
    assert _SESSION_RUNTIME["oop-test-session"]["session"]["puntaje_n1"] == pts_locked
    assert _SESSION_RUNTIME["oop-test-session"]["session"]["aciertos"] == aciertos_locked
    r_wrong_ch = json.loads(py_submit_answer(json.dumps({"session_id": "oop-test-session", "challenge_id": "n1_07", "answer": "0"})))
    assert r_wrong_ch["ok"] is False and r_wrong_ch.get("ignored") is True

    # Avanzar al siguiente reto (n1_07) antes de fallar y luego retomar racha de 5
    py_next_challenge("oop-test-session")

    # No se puede usar doble pista en el mismo reto
    assert json.loads(py_submit_answer(json.dumps({"session_id": "oop-test-session", "challenge_id": "n1_08", "answer": "0"}))).get("ignored") is True

    # Error penaliza -ERROR_PENALTY
    pts_before_err = r_after_hint["session"]["puntaje_n1"]
    expected_after_err2 = max(0, pts_before_err - ERROR_PENALTY)
    r_err2 = json.loads(py_submit_answer(json.dumps({"session_id": "oop-test-session", "challenge_id": "n1_07", "answer": "class Capsula: pass"})))
    assert not r_err2["correct"] and r_err2["session"]["puntaje_n1"] == expected_after_err2

    # Doble pista en el mismo reto no descuenta dos veces
    expected_after_h1 = max(0, expected_after_err2 - HINT_PENALTY)
    r_h1 = json.loads(py_use_hint("oop-test-session", "n1_07"))
    r_h2 = json.loads(py_use_hint("oop-test-session", "n1_07"))
    assert r_h1["ok"] is True and r_h2["ok"] is False and r_h2.get("ignored") is True
    assert r_h1["session"]["puntaje_n1"] == expected_after_h1

    # py_sync_session restaura exactamente reto, pista usada y puntaje tras recarga
    synced = json.loads(py_sync_session(json.dumps({
        **r_h1["session"],
        "runtime_state": {
            "cursors": {1: 6, 2: 0, 3: 0},
            "recovery": {1: False, 2: False, 3: False},
            "active_challenge_id": "n1_07",
            "solved_current": False,
            "hint_used_current": True,
            "streak_no_hint": 0,
        }
    })))
    assert synced["challenge"]["id"] == "n1_07" and synced["hint_used_current"] is True
    assert synced["session"]["puntaje_n1"] == expected_after_h1
    assert json.loads(py_use_hint("oop-test-session", "n1_07")).get("ignored") is True

    # Acertar n1_07 donde se pidió pista mantiene la racha en 0, luego avanzar a n1_08
    r_n1_07 = json.loads(py_submit_answer(json.dumps({"session_id": "oop-test-session", "challenge_id": "n1_07", "answer": CHALLENGE_BY_ID["n1_07"]["solution"]})))
    assert r_n1_07["correct"] is True and r_n1_07["streak_no_hint"] == 0
    py_next_challenge("oop-test-session")

    # 5 más sin pista desde n1_08 hasta n1_12 -> celebra en 5
    for idx in range(5):
        ch = LEVEL_CHALLENGES[1][7 + idx]
        ans = str(ch["answer_index"]) if ch["kind"] == "mcq" else ch["solution"]
        res = json.loads(py_submit_answer(json.dumps({"session_id": "oop-test-session", "challenge_id": ch["id"], "answer": ans})))
        assert res["correct"] is True
        assert res["streak_no_hint"] == idx + 1
        assert res["streak_celebration"] is (idx == 4)
        if idx < 4:
            py_next_challenge("oop-test-session")

    # Subida de nivel al llegar a 1000
    rt = _SESSION_RUNTIME["oop-test-session"]
    rt["session"]["puntaje_n1"] = 950
    py_next_challenge("oop-test-session")
    r_up = json.loads(py_submit_answer(json.dumps({"session_id": "oop-test-session", "challenge_id": "n1_13", "answer": CHALLENGE_BY_ID["n1_13"]["solution"]})))
    assert r_up["level_up"] is True and r_up["session"]["puntaje_n1"] == 1000 and r_up["session"]["nivel_actual"] == 2

    # Avance sin responder y bloqueo de retroceso a retos ya vistos
    skip_sess = {
        "id_sesion": "oop-skip-session",
        "jugador": "SkipTester",
        "nivel_actual": 1,
        "puntaje": 0,
        "puntaje_n1": 0,
        "puntaje_n2": 0,
        "puntaje_n3": 0,
        "aciertos": 0,
        "errores": 0,
        "pistas_usadas": 0,
        "salidas_foco": 0,
        "estado": "en_progreso",
    }
    skip_start = json.loads(py_start_session(json.dumps(skip_sess)))
    assert skip_start["challenge"]["id"] == "n1_01"
    skip_n2 = json.loads(py_next_challenge("oop-skip-session"))
    assert skip_n2["ok"] is True and skip_n2["challenge"]["id"] == "n1_02" and skip_n2["streak_no_hint"] == 0
    # No se puede responder ni pedir pista por un reto ya visto (n1_01)
    assert json.loads(py_submit_answer(json.dumps({"session_id": "oop-skip-session", "challenge_id": "n1_01", "answer": "1"}))).get("ignored") is True
    assert json.loads(py_use_hint("oop-skip-session", "n1_01")).get("ignored") is True
    # Acertar n1_02 sube racha a 1, luego avanzar en n1_03 sin responder la reinicia a 0
    r_n1_02 = json.loads(py_submit_answer(json.dumps({"session_id": "oop-skip-session", "challenge_id": "n1_02", "answer": CHALLENGE_BY_ID["n1_02"]["solution"]})))
    assert r_n1_02["correct"] is True and r_n1_02["streak_no_hint"] == 1
    skip_n3 = json.loads(py_next_challenge("oop-skip-session"))
    assert skip_n3["challenge"]["id"] == "n1_03"
    skip_n4 = json.loads(py_next_challenge("oop-skip-session"))
    assert skip_n4["challenge"]["id"] == "n1_04" and skip_n4["streak_no_hint"] == 0
    # Agotar los 20 retos del nivel 1 sin completar 1000 pts pasa a nivel 2 (n2_01) y nunca vuelve a n1_01
    seen_ids = _SESSION_RUNTIME["oop-skip-session"]["seen_ids"]
    for _ in range(16):
        step = json.loads(py_next_challenge("oop-skip-session"))
    assert step["challenge"]["id"] == "n1_20"
    lvl2_first = json.loads(py_next_challenge("oop-skip-session"))
    assert lvl2_first["challenge"]["id"] == "n2_01" and lvl2_first["session"]["nivel_actual"] == 2
    assert len(seen_ids) == 21 and len(set(seen_ids)) == 21
    # Agotar todos los retos hasta n3_20 finaliza la sesión sin repetir ninguno
    for _ in range(39):
        last_step = json.loads(py_next_challenge("oop-skip-session"))
    assert last_step["challenge"]["id"] == "n3_20"
    end_step = json.loads(py_next_challenge("oop-skip-session"))
    assert end_step["exhausted"] is True and end_step["challenge"] is None and end_step["session"]["estado"] == "finalizado"

    # Seguridad AST
    for bad in (
        "import os",
        "from sys import exit",
        "open('x')",
        "__import__('os')",
        "().__class__.__bases__",
        "getattr((), '__class__')",
    ):
        try:
            _validate_ast(bad)
            _safe_getattr((), "__class__")
            raise AssertionError(f"Debió bloquear: {bad}")
        except ValueError:
            pass

    py_reset_runtime()

    # Validar cálculo de nota chilena (escala configurable según MAX_TOTAL_SCORE y GRADE_EXIGENCIA)
    assert calcular_nota_chile(0) == 1.0
    assert calcular_nota_chile(MAX_TOTAL_SCORE * GRADE_EXIGENCIA) == 4.0
    assert calcular_nota_chile(MAX_TOTAL_SCORE) == 7.0
    assert py_calcular_nota_chile(GAME_MAX_SCORE) == "7.0"
    assert calcular_nota_chile(100, puntaje_max=2000.0, exigencia=0.60) == 1.3
    assert calcular_nota_chile(1200, puntaje_max=2000.0, exigencia=0.60) == 4.0
    assert calcular_nota_chile(1500, puntaje_max=2500.0, exigencia=0.60) == 4.0
    assert py_calcular_nota_chile(1800, 3000.0, 0.60) == "4.0"

    print(f"OK: {selftest['passed']}/{selftest['total']} retos verificados + rachas + reglas + AST OK")


if __name__ == "__main__" and not _IN_PYSCRIPT:
    _run_cli_verification()
