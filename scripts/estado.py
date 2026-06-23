"""
estado.py — Panel de diagnóstico del sistema científico
Ejecutar: python3 /opt/astro-science/scripts/estado.py
"""
import duckdb, os, psutil, json
from datetime import datetime
from pathlib import Path

DB    = "/opt/astro-science/data/science.db"
RES   = Path("/opt/astro-science/data/resultados")

R="\033[0;31m"; G="\033[0;32m"; Y="\033[1;33m"
O="\033[0;33m"; B="\033[0;34m"; C="\033[0;36m"; W="\033[1;37m"; N="\033[0m"

def f(n):
    if isinstance(n, float): return f"{n:.2e}" if n < 0.01 else f"{n:.4f}"
    if isinstance(n, int):   return f"{n:,}"
    return str(n or "—")

def main():
    print(f"\n{C}{'═'*70}{N}")
    print(f"{W}   🛡️  ASTRO-SCIENCE v1.0 — Estado del Pipeline Científico{N}")
    print(f"{C}   {datetime.now():%Y-%m-%d %H:%M:%S} UTC{N}")
    print(f"{C}{'═'*70}{N}")

    # Servicios
    svc_pipe = os.popen("systemctl is-active astro-pipeline 2>/dev/null").read().strip()
    svc_web  = os.popen("systemctl is-active astro-web 2>/dev/null").read().strip()
    cp = G if svc_pipe == "active" else R
    cw = G if svc_web  == "active" else R
    print(f"\n  Servicios:  Pipeline {cp}{svc_pipe}{N}  |  Web {cw}{svc_web}{N}")

    # Recursos
    mem  = psutil.virtual_memory()
    disk = psutil.disk_usage("/")
    print(f"  RAM:   {mem.used/1e9:.1f}/{mem.total/1e9:.1f} GB ({mem.percent:.0f}%)")
    print(f"  Disco: {disk.used/1e9:.1f}/{disk.total/1e9:.1f} GB ({disk.percent:.0f}%)")

    if not Path(DB).exists():
        print(f"\n{R}  Base de datos no encontrada — ejecuta install.sh{N}\n")
        return

    con = duckdb.connect(DB, read_only=True)

    # ── Datos fuente ──────────────────────────────────────────────────────────
    print(f"\n{B}  DATOS FUENTE{N}")
    tablas_fuente = [
        ("mpcorb_raw",        "MPCORB completo"),
        ("mpcorb_neo",        "NEAs del MPC"),
        ("sentry_referencia", "Sentry-II (referencia)"),
        ("bolidos_cneos",     "Bólidos CNEOS"),
        ("gaia_fpr_asteroides", "Astrometría Gaia FPR"),
    ]
    for tabla, label in tablas_fuente:
        try:
            n = con.execute(f"SELECT COUNT(*) FROM {tabla}").fetchone()[0]
            bar = G if n > 0 else Y
            print(f"    {label:<30} {bar}{f(n):>10}{N}")
        except: print(f"    {label:<30} {R}{'(no existe)':>10}{N}")

    # ── Análisis ──────────────────────────────────────────────────────────────
    print(f"\n{B}  ANÁLISIS DE SESGO ASTROMÉTRICO{N}")
    try:
        stats = con.execute("""
            SELECT
                COUNT(*) as total,
                SUM(CASE WHEN significativo THEN 1 ELSE 0 END) as sig,
                SUM(CASE WHEN direccion='AUMENTA' THEN 1 ELSE 0 END) as aumenta,
                SUM(CASE WHEN direccion='DISMINUYE' THEN 1 ELSE 0 END) as disminuye,
                AVG(delta_log_ip) as media_dlog,
                MIN(delta_log_ip) as min_dlog,
                MAX(delta_log_ip) as max_dlog
            FROM analisis_sesgo_orbital
        """).fetchone()
        if stats and stats[0] > 0:
            total, sig, aum, dis, media, mn, mx = stats
            print(f"    Objetos Sentry analizados:   {W}{f(total):>8}{N}")
            print(f"    Cambios significativos:      {O}{f(sig):>8}{N}  ({sig/total*100:.1f}%)")
            print(f"    ↑ IP aumenta:                {R}{f(aum):>8}{N}")
            print(f"    ↓ IP disminuye:              {G}{f(dis):>8}{N}")
            print(f"    Δlog IP (media/min/max):     {f(media)} / {f(mn)} / {f(mx)}")

            # Top 5 más significativos
            top = con.execute("""
                SELECT des, ip_actual, ip_corregida, delta_log_ip, direccion
                FROM analisis_sesgo_orbital
                WHERE significativo
                ORDER BY ABS(delta_log_ip) DESC LIMIT 5
            """).fetchall()
            if top:
                print(f"\n    {C}Top 5 cambios más significativos:{N}")
                for row in top:
                    des, ip_a, ip_c, dlog, dir = row
                    arrow = "↑" if dir == "AUMENTA" else "↓"
                    col   = R if dir == "AUMENTA" else G
                    print(f"      {col}{arrow} {des:<14}{N} IP: {f(ip_a)} → {f(ip_c)}  Δlog={f(dlog)}")
        else:
            print(f"    {Y}Sin datos todavía — pipeline en ejecución{N}")
    except Exception as e:
        print(f"    {R}Error: {e}{N}")

    # ── Discrepancia bólidos ──────────────────────────────────────────────────
    print(f"\n{B}  DISCREPANCIA BÓLIDOS / MODELOS{N}")
    try:
        tasas = con.execute("""
            SELECT rango_diametro_min_m, rango_diametro_max_m,
                   n_eventos, tasa_por_ano, factor_discrepancia
            FROM tasa_impacto_observada
            ORDER BY rango_diametro_min_m
        """).fetchall()
        if tasas:
            print(f"    {'Diámetro':<14} {'N eventos':>10} {'Tasa/año':>12} {'Factor':>8}")
            print(f"    {'-'*50}")
            for t in tasas:
                dmin, dmax, n, tasa, factor = t
                col = R if (factor or 0) > 5 else O if (factor or 0) > 2 else G
                print(f"    {int(dmin)}-{int(dmax)} m       {f(n):>10} {f(tasa):>12} "
                      f"{col}{f(factor):>8}x{N}")
        else:
            print(f"    {Y}Análisis de bólidos pendiente{N}")
    except Exception as e:
        print(f"    {R}Error: {e}{N}")

    # ── Hallazgos publicables ─────────────────────────────────────────────────
    print(f"\n{B}  HALLAZGOS PUBLICABLES{N}")
    try:
        hall = con.execute("""
            SELECT tipo, titulo_corto, nivel_confianza, fecha_deteccion
            FROM hallazgos_publicables
            ORDER BY fecha_deteccion DESC LIMIT 8
        """).fetchall()
        if hall:
            for h in hall:
                tipo, titulo, nivel, fecha = h
                col = G if nivel == "ALTA" else B if nivel == "MEDIA" else Y
                print(f"    {col}[{nivel}]{N} {titulo[:60]}")
        else:
            print(f"    Sin hallazgos todavía")
    except Exception as e:
        print(f"    {R}Error: {e}{N}")

    # ── Log del pipeline ──────────────────────────────────────────────────────
    print(f"\n{B}  ÚLTIMAS EJECUCIONES DEL PIPELINE{N}")
    try:
        logs = con.execute("""
            SELECT etapa, accion, exito, duracion_s, timestamp
            FROM log_pipeline
            ORDER BY timestamp DESC LIMIT 8
        """).fetchall()
        for l in logs:
            etapa, accion, exito, dur, ts = l
            col = G if exito else R
            st  = "✓" if exito else "✗"
            dur_s = f"{dur:.0f}s" if dur else "?"
            print(f"    {col}{st}{N} {str(ts)[:16]} | {etapa:<15} | {accion:<20} | {dur_s}")
    except Exception as e:
        print(f"    {R}Error: {e}{N}")

    # ── Archivos de resultados ────────────────────────────────────────────────
    print(f"\n{B}  ARCHIVOS DE RESULTADOS{N}")
    for f_path in [
        "zenodo_dataset.json", "paper_draft.md",
        "resumen_estadistico.json", "figuras/figura1_distribucion_delta_ip.png",
        "figuras/figura3_bolidos_vs_neomod3.png"
    ]:
        full = RES / f_path
        if full.exists():
            size = full.stat().st_size
            size_str = f"{size/1e6:.1f}MB" if size > 1e6 else f"{size/1e3:.0f}KB"
            print(f"    {G}✓{N} {f_path:<45} {size_str}")
        else:
            print(f"    {Y}·{N} {f_path:<45} pendiente")

    con.close()
    print(f"\n{C}{'═'*70}{N}")
    print(f"  Logs:  tail -f /opt/astro-science/logs/pipeline.log")
    print(f"  Web:   http://$(hostname -I | awk '{{print $1}}'):8080")
    print(f"  DB:    duckdb {DB}")
    print(f"{C}{'═'*70}{N}\n")

if __name__ == "__main__":
    main()
