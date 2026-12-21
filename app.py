import io
from dataclasses import replace
from datetime import date

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import modelo as m
from modelo import NUESTRO, CHILENO, Params, Trato

st.set_page_config(page_title="Camiones: estrategia y sociedad", page_icon="🚚", layout="wide")
AZUL, NARANJA, GRIS = "#257de0", "#f47230", "#8a8a8a"
MESES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]


# ---------- formato ----------
def num(x, d=0):
    return f"{x:,.{d}f}".replace(",", "_").replace(".", ",").replace("_", ".")


def usd(x):
    return "s/d" if x is None else f"{'-' if x < 0 else ''}USD {num(abs(x))}"


def pct(x, d=1):
    return "s/d" if x is None or (isinstance(x, float) and np.isnan(x)) else f"{num(x * 100, d)}%"


def mes(t):
    return "no recupera" if t is None else f"{MESES[t % 12]} {2027 + t // 12}"


def esc(s):
    return s.replace("$", "\\$")


def linea(fig, titulo_y, alto=360):
    fig.update_layout(height=alto, margin=dict(l=10, r=10, t=30, b=10), hovermode="x unified",
                      separators=",.", yaxis_title=titulo_y,
                      legend=dict(orientation="h", y=1.12, x=0))
    return fig


# ---------- barra lateral ----------
with st.sidebar:
    st.header("Datos")
    tc = st.number_input("Tipo de cambio (ARS por USD)", 100.0, 100_000.0, 1600.0, 50.0)
    with st.expander("Camión", expanded=True):
        precio = st.number_input("Precio por camión, sin IVA (USD)", 10_000.0, 1e6, 170_000.0, 5_000.0)
        tolva = st.number_input("Tolva 18 m³, incluida en el precio (USD)", 0.0, precio, min(39_000.0, precio), 1_000.0)
        vr_t = st.slider("Valor residual de la tolva (%)", 0, 100, 70) / 100
        vr_r = st.slider("Valor residual del resto del camión (%)", 0, 100, 30) / 100
        vida = st.number_input("Vida útil (años)", 1, 20, 10)
        castigo = st.slider("Descuento por vender usado antes de tiempo (%)", 0, 60, 25,
                            help="Se aplica completo a un camión nuevo y baja a cero al final de la vida útil.") / 100
        iva_c = st.selectbox("IVA de compra", [21.0, 10.5, 0.0], format_func=lambda x: f"{num(x, 1)}%",
                             help="Confirmar la alícuota con el contador. Afecta el capital que hay que poner al inicio.") / 100
    with st.expander("Costos e impuestos"):
        seguro = st.number_input("Seguro anual (% del valor)", 0.0, 15.0, 2.5, 0.5) / 100
        admin = st.number_input("Administración y rastreo (USD/mes)", 0.0, 1e5, 4_000.0, 500.0)
        puesta = st.number_input("Puesta en marcha (USD)", 0.0, 1e6, 20_000.0, 5_000.0)
        traslado = st.number_input("Traslado y habilitación por contrato (USD/camión)", 0.0, 50_000.0, 1_500.0, 250.0)
        imp = st.number_input("Ingresos brutos + débitos y créditos (% del canon)", 0.0, 15.0, 4.5, 0.5) / 100
        cobro = st.slider("Demora de cobro (meses)", 0, 6, 2)
        rimi = st.toggle("Amortización acelerada RIMI (2 cuotas)", False)
    with st.expander("Canon en pesos"):
        pp = st.slider("Parte del canon en pesos sin ajuste (%)", 0, 100, 0) / 100
        dev = st.number_input("Devaluación mensual esperada (%)", 0.0, 30.0, 1.5, 0.5) / 100
    with st.expander("Inversor chileno", expanded=True):
        r_inv = st.slider("Tasa de descuento del inversor (% anual, USD)", 5, 35, 15) / 100
        tir_min = st.slider("TIR mínima que exige (%)", 5, 40, 15) / 100
        demora = st.slider("Meses que tardaría en conseguir un contrato solo", 0, 36, 13)
        prob_s = st.slider("Probabilidad de que lo consiga solo (%)", 0, 100, 50) / 100
    with st.expander("Ustedes"):
        r_loc = st.slider("Tasa de descuento de ustedes (% anual, USD)", 5, 50, 20) / 100
        poder = st.slider("Poder de negociación de ustedes (%)", 10, 90, 50) / 100
        alt = st.slider("Comisión que les pagaría otro inversor (% del canon)", 0, 20, 0,
                        help="Su alternativa si no cierran con los chilenos. Una oferta real de otro inversor mejora el reparto.") / 100
        parte = st.slider("Tu parte dentro de lo que reciben vos y tu socio (%)", 0, 100, 50) / 100

