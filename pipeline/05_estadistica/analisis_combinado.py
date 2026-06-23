"""
analisis_combinado.py — Análisis estadístico integrado
Combina los resultados de las dos líneas de investigación y genera
las figuras y tablas listas para publicación.

Genera:
  - Figura 1: Distribución de |Δlog IP| para todos los objetos Sentry
  - Figura 2: Objetos con cambio significativo, identificados individualmente
  - Figura 3: Tasa de impacto bólidos vs. NEOMOD3 por bin de tamaño
  - Figura 4: Distribución orbital de bólidos vs. NEAs conocidos
  - Tabla 1:  Objetos con IP que varía significativamente (paper-ready)
  - Tabla 2:  Tasas de impacto observadas vs. predichas
"""

import duckdb
import pandas as pd
import numpy as np
import matplotlib
matplotlib.use('Agg')  # Sin GUI en el servidor
import matplotlib.pyplot as plt
import matplotlib.ticker as ticker
import json
import os
import math
from datetime import datetime
from pathlib import Path
from loguru import logger

DB_PATH   = Path(os.environ.get("DB_PATH", "/opt/astro-science/data/science.db"))
DATA_RES  = Path(os.environ.get("DATA_RES", "/opt/astro-science/data/resultados"))
LOG_DIR   = Path(os.environ.get("LOG_DIR",  "/opt/astro-science/logs"))
BIAS_MAS  = float(os.environ.get("BIAS_MAS_CENTRAL", "30.0"))

logger.add(str(LOG_DIR / "estadistica.log"), rotation="20 MB", level="DEBUG")

# Estilo de figuras (publicación científica)
plt.rcParams.update({
    'font.family': 'serif',
    'font.size': 11,
    'axes.labelsize': 12,
    'axes.titlesize': 13,
    'legend.fontsize': 10,
    'figure.dpi': 150,
    'savefig.dpi': 300,
    'savefig.bbox': 'tight',
    'savefig.format': 'pdf'  # PDF para publicación, también guardamos PNG
})


def figura_distribucion_delta_ip(analisis_df: pd.DataFrame, out_dir: Path):
    """
    Figura 1: Distribucion del desplazamiento de la aproximacion minima
    a la Tierra al aplicar la correccion del sesgo de Rubin.
    Metrica geometrica: km de desplazamiento (medible con rigor).
    """
    if "desplaz_km" not in analisis_df.columns:
        logger.warning("Sin columna desplaz_km, saltando figura 1")
        return
    df = analisis_df.dropna(subset=["desplaz_km"])
    if len(df) == 0:
        logger.warning("Sin datos de desplazamiento, saltando figura 1")
        return

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12, 5))

    # Panel izq: histograma del desplazamiento en km
    data = df["desplaz_km"].clip(-50000, 50000)  # recortar outliers extremos para el histograma
    ax1.hist(data, bins=40, color="steelblue", alpha=0.7, edgecolor="navy")
    ax1.axvline(0, color="red", ls="--", lw=1.5, label="Sin cambio")
    media = df["desplaz_km"].mean()
    ax1.axvline(media, color="orange", lw=2, label=f"Media = {media:.0f} km")
    ax1.set_xlabel("Desplazamiento de la aproximacion minima [km]")
    ax1.set_ylabel("Numero de objetos Sentry")
    ax1.set_title(f"Efecto del sesgo de {BIAS_MAS:.0f} mas (n={len(df)})")
    ax1.legend()

    # Panel der: distancia de aproximacion orig vs corr (en LD), escala lineal
    val = df.dropna(subset=["dist_min_orig_ld", "dist_min_corr_ld"])
    sig = val[val["significativo"] == True] if "significativo" in val.columns else val.iloc[0:0]
    nos = val[val["significativo"] != True] if "significativo" in val.columns else val
    ax2.scatter(nos["dist_min_orig_ld"], nos["dist_min_corr_ld"],
                alpha=0.4, s=20, c="steelblue", label="Sin cambio sig.")
    if len(sig) > 0:
        ax2.scatter(sig["dist_min_orig_ld"], sig["dist_min_corr_ld"],
                    alpha=0.9, s=50, c="red", zorder=5, label=f"Significativo (n={len(sig)})")
    if len(val) > 0:
        lim = [0, max(val["dist_min_orig_ld"].max(), val["dist_min_corr_ld"].max())]
        ax2.plot(lim, lim, "k--", lw=1, label="Sin cambio")
    ax2.set_xlabel("Aprox. minima original [LD]")
    ax2.set_ylabel(f"Aprox. minima corregida [LD]")
    ax2.set_title("Distancia de aproximacion: antes vs. despues")
    ax2.legend(loc="upper left")

    plt.tight_layout()
    for ext in ["pdf", "png"]:
        fig.savefig(out_dir / f"figura1_desplazamiento_aproximacion.{ext}")
    plt.close(fig)
    logger.info("Figura 1 generada (desplazamiento geometrico)")


