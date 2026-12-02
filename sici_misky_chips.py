# -*- coding: utf-8 -*-
"""
==========================================================================
 SICI · Simulador de Costeo en Dos Fases · MÉTODO DIRECTO
 Caso: Misky Chips S.A.C. · Grupo 2 · Costeo de Operaciones 1AIN0444 · UPC
==========================================================================

CÓMO ABRIRLO
  · Windows: doble clic en INICIAR_SIMULADOR.bat
  · A mano:  pip install -r requirements.txt
             streamlit run sici_misky_chips.py

ORDEN DEL COSTEO (el mismo de la explicación del docente)
  1. Lista de materiales (un solo precio por insumo) y receta por producto
  2. Mano de obra directa: sueldo × (1 + ratio de cargas sociales) → costo por minuto
  3. Tabla CIF: recibos del mes y ratios de distribución (kWh, m³, m², …)
  4. CIF 1er nivel: MOI directa a cada auxiliar + recibos × ratios
  5. CIF 2do nivel (MÉTODO DIRECTO): auxiliares → procesos productivos
  6. Tasa CIF = CIF del proceso ÷ (operarios × minutos al mes)
  7. Tarjeta de costos POR 100 BOLSAS: materiales + MOD (min × tasa MOD) + CIF (min × tasa CIF)
                        = COSTO DE FABRICACIÓN
  8. Valor agregado: precio y rentabilidad, cuello de botella y semáforo de validación

ESTRUCTURA DEL ARCHIVO
  PARTE A · DATOS       PARTE B · MOTOR DE COSTEO
  PARTE C · EXTRAS      PARTE D · PANTALLA (Streamlit)
"""

import base64
import io
import json
from copy import deepcopy
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.express as px
import streamlit as st


# =========================================================================
# PARTE A · DATOS DEL CASO
# Lo que viene del TB1 dice «TB1». Lo marcado «SUPUESTO» lo propuso el
# simulador para completar el esquema del docente: el grupo debe revisarlo.
# =========================================================================

PRODUCTOS = ["Papas nativas", "Pituca", "Plátano"]
AUX = ["MANT", "CC", "ALM", "APT"]                 # departamentos auxiliares
PROD = ["P1", "P2", "P3"]                          # procesos productivos
NOMBRE = {
    "MANT": "Mantenimiento de Equipos",
    "CC": "Control de Calidad",
    "ALM": "Almacén de Materiales",
    "APT": "Almacén de Productos Terminados",
    "P1": "P1 Recepción y acondicionamiento",
    "P2": "P2 Transformación (freído)",
    "P3": "P3 Envasado y despacho",
}
DEPTOS = AUX + PROD
BASE_OPERARIOS = "N° de operarios MOD"
BASE_PERSONAS = "N° de personas"


def caso_base():
    parametros = {
        "empresa": "Misky Chips S.A.C.",
        "unidad": "bolsa de 100 g",
        "lote": 100,              # lote de costeo: 100 bolsas (materiales, MOD y CIF por 100)
        "igv": 18.0,
        "sueldo": 1300.00,        # TB1: sueldo mensual de un operario
        "semanas_mes": 30 / 7,    # 4.2857 semanas al mes
        "horas_semana": 48.0,
        "eficiencia": 90.0,       # docente: 90 %
        "ausentismo": 5.0,        # docente (video): 5 %, se aplica al tiempo real, no a la tasa
        "merma": 0.5,             # docente: merma chica, 0.5 % (nunca más de 1 %)
        "operarios": 10,          # TB1: 10 operarios de MOD
        "margen": 30.0,
    }

    # SUPUESTO: desglose del ratio de cargas sociales (régimen general).
    # El docente indicó que con 10 trabajadores en planilla el mínimo es 70 %.
    carga_social = pd.DataFrame([
        ["Gratificaciones (2 sueldos al año)",                 16.67],
        ["Bonificación extraordinaria (9 % de la gratificación)", 1.50],
        ["CTS (1 sueldo + 1/6 de gratificación al año)",          9.72],
        ["Vacaciones (1 sueldo al año)",                          8.33],
        ["EsSalud (9 %)",                                         9.00],
        ["EsSalud sobre vacaciones",                              0.75],
        ["Asignación familiar (verificar RMV vigente)",           8.69],
        ["SCTR (trabajo con freidoras)",                          1.53],
        ["Seguro Vida Ley",                                       0.53],
        ["Otros: uniformes y EPP, capacitación, exámenes médicos, reemplazos", 13.28],
    ], columns=["Concepto", "% del sueldo"])

    # Plan base: 48,000 bolsas al mes (el doble del TB1) para ocupar a los 10 operarios · SUPUESTO: precio de venta sin IGV (el grupo lo ajusta)
    productos = pd.DataFrame({"Producto": PRODUCTOS, "Bolsas al mes": [21600.0, 14400.0, 12000.0],
                              "Precio de venta sin IGV (S/)": [4.50, 4.00, 3.80]})

    # LISTA DE MATERIALES: un solo precio por insumo (TB1, precios sin IGV).
    # La unidad de medida es la UNIDAD DE COMPRA (docente): bolsas y etiquetas se compran por millar.
    insumos = pd.DataFrame([
        ["Papa nativa",            "kg",   3.50],
        ["Pituca",                 "kg",   3.20],
        ["Plátano verde/bellaco",  "kg",   2.60],
        ["Aceite vegetal",         "L",    8.50],
        ["Sal marina",             "kg",   3.00],
        ["Miel de caña",           "kg",  10.00],
        ["Bolsa bilaminada BOPP",  "millar", 280.00],
        ["Etiqueta",               "millar",  70.00],
    ], columns=["Insumo", "Unidad", "Precio (S/)"])
    insumos["Precio incluye IGV"] = False

    # RECETA (TB1, Tablas 9 a 11) POR 100 BOLSAS, producto por producto (docente: todo por 100).
    # Bolsas y etiquetas en millares: 100 bolsas = 0.1 millar.
    receta = pd.DataFrame([
        ["Papas nativas" , "P1", "Papa nativa"           , 35.396935],
        ["Papas nativas" , "P2", "Aceite vegetal"        , 3.8],
        ["Papas nativas" , "P2", "Sal marina"            , 0.2],
        ["Papas nativas" , "P3", "Bolsa bilaminada BOPP" , 0.1],
        ["Papas nativas" , "P3", "Etiqueta"              , 0.1],
        ["Pituca"        , "P1", "Pituca"                , 31.88775],
        ["Pituca"        , "P2", "Aceite vegetal"        , 4.0],
        ["Pituca"        , "P2", "Sal marina"            , 0.2],
        ["Pituca"        , "P3", "Bolsa bilaminada BOPP" , 0.1],
        ["Pituca"        , "P3", "Etiqueta"              , 0.1],
        ["Plátano"       , "P1", "Plátano verde/bellaco" , 34.920967],
        ["Plátano"       , "P2", "Aceite vegetal"        , 3.6],
        ["Plátano"       , "P2", "Sal marina"            , 0.12],
        ["Plátano"       , "P2", "Miel de caña"          , 0.24],
        ["Plátano"       , "P3", "Bolsa bilaminada BOPP" , 0.1],
        ["Plátano"       , "P3", "Etiqueta"              , 0.1],
    ], columns=["Producto", "Proceso", "Insumo", "Cantidad por 100 bolsas"])

    # Tiempo de ciclo en MINUTOS-HOMBRE por lote de 100 bolsas (tiempo × operarios de la operación).
    # Procesos 1 y 2: estudio de Menoscal-Chichanda et al. (2024) por kg de materia prima;
    # Proceso 3: por número de bolsas.
    tiempos = pd.DataFrame([
        ["E-01", "Recepción y pesado de MP",  "P1",   4.96,   4.46,   4.89],
        ["E-02", "Selección y clasificación", "P1",  12.03,  10.84,  11.87],
        ["E-03", "Lavado",                    "P1",  14.16,  12.76,  13.97],
        ["E-04", "Pelado manual",             "P1",  67.96,  61.22,  67.05],
        ["E-05", "Laminado / corte",          "P2",   1.11,   0.88,   1.46],
        ["E-06", "Freído",                    "P2",   7.21,   6.58,   6.92],
        ["E-07", "Escurrido de aceite",       "P2",   1.93,   1.79,   1.89],
        ["E-08", "Sazonado",                  "P2",   3.54,   3.19,   3.49],
        ["E-09", "Enfriado",                  "P2",   2.84,   2.55,   2.65],
        ["E-10", "Envasado",                  "P3",   2.86,   2.86,   2.86],
        ["E-11", "Sellado y etiquetado",      "P3",   2.43,   2.43,   2.43],
        ["E-12", "Traslado a almacén PT",     "P3",   2.14,   2.14,   2.14],
    ], columns=["Estación", "Actividad", "Proceso"] + PRODUCTOS)

    # Operarios asignados: el pelado manual (P1) concentra la carga; un operario atiende las freidoras (P2)
    operarios = pd.DataFrame({"Código": PROD, "Proceso": [NOMBRE[p] for p in PROD],
                              "Operarios asignados": [8, 1, 1]})

    # MOI: sueldo + 70 % de cargas, cargado directo a su auxiliar en el 1er nivel.
    # Docente: UN almacenero atiende los dos almacenes, 50 % / 50 %.
    moi = pd.DataFrame({
        "Puesto": ["Técnico de mantenimiento", "Analista de control de calidad",
                   "Almacenero (materiales y productos terminados)"],
        "Sueldo (S/)": [1600.0, 1800.0, 1300.0],
        "MANT": [1.0, 0.0, 0.0], "CC": [0.0, 1.0, 0.0], "ALM": [0.0, 0.0, 0.5], "APT": [0.0, 0.0, 0.5],
    })

    # Depreciación (docente): valor de compra × 20 % al año (5 años) ÷ 12 meses, directo a cada área.
    equipos = pd.DataFrame({
        "Código": DEPTOS,
        "Departamento": [NOMBRE[d] for d in DEPTOS],
        "Equipos": ["Herramientas y banco de trabajo", "Balanza analítica y termómetros", "Estantería y balanza de plataforma",
                    "Estantería y transpaleta", "Lavadora y mesas de acero", "Freidoras, rebanadora y centrífuga",
                    "Selladora y codificadora"],
        "Valor de compra (S/)": [3000.0, 2500.0, 1500.0, 1500.0, 6000.0, 30000.0, 8000.0],
        "Vida útil (años)": [5.0] * 7,
    })

    # Recibos del mes (TB1, Tabla 13, sin IGV) y con qué se distribuye cada uno. Los variables
    # (energía, gas, agua y materiales indirectos) se duplican con el volumen de 48,000 bolsas.
    # La supervisión de producción es SUPUESTO (jefe de producción).
    recibos = pd.DataFrame([
        ["Energía eléctrica",                                       1440.68, "Energía eléctrica (kWh)"],
        ["Gas GLP para freidoras",                                  4067.80, "Gas GLP (m³)"],
        ["Agua potable",                                             542.38, "Agua (m³)"],
        ["Alquiler de planta",                                      2966.10, "Área (m²)"],
        ["Repuestos y servicios de mantenimiento",                   338.98, "Directo → Mantenimiento de Equipos"],
        ["Materiales indirectos (EPP, detergentes, desinfectantes)", 762.72, "N° de personas"],
        ["Limpieza y control de plagas",                             169.49, "Área (m²)"],
        ["Supervisión de producción (jefe de producción)",          4250.00, BASE_OPERARIOS],
    ], columns=["Concepto", "Costo mensual (S/)", "Se distribuye con"])

    # TABLA CIF: consumo de cada departamento (SUPUESTO, salvo gas y m² de producción: TB1).
    # La fila «N° de personas» se calcula sola: MOI de cada auxiliar + operarios de cada proceso.
    ratios = pd.DataFrame([
        ["Energía eléctrica (kWh)",   40,   30,   50,   40,   120,    600,   150],
        ["Gas GLP (m³)",               0,    0,    0,    0,     0, 478.56,     0],
        ["Agua (m³)",                1.8,  1.2,  0.5,    0,  31.9,    2.5,   0.5],
        ["Área (m²)",                 12,   10,   25,   25,  37.5,   82.5,    30],
    ], columns=["Inductor"] + DEPTOS)

    # SUPUESTO: inductores de 2do nivel (de cada auxiliar a los procesos)
    drivers = pd.DataFrame({
        "Código": AUX,
        "Departamento auxiliar": [NOMBRE[a] for a in AUX],
        "Inductor de 2do nivel": ["Horas de mantenimiento", "Horas de control de calidad",
                                  "N° de pedidos de materiales", "N° de ingresos al almacén PT"],
        "P1": [10.0, 20.0, 30.0, 0.0],
        "P2": [45.0, 35.0, 20.0, 0.0],
        "P3": [15.0, 25.0, 25.0, 240.0],
    })

    ordenes = pd.DataFrame([["OP-101", "Papas nativas", 2200.0],
                            ["OP-102", "Pituca", 1000.0],
                            ["OP-103", "Plátano", 1200.0]],
                           columns=["Orden", "Producto", "Bolsas"])

    bitacora = pd.DataFrame([
        ["Nov. 2026", "Gemini · Tutor del curso (Gem del docente)",
         "Evaluó el simulador con la rúbrica y sugirió mejoras: validaciones y mensajes de error",
         "Aplicamos las sugerencias y probamos datos que no cuadran"],
        ["Nov. 2026", "Gemini", "Propuso el gráfico de barras apiladas al 100 % de la estructura del costo",
         "Lo integramos en Inicio y comprobamos que cada barra sume 100 %"],
        ["Nov. 2026", "Gemini", "Auditó el código y armó una tabla de verificación de las fórmulas",
         "Revisamos cada fórmula contra la Bitácora de fórmulas"],
        ["Nov. 2026", "Claude (Anthropic)",
         "Programó el simulador en Python según la explicación del docente y aplicó su retroalimentación",
         "Comparamos con el ejemplo de clase: tasa MOD, 1er y 2do nivel, tasa CIF"],
        ["Nov. 2026", "Grupo 2", "Validación manual con calculadora",
         "Tasa P1 = 7,081.70 ÷ (8 × 12,342.86) = S/ 0.0717 por minuto"],
    ], columns=["Fecha", "Herramienta", "Qué hizo", "Cómo lo validamos"])

    return {"parametros": parametros, "carga_social": carga_social, "productos": productos,
            "insumos": insumos, "receta": receta, "tiempos": tiempos, "operarios": operarios,
            "moi": moi, "equipos": equipos, "recibos": recibos, "ratios": ratios, "drivers": drivers,
            "ordenes": ordenes, "bitacora": bitacora}


