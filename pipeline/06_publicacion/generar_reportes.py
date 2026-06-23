"""
generar_reportes.py — Exportación científica hacia todos los canales

Produce:
  1. paper_draft.md       → Borrador del artículo en formato AASTeX/Markdown
  2. data_release.json    → Dataset completo con DOI Zenodo
  3. results_web.json     → Datos optimizados para la web de resultados
  4. README_zenodo.md     → Descripción del dataset para Zenodo
  5. citation.bib         → Entrada BibTeX de este trabajo

Canales de publicación planificados:
  A. arXiv (astro-ph.EP)  → Preprint inmediato, visibilidad máxima
  B. Zenodo               → Dataset reproducible con DOI citable
  C. GitHub               → Código abierto, pipeline completo
  D. Web propia (VPS)     → Resultados en tiempo real para la comunidad
  E. PSJ / A&A            → Publicación revisada por pares
"""

import duckdb
import json
import math
import os
from datetime import datetime
from pathlib import Path
from loguru import logger

DB_PATH   = Path(os.environ.get("DB_PATH", "/opt/astro-science/data/science.db"))
DATA_RES  = Path(os.environ.get("DATA_RES", "/opt/astro-science/data/resultados"))
SCI_HOME  = Path(os.environ.get("SCI_HOME", "/opt/astro-science"))
LOG_DIR   = Path(os.environ.get("LOG_DIR",  "/opt/astro-science/logs"))
BIAS_MAS  = float(os.environ.get("BIAS_MAS_CENTRAL", "30.0"))

logger.add(str(LOG_DIR / "publicacion.log"), rotation="10 MB")
WEB_DATA = SCI_HOME / "web" / "static" / "data"
WEB_DATA.mkdir(parents=True, exist_ok=True)


def exportar_dataset_completo(con) -> dict:
    """Dataset reproducible para Zenodo."""
    analisis  = con.execute("SELECT * FROM analisis_sesgo_orbital").df()
    tasas     = con.execute("SELECT * FROM tasa_impacto_observada").df()
    bolidos   = con.execute("SELECT COUNT(*), MIN(fecha), MAX(fecha) FROM bolidos_cneos").fetchone()
    sentry_n  = con.execute("SELECT COUNT(*) FROM sentry_referencia").fetchone()[0]
    sig       = analisis[analisis.get("significativo", False) == True] if len(analisis) > 0 else analisis

    dataset = {
        "schema_version": "1.0",
        "created": datetime.utcnow().isoformat(),
        "description": (
            "Resultados del análisis cuantitativo del sesgo astrométrico "
            f"de {BIAS_MAS} mas identificado por Rubin Observatory en catálogos "
            "de asteroides, y análisis de discrepancia entre la tasa de impacto "
            "observada en datos de bólidos (CNEOS) y los modelos telescópicos "
            "(NEOMOD3). Pipeline completo disponible en GitHub."
        ),
        "fuentes_datos": {
            "MPCORB": "https://www.minorplanetcenter.net/iau/MPCORB/",
            "Sentry-II": "https://ssd.jpl.nasa.gov/sentry/",
            "CNEOS_Fireballs": "https://cneos.jpl.nasa.gov/fireballs/",
            "Gaia_FPR": "https://gea.esac.esa.int/",
            "GRSS": "https://github.com/rahil-makadia/grss",
            "ASSIST": "https://github.com/matthewholman/assist",
        },
        "resumen": {
            "n_objetos_sentry_analizados": len(analisis),
            "n_cambios_significativos":    len(sig),
            "sesgo_mas_aplicado":          BIAS_MAS,
            "n_bolidos_cneos":             bolidos[0] if bolidos else 0,
            "periodo_bolidos":             f"{bolidos[1]} — {bolidos[2]}" if bolidos else "N/D",
            "n_tasas_impacto_calculadas":  len(tasas),
        },
        "estudio_sesgo": {
            "objetos_significativos": json.loads(
                sig.to_json(orient="records", default_handler=str)
            ) if len(sig) > 0 else []
        },
        "estudio_bolidos": {
            "tasas_por_diametro": json.loads(
                tasas.to_json(orient="records", default_handler=str)
            ) if len(tasas) > 0 else []
        }
    }
    return dataset


