"""
descargador.py - Descarga y validacion de todos los datos fuente.

Fuentes:
  1. MPCORB.DAT - todos los cuerpos menores (~1.4M objetos)
  2. NEA.txt - subconjunto NEAs del MPC
  3. NASA CNEOS Fireballs - base de datos de bolidos
  4. Sentry-II - tabla de riesgo actual

Los nombres de columna coinciden EXACTAMENTE con init_db.py.
La insercion es por nombre de columna explicito (inmune al orden).
"""

import asyncio
import aiohttp
import duckdb
import pandas as pd
import gzip
import math
import os
import time
from datetime import datetime
from pathlib import Path
from loguru import logger

DB_PATH   = Path(os.environ.get("DB_PATH", "/opt/astro-science/data/science.db"))
DATA_RAW  = Path(os.environ.get("DATA_RAW", "/opt/astro-science/data/raw"))
LOG_DIR   = Path(os.environ.get("LOG_DIR", "/opt/astro-science/logs"))
DATA_RAW.mkdir(parents=True, exist_ok=True)
LOG_DIR.mkdir(parents=True, exist_ok=True)

logger.add(str(LOG_DIR / "descargador.log"), rotation="50 MB", level="DEBUG")


# === Utilidades de parseo ===

def _parse_float(s):
    try: return float(s.strip())
    except: return None

def _parse_int(s):
    try: return int(s.strip())
    except: return None

def _clasificar_tipo(a, q, Q):
    if not a or not q: return "DESCONOCIDO"
    if q < 1.3:    return "NEA"
    if a < 4.0:    return "MBA"
    if a < 5.5:    return "JUPITER_TROJAN"
    if a < 30:     return "CENTAUR"
    return "TNO"

def _clase_nea(q, Q):
    if not q or not Q: return "DESCONOCIDO"
    if q < 0.983:  return "ATEN"
    if q < 1.017:  return "APOLLO"
    if q < 1.3:    return "AMOR"
    return "IEO"

def _epoch_a_jd(epoch_packed):
    try:
        chars = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
        c = epoch_packed
        if not c or len(c) < 5: return None
        yr = (chars.index(c[0]) - 1) * 100 + int(c[1:3])
        mn = chars.index(c[3])
        dy = chars.index(c[4])
        from astropy.time import Time
        t = Time(f"{yr}-{mn:02d}-{dy:02d}", format='iso', scale='tt')
        return t.jd
    except: return None


# Tablas que tienen PRIMARY KEY (admiten INSERT OR IGNORE)
_TABLAS_CON_PK = {"mpcorb_neo", "sentry_referencia", "bolidos_cneos",
                  "hallazgos_publicables", "analisis_sesgo_orbital"}

def _insertar_lote(con, tabla, rows):
    """Insercion robusta por nombre de columna explicito (inmune al orden).
    Usa INSERT OR IGNORE solo en tablas con PRIMARY KEY; INSERT normal en el resto."""
    if not rows:
        return 0
    df = pd.DataFrame(rows)
    cols = list(df.columns)
    col_list = ", ".join(cols)
    verbo = "INSERT OR IGNORE" if tabla in _TABLAS_CON_PK else "INSERT"
    con.register("_tmp", df)
    con.execute(f"{verbo} INTO {tabla} ({col_list}) SELECT {col_list} FROM _tmp")
    con.unregister("_tmp")
    return len(df)


# === Descarga MPCORB ===