# =========================================================================
# PARTE B · MOTOR DE COSTEO
# =========================================================================

def numero(x):
    """Celda → número (vacía = 0)."""
    try:
        v = float(x)
        return 0.0 if np.isnan(v) else v
    except (TypeError, ValueError):
        return 0.0


# ---- 1. MATERIALES --------------------------------------------------------
def materiales(insumos, receta, igv, merma=0.0, lote=100):
    """Costo de cada insumo por 100 bolsas = cantidad por 100 × (1 + merma) × precio de la unidad de compra.
    Papa nativa en P1: 35.40 kg × 1.005 × S/ 3.50 = S/ 124.51 por 100 bolsas."""
    lista = insumos.copy()
    lista["Precio (S/)"] = lista["Precio (S/)"].map(numero)
    con_igv = lista["Precio incluye IGV"].fillna(False).astype(bool)
    lista["Precio sin IGV (S/)"] = np.where(con_igv, lista["Precio (S/)"] / (1 + igv / 100), lista["Precio (S/)"])
    r = receta.copy()
    r["Cantidad por 100 bolsas"] = r["Cantidad por 100 bolsas"].map(numero) * (1 + merma / 100)
    r["Cantidad por bolsa"] = r["Cantidad por 100 bolsas"] / lote
    r = r.merge(lista[["Insumo", "Unidad", "Precio sin IGV (S/)"]], on="Insumo", how="left")
    faltan = sorted(set(r.loc[r["Precio sin IGV (S/)"].isna(), "Insumo"].dropna().astype(str)))
    r["Precio sin IGV (S/)"] = r["Precio sin IGV (S/)"].fillna(0.0)
    r["Costo por 100 bolsas (S/)"] = r["Cantidad por 100 bolsas"] * r["Precio sin IGV (S/)"]
    r["Costo por bolsa (S/)"] = r["Costo por 100 bolsas (S/)"] / lote
    md = (r.pivot_table(index="Producto", columns="Proceso", values="Costo por bolsa (S/)", aggfunc="sum")
          .reindex(index=PRODUCTOS, columns=PROD).fillna(0.0))
    alertas = [f"El insumo «{i}» de la receta no está en la lista de materiales." for i in faltan]
    return lista, r, md, alertas


# ---- 2. MANO DE OBRA DIRECTA ---------------------------------------------
def mano_de_obra(p, carga_social):
    """Costo de un operario = sueldo × (1 + ratio de cargas sociales).
    Minutos al mes = 30/7 semanas × 48 h × 60 = 12,343 min.
    Costo por minuto = costo del operario ÷ minutos al mes."""
    ratio = carga_social["% del sueldo"].map(numero).sum() / 100
    costo_operario = p["sueldo"] * (1 + ratio)
    minutos_mes = p["semanas_mes"] * p["horas_semana"] * 60
    return {"ratio": ratio, "carga": p["sueldo"] * ratio, "costo_operario": costo_operario,
            "minutos_mes": minutos_mes, "costo_minuto": costo_operario / minutos_mes,
            "planilla": p["operarios"] * costo_operario}


# ---- 6a. MINUTOS (se calculan antes porque el 1er nivel usa los operarios) --
def minutos(tiempos, productos, p):
    """Minutos reales por bolsa = minutos por lote ÷ bolsas por lote ÷ eficiencia ÷ (1 − ausentismo).
    Minutos del proceso = Σ bolsas × minutos por bolsa."""
    t = tiempos.copy()
    for prod in PRODUCTOS:
        t[prod] = t[prod].map(numero)
    min_lote = t.groupby("Proceso")[PRODUCTOS].sum().reindex(PROD).fillna(0.0).T
    min_bolsa = min_lote / p["lote"] / (p["eficiencia"] / 100) / (1 - p["ausentismo"] / 100)
    bolsas = productos.set_index("Producto")["Bolsas al mes"].map(numero).reindex(PRODUCTOS)
    min_mes = min_bolsa.mul(bolsas, axis=0)
    return min_bolsa, min_mes


def sugerir_operarios(min_proceso, total):
    """Reparte los operarios según los minutos de cada proceso (método del mayor residuo)."""
    if min_proceso.sum() <= 0 or total <= 0:
        return pd.Series(0, index=PROD)
    cuota = min_proceso / min_proceso.sum() * total
    base = np.floor(cuota).astype(int)
    for p in (cuota - base).sort_values(ascending=False).index[: int(total - base.sum())]:
        base[p] += 1
    return base


# ---- 3 y 4. TABLA CIF Y 1er NIVEL ----------------------------------------
def tabla_ratios(ratios, operarios_proc, personas_aux):
    """Convierte el consumo de cada departamento en ratios que suman 1.
    Energía: 600 kWh de P2 ÷ 1,030 kWh = 0.583."""
    fisico = ratios.set_index("Inductor")[DEPTOS].apply(lambda c: c.map(numero))
    fisico.loc[BASE_PERSONAS] = [personas_aux[a] for a in AUX] + [operarios_proc[p] for p in PROD]
    fisico.loc[BASE_OPERARIOS] = [0.0] * len(AUX) + [operarios_proc[p] for p in PROD]
    total = fisico.sum(axis=1).replace(0, np.nan)
    return fisico, fisico.div(total, axis=0).fillna(0.0)


def depreciacion(equipos):
    """Depreciación mensual = valor de compra ÷ vida útil ÷ 12 (5 años = 20 % al año)."""
    e = equipos.set_index("Código")
    vida = e["Vida útil (años)"].map(numero).replace(0, np.nan)
    return (e["Valor de compra (S/)"].map(numero) / vida / 12).fillna(0.0).reindex(DEPTOS).fillna(0.0)


def primer_nivel(moi, recibos, ratio_tabla, ratio_cs, dep):
    """1er nivel: la MOI (sueldo + cargas) va directo a su auxiliar según su reparto;
    la depreciación va directo a cada área; cada recibo se reparte con su ratio."""
    filas, alertas = [], []
    for _, m in moi.iterrows():
        costo = numero(m["Sueldo (S/)"]) * (1 + ratio_cs)
        rep = pd.Series({a: max(numero(m[a]), 0.0) for a in AUX})
        if rep.sum() <= 0:
            alertas.append(f"«{m['Puesto']}» no tiene reparto a ningún auxiliar.")
            continue
        rep = rep / rep.sum()
        fila = {"Concepto": f"MOI · {m['Puesto']}", "Base": "Directo (sueldo + cargas)", "Costo mensual": costo,
                **dict.fromkeys(DEPTOS, 0.0)}
        fila.update((rep * costo).to_dict())
        filas.append(fila)
    filas.append({"Concepto": "Depreciación de maquinaria y equipos", "Base": "Directo (equipos de cada área)",
                  "Costo mensual": dep.sum(), **dep.to_dict()})
    for _, r in recibos.iterrows():
        concepto, monto, base = str(r["Concepto"] or "(sin nombre)"), numero(r["Costo mensual (S/)"]), r["Se distribuye con"]
        fila = {"Concepto": concepto, "Base": base, "Costo mensual": monto, **dict.fromkeys(DEPTOS, 0.0)}
        if isinstance(base, str) and base.startswith("Directo"):
            destino = [d for d in DEPTOS if NOMBRE[d] in base]
            if destino:
                fila[destino[0]] = monto
        elif base in ratio_tabla.index and ratio_tabla.loc[base].sum() > 0:
            fila.update((ratio_tabla.loc[base] * monto).to_dict())
        else:
            alertas.append(f"«{concepto}»: la base «{base}» no tiene consumos; no se pudo distribuir.")
        filas.append(fila)
    return pd.DataFrame(filas, columns=["Concepto", "Base", "Costo mensual"] + DEPTOS), alertas