st.title("Alquiler de camiones: estrategia y sociedad con el inversor chileno")

# ---------- contratos ----------
st.subheader("Contrato con la petrolera")
c1, c2, c3, c4 = st.columns(4)
canon_pet = c1.number_input("Canon (USD por camión y mes)", 1.0, 1e6, 11_000.0, 250.0)
cam_pet = c2.number_input("Camiones", 1, 500, 15)
mes_pet = c3.number_input("Meses", 1, 120, 12)
ini_pet = c4.date_input("Inicio", date(2027, 2, 1), min_value=date(2027, 2, 1), max_value=date(2036, 12, 1), format="DD/MM/YYYY")
st.caption(esc(f"Factura USD {num(canon_pet * cam_pet)} por mes ($ {num(canon_pet * cam_pet * tc / 1e6)} millones) y "
               f"{usd(canon_pet * cam_pet * mes_pet)} en todo el contrato, sin IVA. El precio del camión se cambia en la barra lateral."))

st.subheader("Otros contratos")
st.write("Agregá una fila por contrato, con su canon y el precio de sus equipos. Sólo se usan las filas con **Incluir** marcado.")
if "otros0" not in st.session_state:
    st.session_state.otros0 = pd.DataFrame([
        dict(Incluir=True, Contrato="Minería (misma flota)", Origen=NUESTRO, Camiones=15, Inicio=date(2028, 4, 1), Meses=36, Canon=8000.0, Precio=170_000.0, Tolva=39_000.0, Prob=60),
        dict(Incluir=False, Contrato="Minería 2 (equipos nuevos)", Origen=NUESTRO, Camiones=10, Inicio=date(2027, 10, 1), Meses=36, Canon=8000.0, Precio=170_000.0, Tolva=39_000.0, Prob=40),
        dict(Incluir=False, Contrato="Contrato de los chilenos", Origen=CHILENO, Camiones=10, Inicio=date(2028, 7, 1), Meses=24, Canon=8000.0, Precio=170_000.0, Tolva=39_000.0, Prob=40),
    ])
tabla = st.data_editor(
    st.session_state.otros0, num_rows="dynamic", hide_index=True, width="stretch", key="editor",
    column_config={
        "Incluir": st.column_config.CheckboxColumn(default=True, width=85),
        "Contrato": st.column_config.TextColumn(width=175),
        "Origen": st.column_config.SelectboxColumn("Lo trae", options=[NUESTRO, CHILENO], default=NUESTRO, width=80),
        "Camiones": st.column_config.NumberColumn(min_value=1, max_value=500, step=1, default=10, width=105),
        "Inicio": st.column_config.DateColumn(format="MM/YYYY", min_value=date(2027, 2, 1), max_value=date(2036, 12, 1), default=date(2028, 1, 1), width=80),
        "Meses": st.column_config.NumberColumn(min_value=1, max_value=120, step=1, default=12, width=85),
        "Canon": st.column_config.NumberColumn("Canon USD", min_value=1.0, step=100.0, default=8000.0, width=110, help="Por camión y por mes."),
        "Precio": st.column_config.NumberColumn("Equipo USD", min_value=1000.0, step=1000.0, default=170_000.0, width=115,
                                                help="Por equipo, sin IVA, tolva incluida. Se usa sólo para los equipos que haya que comprar."),
        "Tolva": st.column_config.NumberColumn("Tolva USD", min_value=0.0, step=1000.0, default=39_000.0, width=105, help="Parte del precio que corresponde a la tolva."),
        "Prob": st.column_config.NumberColumn("Prob. %", min_value=0, max_value=100, default=50, width=85, help="Se usa sólo en la pestaña Riesgo."),
    })
