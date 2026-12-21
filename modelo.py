"""Motor financiero: alquiler de camiones + sociedad con el inversor chileno.

Convenciones
- Paso mensual. Mes 0 = enero 2027 (compra). Mes 1 = febrero 2027 (inicio del contrato petrolero).
- Todo en USD. El tipo de cambio se usa para mostrar pesos, para la escala de Ganancias
  y para la parte del canon que se cobre en pesos sin ajuste.
- El inversor aporta todo el capital; ustedes aportan contratos y gestión.
"""
from dataclasses import dataclass, field, replace
import numpy as np

NUESTRO, CHILENO = "Nuestro", "Chileno"


@dataclass
class Params:
    tc: float = 1600.0
    precio: float = 170_000.0          # USD por camión, sin IVA, tolva incluida
    tolva: float = 39_000.0            # incluida en el precio
    vr_tolva: float = 0.70
    vr_resto: float = 0.30
    vida: int = 10                     # años
    castigo: float = 0.25              # descuento por vender usado antes de tiempo (cae a 0 al fin de la vida útil)
    contratos: list = field(default_factory=list)
    venta_mes: int = 52
    anticipo_compra: int = 1           # meses entre comprar y empezar a facturar
    dias_cobro_meses: int = 2
    iva_compra: float = 0.21
    iva_canon: float = 0.21
    seguro: float = 0.025              # anual sobre valor de compra
    admin: float = 4_000.0             # USD/mes
    puesta_marcha: float = 20_000.0
    traslado: float = 1_500.0          # USD/camión al iniciar cada contrato
    imp_ingresos: float = 0.045        # IIBB + débitos y créditos
    dividendos: float = 0.07
    amort_acelerada: bool = False      # RIMI: 2 cuotas anuales
    pct_pesos: float = 0.0             # parte del canon en pesos sin ajuste
    deval_mensual: float = 0.0


@dataclass
class Trato:
    nombre: str = "Capital primero, después reparto"
    preferente: bool = True            # el inversor recupera capital + tasa antes de repartir
    tasa_pref: float = 0.10
    honorario: float = 0.05            # % del canon cobrado que va a ustedes todos los meses
    pct_nuestro: float = 0.50          # parte de ustedes en contratos que traen ustedes
    pct_chileno: float = 0.20          # parte de ustedes en contratos que traen ellos


# ---------- utilidades ----------
def residual_camion(p, precio=None, tolva=None):
    precio = p.precio if precio is None else precio
    tolva = p.tolva if tolva is None else tolva
    return tolva * p.vr_tolva + (precio - tolva) * p.vr_resto


def valor_venta(p, edad_meses, precio=None, tolva=None):
    """Valor lineal hasta el residual en `vida` años, con castigo por venta anticipada."""
    f = min(edad_meses / (p.vida * 12), 1.0)
    precio = p.precio if precio is None else precio
    libro = precio - (precio - residual_camion(p, precio, tolva)) * f
    return libro * (1 - p.castigo * (1 - f))


def van(flujos, tasa_anual):
    f = np.asarray(flujos, float)
    return float(np.sum(f / (1 + tasa_anual) ** (np.arange(len(f)) / 12)))


def tir(flujos):
    """TIR anual efectiva; None si el flujo no cambia de signo."""
    f = np.asarray(flujos, float)
    if not (f.min() < -1e-6 and f.max() > 1e-6):
        return None
    lo, hi = -0.95, 10.0
    if van(f, lo) < 0:
        return -0.95
    if van(f, hi) > 0:
        return hi
    for _ in range(80):
        m = (lo + hi) / 2
        if van(f, m) > 0:
            lo = m
        else:
            hi = m
    return (lo + hi) / 2


def ganancias(base_usd, tc):
    """Escala 2026 para sociedades (25/30/35%), tramos en pesos convertidos al TC."""
    if base_usd <= 0:
        return 0.0
    t1, t2 = 133.2e6 / tc, 1332e6 / tc
    return (0.25 * min(base_usd, t1)
            + 0.30 * max(0.0, min(base_usd, t2) - t1)
            + 0.35 * max(0.0, base_usd - t2))


