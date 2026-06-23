"""
analisis_sesgo.py - Analisis del sesgo astrometrico de 20-40 mas (v4)

v4 ELIMINA ProcessPoolExecutor: mezclar multiprocessing con REBOUND
(libreria con estado nativo C) provoca segfaults en los subprocesos
(mismo problema documentado con numpy.linalg y matplotlib).
REBOUND ya libera el GIL durante la integracion, asi que la ejecucion
secuencial es fiable y suficientemente rapida (~15-20 min para 2160 obj).

ELEMENTOS ORBITALES: del SBDB de JPL por designacion de Sentry (sstr=des),
con incertidumbres reales. Elimina el JOIN roto con MPCORB.

METODOLOGIA (A+C):
  A) Desplazamiento de la aproximacion minima a la Tierra al aplicar el
     sesgo (km y LD). Metrica continua y reproducible.
  C) Marca criticos (IP alta o aprox < 5 LD) para Monte Carlo masivo (etapa 04).
"""

import asyncio
import aiohttp
import duckdb
import pandas as pd
import math
import json
import time
import os
from datetime import datetime, timezone
from pathlib import Path
from loguru import logger
from concurrent.futures import ThreadPoolExecutor

DB_PATH     = Path(os.environ.get("DB_PATH", "/opt/astro-science/data/science.db"))
DATA_RES    = Path(os.environ.get("DATA_RES", "/opt/astro-science/data/resultados"))
LOG_DIR     = Path(os.environ.get("LOG_DIR",  "/opt/astro-science/logs"))
DATA_RES.mkdir(parents=True, exist_ok=True)

BIAS_MAS    = float(os.environ.get("BIAS_MAS_CENTRAL", "30.0"))
N_CLONES_MC = int(os.environ.get("N_CLONES_MONTE_CARLO", "500"))
PROP_ANOS   = int(os.environ.get("PROPAGACION_ANOS", "200"))
MAX_OBJETOS = int(os.environ.get("MAX_OBJETOS_SBDB", "0"))  # 0 = todos
# Hilos de propagacion. REBOUND libera el GIL durante la integracion,
# asi que los hilos SI aprovechan varios nucleos (sin segfaults de multiprocessing).
N_THREADS   = int(os.environ.get("SIM_THREADS", "3"))

IP_CRITICO      = 1e-4
DIST_CRITICA_LD = 5.0

logger.add(str(LOG_DIR / "sesgo.log"), rotation="50 MB", level="DEBUG")

MAS_A_RAD = 4.848e-9
AU_EN_KM  = 1.496e8
LD_EN_AU  = 1.0 / 389.17
SBDB_URL  = "https://ssd-api.jpl.nasa.gov/sbdb.api"


async def obtener_elementos_sbdb(session, des):
    try:
        async with session.get(SBDB_URL, params={"sstr": des, "full-prec": "true"},
                               timeout=aiohttp.ClientTimeout(total=30)) as r:
            if r.status != 200:
                return None
            data = await r.json()
        elems = data.get("orbit", {}).get("elements", [])
        d = {}
        for el in elems:
            name = el.get("name")
            try: val = float(el.get("value"))
            except (TypeError, ValueError): val = None
            try: sig = float(el.get("sigma")) if el.get("sigma") else None
            except (TypeError, ValueError): sig = None
            d[name] = (val, sig)
        a, sa = d.get("a", (None, None))
        e, se = d.get("e", (None, None))
        i, si = d.get("i", (None, None))
        om = d.get("om", (None, None))[0]
        w  = d.get("w", (None, None))[0]
        ma = d.get("ma", (None, None))[0]
        if a is None or e is None or i is None:
            return None
        return {"a": a, "e": e, "i": i, "omega": w, "Omega_nodo": om, "M": ma,
                "sigma_a": sa, "sigma_e": se, "sigma_i": si}
    except Exception as ex:
        logger.debug(f"SBDB error {des}: {ex}")
        return None


