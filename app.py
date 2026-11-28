import hashlib
import matplotlib.pyplot as plt
import pandas as pd
import streamlit as st

from modelo import CIUDADES, preparar_historial, estadisticas, calcular_parametros, comparar_politicas


st.set_page_config(page_title="Simulación de inventarios EOQ", layout="wide")
st.title("Simulación de inventarios EOQ")
st.write("Compara una política de abastecimiento propuesta con la calculada por el modelo, utilizando la misma demanda Monte Carlo.")

archivo = st.file_uploader("Cargar historial de demanda", type=["xlsx"])
if archivo is None:
    st.info("Carga el Excel de demanda de las tres ubicaciones para comenzar.")
    st.stop()

try:
    historial = preparar_historial(archivo)
except (ValueError, KeyError, TypeError) as error:
    st.error(str(error))
    st.stop()

clave_archivo = hashlib.sha256(archivo.getvalue()).hexdigest()
if st.session_state.get("archivo_resultados") != clave_archivo:
    st.session_state.pop("resultados", None)
    st.session_state["archivo_resultados"] = clave_archivo

st.caption(f"Historial: {len(historial)} días ({historial.index.min():%d/%m/%Y} – {historial.index.max():%d/%m/%Y}). La demanda anual se estima a 365 días. Días sin pedidos dentro del periodo = demanda cero.")
with st.expander("Historial y estadísticas de demanda"):
    st.dataframe(estadisticas(historial).round(3))
    st.dataframe(historial)

semilla = 5
condiciones = {}
propuestas = {}

with st.form("parametros"):
    st.subheader("Configuración general")
    col_a, col_b = st.columns(2)
    n = col_a.number_input("Días a simular", min_value=1, max_value=3650, value=365)
    servicio = col_b.slider("Nivel de servicio objetivo (%)", 50.0, 99.9, 95.0, step=0.1) / 100
    st.caption("El porcentaje objetivo se utiliza para calcular el inventario de seguridad. El servicio obtenido se mide después de simular.")

    for i, ciudad in enumerate(CIUDADES):
        referencia = calcular_parametros(historial[ciudad], 300, 36, 3, 0.95)
        with st.expander(f"Parámetros de {ciudad}", expanded=(i == 0)):
            c1, c2 = st.columns(2)
            with c1:
                st.markdown("**Condiciones de operación**")
                inicial = st.number_input("Inventario inicial", min_value=0, value=[400, 300, 200][i], key=f"inv_{ciudad}")
                K = st.number_input("Costo por pedido ($)", min_value=0.01, value=300.0, key=f"K_{ciudad}")
                H = st.number_input("Costo anual de mantener una unidad ($)", min_value=0.01, value=36.0, key=f"H_{ciudad}")
                L = st.number_input("Tiempo de entrega (días)", min_value=1, value=3, key=f"L_{ciudad}")
                F = st.number_input("Costo por unidad no atendida inmediatamente ($)", min_value=0.0, value=80.0, key=f"F_{ciudad}")
            with c2:
                st.markdown("**Política propuesta por el usuario**")
                q = st.number_input("Cantidad de pedido (unidades)", min_value=1, value=max(referencia["Q"], 1), key=f"Q_{ciudad}")
                ss = st.number_input("Inventario de seguridad (unidades)", min_value=0, value=referencia["SS"], key=f"SS_{ciudad}")
                modo = st.radio("Punto de reorden", ["Calcular a partir de SS", "Definir manualmente"], key=f"modo_{ciudad}")
                rop = st.number_input("ROP propuesto (si eliges manual)", min_value=0, value=referencia["ROP"], key=f"ROP_{ciudad}")
                st.caption("Si defines el ROP manualmente, SS queda como referencia; el ROP controla cuándo se ordena.")
            condiciones[ciudad] = {"Inicial": inicial, "K": K, "H": H, "L": L, "F": F}
            propuestas[ciudad] = {"Q": q, "SS": ss, "ROP": rop if modo == "Definir manualmente" else None}

    ejecutar = st.form_submit_button("Ejecutar y comparar políticas", type="primary")

if ejecutar:
    with st.spinner("Simulando ambas políticas..."):
        st.session_state["resultados"] = comparar_politicas(historial, n, servicio, condiciones, propuestas, semilla)
    st.session_state["configuracion"] = pd.DataFrame(condiciones).T
    st.session_state["horizonte"] = n
    st.session_state["objetivo"] = servicio * 100

if "resultados" not in st.session_state:
    st.stop()