# ---------- proyecto (100%, antes de repartir) ----------
def proyecto(p):
    T = int(p.venta_mes)
    n = T + 1
    demanda = np.zeros(n)
    fact = {NUESTRO: np.zeros(n), CHILENO: np.zeros(n)}
    traslado = np.zeros(n)
    for c in p.contratos:
        i, f = int(c["inicio"]), min(int(c["inicio"] + c["meses"]), n)
        if i >= n:
            continue
        # la flota tiene que estar comprada `anticipo_compra` meses antes
        demanda[max(0, i - p.anticipo_compra):f] += c["camiones"]
        canon = c["camiones"] * c["canon"]
        t = np.arange(i, f)
        ajuste = (1 - p.pct_pesos) + p.pct_pesos / (1 + p.deval_mensual) ** t
        fact[c["origen"]][i:f] += canon * ajuste
        traslado[i] += p.traslado * c["camiones"]

    # cada compra es un lote con el precio de equipo del contrato que la origina
    lotes = []                         # (mes, cantidad, precio, tolva)
    compras = np.zeros(n)
    flota = np.zeros(n)
    actual = 0.0
    for t in range(n):
        if t < T and demanda[t] > actual:
            compras[t] = falta = demanda[t] - actual
            actual = demanda[t]
            for c in p.contratos:
                if max(0, int(c["inicio"]) - p.anticipo_compra) == t and falta > 0:
                    q = min(falta, c["camiones"])
                    lotes.append((t, q, c.get("precio") or p.precio,
                                  p.tolva if c.get("tolva") is None else c["tolva"]))
                    falta -= q
        flota[t] = actual
    alquilados = np.zeros(n)
    for c in p.contratos:
        i, f = int(c["inicio"]), min(int(c["inicio"] + c["meses"]), n)
        alquilados[i:f] += c["camiones"]

    # cobranza con demora; lo pendiente se cobra al cierre
    def cobrar(x):
        y = np.zeros(n)
        for t in range(n):
            y[min(T, t + p.dias_cobro_meses)] += x[t]
        return y

    cobro = {k: cobrar(v) for k, v in fact.items()}
    facturado = fact[NUESTRO] + fact[CHILENO]
    cobrado = cobro[NUESTRO] + cobro[CHILENO]

    capex = np.zeros(n)
    for t, q, pre, tol in lotes:
        capex[t] += q * pre
    opex = (np.cumsum(capex) * p.seguro / 12 + (flota > 0) * p.admin + traslado
            + p.imp_ingresos * facturado)
    opex[0] += p.puesta_marcha
    ebitda = facturado - opex

    venta = np.zeros(n)
    venta[T] = sum(q * valor_venta(p, T - t, pre, tol) for t, q, pre, tol in lotes)

    # IVA: se paga al comprar y se recupera reteniendo el débito fiscal del canon y de la venta
    iva = np.zeros(n)
    credito = 0.0
    for t in range(n):
        credito += capex[t] * p.iva_compra
        iva[t] -= capex[t] * p.iva_compra
        rec = min(credito, cobrado[t] * p.iva_canon + venta[t] * p.iva_compra)
        credito -= rec
        iva[t] += rec

    # Ganancias por ejercicio de 12 meses, pagado en cuotas mensuales iguales
    vida_f = 24 if p.amort_acelerada else p.vida * 12
    amort = np.zeros(n)
    for t, q, pre, tol in lotes:
        amort_total = pre - (0 if p.amort_acelerada else residual_camion(p, pre, tol))
        amort[t:min(n, t + vida_f)] += q * amort_total / vida_f
    libro = capex.sum() - amort.sum()
    base_m = ebitda - amort
    base_m[T] += venta[T] - libro
    impuesto = np.zeros(n)
    quebranto = 0.0
    for a in range(0, n, 12):
        b = min(a + 12, n)
        # los meses finales sueltos se liquidan con el último ejercicio
        base = base_m[a:b].sum() + quebranto
        quebranto = min(base, 0.0)
        impuesto[a:b] = ganancias(base, p.tc) / (b - a)

    flujo = cobrado - opex - capex + venta + iva - impuesto
    acum = {k: np.cumsum(v) for k, v in fact.items()}
    tot = acum[NUESTRO] + acum[CHILENO]
    peso_n = np.where(tot > 0, acum[NUESTRO] / np.where(tot > 0, tot, 1), 1.0)
    return dict(flujo=flujo, facturado=facturado, cobrado=cobrado, opex=opex, ebitda=ebitda,
                capex=capex, venta=venta, iva=iva, impuesto=impuesto, flota=flota,
                alquilados=alquilados, compras=compras, lotes=lotes, peso_nuestro=peso_n, iva_perdido=credito)


