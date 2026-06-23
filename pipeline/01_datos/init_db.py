"""
init_db.py - Esquema de base de datos cientifica.

IMPORTANTE: DuckDB es CASE-INSENSITIVE en nombres de columna.
No puede haber dos columnas que solo difieran en mayusculas.
Todos los nombres aqui son distintos ignorando mayusculas.
"""
import duckdb
from pathlib import Path
from datetime import datetime

import os
DB_PATH = Path(os.environ.get("DB_PATH", "/opt/astro-science/data/science.db"))
DB_PATH.parent.mkdir(parents=True, exist_ok=True)

print(f"[{datetime.now():%H:%M:%S}] Inicializando base de datos cientifica...")
con = duckdb.connect(str(DB_PATH))

con.execute("SET threads TO 4")
con.execute("SET memory_limit = '5GB'")

con.execute("""
CREATE TABLE IF NOT EXISTS mpcorb_raw (
    designation     VARCHAR,
    h_mag           DOUBLE,
    g_slope         DOUBLE,
    epoch_packed    VARCHAR,
    anom_media      DOUBLE,
    arg_perihelio   DOUBLE,
    long_nodo       DOUBLE,
    inclinacion     DOUBLE,
    excentricidad   DOUBLE,
    mov_medio       DOUBLE,
    semieje_a       DOUBLE,
    incert_u        INTEGER,
    ref_orbita      VARCHAR,
    num_obs         INTEGER,
    num_opos        INTEGER,
    arco_anos       VARCHAR,
    rms_residual    DOUBLE,
    perturbadores   VARCHAR,
    computador      VARCHAR,
    flags           VARCHAR,
    fecha_descarga  TIMESTAMP DEFAULT now(),
    dist_perihelio  DOUBLE,
    dist_afelio     DOUBLE,
    tipo_orbital    VARCHAR
)""")

con.execute("""
CREATE TABLE IF NOT EXISTS mpcorb_neo (
    designation     VARCHAR PRIMARY KEY,
    h_mag           DOUBLE,
    semieje_a       DOUBLE,
    excentricidad   DOUBLE,
    inclinacion     DOUBLE,
    arg_perihelio   DOUBLE,
    long_nodo       DOUBLE,
    anom_media      DOUBLE,
    epoch_jd        DOUBLE,
    incert_u        INTEGER,
    num_obs         INTEGER,
    arco_anos       VARCHAR,
    moid_au         DOUBLE,
    pha             BOOLEAN,
    clase_orbital   VARCHAR,
    fecha_descarga  TIMESTAMP DEFAULT now()
)""")

con.execute("""
CREATE TABLE IF NOT EXISTS sentry_referencia (
    des             VARCHAR PRIMARY KEY,
    fullname        VARCHAR,
    ip              DOUBLE,
    ts_max          INTEGER,
    ps_max          DOUBLE,
    ps_cum          DOUBLE,
    n_imp           INTEGER,
    h_mag           DOUBLE,
    diameter_km     DOUBLE,
    v_imp_kms       DOUBLE,
    range_min       INTEGER,
    range_max       INTEGER,
    fecha_descarga  TIMESTAMP DEFAULT now()
)""")

con.execute("""
CREATE TABLE IF NOT EXISTS bolidos_cneos (
    id              VARCHAR PRIMARY KEY,
    fecha           TIMESTAMP,
    lat             DOUBLE,
    lon             DOUBLE,
    altitud_km      DOUBLE,
    velocidad_kms   DOUBLE,
    azimut          DOUBLE,
    elevacion       DOUBLE,
    energia_total_kt DOUBLE,
    energia_impacto_kt DOUBLE,
    diametro_est_m  DOUBLE,
    masa_est_kg     DOUBLE,
    fecha_descarga  TIMESTAMP DEFAULT now()
)""")

con.execute("""
CREATE TABLE IF NOT EXISTS gaia_fpr_asteroides (
    source_id       BIGINT,
    designation     VARCHAR,
    epoch_jd        DOUBLE,
    ra_deg          DOUBLE,
    dec_deg         DOUBLE,
    ra_error_mas    DOUBLE,
    dec_error_mas   DOUBLE,
    g_mag           DOUBLE,
    n_transits      INTEGER,
    fecha_descarga  TIMESTAMP DEFAULT now()
)""")

con.execute("""
CREATE TABLE IF NOT EXISTS analisis_sesgo_orbital (
    id              VARCHAR PRIMARY KEY,
    des             VARCHAR,
    ip_actual       DOUBLE,
    ts_actual       INTEGER,
    ps_actual       DOUBLE,
    a_nom           DOUBLE,
    e_nom           DOUBLE,
    i_nom           DOUBLE,
    sigma_a         DOUBLE,
    sigma_e         DOUBLE,
    sigma_i         DOUBLE,
    sesgo_mas       DOUBLE,
    n_obs_afectadas INTEGER,
    catalogo_afectado VARCHAR,
    delta_a_au      DOUBLE,
    delta_e         DOUBLE,
    delta_i_deg     DOUBLE,
    dist_min_orig_au DOUBLE,
    dist_min_corr_au DOUBLE,
    dist_min_orig_ld DOUBLE,
    dist_min_corr_ld DOUBLE,
    desplaz_km      DOUBLE,
    desplaz_ld      DOUBLE,
    desplaz_km_200a DOUBLE,
    dist_min_orig_ld_200a DOUBLE,
    dist_min_corr_ld_200a DOUBLE,
    caotico         BOOLEAN,
    anio_aprox      INTEGER,
    ip_corregida    DOUBLE,
    ts_corregido    INTEGER,
    ps_corregido    DOUBLE,
    delta_ip        DOUBLE,
    delta_log_ip    DOUBLE,
    direccion       VARCHAR,
    significativo   BOOLEAN,
    critico         BOOLEAN,
    metodo          VARCHAR,
    n_clones_mc     INTEGER,
    convergencia    BOOLEAN,
    duracion_s      DOUBLE,
    fecha_analisis  TIMESTAMP DEFAULT now(),
    version_pipeline VARCHAR DEFAULT '1.0'
)""")