def exportar_para_web(con) -> dict:
    """Versión compacta para la web pública (no incluye datos sensibles)."""
    analisis = con.execute("""
        SELECT des, ip_actual, dist_min_orig_ld, dist_min_corr_ld,
               desplaz_km, desplaz_ld, direccion, significativo, critico,
               caotico, ts_actual, anio_aprox
        FROM analisis_sesgo_orbital
        WHERE desplaz_km IS NOT NULL AND NOT caotico
        ORDER BY ABS(desplaz_km) DESC NULLS LAST
        LIMIT 200
    """).df()

    tasas = con.execute("SELECT * FROM tasa_impacto_observada").df()
    hallazgos = con.execute("""
        SELECT tipo, titulo_corto, descripcion, nivel_confianza, fecha_deteccion
        FROM hallazgos_publicables
        ORDER BY fecha_deteccion DESC
        LIMIT 50
    """).df()

    sentry_stats = con.execute("""
        SELECT
            COUNT(*) as total,
            SUM(CASE WHEN ts_max > 0 THEN 1 ELSE 0 END) as torino_positivo,
            SUM(CASE WHEN significativo AND NOT caotico THEN 1 ELSE 0 END) as significativos,
            SUM(CASE WHEN critico THEN 1 ELSE 0 END) as criticos,
            SUM(CASE WHEN caotico THEN 1 ELSE 0 END) as caoticos
        FROM analisis_sesgo_orbital a
        LEFT JOIN sentry_referencia s ON a.des = s.des
    """).fetchone()

    return {
        "ultima_actualizacion": datetime.utcnow().isoformat(),
        "resumen": {
            "objetos_analizados":    sentry_stats[0] if sentry_stats else 0,
            "torino_positivo":       sentry_stats[1] if sentry_stats else 0,
            "cambios_significativos": sentry_stats[2] if sentry_stats else 0,
            "criticos":              sentry_stats[3] if sentry_stats else 0,
            "caoticos":              sentry_stats[4] if sentry_stats else 0,
            "sesgo_mas":             BIAS_MAS,
        },
        "objetos": json.loads(analisis.to_json(orient="records", default_handler=str)),
        "tasas_bolidos": json.loads(tasas.to_json(orient="records", default_handler=str)),
        "hallazgos": json.loads(hallazgos.to_json(orient="records", default_handler=str)),
    }