# ---- 5. 2do NIVEL · MÉTODO DIRECTO ---------------------------------------
def metodo_directo(saldo_aux, drivers):
    """Cada auxiliar reparte su total SOLO a los procesos productivos, con su
    inductor (horas de mantenimiento, horas de CC, N° de pedidos, N° de ingresos).
    El servicio entre auxiliares se ignora (método directo)."""
    d = drivers.set_index("Código")
    filas, alertas = [], []
    for a in AUX:
        v = pd.Series({p: max(numero(d.loc[a, p]), 0.0) for p in PROD})
        if v.sum() <= 0:
            alertas.append(f"El inductor de {NOMBRE[a]} suma cero; se reparte en partes iguales.")
            v = pd.Series(1.0, index=PROD)
        fila = dict.fromkeys(AUX, 0.0)
        fila[a] = -saldo_aux[a]
        fila.update((saldo_aux[a] * v / v.sum()).to_dict())
        filas.append(fila)
    return pd.DataFrame(filas, index=[f"Reparto de {NOMBRE[a]}" for a in AUX], columns=AUX + PROD), alertas


# ---- TODO JUNTO ----------------------------------------------------------
def calcular(caso):
    p = dict(caso["parametros"])
    p["lote"] = max(numero(p["lote"]), 1e-9)
    p["eficiencia"] = min(max(numero(p["eficiencia"]), 1), 100)
    p["ausentismo"] = min(max(numero(p["ausentismo"]), 0), 99)
    p["operarios"] = numero(p["operarios"])
    alertas, avisos = [], []

    # 1. Materiales
    lista, receta, md, a = materiales(caso["insumos"], caso["receta"], numero(p["igv"]), numero(p.get("merma", 0)), p["lote"])
    alertas += a

    # 2. Mano de obra
    mo = mano_de_obra(p, caso["carga_social"])
    if mo["ratio"] < 0.70 - 1e-9:
        avisos.append(f"El ratio de cargas sociales es {mo['ratio'] * 100:.1f} %: el docente indicó un mínimo de 70 %.")

    # 6a. Minutos y operarios por proceso
    min_bolsa, min_mes = minutos(caso["tiempos"], caso["productos"], p)
    min_proceso = min_mes.sum()
    sugeridos = sugerir_operarios(min_proceso, int(round(p["operarios"])))
    asignados = caso["operarios"].set_index("Código")["Operarios asignados"].map(numero).reindex(PROD).fillna(0)
    if abs(asignados.sum() - p["operarios"]) > 1e-9:
        avisos.append(f"Hay {asignados.sum():.0f} operarios asignados a procesos y {p['operarios']:.0f} en planilla.")
    disponibles = asignados * mo["minutos_mes"]          # docente: operarios × 12,342.86 (sin descontar)
    capacidad = pd.DataFrame({"Operarios asignados": asignados, "Sugeridos según minutos": sugeridos,
                              "Minutos requeridos": min_proceso, "Minutos disponibles": disponibles})
    capacidad["Uso (%)"] = capacidad["Minutos requeridos"] / capacidad["Minutos disponibles"].replace(0, np.nan) * 100
    uso_total = min_proceso.sum() / disponibles.sum() * 100 if disponibles.sum() > 0 else 0.0
    lote_lleno = p["lote"] * uso_total / 100 if uso_total > 0 else 0.0

    # MOD por bolsa = minutos × costo por minuto
    mod = min_bolsa * mo["costo_minuto"]

    # 3 y 4. Tabla CIF y 1er nivel
    personas_aux = pd.Series({x: caso["moi"][x].map(numero).sum() for x in AUX})
    fisico, ratio_tabla = tabla_ratios(caso["ratios"], asignados, personas_aux)
    dep = depreciacion(caso["equipos"])
    nivel1, a = primer_nivel(caso["moi"], caso["recibos"], ratio_tabla, mo["ratio"], dep)
    alertas += a
    saldo_aux = nivel1[AUX].sum()

    # 5. 2do nivel · método directo
    nivel2, a = metodo_directo(saldo_aux, caso["drivers"])
    alertas += a
    saldo_final = saldo_aux + nivel2[AUX].sum()
    cif_proceso = nivel1[PROD].sum() + nivel2[PROD].sum()

    # 6b. Tasa CIF (docente) = CIF consolidado del proceso ÷ (operarios del proceso × minutos al mes)
    tasa_min = (cif_proceso / disponibles.replace(0, np.nan)).fillna(0.0)
    for pr in PROD:
        if disponibles[pr] <= 0 and cif_proceso[pr] > 0:
            alertas.append(f"{NOMBRE[pr]} tiene CIF pero ningún operario: no se puede calcular su tasa.")
    tasas = pd.DataFrame({"Proceso": [NOMBRE[x] for x in PROD], "CIF consolidado (S/)": cif_proceso.values,
                          "Operarios": asignados.values, "Minutos disponibles": disponibles.values,
                          "Tasa (S/ por minuto)": tasa_min.values, "Tasa (S/ por hora)": tasa_min.values * 60},
                         index=PROD)
    cif = min_bolsa * tasa_min

    # 7. Tarjeta de costos
    resumen = pd.DataFrame({"Materiales": md.sum(axis=1), "MOD": mod.sum(axis=1), "CIF": cif.sum(axis=1)})
    resumen["Costo de fabricación"] = resumen.sum(axis=1)
    resumen["Bolsas al mes"] = caso["productos"].set_index("Producto")["Bolsas al mes"].map(numero).reindex(PRODUCTOS)
    for k in ["Materiales", "MOD", "CIF", "Costo de fabricación"]:
        resumen[f"{k} del mes"] = resumen[k] * resumen["Bolsas al mes"]

    # Costeo por procesos (acumulado P1 → P2 → P3)
    filas = []
    for prod in PRODUCTOS:
        acum = 0.0
        for pr in PROD:
            costo = md.loc[prod, pr] + mod.loc[prod, pr] + cif.loc[prod, pr]
            filas.append({"Producto": prod, "Proceso": NOMBRE[pr], "Recibe": acum, "Materiales": md.loc[prod, pr],
                          "MOD": mod.loc[prod, pr], "CIF": cif.loc[prod, pr], "Acumulado": acum + costo})
            acum += costo
    acumulado = pd.DataFrame(filas)

    # Valor agregado 1 · Precio y rentabilidad (margen bruto sobre el costo de fabricación)
    precio = caso["productos"].set_index("Producto")["Precio de venta sin IGV (S/)"].map(numero).reindex(PRODUCTOS)
    rent = pd.DataFrame({"Precio sin IGV": precio, "Costo de fabricación": resumen["Costo de fabricación"]})
    rent["Margen por bolsa"] = rent["Precio sin IGV"] - rent["Costo de fabricación"]
    rent["Margen (%)"] = (rent["Margen por bolsa"] / rent["Precio sin IGV"].replace(0, np.nan) * 100).fillna(0.0)
    rent["Ventas del mes"] = rent["Precio sin IGV"] * resumen["Bolsas al mes"]
    rent["Utilidad bruta del mes"] = rent["Margen por bolsa"] * resumen["Bolsas al mes"]
    rent["Precio con margen deseado"] = rent["Costo de fabricación"] / (1 - min(numero(p.get("margen", 30)), 95) / 100)
    for prod in PRODUCTOS:
        if rent.loc[prod, "Precio sin IGV"] > 0 and rent.loc[prod, "Margen por bolsa"] < 0:
            avisos.append(f"{prod} se vende por debajo de su costo de fabricación.")

    # Valor agregado 2 · Capacidad y cuello de botella (manteniendo la mezcla actual)
    holgura = (capacidad["Minutos disponibles"] / capacidad["Minutos requeridos"].replace(0, np.nan)).replace([np.inf], np.nan)
    cuello = holgura.idxmin() if holgura.notna().any() else PROD[0]
    factor = holgura[cuello] if holgura.notna().any() else 0.0
    extra = (asignados[cuello] + 1) * mo["minutos_mes"]
    holgura_extra = holgura.copy()
    holgura_extra[cuello] = extra / capacidad.loc[cuello, "Minutos requeridos"] if capacidad.loc[cuello, "Minutos requeridos"] else np.nan
    cuello_info = {"proceso": cuello, "factor": factor, "max_bolsas": resumen["Bolsas al mes"] * factor,
                   "factor_extra": holgura_extra.min(), "holgura": holgura}

    # Validaciones
    cif_planta = nivel1["Costo mensual"].sum()
    cif_aplicado = resumen["CIF del mes"].sum()
    if (saldo_final.abs() > 0.01).any():
        alertas.append("Algún departamento auxiliar no quedó en cero.")
    if abs(cif_planta - cif_proceso.sum()) > 0.05:
        alertas.append(f"El CIF de los procesos (S/ {cif_proceso.sum():,.2f}) no cuadra con el CIF del mes "
                       f"(S/ {cif_planta:,.2f}).")
    if uso_total > 100:
        avisos.append(f"Los operarios necesitarían el {uso_total:.1f} % de sus minutos: la producción no alcanza.")
    elif uso_total < 50:
        avisos.append(f"Los operarios usan solo el {uso_total:.1f} % de sus minutos: hay mucha capacidad ociosa.")

    return {"p": p, "mo": mo, "lista": lista, "receta": receta, "md": md, "min_bolsa": min_bolsa,
            "min_mes": min_mes, "capacidad": capacidad, "uso_total": uso_total, "lote_lleno": lote_lleno,
            "mod": mod, "fisico": fisico, "ratio_tabla": ratio_tabla, "nivel1": nivel1,
            "saldo_aux": saldo_aux, "nivel2": nivel2, "saldo_final": saldo_final, "cif_proceso": cif_proceso,
            "tasas": tasas, "cif": cif, "resumen": resumen, "acumulado": acumulado, "dep": dep,
            "disponibles": disponibles,
            "cif_planta": cif_planta, "cif_aplicado": cif_aplicado,
            "mod_absorbida": resumen["MOD del mes"].sum(), "rent": rent, "cuello": cuello_info,
            "asignados": asignados, "alertas": alertas, "avisos": avisos}