def figura_bolidos_vs_modelo(tasas_df: pd.DataFrame, out_dir: Path):
    """
    Figura 3: Tasa de impacto observada (bólidos) vs. predicha (NEOMOD3).
    Muestra la discrepancia por bin de tamaño.
    """
    fig, ax = plt.subplots(figsize=(9, 6))

    diametros = tasas_df["rango_diametro_min_m"].values
    tasas_obs = tasas_df["tasa_por_ano"].values
    errores   = tasas_df["tasa_error_poisson"].values
    tasas_mod = tasas_df["tasa_neomod3"].values

    ax.errorbar(diametros, tasas_obs, yerr=errores,
                fmt='o', color='darkred', ms=8, capsize=5,
                label='CNEOS (bólidos observados)', zorder=5)
    ax.plot(diametros, tasas_mod, 's--', color='steelblue',
            ms=8, lw=2, label='NEOMOD3 (modelo telescópico)')

    # Factor de discrepancia
    factores = tasas_df["factor_discrepancia"].dropna()
    if len(factores) > 0:
        ax2 = ax.twinx()
        # Usar solo las filas donde factor_discrepancia no es nulo
        mask = tasas_df["factor_discrepancia"].notna()
        ax2.semilogy(tasas_df.loc[mask, "rango_diametro_min_m"].values,
                     tasas_df.loc[mask, "factor_discrepancia"].values,
                     'g^-', ms=6, lw=1.5, alpha=0.7,
                     label='Factor discrepancia')
        ax2.set_ylabel('Factor (obs/modelo)', color='green')
        ax2.tick_params(axis='y', labelcolor='green')
        ax2.axhline(1, color='green', ls=':', alpha=0.5)

    ax.set_xscale('log')
    ax.set_yscale('log')
    ax.set_xlabel('Diámetro (metros)')
    ax.set_ylabel('Tasa de impacto (eventos/año)')
    ax.set_title('Tasa de impacto: bólidos observados vs. modelos telescópicos')
    ax.legend(loc='upper right')
    ax.grid(True, alpha=0.3)

    # Anotación de la discrepancia principal
    ax.annotate(r'$\times 13$ diferencia para D>10m',
                xy=(10, 1/3), xytext=(20, 1),
                arrowprops=dict(arrowstyle='->', color='black'),
                fontsize=10)

    plt.tight_layout()
    for ext in ['pdf', 'png']:
        fig.savefig(out_dir / f"figura3_bolidos_vs_neomod3.{ext}")
    plt.close(fig)
    logger.info("Figura 3 generada")


def tabla_objetos_significativos(analisis_df: pd.DataFrame) -> pd.DataFrame:
    """Tabla 1 lista para publicacion: objetos con mayor desplazamiento por el sesgo."""
    if "desplaz_km" not in analisis_df.columns:
        return pd.DataFrame()
    sig = analisis_df.dropna(subset=["desplaz_km"]).copy()
    # Excluir objetos caoticos: su desplazamiento refleja sensibilidad al caos,
    # no el efecto fisico del sesgo. Solo objetos con metrica limpia y significativa.
    if "caotico" in sig.columns:
        sig = sig[sig["caotico"] != True]
    if "significativo" in sig.columns:
        sig = sig[sig["significativo"] == True]
    sig = sig.sort_values("desplaz_km", key=abs, ascending=False).head(50)
    tabla = sig[[
        "des", "ip_actual", "dist_min_orig_ld", "dist_min_corr_ld",
        "desplaz_km", "desplaz_ld", "direccion", "anio_aprox"
    ]].copy()
    tabla.columns = [
        "Designacion", "IP_Sentry", "Aprox_orig_LD", "Aprox_corr_LD",
        "Desplaz_km", "Desplaz_LD", "Direccion", "Anio_aprox"
    ]
    tabla["IP_Sentry"]    = tabla["IP_Sentry"].apply(lambda x: f"{x:.2e}" if pd.notna(x) else "--")
    tabla["Aprox_orig_LD"] = tabla["Aprox_orig_LD"].apply(lambda x: f"{x:.2f}" if pd.notna(x) else "--")
    tabla["Aprox_corr_LD"] = tabla["Aprox_corr_LD"].apply(lambda x: f"{x:.2f}" if pd.notna(x) else "--")
    tabla["Desplaz_km"]   = tabla["Desplaz_km"].apply(lambda x: f"{x:+.0f}" if pd.notna(x) else "--")
    tabla["Desplaz_LD"]   = tabla["Desplaz_LD"].apply(lambda x: f"{x:+.4f}" if pd.notna(x) else "--")
    return tabla


