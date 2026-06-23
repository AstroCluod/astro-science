"""
propagacion_alta_precision.py v7
- ThreadPoolExecutor para procesar candidatos en paralelo (N_THREADS nucleos)
- Ruta de efemerides JPL configurable via variable de entorno
- Resto de logica identica a v6
"""

import duckdb
import pandas as pd
import numpy as np
import json
import math
import os
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path
from loguru import logger

DB_PATH    = Path(os.environ.get("DB_PATH",   "/opt/astro-science/data/science.db"))
DATA_RES   = Path(os.environ.get("DATA_RES",  "/opt/astro-science/data/resultados"))
LOG_DIR    = Path(os.environ.get("LOG_DIR",   "/opt/astro-science/logs"))
BIAS_MAS   = float(os.environ.get("BIAS_MAS_CENTRAL",     "30.0"))
N_CLONES   = int(os.environ.get("N_CLONES_MONTE_CARLO",   "500"))
PROP_ANOS  = int(os.environ.get("PROPAGACION_ANOS",       "200"))
N_THREADS  = int(os.environ.get("SIM_THREADS",            "3"))
EPH_PATH   = os.environ.get("JPL_EPHEM_PATH",
             "/opt/astro-science/data/ephem/linux_m13000p17000.441")

logger.add(str(LOG_DIR / "orbitas.log"), rotation="50 MB", level="DEBUG")


def propagar_monte_carlo(des, a, e, i_deg, sigma_a, sigma_e, sigma_i,
                          n_clones, anos):
    try:
        import rebound
        import assist

        rng = np.random.default_rng(abs(hash(des)) % (2**31))
        a_cl = rng.normal(a, sigma_a or a*1e-6, n_clones)
        e_cl = np.clip(rng.normal(e, sigma_e or e*1e-4, n_clones), 0, 0.9999)
        i_cl = rng.normal(i_deg, sigma_i or 0.01, n_clones)

        n_imp = 0
        dists = []
        eph = assist.Ephem(EPH_PATH)
        dt  = 30 / 365.25

        for k in range(n_clones):
            sim = rebound.Simulation()
            sim.units = ("yr", "AU", "Msun")
            assist.Extras(sim, eph)
            sim.add(m=1.0, x=0, y=0, z=0)
            sim.add(m=3.003e-6, a=1.0, e=0.0167, inc=0.0)
            sim.add(m=0, a=a_cl[k], e=e_cl[k], inc=math.radians(i_cl[k]))
            sim.move_to_com()
            tierra = sim.particles[1]
            objeto = sim.particles[2]
            md = float('inf')
            for _ in range(int(anos / dt)):
                sim.integrate(sim.t + dt)
                dx = tierra.x - objeto.x
                dy = tierra.y - objeto.y
                dz = tierra.z - objeto.z
                d  = math.sqrt(dx*dx + dy*dy + dz*dz)
                if d < md:
                    md = d
                if d < 0.000044:
                    n_imp += 1
                    break
            dists.append(md)

        return {
            "ip": n_imp / n_clones,
            "n_impactos": n_imp,
            "n_clones": n_clones,
            "dist_min_median_au": float(np.median(dists)),
            "dist_min_p5_au": float(np.percentile(dists, 5)),
            "metodo": "MONTE_CARLO_ASSIST"
        }
    except Exception as ex:
        logger.error(f"Error Monte Carlo para {des}: {ex}")
        return {"ip": None, "error": str(ex)}


def procesar_candidato(row):
    """Procesa un candidato completo (original + corregido). Se ejecuta en un hilo."""
    des = row["des"]
    t0  = time.time()
    logger.info(f"Procesando {des} (IP={row['ip_actual']:.2e}, aprox={row['dist_min_orig_ld']:.1f} LD)")

    mc_orig = propagar_monte_carlo(
        des, row["a_nom"], row["e_nom"], row["i_nom"],
        row["a_nom"]*1e-6, row["e_nom"]*1e-4, 0.01,
        N_CLONES, PROP_ANOS
    )

    a_c = row["a_nom"] + row["delta_a_au"]
    e_c = max(0, min(0.999, row["e_nom"] + row["delta_e"]))
    i_c = row["i_nom"] + row["delta_i_deg"]

    mc_corr = propagar_monte_carlo(
        des + "_corr", a_c, e_c, i_c,
        a_c*1e-6, e_c*1e-4, 0.01,
        N_CLONES, PROP_ANOS
    )

    ip_orig = mc_orig.get("ip")
    ip_corr = mc_corr.get("ip")
    s_orig  = f"{ip_orig:.2e}" if ip_orig is not None else "N/D"
    s_corr  = f"{ip_corr:.2e}" if ip_corr is not None else "N/D"
    logger.info(f"  {des}: IP Sentry={row['ip_actual']:.2e} | MC orig={s_orig} | MC corr={s_corr}")

    return {
        "des":             des,
        "ip_sentry":       row["ip_actual"],
        "ip_mc_original":  ip_orig,
        "ip_mc_corregida": ip_corr,
        "delta_ip_mc":     (ip_corr - ip_orig) if (ip_orig is not None and ip_corr is not None) else None,
        "metodo":          "MONTE_CARLO_ASSIST",
        "n_clones":        N_CLONES,
        "anos":            PROP_ANOS,
        "duracion_s":      round(time.time() - t0, 1)
    }


def main():
    logger.info("=" * 60)
    logger.info(f"INICIO — Propagacion alta precision v7 | {N_THREADS} hilos")
    logger.info(f"Clones MC: {N_CLONES} | Propagacion: {PROP_ANOS} anos")
    t0 = time.time()

    con = duckdb.connect(str(DB_PATH))
    candidatos = con.execute("""
        SELECT a.des, a.a_nom, a.e_nom, a.i_nom,
               a.ip_actual, a.dist_min_orig_ld, a.desplaz_km,
               a.delta_a_au, a.delta_e, a.delta_i_deg,
               s.h_mag AS h, s.diameter_km
        FROM analisis_sesgo_orbital a
        JOIN sentry_referencia s ON a.des = s.des
        WHERE a.critico = true
        ORDER BY a.ip_actual DESC NULLS LAST
    """).df()
    con.close()

    if len(candidatos) == 0:
        logger.info("Sin candidatos criticos.")
        return

    logger.info(f"Candidatos: {len(candidatos)} | procesando con {N_THREADS} hilos")

    resultados = []
    filas = [row for _, row in candidatos.iterrows()]

    with ThreadPoolExecutor(max_workers=N_THREADS) as executor:
        futuros = {executor.submit(procesar_candidato, row): row["des"] for row in filas}
        for i, fut in enumerate(as_completed(futuros), 1):
            try:
                res = fut.result()
                resultados.append(res)
                if i % 10 == 0:
                    logger.info(f"[{i}/{len(filas)}] completados | {time.time()-t0:.0f}s")
            except Exception as ex:
                logger.error(f"Fallo futuro {futuros[fut]}: {ex}")

    out = DATA_RES / "propagacion_alta_precision.json"
    out.write_text(json.dumps({
        "metadata": {
            "n_candidatos": len(candidatos),
            "n_clones_mc":  N_CLONES,
            "prop_anos":    PROP_ANOS,
            "sesgo_mas":    BIAS_MAS,
            "n_threads":    N_THREADS,
            "fecha":        datetime.utcnow().isoformat()
        },
        "resultados": resultados
    }, indent=2, default=str))

    dur = time.time() - t0
    logger.success(f"Alta precision completada en {dur/60:.1f} min | {len(resultados)} candidatos")


if __name__ == "__main__":
    main()