def semaforo(r, caso):
    """Valor agregado 3 · Chequeos del modelo: verde = cumple, ámbar = revisar, rojo = error."""
    p, rt = r["p"], r["ratio_tabla"]
    filas_ok = bool(((rt.sum(axis=1) - 1).abs() < 1e-6)[rt.sum(axis=1) > 0].all())
    n_igv = int(caso["insumos"]["Precio incluye IGV"].fillna(False).astype(bool).sum())
    uso = r["uso_total"]
    perdida = [x for x in PRODUCTOS if r["rent"].loc[x, "Margen por bolsa"] < 0]
    return [
        ("Ratios de la tabla CIF suman 1", "verde" if filas_ok else "rojo", "Cada fila reparte el 100 % del recibo."),
        ("Cargas sociales ≥ 70 %", "verde" if r["mo"]["ratio"] >= 0.70 - 1e-9 else "ambar",
         f"Ratio actual: {r['mo']['ratio'] * 100:.2f} %."),
        ("Auxiliares en cero tras el 2do nivel", "verde" if (r["saldo_final"].abs() < 0.01).all() else "rojo",
         "El método directo vacía los cuatro auxiliares."),
        ("CIF de los procesos = CIF del mes", "verde" if abs(r["cif_planta"] - r["cif_proceso"].sum()) <= 0.05 else "rojo",
         f"S/ {r['cif_proceso'].sum():,.2f} de S/ {r['cif_planta']:,.2f}."),
        ("CIF aplicado ≤ CIF del mes", "verde" if r["cif_aplicado"] <= r["cif_planta"] + 0.05 else "ambar",
         f"Aplicado S/ {r['cif_aplicado']:,.2f} ({r['cif_aplicado'] / r['cif_planta'] * 100 if r['cif_planta'] else 0:.1f} %); "
         "el resto es capacidad no usada."),
        ("Operarios asignados = planilla", "verde" if abs(r["asignados"].sum() - p["operarios"]) < 1e-9 else "ambar",
         f"{r['asignados'].sum():.0f} asignados de {p['operarios']:.0f}."),
        ("Precios de materiales sin IGV", "verde" if n_igv == 0 else "ambar",
         "Todos sin IGV." if n_igv == 0 else f"{n_igv} insumo(s) con IGV: se descuenta solo."),
        ("Uso de los operarios entre 50 % y 100 %", "verde" if 50 <= uso <= 100 else "ambar",
         f"Uso actual: {uso:.1f} %."),
        ("Todos los productos con margen positivo", "verde" if not perdida else "rojo",
         "Precio > costo de fabricación." if not perdida else "Con pérdida: " + ", ".join(perdida) + "."),
    ]


# =========================================================================
# PARTE C · EXTRAS (órdenes, escenarios, guardar, exportar)
# =========================================================================

def orden_mrp(r, producto, bolsas):
    """Lo que el almacén despacha a cada proceso para una orden y su costo."""
    rec = r["receta"][r["receta"]["Producto"] == producto].copy()
    rec["Cantidad a despachar"] = rec["Cantidad por bolsa"] * bolsas
    rec["Costo (S/)"] = rec["Costo por bolsa (S/)"] * bolsas
    costos = pd.DataFrame({
        "Proceso": [NOMBRE[p] for p in PROD],
        "Minutos": [r["min_bolsa"].loc[producto, p] * bolsas for p in PROD],
        "Materiales": [r["md"].loc[producto, p] * bolsas for p in PROD],
        "MOD": [r["mod"].loc[producto, p] * bolsas for p in PROD],
        "CIF": [r["cif"].loc[producto, p] * bolsas for p in PROD]})
    costos["Total"] = costos[["Materiales", "MOD", "CIF"]].sum(axis=1)
    return rec, costos


def escenario(caso, bolsas=0.0, precios=0.0, recibos=0.0, sueldo=0.0, eficiencia=0.0):
    c = deepcopy(caso)
    c["productos"]["Bolsas al mes"] = c["productos"]["Bolsas al mes"].map(numero) * (1 + bolsas / 100)
    c["insumos"]["Precio (S/)"] = c["insumos"]["Precio (S/)"].map(numero) * (1 + precios / 100)
    c["recibos"]["Costo mensual (S/)"] = c["recibos"]["Costo mensual (S/)"].map(numero) * (1 + recibos / 100)
    c["parametros"]["sueldo"] = numero(c["parametros"]["sueldo"]) * (1 + sueldo / 100)
    c["parametros"]["eficiencia"] = min(max(numero(c["parametros"]["eficiencia"]) + eficiencia, 1), 100)
    return c


TABLAS = ["carga_social", "productos", "insumos", "receta", "tiempos", "operarios", "moi", "equipos",
          "recibos", "ratios", "drivers", "ordenes", "bitacora"]


def caso_a_json(caso):
    d = {"version": 4, "parametros": caso["parametros"]}
    d.update({k: caso[k].to_dict(orient="records") for k in TABLAS})
    return json.dumps(d, ensure_ascii=False, indent=2)


def json_a_caso(texto):
    d, base = json.loads(texto), caso_base()
    if d.get("version") != 4:
        raise ValueError("versión anterior")
    caso = {"parametros": {**base["parametros"], **d.get("parametros", {})}}
    for k in TABLAS:
        t = pd.DataFrame(d[k]) if k in d else base[k]
        for col in base[k].columns:
            if col not in t.columns:
                t[col] = base[k][col].values if len(t) == len(base[k]) else 0
        caso[k] = t[list(base[k].columns)]
    return caso


def exportar_excel(r):
    buf = io.BytesIO()
    hojas = [("1_Lista_materiales", r["lista"], False), ("1_Receta_x100", r["receta"], False),
             ("1_Materiales_x_proceso", r["md"], True), ("2_MOD_x_bolsa", r["mod"], True),
             ("3_Consumos", r["fisico"], True), ("3_Ratios", r["ratio_tabla"], True),
             ("3_Depreciacion", r["dep"].to_frame("Depreciación mensual (S/)"), True),
             ("4_CIF_1er_nivel", r["nivel1"], False), ("5_CIF_2do_nivel", r["nivel2"], True),
             ("6_Minutos_x_bolsa", r["min_bolsa"], True), ("6_Capacidad", r["capacidad"], True),
             ("6_Tasas", r["tasas"], True), ("7_CIF_x_bolsa", r["cif"], True),
             ("7_Costo_fabricacion", r["resumen"], True), ("7_Costeo_procesos", r["acumulado"], False),
             ("8_Rentabilidad", r["rent"], True)]
    with pd.ExcelWriter(buf, engine="openpyxl") as xl:
        for nombre, tabla, indice in hojas:
            tabla.to_excel(xl, sheet_name=nombre, index=indice)
    return buf.getvalue()


# =========================================================================
# PARTE D · PANTALLA (Streamlit)
# =========================================================================

COLORES = {"Materiales": "#2F7D5F", "MOD": "#E8862A", "CIF": "#5B6FB5"}
VERDE, NARANJA, VERDE_OSC = "#2F7D5F", "#E8862A", "#1F5A43"
CARPETA = Path(__file__).parent