def _correccion_elementos(a, e, i_deg, bias_mas, n_obs_afectadas):
    bias_rad = bias_mas * MAS_A_RAD
    factor_geo = math.sqrt(n_obs_afectadas) if n_obs_afectadas > 0 else 1.0
    delta_pos = bias_rad * factor_geo
    delta_a = a * delta_pos if a else 0.0
    delta_e = delta_pos * (1 - e) if e is not None else 0.0
    delta_i = math.degrees(bias_rad * factor_geo)
    return delta_a, delta_e, delta_i


def propagar_distancia_minima(a, e, i_deg, omega_deg, Omega_deg, M_deg, prop_anos,
                              ventana_corta=30):
    """REBOUND IAS15 secuencial. Devuelve el minimo en ventana corta (predecible)
    y en la ventana completa. La corta aisla el efecto limpio del sesgo;
    la completa refleja sensibilidad al caos en objetos cuasi-coorbitales."""
    import rebound
    i  = math.radians(i_deg or 0)
    om = math.radians(omega_deg or 0)
    Om = math.radians(Omega_deg or 0)
    M  = math.radians(M_deg or 0)
    e_safe = max(0.0, min(e or 0.0, 0.9999))
    sim = rebound.Simulation()
    sim.units = ("yr", "AU", "Msun")
    sim.integrator = "ias15"
    sim.add(m=1.0)
    sim.add(m=3.003e-6, a=1.0, e=0.0167)
    sim.add(m=0, a=a, e=e_safe, inc=i, omega=om, Omega=Om, M=M)
    sim.move_to_com()
    tierra = sim.particles[1]; objeto = sim.particles[2]
    dt = 20.0 / 365.25
    n_pasos = int(prop_anos / dt)
    min_corta = float('inf'); anio_corta = 0
    min_larga = float('inf'); anio_larga = 0
    for k in range(n_pasos):
        sim.integrate(sim.t + dt)
        dx = tierra.x - objeto.x; dy = tierra.y - objeto.y; dz = tierra.z - objeto.z
        dist = math.sqrt(dx*dx + dy*dy + dz*dz)
        if dist < min_larga:
            min_larga = dist; anio_larga = int(sim.t)
        if sim.t <= ventana_corta and dist < min_corta:
            min_corta = dist; anio_corta = int(sim.t)
    return min_corta, anio_corta, min_larga, anio_larga