async def descargar_mpcorb(session):
    url  = "https://www.minorplanetcenter.net/iau/MPCORB/MPCORB.DAT.gz"
    dest = DATA_RAW / "MPCORB.DAT.gz"
    logger.info(f"Descargando MPCORB desde {url}")
    logger.info("Este archivo tiene ~100MB comprimido. Puede tardar varios minutos.")

    async with session.get(url) as r:
        r.raise_for_status()
        dest.write_bytes(await r.read())
    logger.info(f"MPCORB descargado: {dest.stat().st_size/1e6:.1f} MB")

    con = duckdb.connect(str(DB_PATH))
    rows = []
    n_total = 0
    n_ignorados = 0

    with gzip.open(dest, 'rt', encoding='latin-1') as f:
        for _ in range(43):
            try: next(f)
            except StopIteration: break

        for linea in f:
            if len(linea) < 160 or linea.startswith('--'):
                n_ignorados += 1
                continue
            try:
                des   = linea[0:7].strip()
                H     = _parse_float(linea[8:13])
                G     = _parse_float(linea[14:19])
                epoch = linea[20:25].strip()
                M     = _parse_float(linea[26:35])
                omega = _parse_float(linea[37:46])
                Omega = _parse_float(linea[48:57])
                i     = _parse_float(linea[59:68])
                e     = _parse_float(linea[70:79])
                n     = _parse_float(linea[80:91])
                a     = _parse_float(linea[92:103])
                U     = _parse_int(linea[105:106])
                nobs  = _parse_int(linea[117:122])
                nopp  = _parse_int(linea[123:126])
                arc   = linea[127:136].strip()
                rms   = _parse_float(linea[137:141])
                flags = linea[161:165].strip() if len(linea) > 161 else ""

                q = a * (1 - e) if a and e else None
                Q = a * (1 + e) if a and e else None

                rows.append({
                    "designation": des, "h_mag": H, "g_slope": G,
                    "epoch_packed": epoch, "anom_media": M,
                    "arg_perihelio": omega, "long_nodo": Omega,
                    "inclinacion": i, "excentricidad": e, "mov_medio": n,
                    "semieje_a": a, "incert_u": U, "num_obs": nobs,
                    "num_opos": nopp, "arco_anos": arc, "rms_residual": rms,
                    "flags": flags, "dist_perihelio": q, "dist_afelio": Q,
                    "tipo_orbital": _clasificar_tipo(a, q, Q)
                })
                n_total += 1

                if len(rows) >= 50000:
                    _insertar_lote(con, "mpcorb_raw", rows)
                    logger.debug(f"Insertados {n_total:,} objetos MPCORB...")
                    rows = []
            except Exception:
                n_ignorados += 1
                continue

    if rows:
        _insertar_lote(con, "mpcorb_raw", rows)
    con.close()
    logger.success(f"MPCORB: {n_total:,} objetos insertados ({n_ignorados:,} ignorados)")
    return n_total


async def descargar_nea_list(session):
    url = "https://www.minorplanetcenter.net/iau/MPCORB/NEA.txt"
    logger.info(f"Descargando lista NEA: {url}")
    async with session.get(url) as r:
        r.raise_for_status()
        contenido = await r.text(encoding='latin-1')

    con = duckdb.connect(str(DB_PATH))
    rows = []
    n = 0
    for linea in contenido.split('\n'):
        if len(linea) < 100 or linea.startswith('#') or linea.startswith(' '):
            continue
        try:
            des   = linea[0:7].strip()
            H     = _parse_float(linea[8:13])
            a     = _parse_float(linea[92:103])
            e     = _parse_float(linea[70:79])
            i     = _parse_float(linea[59:68])
            omega = _parse_float(linea[37:46])
            Omega = _parse_float(linea[48:57])
            M     = _parse_float(linea[26:35])
            epoch = linea[20:25].strip()
            U     = _parse_int(linea[105:106])
            nobs  = _parse_int(linea[117:122])
            arc   = linea[127:136].strip()

            q = a * (1 - e) if a and e else None
            Q = a * (1 + e) if a and e else None
            moid_approx = max(0, q - 1.0) if q else None

            rows.append({
                "designation": des, "h_mag": H, "semieje_a": a,
                "excentricidad": e, "inclinacion": i,
                "arg_perihelio": omega, "long_nodo": Omega, "anom_media": M,
                "epoch_jd": _epoch_a_jd(epoch), "incert_u": U,
                "num_obs": nobs, "arco_anos": arc, "moid_au": moid_approx,
                "pha": (H is not None and H <= 22 and moid_approx is not None and moid_approx <= 0.05),
                "clase_orbital": _clase_nea(q, Q)
            })
            n += 1
        except Exception:
            continue

    if rows:
        _insertar_lote(con, "mpcorb_neo", rows)
    con.close()
    logger.success(f"NEAs: {n:,} objetos insertados")
    return n


async def descargar_bolidos_cneos(session):
    url = "https://ssd-api.jpl.nasa.gov/fireball.api?req-loc=true&req-alt=true&req-vel=true"
    logger.info("Descargando datos de bolidos CNEOS...")
    async with session.get(url, timeout=aiohttp.ClientTimeout(total=60)) as r:
        r.raise_for_status()
        data = await r.json()
    campos = data.get("fields", [])
    filas  = data.get("data", [])
    logger.info(f"Bolidos CNEOS: {len(filas)} eventos")
    def ix(n):
        try: return campos.index(n)
        except: return None
    i_date,i_en,i_imp = ix("date"),ix("energy"),ix("impact-e")
    i_lat,i_latd,i_lon,i_lond = ix("lat"),ix("lat-dir"),ix("lon"),ix("lon-dir")
    i_alt,i_vel = ix("alt"),ix("vel")
    def gf(fila,i):
        if i is None: return None
        try:
            v=fila[i]; return float(v) if v not in (None,"","-") else None
        except: return None
    con = duckdb.connect(str(DB_PATH))
    rows=[]; n=0
    for k,fila in enumerate(filas):
        try:
            en_kt=gf(fila,i_imp); vel=gf(fila,i_vel)
            lat=gf(fila,i_lat); lon=gf(fila,i_lon)
            if lat is not None and i_latd is not None and fila[i_latd]=="S": lat=-lat
            if lon is not None and i_lond is not None and fila[i_lond]=="W": lon=-lon
            diam=None; masa=None
            v_use = vel if vel else 18.0
            if en_kt:
                masa = 2*(en_kt*4.184e12)/((v_use*1000)**2)
                diam = (6*(masa/3000)/math.pi)**(1/3)
            rows.append({"id":f"CNEOS_{k+1:04d}","fecha":fila[i_date] if i_date is not None else None,
                "lat":lat,"lon":lon,"altitud_km":gf(fila,i_alt),"velocidad_kms":vel,
                "azimut":None,"elevacion":None,"energia_total_kt":gf(fila,i_en),
                "energia_impacto_kt":en_kt,"diametro_est_m":round(diam,2) if diam else None,
                "masa_est_kg":round(masa,0) if masa else None})
            n+=1
        except Exception as e:
            logger.debug(f"Error bolido {k}: {e}")
    if rows: _insertar_lote(con,"bolidos_cneos",rows)
    con.close()
    logger.success(f"Bolidos CNEOS: {n} eventos insertados")
    return n