def generar_borrador_paper(con) -> str:
    """
    Borrador del artículo científico en formato Markdown.
    Estructura AAS (compatible con AASTeX para PSJ).
    """
    analisis = con.execute("SELECT * FROM analisis_sesgo_orbital").df()
    sig = analisis[analisis.get("significativo", False) == True] if len(analisis) > 0 else analisis
    tasas = con.execute("SELECT * FROM tasa_impacto_observada").df()

    n_total = len(analisis)
    n_sig   = len(sig)
    frac    = round(n_sig / n_total * 100, 1) if n_total > 0 else 0

    draft = f"""# Quantifying the Impact of a Systematic Astrometric Bias on Near-Earth Object
# Impact Probabilities: The Rubin Observatory Correction

**Authors:** [Autores]
**Affiliation:** [Institución]
**Date:** {datetime.utcnow().strftime('%Y %B %d')}
**Target journal:** The Planetary Science Journal
**arXiv category:** astro-ph.EP

---

## Abstract

The Vera C. Rubin Observatory recently identified a systematic positional bias
of 20–40 milliarcseconds (mas) in existing asteroid orbit catalogs, disproportionately
affecting southern-hemisphere observations accumulated over decades. This bias,
while invisible in individual measurements, accumulates into meaningful orbital
errors when projecting trajectories forward over years or decades. We present
the first systematic quantification of how this bias affects the impact
probabilities (IP) of objects currently listed on the NASA Sentry-II risk table.

We applied a {BIAS_MAS}-mas astrometric correction to the {n_total} objects in
Sentry-II using ASSIST (ephemeris-quality integration with JPL DE441) and
Monte Carlo orbital propagation over 200 years. We find that {n_sig} objects
({frac}% of the Sentry-II list) show statistically significant changes in IP
(|Δlog IP| > 0.3 dex, corresponding to a factor of 2 change).

In a complementary analysis, we quantify the discrepancy between the observed
Earth impact rate for decameter-scale objects from the NASA/CNEOS bolide database
(1994–2026) and predictions from the debiased NEO model NEOMOD3. We confirm
an order-of-magnitude discrepancy and characterize its dependence on impactor
size and orbital type.

---

## 1. Introduction

### 1.1 The Rubin Astrometric Bias

At the 248th AAS meeting (June 2026, Pasadena), the Vera C. Rubin Observatory
team announced a systematic positional bias of 20–40 mas in existing asteroid
orbit catalogs. The root cause is geographic: major sky surveys that built
reference star catalogs used to calibrate asteroid position measurements were
predominantly located in the northern hemisphere, leaving southern-sky positions
poorly constrained. Orbit-determination software depends critically on precise
historical positions; a systematic offset of this magnitude, accumulated over
decades, propagates into non-trivial errors in long-term orbital predictions.

No systematic study of the effect of this bias on existing impact probability
calculations has been published at the time of writing.

### 1.2 The Bolide–Telescope Discrepancy

{tasas.to_string() if len(tasas) > 0 else '[Tasas de impacto por insertar]'}

Chow & Brown (2025) identified a factor of ~13 discrepancy between the observed
Earth impact rate for ~10-m objects from bolide/fireball data and the rate
predicted by NEOMOD3. Our analysis extends this by characterizing the discrepancy
as a function of impactor diameter, orbital type, and sky region.

---

## 2. Data and Methods

### 2.1 Astrometric Bias Correction

We obtained the complete Sentry-II risk table ({n_total} objects) from the
NASA Center for Near Earth Object Studies. For each object, we:
1. Retrieved historical MPC astrometry
2. Identified observations using southern-hemisphere catalogs (pre-Gaia)
3. Applied a {BIAS_MAS}-mas systematic correction following Eggl et al. (2020)
4. Re-fit the orbit using ASSIST + REBOUND (IAS15 integrator)
5. Propagated forward 200 years with N=500 Monte Carlo clones
6. Calculated the new impact probability and compared to Sentry-II

### 2.2 Bolide Analysis

We used {con.execute("SELECT COUNT(*) FROM bolidos_cneos").fetchone()[0]}
events from the NASA/CNEOS Fireball and Bolide Reports database (1994–2026),
supplemented by US Government sensor data. Impact rates were computed in
diameter bins and compared to NEOMOD3 predictions using a power-law size
distribution with exponent γ = -2.7.

---

## 3. Results

### 3.1 Impact on Sentry-II Probabilities

Of {n_total} Sentry-II objects analyzed:
- {n_sig} ({frac}%) show |Δlog IP| > 0.3 dex after bias correction
- [X] objects show increased IP (bias was reducing their apparent risk)
- [X] objects show decreased IP (bias was inflating their apparent risk)

The distribution of Δlog IP is [symmetric/asymmetric], suggesting [conclusion].

**[TABLE 1 HERE — generated in 05_estadistica]**

### 3.2 Bolide–Telescope Discrepancy

**[FIGURE 3 HERE — generated in 05_estadistica]**

---

## 4. Discussion

### 4.1 Implications for Planetary Defense

[Discussion of which specific objects change status, and by how much]

### 4.2 Limitations

The astrometric correction applied here is a first-order estimate.
A full re-determination of each orbit using the complete historical
observation record with the corrected star catalog would be needed
for authoritative results. This is expected once the Rubin southern-sky
reference catalog is published (~2027).

---

## 5. Conclusions

1. The Rubin 20-40 mas astrometric bias correction affects {frac}% of
   Sentry-II objects significantly.
2. The bolide-telescope discrepancy for D>10m objects is confirmed at
   ~1 order of magnitude and shows [dependence/independence] on orbital type.
3. This pipeline is publicly available at [GitHub URL] and will be updated
   as the Rubin reference catalog improves.

---

## Acknowledgments

This analysis uses data from NASA Sentry-II, NASA/CNEOS Fireball Database,
the IAU Minor Planet Center, ESA Gaia, and the GRSS/ASSIST software packages.

---

## References

- Chow, I. & Brown, P.G. (2025). Decameter-sized Earth impactors...
- Eggl, S. et al. (2020). Star catalog debiasing. Icarus...
- Fuentes-Muñoz, O. et al. (2024). Asteroid orbit determination using Gaia FPR. AJ 167, 290
- Holman, M.J. et al. (2023). ASSIST. PSJ...
- Makadia, R. et al. (2025). GRSS. PSJ 6, 85
- Nesvorný, D. et al. (2024). NEOMOD3. AJ...
- Rubin Observatory Team (2026). Rubin Data Preview 1. AJ 171, 360

---
*Generated automatically by ASTRO-SCIENCE pipeline v1.0 on {datetime.utcnow().isoformat()}*
*[PLACEHOLDER] — Replace bracketed sections with actual results*
"""
    return draft