st.caption("Los camiones que quedan libres pasan al contrato siguiente; sólo se compran los que falten, al precio de esa fila. "
           "Los canones de esta tabla son supuestos hasta que cargues los reales.")


def indice(d):
    d = pd.Timestamp(d)
    return (d.year - 2027) * 12 + d.month - 1


contratos = [dict(nombre="Petrolera", origen=NUESTRO, camiones=int(cam_pet), inicio=indice(ini_pet), meses=int(mes_pet),
                  canon=canon_pet, precio=precio, tolva=tolva, prob=1.0)]
for _, f in tabla.iterrows():
    if pd.isna(f["Incluir"]) or not bool(f["Incluir"]):
        continue
    if f[["Camiones", "Inicio", "Meses", "Canon", "Precio"]].isna().any():
        st.info("Hay una fila incompleta; no se tiene en cuenta hasta que la termines.")
        continue
    nombre = "Sin nombre" if pd.isna(f["Contrato"]) else str(f["Contrato"])
    tol = 0.0 if pd.isna(f["Tolva"]) else float(f["Tolva"])
    if tol > f["Precio"]:
        st.error(f"En «{nombre}» la tolva vale más que el equipo completo. Corregí la fila para incluirla.")
        continue
    contratos.append(dict(nombre=nombre, origen=f["Origen"] if f["Origen"] in (NUESTRO, CHILENO) else NUESTRO,
                          camiones=int(f["Camiones"]), inicio=indice(f["Inicio"]), meses=int(f["Meses"]),
                          canon=float(f["Canon"]), precio=float(f["Precio"]), tolva=tol,
                          prob=(0 if pd.isna(f["Prob"]) else f["Prob"]) / 100))
fin = max(c["inicio"] + c["meses"] for c in contratos) + cobro

p = Params(tc=tc, precio=precio, tolva=tolva, vr_tolva=vr_t, vr_resto=vr_r, vida=int(vida), castigo=castigo,
           contratos=contratos, venta_mes=fin, dias_cobro_meses=cobro, iva_compra=iva_c, seguro=seguro,
           admin=admin, puesta_marcha=puesta, traslado=traslado, imp_ingresos=imp,
           amort_acelerada=rimi, pct_pesos=pp, deval_mensual=dev)

# ---------- trato ----------
st.subheader("Trato que se evalúa")
c1, c2, c3, c4 = st.columns(4)
pn = c1.slider("% de ustedes, contratos propios", 0, 100, 50) / 100
pc = c2.slider("% de ustedes, contratos de ellos", 0, 100, 20) / 100
hon = c3.slider("Honorario mensual de ustedes (% del canon)", 0, 20, 5,
                help="Lo cobran todos los meses, aunque el inversor todavía no haya recuperado el capital.") / 100
tp = c4.slider("Tasa preferente del inversor (% anual)", 0, 25, 10,
               help="Rendimiento que el inversor cobra sobre su capital antes de repartir ganancias.") / 100
trato = Trato("Capital primero, después reparto", True, tp, hon, pn, pc)

pr, rp, k = m.evaluar(p, trato, r_loc, r_inv)
ng = m.negociacion(p, trato, r_inv, demora, prob_s, alt, poder, pr)
techo = m.pct_maximo(p, pr, trato, r_loc, r_inv, ng["d_inv"], tir_min)
opt = m.optimizar(p, pr, r_loc, r_inv, ng["d_inv"], tir_min, ng["excedente"], cesion=1 - poder)
opt_max = m.optimizar(p, pr, r_loc, r_inv, ng["d_inv"], tir_min, ng["excedente"], cesion=0.0, tope_hon=0.10)
pet = m.solo_petrolero(p)
k_pet = m.evaluar(pet, trato, r_loc, r_inv)[2]
acepta = m.inversor_acepta(k, ng["d_inv"], tir_min)