con.execute("""
CREATE TABLE IF NOT EXISTS propagaciones_orbitales (
    id_analisis     VARCHAR,
    des             VARCHAR,
    anio            INTEGER,
    dist_min_au     DOUBLE,
    dist_min_ld     DOUBLE,
    ip_ventana      DOUBLE,
    keyhole_presente BOOLEAN,
    keyhole_km      DOUBLE,
    a_sim           DOUBLE,
    e_sim           DOUBLE,
    i_sim           DOUBLE,
    con_correccion  BOOLEAN DEFAULT FALSE
)""")

con.execute("""
CREATE TABLE IF NOT EXISTS tasa_impacto_observada (
    rango_diametro_min_m DOUBLE,
    rango_diametro_max_m DOUBLE,
    n_eventos           INTEGER,
    periodo_inicio      DATE,
    periodo_fin         DATE,
    anos_cobertura      DOUBLE,
    tasa_por_ano        DOUBLE,
    tasa_error_poisson  DOUBLE,
    tasa_neomod3        DOUBLE,
    factor_discrepancia DOUBLE,
    p_valor             DOUBLE,
    fecha_calculo       TIMESTAMP DEFAULT now()
)""")

con.execute("""
CREATE TABLE IF NOT EXISTS distribucion_orbital_bolidos (
    id_bolido       VARCHAR,
    semieje_a_au    DOUBLE,
    excentricidad   DOUBLE,
    inclinacion_deg DOUBLE,
    arg_perihelio_deg DOUBLE,
    long_nodo_deg   DOUBLE,
    dist_perihelio_au DOUBLE,
    dist_afelio_au  DOUBLE,
    clase_orbital   VARCHAR,
    sigma_a         DOUBLE,
    sigma_e         DOUBLE,
    sigma_i         DOUBLE,
    calidad         VARCHAR,
    metodo_reconstruccion VARCHAR
)""")

con.execute("""
CREATE TABLE IF NOT EXISTS comparacion_poblaciones (
    bin_h_min       DOUBLE,
    bin_h_max       DOUBLE,
    n_telescopico   INTEGER,
    densidad_telescopica DOUBLE,
    n_bolidos       INTEGER,
    densidad_bolidos DOUBLE,
    ratio           DOUBLE,
    log_ratio       DOUBLE,
    p_valor         DOUBLE,
    significativo   BOOLEAN,
    region          VARCHAR DEFAULT 'TOTAL',
    fecha_calculo   TIMESTAMP DEFAULT now()
)""")

con.execute("""
CREATE TABLE IF NOT EXISTS hallazgos_publicables (
    id              VARCHAR PRIMARY KEY,
    tipo            VARCHAR,
    titulo_corto    VARCHAR,
    descripcion     VARCHAR,
    nivel_confianza VARCHAR,
    des_objeto      VARCHAR,
    ip_antes        DOUBLE,
    ip_despues      DOUBLE,
    listo_arxiv     BOOLEAN DEFAULT FALSE,
    doi_zenodo      VARCHAR,
    fecha_deteccion TIMESTAMP DEFAULT now(),
    notas           VARCHAR
)""")

con.execute("CREATE SEQUENCE IF NOT EXISTS seq_log START 1")

con.execute("""
CREATE TABLE IF NOT EXISTS log_pipeline (
    id              BIGINT DEFAULT nextval('seq_log'),
    etapa           VARCHAR,
    accion          VARCHAR,
    objetos_procesados INTEGER,
    exito           BOOLEAN,
    duracion_s      DOUBLE,
    mensaje         VARCHAR,
    timestamp       TIMESTAMP DEFAULT now()
)""")

indices = [
    ("idx_mpcorb_neo_u",      "mpcorb_neo(incert_u DESC)"),
    ("idx_mpcorb_neo_moid",   "mpcorb_neo(moid_au)"),
    ("idx_mpcorb_neo_h",      "mpcorb_neo(h_mag)"),
    ("idx_sentry_ip",         "sentry_referencia(ip DESC)"),
    ("idx_sentry_ts",         "sentry_referencia(ts_max DESC)"),
    ("idx_analisis_sig",      "analisis_sesgo_orbital(significativo)"),
    ("idx_analisis_des",      "analisis_sesgo_orbital(des)"),
    ("idx_analisis_dir",      "analisis_sesgo_orbital(direccion)"),
    ("idx_bolidos_diametro",  "bolidos_cneos(diametro_est_m)"),
    ("idx_bolidos_fecha",     "bolidos_cneos(fecha)"),
    ("idx_hallazgos_tipo",    "hallazgos_publicables(tipo, nivel_confianza)"),
]
for nombre, definicion in indices:
    con.execute(f"CREATE INDEX IF NOT EXISTS {nombre} ON {definicion}")

con.close()
print(f"[{datetime.now():%H:%M:%S}] Base de datos cientifica lista")
print(f"  Tablas fuente:     mpcorb_raw, mpcorb_neo, sentry_referencia, bolidos_cneos, gaia_fpr_asteroides")
print(f"  Tablas analisis:   analisis_sesgo_orbital, propagaciones_orbitales, tasa_impacto_observada, comparacion_poblaciones")
print(f"  Tablas publicacion: hallazgos_publicables, log_pipeline")
print(f"  Indices: {len(indices)}")