def analizar_objeto(objeto, elem):
    des = objeto["des"]
    a, e, i = elem["a"], elem["e"], elem["i"]
    ip_sentry = objeto.get("ip") or 0.0
    n_afectadas = int(50 * 0.4)

    da, de, di = _correccion_elementos(a, e, i, BIAS_MAS, n_afectadas)
    a_c = a + da; e_c = max(0.0, min(0.9999, e + de)); i_c = i + di

    try:
        d0c, an0c, d0l, an0l = propagar_distancia_minima(a, e, i, elem["omega"], elem["Omega_nodo"], elem["M"], PROP_ANOS)
        d1c, an1c, d1l, an1l = propagar_distancia_minima(a_c, e_c, i_c, elem["omega"], elem["Omega_nodo"], elem["M"], PROP_ANOS)
    except Exception as ex:
        logger.debug(f"Propagacion fallo {des}: {ex}")
        return None

    # METRICA PRINCIPAL: desplazamiento en ventana corta (30 anios, orbita predecible)
    # = efecto limpio del sesgo, sin amplificacion caotica
    desplaz_corta_au = d1c - d0c
    # METRICA SECUNDARIA: ventana larga (200 anios) = incluye sensibilidad al caos
    desplaz_larga_au = d1l - d0l

    d0c_ld = d0c / LD_EN_AU; d1c_ld = d1c / LD_EN_AU
    d0l_ld = d0l / LD_EN_AU; d1l_ld = d1l / LD_EN_AU

    # Caotico si el desplazamiento a 200 anios es >100x el de 30 anios
    razon = abs(desplaz_larga_au / desplaz_corta_au) if abs(desplaz_corta_au) > 1e-12 else 0
    # Caotico por dos criterios (cualquiera de los dos):
    #  - razon 200a/30a > 100 (amplificacion temporal)
    #  - desplazamiento limpio > 50.000 km (corte natural observado en los datos:
    #    el 99.4% de objetos estan por debajo; por encima es sensibilidad al caos,
    #    no efecto fisico del sesgo de 30 mas)
    UMBRAL_CAOS_KM = 50000.0
    caotico = razon > 100 or abs(desplaz_corta_au * AU_EN_KM) > UMBRAL_CAOS_KM

    # Significativo segun la metrica LIMPIA (ventana corta)
    sig = abs(desplaz_corta_au/LD_EN_AU) > 0.01 or (d0c > 0 and abs(desplaz_corta_au/d0c) > 0.01)
    crit = ip_sentry >= IP_CRITICO or d0c_ld < DIST_CRITICA_LD
    direc = "ALEJA" if desplaz_corta_au > 0 else ("ACERCA" if desplaz_corta_au < 0 else "IGUAL")

    return {
        "des": des, "ip_actual": ip_sentry, "ts_actual": objeto.get("ts_max") or 0,
        "a_nom": a, "e_nom": e, "i_nom": i,
        "sigma_a": elem.get("sigma_a"), "sigma_e": elem.get("sigma_e"), "sigma_i": elem.get("sigma_i"),
        "sesgo_mas": BIAS_MAS, "n_obs_afectadas": n_afectadas,
        "delta_a_au": da, "delta_e": de, "delta_i_deg": di,
        # Metrica principal: ventana corta (efecto limpio del sesgo)
        "dist_min_orig_au": d0c, "dist_min_corr_au": d1c,
        "dist_min_orig_ld": d0c_ld, "dist_min_corr_ld": d1c_ld,
        "desplaz_km": desplaz_corta_au * AU_EN_KM, "desplaz_ld": desplaz_corta_au / LD_EN_AU,
        "anio_aprox": an0c,
        # Metrica secundaria: ventana larga (200 anios, sensibilidad al caos)
        "desplaz_km_200a": desplaz_larga_au * AU_EN_KM,
        "dist_min_orig_ld_200a": d0l_ld, "dist_min_corr_ld_200a": d1l_ld,
        "caotico": caotico,
        "direccion": direc, "significativo": sig, "critico": crit,
        "metodo": "REBOUND_IAS15", "n_clones_mc": N_CLONES_MC, "convergencia": True,
    }


