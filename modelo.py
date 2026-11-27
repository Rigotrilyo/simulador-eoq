import math
import random
from bisect import bisect_left
from statistics import NormalDist

import pandas as pd


CIUDADES = ["CDMX", "Guadalajara", "Monterrey"]
DIAS_ANIO = 365


def preparar_historial(archivo):
    datos = pd.read_excel(archivo, sheet_name="Demanda simulada")
    campos = ["Fecha del pedido", "Ubicación", "Cantidad demandada"]
    if not set(campos).issubset(datos.columns) or datos.empty:
        raise ValueError("El archivo debe incluir las tres columnas de la actividad y datos.")
    if datos[campos].isna().any().any():
        raise ValueError("Hay registros incompletos en el Excel.")
    datos["Fecha del pedido"] = pd.to_datetime(datos["Fecha del pedido"]).dt.normalize()
    datos["Ubicación"] = datos["Ubicación"].str.strip().replace({"Ciudad de México": "CDMX"})
    cantidad = pd.to_numeric(datos["Cantidad demandada"], errors="raise")
    if not cantidad.map(math.isfinite).all() or (cantidad < 0).any() or (cantidad % 1 != 0).any():
        raise ValueError("Las cantidades deben ser enteros no negativos.")
    datos["Cantidad demandada"] = cantidad.astype(int)
    diario = datos.groupby(["Fecha del pedido", "Ubicación"])["Cantidad demandada"].sum().unstack(fill_value=0)
    if not set(CIUDADES).issubset(diario.columns):
        raise ValueError("El Excel debe contener CDMX, Guadalajara y Monterrey.")
    fechas = pd.date_range(diario.index.min(), diario.index.max(), freq="D")
    if len(fechas) < 2:
        raise ValueError("Se requieren al menos dos días de historial.")
    historial = diario.reindex(fechas, fill_value=0)[CIUDADES].astype(int)
    historial.index.name = "Fecha"
    return historial


def tabla_frecuencias(datos):
    frecuencia = datos.value_counts().sort_index()
    tabla = pd.DataFrame({"Demanda": frecuencia.index, "Frecuencia absoluta": frecuencia.values})
    tabla["Frecuencia relativa"] = tabla["Frecuencia absoluta"] / len(datos)
    tabla["Frecuencia acumulada"] = tabla["Frecuencia absoluta"].cumsum()
    tabla["Frecuencia relativa acumulada"] = tabla["Frecuencia acumulada"] / len(datos)
    return tabla


def estadisticas(historial):
    return pd.DataFrame({
        "Media diaria": historial.mean(),
        "Desviación estándar diaria": historial.std(ddof=1),
        "Mínimo": historial.min(), "Máximo": historial.max(),
        "Demanda observada": historial.sum(),
        "Demanda anual estimada": historial.mean() * DIAS_ANIO,
        "Días sin demanda": historial.eq(0).sum()
    })


def calcular_parametros(datos, K, H, L, servicio):
    if K <= 0 or H <= 0 or L < 1 or not 0.5 <= servicio < 1:
        raise ValueError("Revisa costos, plazo y nivel de servicio.")
    media = datos.mean()
    D = media * DIAS_ANIO
    z = NormalDist().inv_cdf(servicio)
    q = math.sqrt(2 * D * K / H)
    ss = math.ceil(z * datos.std(ddof=1) * math.sqrt(L))
    return {"Q": math.ceil(q), "SS": ss, "ROP": math.ceil(media * L + ss)}


def generar_demanda(tabla, n, semilla):
    # La demanda se genera una sola vez para cada ciudad.
    rng = random.Random(semilla)
    valores = tabla["Demanda"].tolist()
    acumuladas = tabla["Frecuencia relativa acumulada"].tolist()
    acumuladas[-1] = 1.0
    aleatorios = [rng.random() for _ in range(n)]
    demandas = [int(valores[bisect_left(acumuladas, u)]) for u in aleatorios]
    return pd.DataFrame({"Día": range(1, n + 1), "Aleatorio": aleatorios, "Demanda": demandas})