# ---------- reparto ----------
def repartir(p, pr, tr):
    n = len(pr["flujo"])
    L, C = np.zeros(n), np.zeros(n)
    saldo = np.zeros(n)                # capital + tasa pendiente a favor del inversor
    s = cap = 0.0
    aporte = np.zeros(n)
    hon = np.zeros(n)
    for t in range(n):
        s *= (1 + tr.tasa_pref) ** (1 / 12) if tr.preferente else 1.0
        hon[t] = tr.honorario * pr["cobrado"][t]
        x = pr["flujo"][t] - hon[t]
        L[t] += hon[t]
        if x < 0:
            aporte[t] = -x
            C[t] += x
            s -= x
            cap -= x
        elif x > 0:
            q = pr["peso_nuestro"][t] * tr.pct_nuestro + (1 - pr["peso_nuestro"][t]) * tr.pct_chileno
            previo = min(s, x) if tr.preferente else 0.0
            s -= previo
            resto = x - previo
            l_br, c_br = q * resto, previo + (1 - q) * resto
            devol = min(cap, c_br)     # devolución de capital: no tributa como dividendo
            cap -= devol
            L[t] += l_br * (1 - p.dividendos)
            C[t] += devol + (c_br - devol) * (1 - p.dividendos)
        saldo[t] = s if tr.preferente else 0.0
    return dict(L=L, C=C, saldo=saldo, aporte=aporte, honorario=hon)


def metricas(L, C, r_loc, r_inv):
    cum = np.cumsum(C)
    rec = [t for t in range(len(C)) if cum[t] >= -1e-6 and t > 0 and cum[:t].min() < 0]
    pos = np.nonzero(L > 1e-6)[0]
    return dict(van_loc=van(L, r_loc), van_loc_ri=van(L, r_inv), van_inv=van(C, r_inv),
                tir_inv=tir(C), total_loc=float(L.sum()), total_inv=float(C.sum()),
                exposicion=float(-cum.min()), recupero=(rec[0] if rec else None),
                primer_cobro=(int(pos[0]) if len(pos) else None))


def evaluar(p, tr, r_loc, r_inv, pr=None):
    pr = pr or proyecto(p)
    rp = repartir(p, pr, tr)
    return pr, rp, metricas(rp["L"], rp["C"], r_loc, r_inv)


# ---------- negociación ----------
def van_total(p, pr, r_inv):
    """Valor del negocio si todo fuera de un solo dueño, a la tasa del inversor."""
    solo = Trato(preferente=False, honorario=0, pct_nuestro=0, pct_chileno=0)
    return van(repartir(p, pr, solo)["C"], r_inv)


def negociacion(p, tr, r_inv, demora, prob_solos, alt_local, poder, pr=None):
    """Nash: cada parte recibe lo que tendría sin acuerdo + una fracción del valor creado."""
    pr = pr or proyecto(p)
    V = van_total(p, pr, r_inv)
    d_inv = max(0.0, prob_solos * V / (1 + r_inv) ** (demora / 12))
    d_loc = van(alt_local * pr["cobrado"], r_inv)
    exc = V - d_inv - d_loc
    obj = d_loc + poder * exc if exc > 0 else None
    return dict(V=V, d_inv=d_inv, d_loc=d_loc, excedente=exc, objetivo_loc=obj)


def _pct(tr, q):
    """Mueve el % propio manteniendo la proporción del % en contratos de ellos."""
    k = tr.pct_chileno / tr.pct_nuestro if tr.pct_nuestro > 0 else 0.0
    return replace(tr, pct_nuestro=q, pct_chileno=min(1.0, q * k))


def pct_para_van(p, pr, tr, r_inv, objetivo):
    """% que da a ustedes el VAN objetivo (a la tasa del inversor). None si ni 100% alcanza."""
    def g(q):
        return van(repartir(p, pr, _pct(tr, q))["L"], r_inv) - objetivo
    if g(0) >= 0:
        return 0.0
    if g(1) < 0:
        return None
    lo, hi = 0.0, 1.0
    for _ in range(40):
        m = (lo + hi) / 2
        lo, hi = (m, hi) if g(m) < 0 else (lo, m)
    return (lo + hi) / 2