t1, t2, t3, t4, t5, t6 = st.tabs(["Resultado", "¿Qué % corresponde?", "Comparar tratos", "Proyecto", "Riesgo", "Armado de la sociedad"])

# ---------- 1 ----------
with t1:
    if acepta:
        st.success(f"**Este trato cierra.** El inversor gana {pct(k['tir_inv'])} anual en dólares, "
                   f"por encima del {pct(tir_min, 0)} que exige, y le conviene más que entrar solo.")
    else:
        motivo = (f"gana {pct(k['tir_inv'])} anual y exige {pct(tir_min, 0)}"
                  if k["tir_inv"] is None or k["tir_inv"] < tir_min else "le conviene más esperar y entrar solo")
        st.error(f"**Este trato no le cierra al inversor:** {motivo}.")
    a, b, c, d = st.columns(4)
    a.metric("Capital que pone el inversor", usd(k["exposicion"]), help="Máximo acumulado, con IVA y gastos iniciales.")
    b.metric("TIR del inversor", pct(k["tir_inv"]))
    c.metric("El inversor recupera el capital", mes(k["recupero"]))
    d.metric("Ganancia total del inversor", usd(k["total_inv"]))
    a, b, c, d = st.columns(4)
    a.metric("Total para ustedes", usd(k["total_loc"]))
    b.metric("Tu parte", usd(k["total_loc"] * parte))
    c.metric("Valor actual de tu parte", usd(k["van_loc"] * parte))
    d.metric("Primer cobro de ustedes", mes(k["primer_cobro"]) if k["primer_cobro"] is not None else "nunca")
    st.caption(esc(f"Capital en pesos: $ {num(k['exposicion'] * tc / 1e6)} millones. Tu parte en pesos: $ {num(k['total_loc'] * parte * tc / 1e6)} millones, al tipo de cambio cargado."))

    x = [f"{2027 + t // 12}-{t % 12 + 1:02d}-01" for t in range(len(rp["L"]))]
    fig = go.Figure()
    for y, n, col in ((rp["C"], "Inversor", NARANJA), (rp["L"], "Ustedes", AZUL)):
        fig.add_scatter(x=x, y=np.cumsum(y), name=n, line=dict(color=col, width=2), hovertemplate="USD %{y:,.0f}")
    fig.add_hline(y=0, line_color=GRIS, line_width=1)
    st.markdown("**Caja acumulada de cada parte**")
    st.plotly_chart(linea(fig, "USD"), width="stretch")
    st.caption("El salto final es la venta de la flota.")

    st.markdown("**Si después de la petrolera no aparece otro contrato**")
    st.write(esc(f"Se vende la flota en {mes(pet.venta_mes)} y el inversor termina con {usd(k_pet['total_inv'])} "
             f"(TIR {pct(k_pet['tir_inv'])}). Ustedes cobran {usd(k_pet['total_loc'])}."))