async def descargar_sentry(session):
    url = "https://ssd-api.jpl.nasa.gov/sentry.api"
    logger.info("Descargando tabla Sentry-II...")
    async with session.get(url, timeout=aiohttp.ClientTimeout(total=60)) as r:
        r.raise_for_status()
        data = await r.json()
    filas = data.get("data", [])
    def gf(d,k):
        v=d.get(k)
        try: return float(v) if v not in (None,"","null") else None
        except: return None
    def gi(d,k):
        v=d.get(k)
        try: return int(float(v)) if v not in (None,"","null") else None
        except: return None
    con = duckdb.connect(str(DB_PATH))
    rows=[]
    for d in filas:
        des=d.get("des")
        if not des: continue
        rng=(d.get("range") or "").split("-")
        rows.append({"des":des,"fullname":d.get("fullname"),"ip":gf(d,"ip"),
            "ts_max":gi(d,"ts_max") or 0,"ps_max":gf(d,"ps_max"),"ps_cum":gf(d,"ps_cum"),
            "n_imp":gi(d,"n_imp") or 0,"h_mag":gf(d,"h"),"diameter_km":gf(d,"diameter"),
            "v_imp_kms":gf(d,"v_inf"),
            "range_min":int(rng[0]) if len(rng)>0 and rng[0].strip().isdigit() else None,
            "range_max":int(rng[-1]) if len(rng)>1 and rng[-1].strip().isdigit() else None})
    if rows: _insertar_lote(con,"sentry_referencia",rows)
    con.close()
    logger.success(f"Sentry-II: {len(rows)} objetos descargados")
    return len(rows)


async def main():
    logger.info("=" * 60)
    logger.info("INICIO DESCARGADOR - Datos fuente para analisis cientifico")
    t0 = time.time()

    timeout = aiohttp.ClientTimeout(total=600)
    headers = {"User-Agent": "ASTRO-SCIENCE/1.0 (research)"}

    n_mpcorb = n_nea = n_bolidos = n_sentry = 0
    async with aiohttp.ClientSession(timeout=timeout, headers=headers) as session:
        try:
            n_mpcorb = await descargar_mpcorb(session)
        except Exception as e:
            logger.error(f"Error MPCORB: {e}")
        await asyncio.sleep(2)
        try:
            n_nea = await descargar_nea_list(session)
        except Exception as e:
            logger.error(f"Error NEA: {e}")
        await asyncio.sleep(2)
        try:
            n_bolidos = await descargar_bolidos_cneos(session)
        except Exception as e:
            logger.error(f"Error bolidos: {e}")
        await asyncio.sleep(2)
        try:
            n_sentry = await descargar_sentry(session)
        except Exception as e:
            logger.error(f"Error Sentry: {e}")

    dur = time.time() - t0
    logger.success(f"Descarga completada en {dur/60:.1f} minutos")
    logger.success(f"  MPCORB: {n_mpcorb:,} | NEAs: {n_nea:,} | Bolidos: {n_bolidos} | Sentry: {n_sentry}")

    con = duckdb.connect(str(DB_PATH))
    con.execute("""
        INSERT INTO log_pipeline (etapa, accion, objetos_procesados, exito, duracion_s, mensaje)
        VALUES (?, ?, ?, ?, ?, ?)
    """, ["01_datos", "descarga_inicial", n_mpcorb+n_nea+n_bolidos+n_sentry,
          True, dur, f"MPCORB={n_mpcorb}, NEA={n_nea}, Bolidos={n_bolidos}, Sentry={n_sentry}"])
    con.close()


if __name__ == "__main__":
    asyncio.run(main())