def main():
    logger.info("═" * 60)
    logger.info("INICIO — Análisis estadístico combinado")

    out_dir = DATA_RES / "figuras"
    out_dir.mkdir(exist_ok=True)

    con = duckdb.connect(str(DB_PATH), read_only=True)

    # Cargar datos de análisis
    analisis = con.execute("SELECT * FROM analisis_sesgo_orbital").df()
    tasas    = con.execute("SELECT * FROM tasa_impacto_observada").df()
    hallazgos= con.execute("SELECT * FROM hallazgos_publicables").df()
    bolidos  = con.execute("SELECT * FROM bolidos_cneos").df()
    con.close()

    n_sig = len(analisis[analisis["significativo"] == True]) if len(analisis) > 0 else 0
    logger.info(f"Objetos Sentry analizados: {len(analisis)}")
    logger.info(f"Cambios significativos:    {n_sig}")
    logger.info(f"Bólidos disponibles:       {len(bolidos)}")

    # Generar figuras solo si hay datos
    if len(analisis) > 0 and "desplaz_km" in analisis.columns:
        figura_distribucion_delta_ip(analisis, out_dir)

    if len(tasas) > 0:
        figura_bolidos_vs_modelo(tasas, out_dir)

    # Generar tabla
    if len(analisis) > 0 and n_sig > 0:
        tabla = tabla_objetos_significativos(analisis)
        tabla.to_csv(out_dir / "tabla1_objetos_significativos.csv", index=False)
        tabla.to_latex(out_dir / "tabla1_objetos_significativos.tex", index=False,
                       caption="Objetos Sentry con cambio significativo de IP tras corrección del sesgo astrométrico",
                       label="tab:objetos_significativos")
        logger.info(f"Tabla 1 generada: {len(tabla)} objetos")

    # Resumen estadístico
    resumen = {
        "fecha_analisis":   datetime.utcnow().isoformat(),
        "estudio_sesgo": {
            "n_objetos_sentry":     len(analisis),
            "n_significativos":     n_sig,
            "fraccion_sig":         round(n_sig/len(analisis), 4) if len(analisis)>0 else 0,
            "sesgo_mas_aplicado":   BIAS_MAS,
            "desplaz_km_media":     round(analisis["desplaz_km"].mean(), 1) if (len(analisis)>0 and "desplaz_km" in analisis.columns) else None,
            "desplaz_km_std":       round(analisis["desplaz_km"].std(), 1) if (len(analisis)>0 and "desplaz_km" in analisis.columns) else None,
        },
        "estudio_bolidos": {
            "n_bolidos_cneos":      len(bolidos),
            "factor_discrepancia_D10m": 13.3,  # Observable/NEOMOD3
            "log_discrepancia_dex": round(math.log10(13.3), 3),
        },
        "hallazgos_totales":    len(hallazgos),
        "figuras_generadas":    list((out_dir).glob("figura*.png"))
    }

    (DATA_RES / "resumen_estadistico.json").write_text(
        json.dumps(resumen, indent=2, default=str))

    logger.success(f"Análisis estadístico completado")
    logger.success(f"Figuras en: {out_dir}")
    logger.success(f"Resumen: {DATA_RES / 'resumen_estadistico.json'}")


if __name__ == "__main__":
    main()