# ---------- 2 ----------
with t2:
    if ng["excedente"] <= 0:
        st.error("Con estos números el acuerdo no crea valor para repartir a la tasa del inversor. "
                 "Hace falta un canon más alto, más meses contratados o un camión más barato.")
    else:
        V = ng["V"]
        s_obj = ng["objetivo_loc"] / V
        st.markdown(f"### A ustedes les corresponde cerca del {pct(s_obj, 0)} del valor del negocio")
        st.write("Se calcula qué tendría cada parte sin acuerdo y se reparte lo que el acuerdo agrega, según el poder de negociación.")
        a, b, c, d = st.columns(4)
        a.metric("Valor total del negocio", usd(V), help="Valor actual neto a la tasa del inversor, después de devolver el capital.")
        b.metric("El inversor, solo", usd(ng["d_inv"]))
        c.metric("Ustedes, sin acuerdo", usd(ng["d_loc"]))
        d.metric("Lo que agrega el acuerdo", usd(ng["excedente"]))
        st.markdown("**Distintas formas de cobrar ese mismo valor**")
        filas = []
        for h in (0, .02, .03, .05, .08, .10):
            tr = replace(trato, honorario=h)
            q = m.pct_para_van(p, pr, tr, r_inv, ng["objetivo_loc"])
            sobra = q == 0.0
            mx = m.pct_maximo(p, pr, tr, r_loc, r_inv, ng["d_inv"], tir_min)
            filas.append({"Honorario (% del canon)": pct(h, 0),
                          "% de ganancias equilibrado": "no hace falta, el honorario ya lo cubre" if sobra else ("ni con 100% alcanza" if q is None else pct(q, 0)),
                          "% máximo que acepta el inversor": "ninguno" if mx is None else pct(mx, 0)})
        st.dataframe(pd.DataFrame(filas), hide_index=True, width="stretch")
        st.caption(f"Porcentajes sobre contratos propios, con tasa preferente del {pct(tp, 0)} y después de devolver el capital.")

        st.markdown("**Parte del valor para ustedes, según qué tan fácil le sea al inversor entrar solo**")
        ds, ps = [6, 9, 12, 15, 18, 24], [0.1, 0.25, 0.5, 0.75, 0.9]
        z = []
        for pb in ps:
            fila = []
            for de in ds:
                o = m.negociacion(p, trato, r_inv, de, pb, alt, poder, pr)
                fila.append(o["objetivo_loc"] / V * 100 if o["objetivo_loc"] is not None else np.nan)
            z.append(fila)
        zz = np.array(z)
        fig = go.Figure(go.Heatmap(z=zz, x=[f"{d} meses" for d in ds], y=[pct(q, 0) for q in ps],
                                   text=[[("" if np.isnan(v) else f"{v:.0f}%") for v in r] for r in z], texttemplate="%{text}",
                                   colorscale=[[0, "#cce3fd"], [1, "#257de0"]], showscale=False, xgap=2, ygap=2,
                                   textfont=dict(color="#191919"),
                                   hovertemplate="Demora %{x}, probabilidad %{y}: %{text}<extra></extra>"))
        fig.update_layout(height=320, margin=dict(l=10, r=10, t=10, b=10), xaxis_title="Demora del inversor si va solo",
                          yaxis_title="Probabilidad de lograrlo")
        fig.update_yaxes(type="category")
        st.plotly_chart(fig, width="stretch")
        st.caption("Cuanto más tarde y menos seguro sea que consigan un contrato solos, mayor es la parte de ustedes.")

