# Plan de Publicación Científica
## ASTRO-SCIENCE — Sesgo Astrométrico NEO + Discrepancia Bólidos

---

## Filosofía

**Publicar rápido, publicar abierto, publicar todo.**
La ciencia de defensa planetaria es urgente por definición.
No esperamos al peer review para compartir resultados preliminares.

---

## Canal 1 — arXiv (preprint inmediato)

**URL:** https://arxiv.org/submit
**Categoría:** `astro-ph.EP` (Earth and Planetary Astrophysics)
**Segunda categoría:** `astro-ph.IM` (Instrumentation and Methods)

**Cuándo:** En cuanto el análisis de sesgo tenga resultados para ≥20 objetos.
No esperar al análisis completo. Actualizar el preprint cuando haya más datos.

**Ventajas:**
- Visibilidad inmediata en la comunidad astronómica mundial
- Índexado en NASA/ADS y Google Scholar
- Citable con DOI permanente
- Permite versiones posteriores

**Estructura del preprint (ver `data/resultados/paper_draft.md`):**
1. Abstract — 150 palabras, cifras concretas
2. Introduction — contexto Rubin + discrepancia bólidos
3. Data & Methods — transparente y reproducible
4. Results — tablas y figuras generadas por el pipeline
5. Discussion — implicaciones para defensa planetaria
6. Conclusions
7. Data Availability — apuntar a Zenodo + GitHub

---

## Canal 2 — Zenodo (dataset reproducible con DOI)

**URL:** https://zenodo.org
**Comunidad:** `astronomy` + `planetary-science`

**Qué subir:**
- `zenodo_dataset.json` — resultados completos en JSON
- `figures/` — todas las figuras en PDF y PNG
- `tables/` — tablas en CSV y LaTeX
- `README_zenodo.md` — descripción del dataset
- `pipeline/` — código del pipeline (o link a GitHub)

**Cuándo:** Simultáneamente con el preprint arXiv.
El DOI de Zenodo va en el paper como "Data Availability".

**Ventajas:**
- DOI citable independiente para los datos
- Preservación a largo plazo (CERN)
- Versionado: los datos pueden actualizarse manteniendo DOI

---

## Canal 3 — GitHub (código abierto)

**URL:** github.com/[usuario]/astro-science
**Licencia:** GPLv3 (compatible con GRSS, que también es GPLv3)

**Qué publicar:**
```
astro-science/
├── install.sh              ← Un comando instala todo
├── pipeline/               ← Todo el código del análisis
├── config/science.env      ← Todos los parámetros documentados
├── docs/
│   ├── PLAN_PUBLICACION.md (este fichero)
│   └── METHODOLOGY.md
├── notebooks/              ← Jupyter notebooks para exploración
│   ├── 01_sesgo_exploratorio.ipynb
│   └── 02_bolidos_analisis.ipynb
└── README.md               ← Instrucciones completas
```

**Cuándo:** Antes del preprint arXiv.
El código debe estar público antes de que el paper sea citado.

**Ventajas:**
- Reproducibilidad total — cualquier astrónomo puede repetir el análisis
- Issues = feedback de la comunidad
- Contribuciones externas posibles (PR)
- Zenodo integrado → DOI automático para cada release

---

## Canal 4 — Web propia (VPS, resultados en tiempo real)

**URL:** http://IP_DEL_VPS:8080 (y luego con dominio propio)
**Tecnología:** Flask + Gunicorn + Nginx

**Contenido:**
- Dashboard con estado del pipeline en tiempo real
- Tabla de todos los objetos Sentry analizados
- Alertas cuando un objeto cambia de categoría de riesgo
- API pública en `/api/results` y `/api/status`

**Configurar dominio (opcional pero recomendado):**
```bash
# En Hetzner, asignar IP flotante y apuntar dominio
# En el servidor:
apt-get install certbot python3-certbot-nginx
certbot --nginx -d tu-dominio.com
```

**Ventajas:**
- Visibilidad continua del proyecto
- La comunidad puede monitorizar los resultados sin descargar nada
- Demuestra que el pipeline está activo y funcionando

---

## Canal 5 — Revista científica revisada por pares

**Objetivo primario:** The Planetary Science Journal (PSJ)
- Open access, publicado por AAS
- Tiempo de revisión típico: 2-4 meses
- Sin cargo de publicación para autores sin fondos (waiver disponible)
- Mismo editorial board que Astrophysical Journal

**Alternativas:**
- Astronomy & Astrophysics (A&A) — europea, muy respetada, open access
- The Astronomical Journal (AJ) — AAS, open access

**Cuándo:** Después del preprint arXiv, una vez que la comunidad
haya podido dar feedback y el análisis esté completo.

**Formato:** AASTeX6.3 (LaTeX)
- Las figuras generadas por el pipeline son PDF → directamente usables
- Las tablas se generan en LaTeX → directamente usables
- El borrador `paper_draft.md` se convierte a AASTeX

---

## Canal 6 — Comunidades científicas y notificaciones

### Minor Planet Center (MPC)
Si identificamos un objeto cuya IP cambia significativamente,
comunicarlo directamente al MPC mediante su formulario oficial:
https://www.minorplanetcenter.net/contact

### MPEC (Minor Planet Electronic Circular)
Para objetos con cambios muy significativos (Torino ≥ 1 después de corrección).

### NASA/JPL Sentry team
Contactar directamente: cneos@jpl.nasa.gov
Compartir los resultados antes de publicar como cortesía profesional.

### ESA NEOCC
Para objetos que también aparecen en su Risk List:
neo.ssa.esa.int

### Listas de correo / foros astronómicos
- Minor Planet Mailing List (MPML)
- AAS Minor Planets Division
- IAU Working Group on Near-Earth Objects

---

## Cronograma sugerido

```
Semana 1-2:   Instalar VPS, ejecutar pipeline por primera vez
Semana 3-4:   Verificar resultados manualmente, ajustar parámetros
Semana 5-6:   GitHub público + README completo
Semana 7:     Zenodo release v1.0
Semana 7:     Preprint arXiv (borrador preliminar)
Semana 8-10:  Obtener feedback de la comunidad
Semana 12:    Análisis completo (todos los objetos Sentry)
Semana 14:    Actualizar preprint arXiv con resultados completos
Semana 16+:   Enviar a PSJ
```

---

## Criterios para preprint "publicable"

Un resultado está listo para arXiv cuando:
1. ✅ ≥20 objetos Sentry analizados con el mismo método
2. ✅ Al menos 1 resultado significativo (|Δlog IP| > 0.3)
3. ✅ Figura 1 generada (distribución de Δlog IP)
4. ✅ Figura 3 generada (bólidos vs NEOMOD3)
5. ✅ Código en GitHub con README
6. ✅ Dataset en Zenodo con DOI
7. ✅ Borrador tiene abstract, metodología y al menos resultados preliminares

---

## Notas éticas

- Antes de publicar resultados sobre un objeto específico con IP alta,
  contactar con JPL Sentry team y ESA NEOCC para validación cruzada.
- No hacer afirmaciones públicas sobre objetos individuales antes
  de que el pipeline haya convergido para ese objeto.
- Todos los resultados son "preliminary" hasta peer review.
- Citar todas las fuentes de datos y herramientas de software.