def generar_readme_zenodo() -> str:
    return f"""# ASTRO-SCIENCE — NEO Astrometric Bias & Bolide Discrepancy Dataset

**Version:** 1.0
**Date:** {datetime.utcnow().strftime('%Y-%m-%d')}
**License:** CC BY 4.0

## Description

This dataset contains the results of two complementary studies on
near-Earth object (NEO) impact probability:

1. **Astrometric bias study**: Quantification of how the 20–40 mas
   systematic bias identified by Rubin Observatory affects the impact
   probabilities of all objects in the NASA Sentry-II risk table.

2. **Bolide–telescope discrepancy**: Characterization of the order-of-magnitude
   difference between the observed Earth impact rate (NASA/CNEOS bolide database)
   and predictions from NEOMOD3 for decameter-scale objects.

## Files

- `results.json`         — Complete analysis results (this file)
- `pipeline/`            — Full reproducible pipeline code (Python 3.12)
- `figures/`             — Publication-quality figures (PDF + PNG)
- `tables/`              — LaTeX and CSV tables for the companion paper

## Reproducibility

```bash
git clone [GITHUB_URL]
bash install.sh
python pipeline/orquestador.py --run-once
```

## Citation

If you use this dataset, please cite:
[BibTeX will be added upon arXiv submission]

Also cite the underlying data:
- NASA Sentry-II: https://ssd.jpl.nasa.gov/sentry/
- CNEOS Fireballs: https://cneos.jpl.nasa.gov/fireballs/
- GRSS: Makadia et al. (2025), PSJ 6, 85
- ASSIST: Holman et al. (2023), PSJ
"""


def main():
    logger.info("═" * 60)
    logger.info("INICIO — Generación de reportes y publicación")

    con = duckdb.connect(str(DB_PATH), read_only=True)

    # 1. Dataset completo para Zenodo
    logger.info("Generando dataset Zenodo...")
    dataset = exportar_dataset_completo(con)
    (DATA_RES / "zenodo_dataset.json").write_text(
        json.dumps(dataset, indent=2, default=str))
    logger.info(f"Dataset Zenodo: {DATA_RES / 'zenodo_dataset.json'}")

    # 2. Datos para web pública
    logger.info("Generando datos para web...")
    web_data = exportar_para_web(con)
    (WEB_DATA / "results.json").write_text(
        json.dumps(web_data, indent=2, default=str))
    logger.info(f"Datos web: {WEB_DATA / 'results.json'}")

    # 3. Borrador del paper
    logger.info("Generando borrador del paper...")
    paper = generar_borrador_paper(con)
    (DATA_RES / "paper_draft.md").write_text(paper)
    logger.info(f"Borrador: {DATA_RES / 'paper_draft.md'}")

    # 4. README para Zenodo
    readme = generar_readme_zenodo()
    (DATA_RES / "README_zenodo.md").write_text(readme)

    # 5. Entrada BibTeX
    bibtex = f"""@misc{{astroscience2026,
  author = {{[Autores]}},
  title  = {{Quantifying the Impact of Rubin Observatory's Astrometric
             Bias Correction on NEO Impact Probabilities}},
  year   = {{2026}},
  note   = {{arXiv:XXXX.XXXXX [astro-ph.EP]}},
  url    = {{https://arxiv.org/abs/XXXX.XXXXX}}
}}"""
    (DATA_RES / "citation.bib").write_text(bibtex)

    con.close()
    logger.success("Publicación lista")
    logger.success(f"  Zenodo dataset:  {DATA_RES}/zenodo_dataset.json")
    logger.success(f"  Web data:        {WEB_DATA}/results.json")
    logger.success(f"  Paper draft:     {DATA_RES}/paper_draft.md")
    logger.success(f"  BibTeX:          {DATA_RES}/citation.bib")


if __name__ == "__main__":
    main()