# ---------- 3 ----------
with t3:
    opciones = [
        (Trato("50/50 directo, el inversor pone todo", False, 0, 0, .5, .5)),
        (Trato("50/50 después de devolver el capital", True, tp, 0, .5, .5)),
        replace(trato, nombre="El trato cargado arriba"),
        (Trato("Sólo comisión del 8% del canon", False, 0, .08, 0, 0)),
    ]
    if opt:
        o = opt[0][1]
        opciones.append(replace(o, nombre="Equilibrado"))
    if opt_max:
        om = opt_max[0][1]
        opciones.append(replace(om, nombre="Máximo que el inversor aceptaría"))
    filas, base = [], []
    for tr in opciones:
        q = m.evaluar(p, tr, r_loc, r_inv, pr)[2]
        q0 = m.evaluar(pet, tr, r_loc, r_inv)[2]
        filas.append({"Trato": tr.nombre, "TIR inversor": pct(q["tir_inv"]),
                      "¿El inversor acepta?": "Sí" if m.inversor_acepta(q, ng["d_inv"], tir_min) else "No",
                      "Total ustedes": usd(q["total_loc"]), "Valor actual ustedes": usd(q["van_loc"]),
                      "Primer cobro": mes(q["primer_cobro"]) if q["primer_cobro"] is not None else "nunca",
                      "Ustedes si no renueva": usd(q0["total_loc"]), "Inversor si no renueva": usd(q0["total_inv"])})
    st.dataframe(pd.DataFrame(filas), hide_index=True, width="stretch")
    def describir(tr):
        return (f"honorario del {pct(tr.honorario, 0)} del canon, tasa preferente del {pct(tr.tasa_pref, 0)} para el inversor, "
                f"y después {pct(tr.pct_nuestro, 0)} de las ganancias para ustedes en contratos propios y {pct(tr.pct_chileno, 0)} en contratos de ellos")
    if opt or opt_max:
        if opt_max:
            st.info(f"**Para abrir la negociación (máximo que el inversor aceptaría):** {describir(om)}.")
        if opt:
            st.success(f"**Para cerrar (equilibrado):** {describir(o)}.")
        st.caption("El máximo deja al inversor apenas mejor que solo. El equilibrado reparte lo que agrega el acuerdo según el poder de negociación.")
    else:
        st.warning("Ningún trato le alcanza al inversor con estos datos. Mirá el canon mínimo en la pestaña Proyecto.")

    cuales = "siguientes" if len(contratos) > 1 else "primero"
    quien = "de los contratos siguientes" if len(contratos) > 1 else "de la petrolera"
    st.markdown(f"**TIR del inversor según el canon {quien}**")
    xs = np.linspace(3000, 15000, 13)
    fig = go.Figure()
    for tr, n, col in ((opciones[1], "50/50 después de devolver el capital", AZUL), (opciones[3], "Sólo comisión 8%", NARANJA)):
        ys = []
        for c in xs:
            v = m.evaluar(m.con_canon(p, c, cuales), tr, r_loc, r_inv)[2]["tir_inv"]
            ys.append(None if v is None else v * 100)
        fig.add_scatter(x=xs, y=ys, name=n, line=dict(color=col, width=2), hovertemplate="%{y:.1f}%")
    fig.add_hline(y=tir_min * 100, line_color=GRIS, line_dash="dash", annotation_text="TIR mínima", annotation_position="top left")
    fig.update_xaxes(title=f"Canon por camión y mes {quien} (USD)", tickformat=",.0f")
    st.plotly_chart(linea(fig, "TIR anual %"), width="stretch")