# Logo (opción 2: wordmark con hoja). También va como logo_misky_chips.svg en la carpeta.
LOGO_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="52 6 196 108">
<path d="M58 34 Q72 8 96 12 Q88 38 58 34 Z" fill="#5DAA6E"/>
<path d="M60 33 Q76 22 92 14" fill="none" stroke="#2F7D5F" stroke-width="1.5"/>
<text x="150" y="72" text-anchor="middle" font-family="Georgia, serif" font-size="52" font-weight="bold" fill="#2F7D5F">misky</text>
<text x="154" y="106" text-anchor="middle" font-family="Arial, sans-serif" font-size="26" font-weight="bold" fill="#E8862A" letter-spacing="8">CHIPS</text>
</svg>"""

CSS = """
<style>
#MainMenu, footer, .stDeployButton, [data-testid="stAppDeployButton"], [data-testid="stToolbarActions"] {display: none !important;}
header[data-testid="stHeader"] {background: transparent;}
.block-container {padding-top: 1.2rem; max-width: 1400px;}
.stTabs [data-baseweb="tab-list"] {gap: 4px; flex-wrap: wrap;}
.stTabs [data-baseweb="tab"] {background: #F4F8F5; border-radius: 8px 8px 0 0; padding: 6px 14px;}
.stTabs [aria-selected="true"] {background: #2F7D5F !important; color: #FFFFFF !important;}
.stTabs [aria-selected="true"] p {color: #FFFFFF !important;}
h2, h3 {color: #1F5A43;}
.sici-head {display: flex; align-items: center; gap: 22px; padding: 10px 18px; border-radius: 14px;
            background: #F4F8F5; border-bottom: 4px solid #E8862A; margin-bottom: 14px;}
.sici-head img {height: 78px;}
.sici-head .t1 {font-size: 1.55rem; font-weight: 700; color: #1F5A43; line-height: 1.2;}
.sici-head .t2 {font-size: 0.92rem; color: #4B5B52;}
.sici-chip {display: inline-block; background: #FFFFFF; border: 1px solid #CFE3D6; color: #1F5A43;
            border-radius: 999px; padding: 2px 10px; margin: 4px 6px 0 0; font-size: 0.8rem;}
.kpi-grid {display: grid; grid-template-columns: repeat(auto-fit, minmax(190px, 1fr)); gap: 12px; margin: 6px 0 14px;}
.kpi {background: #FFFFFF; border: 1px solid #E3ECE6; border-radius: 12px; padding: 12px 16px;}
.kpi .k1 {font-size: 0.82rem; color: #4B5B52;}
.kpi .k2 {font-size: 1.55rem; font-weight: 700; color: #1F2A24; margin-top: 2px;}
.kpi .k3 {font-size: 0.78rem; color: #6B7A71;}
.flujo {display: flex; flex-wrap: wrap; align-items: stretch; gap: 6px; margin: 6px 0 14px;}
.flujo .caja {flex: 1 1 120px; background: #FFFFFF; border: 1px solid #E3ECE6; border-radius: 10px;
              padding: 8px 10px; text-align: center;}
.flujo .caja b {display: block; font-size: 0.8rem; color: #4B5B52; font-weight: 600;}
.flujo .caja span {font-size: 1.05rem; font-weight: 700; color: #1F2A24;}
.flujo .caja small {display: block; font-size: 0.72rem; color: #6B7A71;}
.flujo .fin {background: #2F7D5F; border-color: #2F7D5F;}
.flujo .fin b, .flujo .fin span, .flujo .fin small {color: #FFFFFF;}
.flujo .flecha {align-self: center; color: #E8862A; font-size: 1.3rem; font-weight: 700;}
.semaforo {display: grid; grid-template-columns: repeat(auto-fit, minmax(270px, 1fr)); gap: 8px; margin: 6px 0 14px;}
.luz {display: flex; gap: 10px; align-items: flex-start; background: #FFFFFF; border: 1px solid #E3ECE6;
      border-radius: 10px; padding: 8px 12px;}
.luz .dot {width: 14px; height: 14px; border-radius: 50%; margin-top: 4px; flex: none;}
.luz .l1 {font-size: 0.86rem; font-weight: 600; color: #1F2A24;}
.luz .l2 {font-size: 0.76rem; color: #6B7A71;}
</style>
"""
LUZ = {"verde": "#2E9E5B", "ambar": "#E8A33A", "rojo": "#D64545"}


def logo_uri():
    return "data:image/svg+xml;base64," + base64.b64encode(LOGO_SVG.encode("utf-8")).decode()


def encabezado(P):
    st.markdown(CSS, unsafe_allow_html=True)
    st.markdown(f"""<div class="sici-head"><img src="{logo_uri()}" alt="Misky Chips">
<div><div class="t1">SICI · Simulador de costeo en dos fases</div>
<div class="t2">{P['empresa']} · Costeo de Operaciones (1AIN0444) · Grupo 2</div>
<span class="sici-chip">Método directo</span><span class="sici-chip">Unidad: {P['unidad']}</span>
<span class="sici-chip">Costo por minuto</span><span class="sici-chip">Moneda: S/ sin IGV</span></div></div>""",
                unsafe_allow_html=True)


def tarjetas(items):
    """items = [(título, valor, nota, color)] → fila de tarjetas KPI."""
    html = "".join(f'<div class="kpi" style="border-top: 4px solid {c};"><div class="k1">{t}</div>'
                   f'<div class="k2">{v}</div><div class="k3">{n}</div></div>' for t, v, n, c in items)
    st.markdown(f'<div class="kpi-grid">{html}</div>', unsafe_allow_html=True)


def flujo(r):
    res = r["resumen"]
    cajas = [("Materiales", res["Materiales del mes"].sum(), "lista × receta"),
             ("MOD", res["MOD del mes"].sum(), "min × costo/min"),
             ("CIF 1er nivel", r["cif_planta"], f"auxiliares S/ {r['saldo_aux'].sum():,.0f}"),
             ("CIF 2do nivel", r["cif_proceso"].sum(), "método directo"),
             ("Tasas", None, " · ".join(f"{x} {r['tasas'].loc[x, 'Tasa (S/ por minuto)']:,.2f}" for x in PROD)),
             ("Costo de fabricación", res["Costo de fabricación del mes"].sum(), "del mes")]
    partes = []
    for i, (t, v, n) in enumerate(cajas):
        clase = "caja fin" if i == len(cajas) - 1 else "caja"
        valor = f"S/ {v:,.0f}" if v is not None else "S/ por min"
        partes.append(f'<div class="{clase}"><b>{t}</b><span>{valor}</span><small>{n}</small></div>')
    st.markdown('<div class="flujo">' + '<div class="flecha">→</div>'.join(partes) + "</div>", unsafe_allow_html=True)


def luces(checks):
    html = "".join(f'<div class="luz"><div class="dot" style="background:{LUZ[e]};"></div>'
                   f'<div><div class="l1">{t}</div><div class="l2">{n}</div></div></div>' for t, e, n in checks)
    st.markdown(f'<div class="semaforo">{html}</div>', unsafe_allow_html=True)


NOMBRES_AUX = AUX + [NOMBRE[a] for a in AUX]
CLAVES_TOTAL = ("TOTAL", "COSTO DE FABRICACIÓN", "CIF CONSOLIDADO")


def _filas_total(fila):
    es_total = any(isinstance(x, str) and x.strip().upper().startswith(CLAVES_TOTAL) for x in fila)
    if not es_total and isinstance(fila.name, str) and fila.name.strip().upper().startswith(CLAVES_TOTAL):
        es_total = True
    return ["background-color: #E3F1E8; color: #1F5A43; font-weight: bold" if es_total else ""] * len(fila)


def estilo(sty, df):
    """Totales sombreados en verde y columnas de auxiliares en tono arena."""
    aux = [c for c in df.columns if c in NOMBRES_AUX]
    if aux:
        sty = sty.set_properties(subset=aux, **{"background-color": "#FBF3E8"})
    return sty.apply(_filas_total, axis=1)


def s(x, d=2):
    return f"{x:,.{d}f}"


def contable(x):
    if isinstance(x, (int, float)) and x < -0.005:
        return f"({abs(x):,.2f})"
    return f"{x:,.2f}" if isinstance(x, (int, float)) else str(x)


def tabla(df, d=2, indice=False):
    st.dataframe(estilo(df.style.format(precision=d, thousands=",", na_rep="—"), df), hide_index=not indice)


def editable(nombre, df, **kw):
    return st.data_editor(df, key=f"{nombre}_{st.session_state.version}", hide_index=True, **kw)


def numerica(minimo=0.0, fmt="%.2f", **kw):
    return st.column_config.NumberColumn(min_value=minimo, format=fmt, **kw)


def que_hace(texto):
    st.info(texto, icon="ℹ️")


def main():
    icono = CARPETA / "favicon.png"
    st.set_page_config(page_title="SICI · Misky Chips", page_icon=str(icono) if icono.exists() else "🥔",
                       layout="wide")
    if "caso" not in st.session_state:
        st.session_state.caso, st.session_state.version = caso_base(), 0
    base, v = st.session_state.caso, st.session_state.version
    caso = {"parametros": dict(base["parametros"])}
    P = caso["parametros"]

    with st.sidebar:
        st.markdown(f'<img src="{logo_uri()}" style="width: 170px; margin-bottom: 4px;">', unsafe_allow_html=True)
        st.caption("SICI · costeo en dos fases · **método directo**")
        st.markdown("**Orden del costeo (lote de 100 bolsas)**\n1. Materiales\n2. Mano de obra\n3. CIF 1er nivel\n"
                    "4. CIF 2do nivel\n5. Tasa CIF\n6. Tarjeta de costos\n7. Precio y rentabilidad")
        st.divider()
        archivo = st.file_uploader("Cargar un caso guardado (.json)", type="json")
        if archivo is not None and st.session_state.get("ultimo") != archivo.file_id:
            st.session_state.ultimo = archivo.file_id
            try:
                st.session_state.caso = json_a_caso(archivo.getvalue().decode("utf-8"))
                st.session_state.version += 1
                st.rerun()
            except Exception:
                st.error("Ese archivo no es un caso de esta versión del simulador.")
        if st.button("↺ Volver a los datos iniciales"):
            st.session_state.caso, st.session_state.version = caso_base(), v + 1
            st.rerun()
        zona_descargas = st.container()

    encabezado(base["parametros"])
    zona_alertas = st.container()

    tabs = st.tabs(["🏠 Inicio", "1 · Materiales", "2 · Mano de obra", "3 · CIF 1er nivel", "4 · CIF 2do nivel",
                    "5 · Tasa CIF", "6 · Tarjeta de costos", "7 · Precio y rentabilidad", "📦 Órdenes (MRP)",
                    "🔀 Escenarios", "📘 Bitácora"])
    t0, t1, t2, t3, t4, t5, t6, t7, t_op, t_esc, t_bit = tabs

    # ===================== ENTRADAS (en el orden del costeo) =====================
    with t1:
        que_hace("**Materiales.** La unidad de medida es la **unidad de compra** (kg, L, millar): si la bolsa se "
                 "compra por millar, 100 bolsas consumen 0.1 millar. La receta va **producto por producto** y "
                 "**para 100 bolsas**, que es el lote de la tarjeta de costos.")
        c = st.columns(4)
        P["unidad"] = c[0].text_input("Unidad de venta", base["parametros"]["unidad"], key=f"u{v}")
        P["igv"] = c[1].number_input("IGV (%)", 0.0, 50.0, float(base["parametros"]["igv"]), key=f"igv{v}")
        P["merma"] = c[2].number_input("Merma (%)", 0.0, 1.0, float(base["parametros"]["merma"]), 0.1,
                                       key=f"mer{v}", help="El docente pide una merma chica: 0.5 %, nunca más de 1 %.")
        P["empresa"] = c[3].text_input("Empresa", base["parametros"]["empresa"], key=f"e{v}")
        st.subheader("Productos y bolsas al mes")
        bolsas_df = editable("productos", base["productos"][["Producto", "Bolsas al mes"]], disabled=["Producto"],
                             column_config={"Bolsas al mes": numerica(fmt="%.0f")})
        st.subheader("Lista de materiales (precio por unidad de compra, sin IGV)")
        caso["insumos"] = editable("insumos", base["insumos"], num_rows="dynamic", column_config={
            "Unidad": st.column_config.TextColumn(help="Unidad en que se compra: kg, L, millar…"),
            "Precio (S/)": numerica(fmt="%.4f"),
            "Precio incluye IGV": st.column_config.CheckboxColumn(help="Márcalo y el simulador le quita el IGV")})
        nombres_insumos = [str(x) for x in caso["insumos"]["Insumo"].dropna() if str(x).strip()]
        st.subheader("Receta por producto (cantidad por 100 bolsas)")
        partes = []
        for i, (prod, pest) in enumerate(zip(PRODUCTOS, st.tabs(PRODUCTOS))):
            with pest:
                sub = base["receta"][base["receta"]["Producto"] == prod][
                    ["Proceso", "Insumo", "Cantidad por 100 bolsas"]].reset_index(drop=True)
                ed = editable(f"receta_{i}", sub, num_rows="dynamic", column_config={
                    "Proceso": st.column_config.SelectboxColumn(options=PROD, required=True),
                    "Insumo": st.column_config.SelectboxColumn(options=nombres_insumos, required=True),
                    "Cantidad por 100 bolsas": numerica(fmt="%.4f")})
                partes.append(ed.assign(Producto=prod))
        caso["receta"] = pd.concat(partes, ignore_index=True)[["Producto", "Proceso", "Insumo", "Cantidad por 100 bolsas"]]
        z_mat = st.container()

    with t2:
        que_hace("**Mano de obra directa.** Costo del operario = sueldo × (1 + 70 % de cargas sociales). Ese costo ÷ "
                 "12,342.86 minutos al mes (30/7 semanas × 48 h × 60) es la **tasa MOD por minuto**. "
                 "MOD por 100 bolsas = minutos reales por 100 bolsas × tasa MOD.")
        c = st.columns(4)
        P["sueldo"] = c[0].number_input("Sueldo mensual (S/)", 0.0, 1e6, float(base["parametros"]["sueldo"]), key=f"s{v}")
        P["operarios"] = c[1].number_input("Operarios de MOD", 0, 1000, int(base["parametros"]["operarios"]), key=f"o{v}")
        P["horas_semana"] = c[2].number_input("Horas por semana", 1.0, 168.0, float(base["parametros"]["horas_semana"]), key=f"hs{v}")
        P["semanas_mes"] = c[3].number_input("Semanas por mes", 1.0, 6.0, float(base["parametros"]["semanas_mes"]), format="%.4f", key=f"sm{v}")
        st.subheader("Ratio de cargas sociales")
        caso["carga_social"] = editable("carga_social", base["carga_social"], num_rows="dynamic",
                                        column_config={"% del sueldo": numerica()})
        st.subheader("Tiempo de ciclo por estación (minutos-hombre por 100 bolsas)")
        c = st.columns(3)
        P["lote"] = c[0].number_input("Bolsas por lote de costeo", 1.0, 100000.0, float(base["parametros"]["lote"]), key=f"l{v}")
        P["eficiencia"] = c[1].number_input("Eficiencia (%)", 1.0, 100.0, float(base["parametros"]["eficiencia"]), key=f"ef{v}")
        P["ausentismo"] = c[2].number_input("Ausentismo (%)", 0.0, 99.0, float(base["parametros"]["ausentismo"]), key=f"au{v}")
        caso["tiempos"] = editable("tiempos", base["tiempos"], disabled=["Estación"], column_config={
            "Proceso": st.column_config.SelectboxColumn(options=PROD, required=True),
            **{p: numerica(fmt="%.2f") for p in PRODUCTOS}})
        st.caption("Tiempo de ciclo = carga + maquinado + descarga + traslado. "
                   "Tiempo real = tiempo de ciclo ÷ eficiencia ÷ (1 − ausentismo).")
        st.subheader("Operarios por proceso")
        caso["operarios"] = editable("operarios", base["operarios"], disabled=["Código", "Proceso"],
                                     column_config={"Operarios asignados": numerica(fmt="%.0f")})
        z_mod = st.container()

    with t3:
        que_hace("**CIF 1er nivel.** Todos los costos de la planta se reparten entre los departamentos auxiliares y los "
                 "procesos. La **MOI** entra con sueldo + 70 % de cargas, directo a su auxiliar; la **depreciación** "
                 "entra directo a cada área; los demás costos se reparten con los ratios (kWh, m³, m², personas).")
        st.subheader("Mano de obra indirecta (sueldo y reparto entre auxiliares)")
        caso["moi"] = editable("moi", base["moi"], num_rows="dynamic", column_config={
            "Sueldo (S/)": numerica(), **{a: numerica(fmt="%.2f", label=f"Reparto a {NOMBRE[a]}") for a in AUX}})
        st.caption("Un solo almacenero atiende los dos almacenes: 0.5 y 0.5. Las cargas sociales se suman solas.")
        st.subheader("Depreciación de maquinaria y equipos")
        caso["equipos"] = editable("equipos", base["equipos"], disabled=["Código", "Departamento"], column_config={
            "Valor de compra (S/)": numerica(), "Vida útil (años)": numerica(minimo=1.0, fmt="%.0f")})
        bases = list(caso_base()["ratios"]["Inductor"]) + [BASE_PERSONAS, BASE_OPERARIOS] + \
            [f"Directo → {NOMBRE[d]}" for d in DEPTOS]
        st.subheader("Costos mensuales de la planta (S/ sin IGV)")
        caso["recibos"] = editable("recibos", base["recibos"], num_rows="dynamic", column_config={
            "Costo mensual (S/)": numerica(),
            "Se distribuye con": st.column_config.SelectboxColumn(options=bases, required=True)})
        st.subheader("Consumo de cada departamento")
        caso["ratios"] = editable("ratios", base["ratios"], disabled=["Inductor"],
                                  column_config={d: numerica(label=NOMBRE[d]) for d in DEPTOS})
        st.caption(f"Las filas «{BASE_PERSONAS}» y «{BASE_OPERARIOS}» se calculan solas con la MOI y los operarios.")
        z_n1 = st.container()

    with t4:
        que_hace("**CIF 2do nivel · método directo.** Cada auxiliar reparte su total **solo** a los procesos "
                 "productivos, con su propio inductor. No se reparte nada entre auxiliares.")
        caso["drivers"] = editable("drivers", base["drivers"], disabled=["Código", "Departamento auxiliar"],
                                   column_config={x: numerica(label=NOMBRE[x]) for x in PROD})
        z_n2 = st.container()

    with t7:
        que_hace("**Precio y rentabilidad.** Margen bruto = precio − costo de fabricación. Precio con margen deseado "
                 "= costo ÷ (1 − margen).")
        c = st.columns([2, 1])
        with c[0]:
            precios_df = editable("precios", base["productos"][["Producto", "Precio de venta sin IGV (S/)"]],
                                  disabled=["Producto"], column_config={"Precio de venta sin IGV (S/)": numerica(fmt="%.2f")})
        P["margen"] = c[1].number_input("Margen deseado sobre el precio (%)", 0.0, 95.0,
                                        float(base["parametros"]["margen"]), key=f"m{v}")
        z_rent = st.container()
    caso["productos"] = bolsas_df.merge(precios_df, on="Producto", how="left")

    with t_op:
        que_hace("Cuando llega una orden, el sistema va a la tarjeta de costos, multiplica por las bolsas y le dice "
                 "al almacén qué despachar a cada proceso.")
        caso["ordenes"] = editable("ordenes", base["ordenes"], num_rows="dynamic", column_config={
            "Producto": st.column_config.SelectboxColumn(options=PRODUCTOS, required=True),
            "Bolsas": numerica(fmt="%.0f")})
        z_op = st.container()

    with t_bit:
        z_bit = st.container()
        st.subheader("Bitácora de uso de inteligencia artificial")
        caso["bitacora"] = editable("bitacora", base["bitacora"], num_rows="dynamic")

    # ===================== CÁLCULO =====================
    r = calcular(caso)
    mo, res, tasas = r["mo"], r["resumen"], r["tasas"]
    L = r["p"]["lote"]
    no_aplicado = r["cif_planta"] - r["cif_aplicado"]

    with zona_alertas:
        for a in dict.fromkeys(r["alertas"]):
            st.error(a)
        for a in dict.fromkeys(r["avisos"]):
            st.warning(a)
        if not r["alertas"]:
            st.success(f"✔ CIF del mes S/ {s(r['cif_planta'])} repartido completo a los procesos; los auxiliares "
                       "quedan en cero.")

    with zona_descargas:
        st.download_button("⬇ Guardar este caso (.json)", caso_a_json(caso), "SICI_caso.json", "application/json")
        st.download_button("⬇ Exportar tablas a Excel", exportar_excel(r), "SICI_resultados.xlsx",
                           "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

    # ---------- INICIO ----------
    with t0:
        total, bolsas = res["Costo de fabricación del mes"].sum(), res["Bolsas al mes"].sum()
        rent = r["rent"]
        ventas, utilidad = rent["Ventas del mes"].sum(), rent["Utilidad bruta del mes"].sum()
        tarjetas([("Costo de fabricación del mes", f"S/ {s(total)}", f"{s(bolsas, 0)} bolsas", VERDE),
                  ("Costo promedio por 100 bolsas", f"S/ {s(total / bolsas * L if bolsas else 0)}",
                   f"S/ {s(total / bolsas if bolsas else 0, 3)} por bolsa", NARANJA),
                  ("CIF del mes", f"S/ {s(r['cif_planta'])}", f"aplicado {s(r['cif_aplicado'] / r['cif_planta'] * 100 if r['cif_planta'] else 0, 1)} %",
                   COLORES["CIF"]),
                  ("Tasa MOD", f"S/ {s(mo['costo_minuto'], 4)}", f"por minuto · cargas {s(mo['ratio'] * 100, 0)} %", "#8A6BBE"),
                  ("Utilidad bruta del mes", f"S/ {s(utilidad)}",
                   f"margen {s(utilidad / ventas * 100 if ventas else 0, 1)} % sobre ventas", "#2E9E5B")])
        st.subheader("Flujo del costo en el mes")
        flujo(r)
        st.subheader("Semáforo de validación")
        luces(semaforo(r, caso))
        st.subheader("Costo de fabricación por 100 bolsas")
        t100 = (res[["Materiales", "MOD", "CIF", "Costo de fabricación"]] * L)
        t100["Costo por bolsa"] = res["Costo de fabricación"]
        tabla(t100.rename_axis("Producto").reset_index(), d=2)
        c1, c2 = st.columns(2)
        with c1:
            pct = res[["Materiales", "MOD", "CIF"]].div(res["Costo de fabricación"], axis=0) * 100
            largo = pct.rename_axis("Producto").reset_index().melt(id_vars="Producto", var_name="Elemento",
                                                                   value_name="Porcentaje (%)")
            fig = px.bar(largo, x="Producto", y="Porcentaje (%)", color="Elemento", color_discrete_map=COLORES,
                         text=largo["Porcentaje (%)"].map(lambda x: f"{x:.1f} %"),
                         title="Estructura del costo por bolsa")
            fig.update_layout(yaxis_range=[0, 100], xaxis_title="", legend_title="", height=380)
            st.plotly_chart(fig)
        with c2:
            fig2 = px.bar(tasas, x="Proceso", y="Tasa (S/ por minuto)", title="Tasa CIF por proceso",
                          text=tasas["Tasa (S/ por minuto)"].map(lambda x: f"S/ {x:,.4f}"))
            fig2.update_traces(marker_color=COLORES["CIF"])
            fig2.update_layout(xaxis_title="", height=380)
            st.plotly_chart(fig2)
        st.subheader("Lectura gerencial")
        st.markdown(lectura(r))

    # ---------- 1. MATERIALES ----------
    with z_mat:
        n_igv = int(caso["insumos"]["Precio incluye IGV"].fillna(False).astype(bool).sum())
        (st.success if n_igv == 0 else st.warning)(
            "✔ Todos los precios están sin IGV." if n_igv == 0 else
            f"{n_igv} insumo(s) con IGV: el simulador lo descuenta (÷ {1 + P['igv'] / 100:.2f}).")
        st.subheader("Costo de materiales por 100 bolsas y proceso (S/)")
        m = r["md"] * L
        m["Total materiales"] = m.sum(axis=1)
        tabla(m.rename(columns=NOMBRE).rename_axis("Producto").reset_index())
        st.caption(f"Incluye la merma de {s(P['merma'], 1)} %: cantidad por 100 × (1 + merma) × precio.")

    # ---------- 2. MANO DE OBRA ----------
    with z_mod:
        c = st.columns(4)
        c[0].metric("Ratio de cargas sociales", f"{s(mo['ratio'] * 100, 2)} %")
        c[1].metric("Costo de un operario al mes", f"S/ {s(mo['costo_operario'])}",
                    help=f"{s(P['sueldo'])} × (1 + {s(mo['ratio'], 4)})")
        c[2].metric("Minutos al mes", s(mo["minutos_mes"], 2), help="30/7 semanas × 48 h × 60 min")
        c[3].metric("Tasa MOD", f"S/ {s(mo['costo_minuto'], 4)} por min")
        st.subheader("Tiempo real por 100 bolsas (minutos)")
        tr = r["min_bolsa"] * L
        tr["Total"] = tr.sum(axis=1)
        tabla(tr.rename(columns=NOMBRE).rename_axis("Producto").reset_index())
        st.subheader("MOD por 100 bolsas = minutos reales × tasa MOD (S/)")
        mm = r["mod"] * L
        mm["Total MOD"] = mm.sum(axis=1)
        tabla(mm.rename(columns=NOMBRE).rename_axis("Producto").reset_index())
        st.subheader("Minutos del mes y operarios")
        cap = r["capacidad"][["Operarios asignados", "Minutos requeridos", "Minutos disponibles", "Uso (%)"]].copy()
        cap.index = [NOMBRE[x] for x in cap.index]
        tabla(cap.rename_axis("Proceso").reset_index(), d=1)
        st.caption(f"Minutos disponibles = operarios × {s(mo['minutos_mes'])} min. Los minutos requeridos ya "
                   f"incluyen {s(P['eficiencia'], 0)} % de eficiencia y {s(P['ausentismo'], 0)} % de ausentismo.")
        st.markdown(f"**Planilla de MOD:** {s(P['operarios'], 0)} × S/ {s(mo['costo_operario'])} = "
                    f"**S/ {s(mo['planilla'])}** · **MOD cargada a los productos:** S/ {s(r['mod_absorbida'])} · "
                    f"**MOD no usada:** S/ {s(mo['planilla'] - r['mod_absorbida'])}")

    # ---------- 3. CIF 1er NIVEL ----------
    with z_n1:
        st.subheader("MOI con cargas sociales")
        moi = caso["moi"].copy()
        moi["Cargas (70 %)" if abs(mo["ratio"] - 0.7) < 1e-9 else "Cargas"] = moi["Sueldo (S/)"].map(numero) * mo["ratio"]
        moi["Costo con cargas (S/)"] = moi["Sueldo (S/)"].map(numero) * (1 + mo["ratio"])
        tabla(moi.rename(columns={a: NOMBRE[a] for a in AUX}))
        st.subheader("Depreciación mensual por área")
        eq = caso["equipos"].copy()
        eq["Depreciación anual (S/)"] = r["dep"].values * 12
        eq["Depreciación mensual (S/)"] = r["dep"].values
        tabla(eq.drop(columns="Código"))
        st.caption("Ejemplo del docente: S/ 6,000 × 20 % = S/ 1,200 al año ÷ 12 = S/ 100 al mes.")
        st.subheader("Ratios de distribución (cada fila suma 1.00)")
        rt = r["ratio_tabla"].copy()
        rt["Total"] = rt.sum(axis=1)
        tabla(rt.rename(columns=NOMBRE).rename_axis("Inductor").reset_index(), d=4)
        st.subheader("Distribución de primer nivel (S/)")
        n1 = r["nivel1"].copy()
        total = pd.DataFrame([{"Concepto": "TOTAL POR DEPARTAMENTO", "Base": "", **n1.sum(numeric_only=True).to_dict()}])
        tabla(pd.concat([n1, total], ignore_index=True).rename(columns=NOMBRE))
        with st.expander("🔎 Ejemplo del cálculo"):
            en = r["ratio_tabla"].loc["Energía eléctrica (kWh)"]
            fila = r["nivel1"].set_index("Concepto")
            if "Energía eléctrica" in fila.index:
                st.markdown(f"Energía a P2 = S/ {s(fila.loc['Energía eléctrica', 'Costo mensual'])} × ratio "
                            f"{s(en['P2'], 4)} = **S/ {s(fila.loc['Energía eléctrica', 'P2'])}**")

    # ---------- 4. CIF 2do NIVEL ----------
    with z_n2:
        st.subheader("Matriz del método directo (S/)")
        ini = pd.DataFrame([{**r["saldo_aux"].to_dict(), **r["nivel1"][PROD].sum().to_dict()}],
                           index=["Total del 1er nivel"])
        fin = pd.DataFrame([{**r["saldo_final"].to_dict(), **r["cif_proceso"].to_dict()}],
                           index=["CIF consolidado por proceso"])
        matriz = pd.concat([ini, r["nivel2"], fin]).rename(columns=NOMBRE)
        st.dataframe(estilo(matriz.style.format(contable), matriz))
        st.caption("Entre paréntesis: lo que entrega cada auxiliar; en la misma fila entra a P1, P2 y P3.")
        cero = (r["saldo_final"].abs() < 0.01).all()
        (st.success if cero else st.error)(f"Validación: los auxiliares {'quedan en cero ✔' if cero else 'NO quedan en cero'}.")

    # ---------- 5. TASA CIF ----------
    with t5:
        que_hace("**Tasa CIF** = CIF consolidado del proceso ÷ (operarios del proceso × minutos al mes). "
                 "Luego, CIF por 100 bolsas = minutos reales por 100 bolsas × tasa del proceso.")
        tarjetas([(NOMBRE[x], f"S/ {s(tasas.loc[x, 'Tasa (S/ por minuto)'], 4)}",
                   f"S/ {s(tasas.loc[x, 'CIF consolidado (S/)'])} ÷ ({s(tasas.loc[x, 'Operarios'], 0)} × "
                   f"{s(mo['minutos_mes'])} min)", c)
                  for x, c in zip(PROD, [VERDE, NARANJA, COLORES["CIF"]])])
        st.subheader("Tasa CIF por proceso")
        tabla(tasas.reset_index(drop=True), d=4)
        t1_ = tasas.loc["P1"]
        st.markdown(f"**Ejemplo P1:** S/ {s(t1_['CIF consolidado (S/)'])} ÷ ({s(t1_['Operarios'], 0)} × "
                    f"{s(mo['minutos_mes'])}) = S/ {s(t1_['CIF consolidado (S/)'])} ÷ {s(t1_['Minutos disponibles'])} = "
                    f"**S/ {s(t1_['Tasa (S/ por minuto)'], 4)} por minuto**")
        st.subheader("CIF por 100 bolsas = minutos reales × tasa (S/)")
        cc = r["cif"] * L
        cc["Total CIF"] = cc.sum(axis=1)
        tabla(cc.rename(columns=NOMBRE).rename_axis("Producto").reset_index())
        st.markdown(f"**CIF del mes:** S/ {s(r['cif_planta'])} · **CIF aplicado a la producción:** "
                    f"S/ {s(r['cif_aplicado'])} · **CIF no aplicado (capacidad no usada):** S/ {s(no_aplicado)}")
        with st.expander("📐 ¿Por qué la tasa se calcula con los operarios y no con la producción?"):
            st.markdown("La tasa reparte el CIF del proceso entre **todos los minutos que pueden trabajar sus "
                        "operarios** (capacidad). Así no cambia de un mes a otro. Si la producción usa menos minutos "
                        "de los disponibles, una parte del CIF no se aplica a los productos: es el **costo de la "
                        "capacidad no usada**, que la gerencia debe ver aparte. Si se produce más, se aplica más CIF.")
        st.subheader("Capacidad y cuello de botella")
        cu = r["cuello"]
        if cu["factor"] >= 1:
            nota = f"puede producir {s(cu['factor'], 2)} veces lo planificado con la misma mezcla"
        else:
            nota = f"le faltan {s((1 - cu['factor']) * 100, 1)} % de minutos para cumplir el plan"
        tarjetas([("Cuello de botella", cu["proceso"], NOMBRE[cu["proceso"]], "#D64545"),
                  ("Producción máxima (misma mezcla)", f"{s(cu['max_bolsas'].sum(), 0)} bolsas", nota, VERDE),
                  (f"Con +1 operario en {cu['proceso']}", f"× {s(cu['factor_extra'], 2)}",
                   "nuevo límite de la planta", NARANJA)])
        uso = r["capacidad"]["Uso (%)"].fillna(0)
        fig_u = px.bar(x=[NOMBRE[x] for x in uso.index], y=uso.values, text=[f"{x:.1f} %" for x in uso.values],
                       title="Uso de los minutos disponibles por proceso")
        fig_u.update_traces(marker_color=[("#D64545" if x == cu["proceso"] else VERDE) for x in uso.index])
        fig_u.add_hline(y=100, line_dash="dash", line_color=NARANJA, annotation_text="100 %")
        fig_u.update_layout(xaxis_title="", yaxis_title="Uso (%)", height=340)
        st.plotly_chart(fig_u)

    # ---------- 6. TARJETA DE COSTOS (POR 100 BOLSAS) ----------
    with t6:
        que_hace(f"**Tarjeta de costos por {s(L, 0)} bolsas** (lote de costeo): materiales + MOD (minutos × tasa MOD) "
                 "+ CIF (minutos × tasa CIF del proceso) = **costo de fabricación del lote**.")
        prod = st.selectbox("Producto", PRODUCTOS)
        rec = r["receta"][r["receta"]["Producto"] == prod]
        filas = [{"Elemento": "MATERIALES", "Detalle": "", "Cantidad": None, "Costo (S/)": None}]
        for _, f in rec.iterrows():
            filas.append({"Elemento": f"  {f['Insumo']} ({f['Proceso']})",
                          "Detalle": f"{f['Unidad']} × S/ {s(f['Precio sin IGV (S/)'], 2)}",
                          "Cantidad": f["Cantidad por 100 bolsas"], "Costo (S/)": f["Costo por 100 bolsas (S/)"]})
        filas.append({"Elemento": "Total materiales", "Detalle": "", "Cantidad": None, "Costo (S/)": res.loc[prod, "Materiales"] * L})
        filas.append({"Elemento": "MANO DE OBRA DIRECTA", "Detalle": "", "Cantidad": None, "Costo (S/)": None})
        for x in PROD:
            filas.append({"Elemento": f"  {NOMBRE[x]}", "Detalle": f"min reales × S/ {s(mo['costo_minuto'], 4)}",
                          "Cantidad": r["min_bolsa"].loc[prod, x] * L, "Costo (S/)": r["mod"].loc[prod, x] * L})
        filas.append({"Elemento": "Total MOD", "Detalle": "", "Cantidad": None, "Costo (S/)": res.loc[prod, "MOD"] * L})
        filas.append({"Elemento": "COSTO INDIRECTO DE FABRICACIÓN", "Detalle": "", "Cantidad": None, "Costo (S/)": None})
        for x in PROD:
            filas.append({"Elemento": f"  {NOMBRE[x]}", "Detalle": f"min reales × tasa S/ {s(tasas.loc[x, 'Tasa (S/ por minuto)'], 4)}",
                          "Cantidad": r["min_bolsa"].loc[prod, x] * L, "Costo (S/)": r["cif"].loc[prod, x] * L})
        filas.append({"Elemento": "Total CIF", "Detalle": "", "Cantidad": None, "Costo (S/)": res.loc[prod, "CIF"] * L})
        filas.append({"Elemento": f"COSTO DE FABRICACIÓN POR {s(L, 0)} BOLSAS", "Detalle": "", "Cantidad": None,
                      "Costo (S/)": res.loc[prod, "Costo de fabricación"] * L})
        filas.append({"Elemento": "Costo por bolsa", "Detalle": f"÷ {s(L, 0)}", "Cantidad": None,
                      "Costo (S/)": res.loc[prod, "Costo de fabricación"]})
        tarjeta = pd.DataFrame(filas)

        def _sec(f):
            if f["Elemento"].isupper() and pd.isna(f["Costo (S/)"]):
                return ["background-color: #F4F8F5; color: #1F5A43; font-weight: bold"] * len(f)
            return [""] * len(f)
        sty = tarjeta.style.format({"Cantidad": "{:,.4f}", "Costo (S/)": "{:,.2f}"}, na_rep="")
        st.dataframe(estilo(sty.apply(_sec, axis=1), tarjeta), hide_index=True)
        st.caption("En materiales, la cantidad está en la unidad de compra; en MOD y CIF, en minutos reales.")
        st.subheader(f"Costeo por procesos (costo acumulado por {s(L, 0)} bolsas)")
        acu = r["acumulado"][r["acumulado"]["Producto"] == prod].drop(columns="Producto").copy()
        for col in ["Recibe", "Materiales", "MOD", "CIF", "Acumulado"]:
            acu[col] = acu[col] * L
        tabla(acu)
        st.subheader("Resumen de los tres productos")
        tabla(res.rename_axis("Producto").reset_index(), d=3)

    # ---------- 7. PRECIO Y RENTABILIDAD ----------
    with z_rent:
        rent = r["rent"]
        ventas, utilidad = rent["Ventas del mes"].sum(), rent["Utilidad bruta del mes"].sum()
        mejor = rent["Margen (%)"].idxmax()
        tarjetas([("Ventas del mes (sin IGV)", f"S/ {s(ventas)}", "precio × bolsas", VERDE),
                  ("Utilidad bruta del mes", f"S/ {s(utilidad)}", "ventas − costo de fabricación", NARANJA),
                  ("Margen bruto promedio", f"{s(utilidad / ventas * 100 if ventas else 0, 1)} %", "sobre ventas", COLORES["CIF"]),
                  ("Producto más rentable", mejor, f"margen {s(rent.loc[mejor, 'Margen (%)'], 1)} %", "#2E9E5B")])
        tabla(rent.rename_axis("Producto").reset_index(), d=3)
        largo = pd.DataFrame({"Producto": PRODUCTOS * 2,
                              "Parte": ["Costo de fabricación"] * 3 + ["Margen bruto"] * 3,
                              "S/ por bolsa": list(rent["Costo de fabricación"]) + list(rent["Margen por bolsa"])})
        fig_r = px.bar(largo, x="Producto", y="S/ por bolsa", color="Parte", title="Precio = costo + margen (S/ por bolsa)",
                       color_discrete_map={"Costo de fabricación": VERDE, "Margen bruto": NARANJA},
                       text=largo["S/ por bolsa"].map(lambda x: f"{x:,.2f}"))
        fig_r.update_layout(xaxis_title="", legend_title="", height=380)
        st.plotly_chart(fig_r)
        st.caption("Margen bruto: aún no descuenta gastos de administración y ventas. Los precios son un SUPUESTO editable.")

    # ---------- ÓRDENES ----------
    with z_op:
        ords = caso["ordenes"].dropna(subset=["Producto"])
        ords = ords[ords["Producto"].isin(PRODUCTOS)]
        if ords.empty:
            st.info("Registra una orden.")
        else:
            elegida = st.selectbox("Orden", list(ords["Orden"].astype(str)))
            o = ords[ords["Orden"].astype(str) == elegida].iloc[0]
            despacho, costos = orden_mrp(r, o["Producto"], numero(o["Bolsas"]))
            st.subheader(f"Despacho de materiales para {elegida} ({s(numero(o['Bolsas']), 0)} bolsas de {o['Producto']})")
            tabla(despacho[["Proceso", "Insumo", "Unidad", "Cantidad a despachar", "Costo (S/)"]], d=3)
            st.subheader("Hoja de costos de la orden (S/)")
            tot = pd.DataFrame([{"Proceso": "TOTAL", **costos.sum(numeric_only=True).to_dict()}])
            tabla(pd.concat([costos, tot], ignore_index=True))
            margen = P["margen"]
            unit = costos["Total"].sum() / max(numero(o["Bolsas"]), 1)
            st.markdown(f"Costo por bolsa S/ {s(unit, 3)} → precio sin IGV **S/ {s(unit / (1 - margen / 100), 3)}** · "
                        f"con IGV **S/ {s(unit / (1 - margen / 100) * (1 + P['igv'] / 100), 3)}**")

    # ---------- ESCENARIOS ----------
    with t_esc:
        que_hace("Mueve los controles para responder «¿qué pasa si…?». Los datos guardados no cambian.")
        c = st.columns(5)
        e = dict(bolsas=c[0].slider("Bolsas al mes (%)", -50, 100, 0, 5),
                 precios=c[1].slider("Precios de materiales (%)", -30, 50, 0, 5),
                 recibos=c[2].slider("Costos de la planta (%)", -30, 50, 0, 5),
                 sueldo=c[3].slider("Sueldo de MOD (%)", -20, 50, 0, 5),
                 eficiencia=c[4].slider("Eficiencia (puntos)", -30, 10, 0, 1))
        r2 = calcular(escenario(caso, **e))
        comp = pd.DataFrame({"Actual (S/ por 100)": res["Costo de fabricación"] * L,
                             "Escenario (S/ por 100)": r2["resumen"]["Costo de fabricación"] * L})
        comp["Variación (S/)"] = comp["Escenario (S/ por 100)"] - comp["Actual (S/ por 100)"]
        comp["Variación (%)"] = comp["Variación (S/)"] / comp["Actual (S/ por 100)"] * 100
        tabla(comp.rename_axis("Producto").reset_index(), d=2)

    # ---------- BITÁCORA ----------
    with z_bit:
        st.subheader("Bitácora de fórmulas")
        st.markdown(FORMULAS)


FORMULAS = """
| N° | Concepto | Fórmula |
|---|---|---|
| 1 | Materiales por 100 bolsas | cantidad por 100 bolsas (unidad de compra) × (1 + merma) × precio sin IGV |
| 2 | Precio sin IGV | precio con IGV ÷ (1 + IGV) |
| 3 | Cargas sociales | sueldo × ratio de cargas sociales (mínimo 70 %) |
| 4 | Costo de un operario | sueldo × (1 + ratio) |
| 5 | Minutos al mes | 30/7 semanas × 48 h × 60 min = 12,342.86 |
| 6 | Tasa MOD | costo de un operario ÷ minutos al mes |
| 7 | Tiempo real por 100 bolsas | tiempo de ciclo ÷ eficiencia (90 %) ÷ (1 − ausentismo 5 %) |
| 8 | MOD por 100 bolsas | minutos reales × tasa MOD |
| 9 | Ratio de distribución | consumo del departamento ÷ consumo total (la fila suma 1) |
| 10 | MOI en el 1er nivel | sueldo × (1 + ratio) × reparto (almacenero 0.5 y 0.5) |
| 11 | Depreciación mensual | valor de compra ÷ vida útil (5 años) ÷ 12 |
| 12 | CIF 1er nivel | costo mensual × ratio; MOI y depreciación directo a su área |
| 13 | CIF 2do nivel (directo) | total del auxiliar × inductor del proceso ÷ Σ inductores de los productivos |
| 14 | CIF consolidado del proceso | CIF de 1er nivel + lo recibido de los auxiliares |
| 15 | Tasa CIF del proceso | CIF consolidado ÷ (operarios del proceso × minutos al mes) |
| 16 | CIF por 100 bolsas | Σ minutos reales en cada proceso × tasa de ese proceso |
| 17 | Costo de fabricación | materiales + MOD + CIF (por 100 bolsas; ÷ 100 = por bolsa) |
| 18 | CIF no aplicado | CIF del mes − CIF aplicado a la producción (capacidad no usada) |
| 19 | Margen bruto por bolsa | precio de venta sin IGV − costo de fabricación |
| 20 | Precio con margen deseado | costo de fabricación ÷ (1 − margen deseado) |
| 21 | Cuello de botella | proceso con el menor cociente minutos disponibles ÷ minutos requeridos |

**Referencias:** Hansen, D. R., & Mowen, M. M. (2007). *Administración de costos: Contabilidad y control* (5.ª ed.).
Thomson. · Horngren, C. T., Datar, S. M., & Rajan, M. V. (2012). *Contabilidad de costos: Un enfoque gerencial*
(14.ª ed.). Pearson. · Menoscal-Chichanda, M. A., Cisneros-Pérez, N. I., & Loor-Zambrano, H. Y. (2024).
Contribución a la mejora del proceso de producción de chifle ecuatoriano utilizando el Método Kanban.
*Ingeniería Industrial, 45*(1). · Polimeni, R. S., Fabozzi, F. J., & Adelberg, A. H. (1994). *Contabilidad de costos*
(3.ª ed.). McGraw-Hill.
"""


def lectura(r):
    res, t = r["resumen"], r["tasas"]
    caro, barato = res["Costo de fabricación"].idxmax(), res["Costo de fabricación"].idxmin()
    mat = res["Materiales del mes"].sum() / res["Costo de fabricación del mes"].sum() * 100
    mayor = r["cif_proceso"].idxmax()
    aux = r["saldo_aux"].sum() / r["cif_planta"] * 100 if r["cif_planta"] else 0
    return "\n".join([
        f"- **{caro}** es el producto más caro (S/ {s(res.loc[caro, 'Costo de fabricación'], 3)} por bolsa) y "
        f"**{barato}** el más barato (S/ {s(res.loc[barato, 'Costo de fabricación'], 3)}).",
        f"- Los materiales son el **{s(mat, 1)} %** del costo de fabricación.",
        f"- **{NOMBRE[mayor]}** concentra el {s(r['cif_proceso'][mayor] / r['cif_proceso'].sum() * 100, 1)} % del CIF "
        f"(tasa S/ {s(t.loc[mayor, 'Tasa (S/ por minuto)'], 4)} por minuto).",
        f"- Los auxiliares suman el **{s(aux, 1)} %** del CIF antes de repartirse; sus inductores de 2do nivel "
        "deciden qué proceso lo paga.",
        f"- Los operarios usan el **{s(r['uso_total'], 1)} %** de sus minutos disponibles; el cuello de botella "
        f"es **{NOMBRE[r['cuello']['proceso']]}**.",
        f"- Con los precios actuales, **{r['rent']['Margen (%)'].idxmax()}** deja el mayor margen bruto "
        f"({s(r['rent']['Margen (%)'].max(), 1)} %).",
    ])


main()