resultados = st.session_state["resultados"]
st.success(f"Comparación completada: {st.session_state['horizonte']} días. Ambas políticas recibieron exactamente la misma demanda por ciudad.")
st.caption(f"Nivel objetivo: {st.session_state['objetivo']:.1f} %. Sin pedidos iniciales en tránsito. Se atiende primero la demanda pendiente; se permite un pedido por día de Q unidades. Los costos son del horizonte completo.")
with st.expander("Configuración utilizada en estos resultados"):
    st.dataframe(st.session_state["configuracion"])

politicas = ["Modelo EOQ", "Usuario"]
filas = []
for ciudad in CIUDADES:
    for politica in politicas:
        filas.append({"Ciudad": ciudad, "Política": politica, **resultados[ciudad][politica]["indicadores"]})
resumen = pd.DataFrame(filas)
st.header("Comparación de desempeño")
st.dataframe(resumen.round(3), hide_index=True)
cols = st.columns(3)
for col, indicador in zip(cols, ["Costo total", "Nivel de servicio (%)", "Unidades no atendidas inmediatamente"]):
    col.markdown(f"**{indicador}**")
    col.bar_chart(resumen.pivot(index="Ciudad", columns="Política", values=indicador))

st.download_button("Descargar comparación CSV", resumen.to_csv(index=False).encode("utf-8-sig"), file_name="comparacion_politicas.csv", mime="text/csv")

st.header("Resultados por ciudad")
for ciudad, pestana in zip(CIUDADES, st.tabs(CIUDADES)):
    with pestana:
        r = resultados[ciudad]
        nombre_sistema= (
            "Mejor Monte Carlo"
            if "Mejor Monte Carlo" in r
            else "Modelo EOQ"
        )
        sistema=r[nombre_sistema]
        usuario=r["Usuario"]
        st.subheader(f"Tu propuesta frente al sistema: {nombre_sistema}")
        comparacion=pd.DataFrame({
            "Tu propuesta": {
                "Q (unidades)": usuario["parametros"]["Q"],
                "SS (unidades)": usuario["parametros"]["SS"],
                "ROP (unidades)": usuario["parametros"]["ROP"],
                "Costo total ($)": usuario["indicadores"]["Costo total"],
                "Servicio (%)": usuario["indicadores"]["Nivel de servicio (%)"],
            },
            "Sistema": {
                "Q (unidades)": sistema["parametros"]["Q"],
                "SS (unidades)": sistema["parametros"]["SS"],
                "ROP (unidades)": sistema["parametros"]["ROP"],
                "Costo total ($)": sistema["indicadores"]["Costo total"],
                "Servicio (%)": sistema["indicadores"]["Nivel de servicio (%)"],
            },
        })
        comparacion["Sistema - usuario"] = (
            comparacion["Sistema"] - comparacion["Tu propuesta"]
        )
        st.dataframe(comparacion.round(2))
        ahorro=(
            usuario["indicadores"]["Costo total"]
            - sistema["indicadores"]["Costo total"]
        )
        st.metric("Ahorro del sistema frente a tu propuesta", f"${ahorro:,.2f}")
        st.caption(
            "Ahorro positivo. El sistema costó menos."
            "Ahorro negativo: tu propuesta costó menos"
            "La diferencia de servicio se expresa en puntos porcentuales"
        )

        st.subheader("Evolución del inventario")
        fig, ejes = plt.subplots(2, 1, figsize=(10, 6), sharex=True)
        for eje, politica in zip(ejes, politicas):
            registro = r[politica]["registro"]
            p = r[politica]["parametros"]
            ordenes = registro[registro["Pedido emitido"] > 0]
            entregas = registro[registro["Recepción"] > 0]
            eje.plot(registro["Día"], registro["Inventario final"], label="Inventario final", color="steelblue")
            eje.axhline(p["ROP"], color="darkorange", linestyle="--", label="ROP")
            eje.axhline(p["SS"], color="green", linestyle=":", label="SS")
            eje.scatter(ordenes["Día"], ordenes["Inventario final"], marker="o", s=16, color="red", label="Emisión")
            eje.scatter(entregas["Día"], entregas["Inventario final"], marker="x", s=24, color="green", label="Recepción")
            eje.set_title(politica)
            eje.set_ylabel("Unidades")
            eje.legend(loc="upper right", ncol=3, fontsize=8)
            eje.grid(alpha=0.2)
        ejes[-1].set_xlabel("Día")
        fig.tight_layout()
        st.pyplot(fig)
        plt.close(fig)

        for politica in politicas:
            with st.expander(f"Registro diario: {politica}"):
                registro = r[politica]["registro"]
                st.dataframe(registro, hide_index=True)
                st.download_button("Descargar registro", registro.to_csv(index=False).encode("utf-8-sig"),
                                   file_name=f"{ciudad}_{politica}.csv", mime="text/csv", key=f"csv_{ciudad}_{politica}")