# ---------- 4 ----------
with t4:
    res = m.residual_camion(p)
    a, b, c, d = st.columns(4)
    n_cam = pr["compras"].sum()
    a.metric("Camiones a comprar", num(n_cam))
    b.metric("Inversión en camiones", usd(pr["capex"].sum()))
    c.metric(f"Valor residual a {vida} años", usd(res), help="Por camión: tolva + resto.")
    d.metric("Pérdida de valor por año", usd((precio - res) / vida), help="Por camión.")
    st.markdown("**Equipos que se compran**")
    st.dataframe(pd.DataFrame([{"Mes de compra": mes(t), "Cantidad": num(q), "Precio por equipo": usd(pre), "Total sin IVA": usd(q * pre),
                                f"Valor residual a {vida} años": usd(m.residual_camion(p, pre, tol))} for t, q, pre, tol in pr["lotes"]]),
                 hide_index=True, width="stretch")

    def cm_txt(v):
        if v is None:
            return "no alcanza"
        return "llega con cualquier canon" if v == 0 else f"{usd(v)} (ARS {num(v * tc / 1e6, 1)} millones)"
    sit = [("Petrolera sola, el inversor no pierde", m.canon_minimo(pet, trato, r_loc, r_inv, 0.0001)),
           (f"Petrolera sola, el inversor gana {pct(tir_min, 0)}", m.canon_minimo(pet, trato, r_loc, r_inv, tir_min))]
    if len(contratos) > 1:
        sit.append((f"Contratos siguientes, con la petrolera a {usd(canon_pet)}, el inversor gana {pct(tir_min, 0)}",
                    m.canon_minimo(p, trato, r_loc, r_inv, tir_min, "siguientes")))
    st.markdown("**Canon mínimo por camión y mes, con el trato cargado**")
    st.dataframe(pd.DataFrame([{"Situación": a_, "Canon mínimo": cm_txt(v)} for a_, v in sit]), hide_index=True, width="stretch")

    ej = np.arange(len(pr["flujo"])) // 12 + 2027
    anual = pd.DataFrame({
        "Canon facturado": pr["facturado"], "Canon cobrado": pr["cobrado"], "Costos": -pr["opex"], "Compra de camiones": -pr["capex"],
        "IVA (pago y recupero)": pr["iva"], "Ganancias": -pr["impuesto"], "Venta de la flota": pr["venta"],
        "Flujo del proyecto": pr["flujo"], "Ustedes": rp["L"], "Inversor": rp["C"]}).groupby(ej).sum().T
    anual["Total"] = anual.sum(axis=1)
    anual.columns = [str(c) for c in anual.columns]
    st.markdown("**Flujo por año (USD)**")
    st.dataframe(anual.map(num), width="stretch")
    st.caption("Ustedes e Inversor ya tienen descontado el 7% sobre dividendos.")
    if pr["iva_perdido"] > 1:
        st.warning(f"Quedan {usd(pr['iva_perdido'])} de crédito de IVA sin recuperar al cierre.")

    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as w:
        anual.to_excel(w, sheet_name="Anual")
        pd.DataFrame({"Mes": [mes(t) for t in range(len(pr["flujo"]))],
                      **{q: pr[q] for q in ("flota", "alquilados", "facturado", "cobrado", "opex", "capex", "iva", "impuesto", "venta", "flujo")},
                      "ustedes": rp["L"], "inversor": rp["C"], "saldo_inversor": rp["saldo"]}).to_excel(w, sheet_name="Mensual", index=False)
        pd.DataFrame(filas).to_excel(w, sheet_name="Tratos", index=False)
        pd.DataFrame(contratos).to_excel(w, sheet_name="Contratos", index=False)
        pd.DataFrame([(a_, str(b_)) for a_, b_ in {**p.__dict__, **{f"trato_{x_}": y_ for x_, y_ in trato.__dict__.items()}}.items() if a_ != "contratos"],
                     columns=["Parámetro", "Valor"]).to_excel(w, sheet_name="Supuestos", index=False)
    st.download_button("Descargar Excel", buf.getvalue(), "camiones_resultados.xlsx")

# ---------- 5 ----------
with t5:
    if len(contratos) < 2:
        st.info("Agregá al menos un contrato posterior para simular si aparece o no.")
    a, b = st.columns(2)
    vol = a.slider("Variación del canon en contratos futuros (%)", 0, 40, 10) / 100
    dm = b.slider("Demora máxima en conseguirlos (meses)", 0, 18, 6)
    sims = m.simular(p, trato, r_loc, r_inv, n=400, vol_canon=vol, demora_max=dm)
    a, b, c = st.columns(3)
    a.metric("Probabilidad de que el inversor pierda plata", pct((sims[:, 4] < 0).mean(), 0))
    a2 = np.where(np.isnan(sims[:, 2]), -1, sims[:, 2])
    b.metric("Probabilidad de que llegue a su TIR mínima", pct((a2 >= tir_min).mean(), 0))
    c.metric("Ganancia media de ustedes", usd(sims[:, 3].mean()))
    tb = pd.DataFrame({"Escenario": ["Malo (1 de cada 10)", "Medio", "Bueno (1 de cada 10)"],
                       "Total ustedes": [usd(v) for v in np.percentile(sims[:, 3], [10, 50, 90])],
                       "Ganancia inversor": [usd(v) for v in np.percentile(sims[:, 4], [10, 50, 90])],
                       "TIR inversor": [pct(v) for v in np.nanpercentile(sims[:, 2], [10, 50, 90])]})
    st.dataframe(tb, hide_index=True, width="stretch")
    fig = go.Figure(go.Histogram(x=sims[:, 4], nbinsx=40, marker_color=NARANJA, hovertemplate="%{y} casos<extra></extra>"))
    fig.add_vline(x=0, line_color=GRIS, line_dash="dash")
    fig.update_xaxes(title="Ganancia total del inversor (USD)", tickformat=",.0f")
    fig = linea(fig, "Casos de 400", 300)
    fig.update_layout(bargap=0.05, hovermode="closest")
    st.plotly_chart(fig, width="stretch")
    st.caption("400 simulaciones con las probabilidades cargadas en la tabla de contratos. Son supuestos, no estadísticas.")