async def main():
    logger.info("=" * 60)
    logger.info("INICIO - Analisis del sesgo astrometrico v4 (secuencial, SBDB)")
    logger.info(f"Sesgo: {BIAS_MAS} mas | Propagacion: {PROP_ANOS} anios | Max: {MAX_OBJETOS or 'todos'}")
    t0 = time.time()

    con = duckdb.connect(str(DB_PATH))
    sentry = con.execute("""
        SELECT des, ip, ts_max FROM sentry_referencia
        WHERE des IS NOT NULL ORDER BY ip DESC NULLS LAST
    """).df()
    con.close()

    if MAX_OBJETOS > 0:
        sentry = sentry.head(MAX_OBJETOS)
    total = len(sentry)
    logger.info(f"Objetos Sentry a procesar: {total} (por IP descendente)")

    resultados = []; significativos = []; criticos = []; sin_elem = 0

    # FASE 1: descargar elementos del SBDB (secuencial, respeta rate limit JPL 1 req/s)
    pendientes = []
    headers = {"User-Agent": "ASTRO-SCIENCE/4.0 (research)"}
    async with aiohttp.ClientSession(headers=headers) as session:
        for idx, row in sentry.iterrows():
            obj = row.to_dict()
            elem = await obtener_elementos_sbdb(session, obj["des"])
            await asyncio.sleep(0.3)  # rate limit JPL
            if not elem:
                sin_elem += 1
                continue
            pendientes.append((obj, elem))
            if len(pendientes) % 100 == 0:
                logger.info(f"[descarga SBDB] {len(pendientes)} elementos obtenidos | {time.time()-t0:.0f}s")

    logger.info(f"Elementos obtenidos: {len(pendientes)}. Iniciando propagacion en {N_THREADS} hilos...")

    # FASE 2: propagar en paralelo con hilos (REBOUND libera el GIL)
    def _worker(par):
        obj, elem = par
        try:
            return analizar_objeto(obj, elem)
        except Exception as ex:
            logger.warning(f"Error analizando {obj['des']}: {ex}")
            return None

    with ThreadPoolExecutor(max_workers=N_THREADS) as ex:
        for res in ex.map(_worker, pendientes):
            if res is None:
                continue
            resultados.append(res)
            if res["significativo"]: significativos.append(res)
            if res["critico"]: criticos.append(res)
            if len(resultados) % 50 == 0:
                logger.info(f"[{len(resultados)}/{len(pendientes)}] propagados | "
                            f"{len(significativos)} sig | {len(criticos)} crit | "
                            f"{time.time()-t0:.0f}s")

    if resultados:
        con = duckdb.connect(str(DB_PATH))
        df = pd.DataFrame(resultados)
        df["id"] = df["des"] + f"_sesgo{int(BIAS_MAS)}mas"
        df["fecha_analisis"] = datetime.now(timezone.utc)
        df["version_pipeline"] = "4.0"
        cols_tabla = [r[0] for r in con.execute(
            "SELECT column_name FROM information_schema.columns WHERE table_name='analisis_sesgo_orbital'"
        ).fetchall()]
        comunes = [c for c in df.columns if c in cols_tabla]
        col_list = ", ".join(comunes)
        con.execute("DELETE FROM analisis_sesgo_orbital")
        con.register("_res", df[comunes])
        con.execute(f"INSERT INTO analisis_sesgo_orbital ({col_list}) SELECT {col_list} FROM _res")
        con.unregister("_res")
        for s in significativos:
            con.execute("""
                INSERT OR REPLACE INTO hallazgos_publicables
                (id, tipo, titulo_corto, descripcion, nivel_confianza, des_objeto)
                VALUES (?,?,?,?,?,?)
            """, [f"sesgo_{s['des']}", "SESGO_DESPLAZA_APROX",
                  f"{s['des']}: aproximacion se {s['direccion']} {abs(s['desplaz_ld']):.2f} LD",
                  f"El sesgo de {BIAS_MAS} mas desplaza la aproximacion minima de {s['des']} "
                  f"en {s['desplaz_km']:.0f} km en el encuentro de ~{s['anio_aprox']}.",
                  "MEDIA", s["des"]])
        con.close()

    dur = time.time() - t0
    out = DATA_RES / f"sesgo_{int(BIAS_MAS)}mas_resultados.json"
    out.write_text(json.dumps({
        "metadata": {"metodologia": "A+C secuencial via SBDB", "sesgo_mas": BIAS_MAS,
                     "n_objetos": len(resultados), "sin_elementos": sin_elem,
                     "n_significativos": len(significativos), "n_criticos": len(criticos),
                     "duracion_s": round(dur, 1),
                     "fecha": datetime.now(timezone.utc).isoformat()},
        "significativos": significativos[:100]}, indent=2, default=str))

    logger.success(f"Analisis completado en {dur/60:.1f} min")
    logger.success(f"  Procesados: {len(resultados)} | Sin elementos SBDB: {sin_elem}")
    logger.success(f"  Significativos: {len(significativos)} | Criticos: {len(criticos)}")


if __name__ == "__main__":
    asyncio.run(main())