def simular(demanda_simulada, politica, condiciones):
    # Recepciones al inicio, atención de pendientes y demanda del día, reorden al cierre.
    # Una orden de tamaño Q como máximo por día, igual que el notebook original.
    q, rop = politica["Q"], politica["ROP"]
    L = condiciones["L"]
    inventario = condiciones["Inicial"]
    pendiente = 0
    en_transito = 0
    llegadas = {}
    registros = []
    for dia, u, demanda in demanda_simulada.itertuples(index=False, name=None):
        inicial = inventario
        recepcion = llegadas.pop(dia, 0)
        en_transito -= recepcion
        inventario += recepcion

        atendido_pendiente = min(inventario, pendiente)
        inventario -= atendido_pendiente
        pendiente -= atendido_pendiente
        atendido = min(inventario, demanda)
        inventario -= atendido
        faltante = demanda - atendido
        pendiente += faltante

        posicion = inventario + en_transito - pendiente
        pedido = q if q > 0 and posicion <= rop else 0
        fecha_recepcion = dia + L if pedido else None
        if pedido:
            llegadas[fecha_recepcion] = llegadas.get(fecha_recepcion, 0) + pedido
            en_transito += pedido

        registros.append({
            "Día": dia, "Aleatorio": u, "Demanda": demanda,
            "Inventario inicial": inicial, "Recepción": recepcion,
            "Pendientes atendidos": atendido_pendiente,
            "Demanda atendida inmediatamente": atendido, "Faltante del día": faltante,
            "Inventario final": inventario, "Demanda pendiente": pendiente,
            "Posición antes del pedido": posicion, "Pedido emitido": pedido,
            "Día de recepción esperado": fecha_recepcion,
            "Pedidos en tránsito": en_transito,
            "Posición final": inventario + en_transito - pendiente
        })

    registro = pd.DataFrame(registros)
    total = registro["Demanda"].sum()
    faltantes = registro["Faltante del día"].sum()
    pedidos = registro["Pedido emitido"].gt(0).sum()
    c_ordenar = pedidos * condiciones["K"]
    c_mantener = registro["Inventario final"].sum() * condiciones["H"] / DIAS_ANIO
    # Se cobra cada unidad nueva no atendida inmediatamente una vez.
    c_faltantes = faltantes * condiciones["F"]
    resumen = {
        "Costo total": c_ordenar + c_mantener + c_faltantes,
        "Costo de ordenar": c_ordenar, "Costo de mantener": c_mantener,
        "Costo de faltantes": c_faltantes, "Número de pedidos": pedidos,
        "Unidades pedidas": registro["Pedido emitido"].sum(),
        "Inventario promedio": registro["Inventario final"].mean(),
        "Inventario mínimo": registro["Inventario final"].min(),
        "Demanda total": total, "Demanda media": total / len(registro),
        "Nivel de servicio (%)": 100 * (1 - faltantes / total) if total else float("nan"),
        "Unidades no atendidas inmediatamente": faltantes,
        "Días con faltantes": registro["Faltante del día"].gt(0).sum(),
        "Demanda pendiente final": pendiente, "Inventario final": inventario,
        "Unidades en tránsito al final": en_transito
    }
    return registro, resumen


def comparar_politicas(historial, n, servicio, condiciones, propuestas, semilla=5):
    resultados = {}
    for i, ciudad in enumerate(CIUDADES):
        datos = historial[ciudad]
        c = condiciones[ciudad]
        tabla = tabla_frecuencias(datos)
        demanda = generar_demanda(tabla, n, semilla + i)
        eoq = calcular_parametros(datos, c["K"], c["H"], c["L"], servicio)
        usuario = propuestas[ciudad].copy()
        if usuario["ROP"] is None:
            usuario["ROP"] = math.ceil(datos.mean() * c["L"] + usuario["SS"])
        reg_eoq, ind_eoq = simular(demanda, eoq, c)
        reg_usuario, ind_usuario = simular(demanda, usuario, c)
        resultados[ciudad] = {
            "frecuencias": tabla, "demanda": demanda,
            "Modelo EOQ": {"parametros": eoq, "registro": reg_eoq, "indicadores": ind_eoq},
            "Usuario": {"parametros": usuario, "registro": reg_usuario, "indicadores": ind_usuario}
        }
    return resultados