def inversor_acepta(m, d_inv, tir_min):
    return m["tir_inv"] is not None and m["tir_inv"] >= tir_min and m["van_inv"] >= d_inv - 1e-6


def pct_maximo(p, pr, tr, r_loc, r_inv, d_inv, tir_min):
    """Mayor % para ustedes con el que el inversor llega a su TIR mínima y no está mejor solo."""
    def ok(q):
        rp = repartir(p, pr, _pct(tr, q))
        return inversor_acepta(metricas(rp["L"], rp["C"], r_loc, r_inv), d_inv, tir_min)
    if not ok(0.0):
        return None
    if ok(1.0):
        return 1.0
    lo, hi = 0.0, 1.0
    for _ in range(30):
        m = (lo + hi) / 2
        lo, hi = (m, hi) if ok(m) else (lo, m)
    return lo


def optimizar(p, pr, r_loc, r_inv, d_inv, tir_min, excedente=0.0, cesion=0.5,
              pct_ellos=0.4, tope_hon=0.08):
    """Busca honorario, tasa preferente y % que maximizan el VAN de ustedes.

    Restricciones: TIR del inversor >= mínima, y VAN del inversor >= lo que tendría solo
    más `cesion` del excedente (dejarle parte del valor hace la oferta aceptable).
    """
    piso = d_inv + cesion * max(excedente, 0.0)
    res = []
    for hon in np.arange(0, tope_hon + 1e-9, 0.01):
        for tp in (0.08, 0.10, 0.12, 0.15):
            for q in np.arange(0.05, 0.701, 0.05):
                tr = Trato("Óptimo", True, tp, float(hon), float(q), float(q * pct_ellos))
                rp = repartir(p, pr, tr)
                m = metricas(rp["L"], rp["C"], r_loc, r_inv)
                if inversor_acepta(m, piso, tir_min):
                    res.append((m["van_loc"], tr, m))
    res.sort(key=lambda x: -x[0])
    return res


def con_canon(p, canon, cuales):
    """Copia de p cambiando el canon de la petrolera ("primero") o del resto ("siguientes")."""
    return replace(p, contratos=[{**c, "canon": float(canon)} if (i == 0) == (cuales == "primero") else c
                                 for i, c in enumerate(p.contratos)])


def canon_minimo(p, tr, r_loc, r_inv, tir_min, cuales="primero"):
    """Canon por camión/mes con el que el inversor llega a su TIR, dejando fijos los demás."""
    def f(c):
        m = evaluar(con_canon(p, c, cuales), tr, r_loc, r_inv)[2]
        return (m["tir_inv"] if m["tir_inv"] is not None else -1) - tir_min
    lo, hi = 0.0, p.precio * 0.25
    if f(lo) >= 0:
        return 0.0
    if f(hi) < 0:
        return None
    for _ in range(30):
        m = (lo + hi) / 2
        lo, hi = (m, hi) if f(m) < 0 else (lo, m)
    return hi


def solo_petrolero(p):
    """Se cumple el primer contrato, no aparece otro y se vende la flota."""
    c = p.contratos[0]
    return replace(p, contratos=[c], venta_mes=int(c["inicio"] + c["meses"] + p.dias_cobro_meses))


def simular(p, tr, r_loc, r_inv, n=400, vol_canon=0.10, demora_max=6, semilla=7):
    """Monte Carlo: renovaciones que pueden no salir, demoras, canon y precio de reventa."""
    rng = np.random.default_rng(semilla)
    out = []
    for _ in range(n):
        cs = []
        for i, c in enumerate(p.contratos):
            if i > 0 and rng.random() > c["prob"]:
                continue
            c = dict(c)
            if i > 0:
                c["inicio"] = int(c["inicio"] + rng.integers(0, demora_max + 1))
                c["canon"] *= max(0.3, 1 + vol_canon * rng.standard_normal())
            cs.append(c)
        fin = max(c["inicio"] + c["meses"] for c in cs) + p.dias_cobro_meses
        q = replace(p, contratos=cs, venta_mes=int(fin),
                    castigo=float(np.clip(p.castigo + rng.triangular(-0.10, 0, 0.20), 0, 0.8)))
        m = evaluar(q, tr, r_loc, r_inv)[2]
        out.append((m["van_loc"], m["van_inv"], m["tir_inv"] if m["tir_inv"] is not None else np.nan,
                    m["total_loc"], m["total_inv"], len(cs)))
    return np.array(out, float)