# ---------- 6 ----------
with t6:
    versiones = {"Trato cargado arriba": trato}
    if opt:
        versiones["Equilibrado"] = opt[0][1]
    if opt_max:
        versiones["Máximo que el inversor aceptaría"] = opt_max[0][1]
    elegido = st.radio("Números a usar en la propuesta", list(versiones), index=len(versiones) - 1, horizontal=True)
    ref = versiones[elegido]
    k_ref = m.evaluar(p, ref, r_loc, r_inv, pr)[2]
    st.markdown(esc(f"""
#### Propuesta para llevar a la mesa
| | Inversor chileno | Ustedes |
|---|---|---|
| **Aporta** | Todo el capital ({usd(k_ref['exposicion'])}) | Contrato petrolero, contactos mineros y gestión local |
| **Cobra primero** | Capital + {pct(ref.tasa_pref, 0)} anual | Honorario del {pct(ref.honorario, 0)} del canon, todos los meses |
| **Después, contratos de ustedes** | {pct(1 - ref.pct_nuestro, 0)} | {pct(ref.pct_nuestro, 0)} |
| **Después, contratos de ellos** | {pct(1 - ref.pct_chileno, 0)} | {pct(ref.pct_chileno, 0)} |
| **Garantía** | Prenda sobre los camiones hasta recuperar el capital | No ponen garantías personales |

El porcentaje de **ganancias** y el de **votos** pueden ser distintos. Se puede pactar 50/50 en las decisiones clave aunque el reparto económico sea otro.

#### Los contratos que vengan después
1. Una sociedad única, con cada contrato llevado como una cuenta separada: su capital, su recupero y su reparto.
2. El porcentaje depende de **quién trae el contrato**. Queda registrado por escrito antes de presentar cada oferta.
3. Una renovación o un contrato nuevo con un cliente que trajeron ustedes sigue siendo de ustedes.
4. Si el inversor no quiere financiar un contrato en 15 días, ustedes pueden hacerlo con otro.

#### Cláusulas para no quedar afuera
- **Confidencialidad y no elusión**, firmada antes de dar el nombre de la petrolera, de la mina o de los contactos.
- **Exclusividad recíproca** en Cuyo y para los clientes presentados, con plazo y penalidad.
- **Unanimidad** para vender camiones, tomar deuda, sumar socios, contratar con empresas vinculadas y cambiar honorarios.
- **Antidilución:** nuevos aportes de capital no reducen la parte de ustedes en contratos ya firmados.
- **Salida:** derecho de preferencia, venta conjunta y fórmula de valuación.
- **Acceso** mensual a cuentas bancarias y facturación.

#### Para confirmar antes de firmar
- Que el contrato con la petrolera se pueda poner a nombre de la sociedad nueva o ceder.
- Fecha de entrega de los camiones, penalidad por demora y si hay opción de renovar.
- Quién paga seguro, patente y roturas por mal uso.
- La inscripción de la empresa chilena en Mendoza y el tiempo que lleva. Si no llega a febrero, qué contrato transitorio se usa.
- Con el contador: IVA de los camiones, Ganancias, y si la sociedad puede entrar al RIMI con un socio extranjero.

*Borrador comercial para conversar. El acuerdo tiene que redactarlo un abogado societario.*
"""))
