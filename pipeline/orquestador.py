"""
orquestador.py — Orquestador principal del pipeline científico
Ejecutado como servicio systemd permanente.

El pipeline tiene dos modos:
  1. CARGA INICIAL: descarga todos los datos y ejecuta análisis completo
  2. ACTUALIZACIÓN: descarga solo cambios y re-ejecuta análisis afectados

Orden de ejecución:
  01_datos    → Descarga y validación de fuentes
  02_sesgo    → Análisis del sesgo astrométrico
  03_poblacion → Análisis de discrepancia bólidos
  04_orbitas  → Propagaciones de alta precisión para candidatos
  05_estadistica → Análisis estadístico combinado
  06_publicacion → Generación de reportes y web

El orquestador:
  - Gestiona las dependencias entre etapas
  - Detecta si los datos han cambiado para reejecutar lo necesario
  - Registra todo en log_pipeline para trazabilidad
  - No tiene prisa: ejecuta con la máxima calidad
"""

import asyncio
import signal
import sys
import os
import time
import hashlib
import json
import duckdb
import subprocess
from datetime import datetime, timedelta
from pathlib import Path
from loguru import logger

# Configuración
SCI_HOME  = Path(os.environ.get("SCI_HOME",  "/opt/astro-science"))
DB_PATH   = Path(os.environ.get("DB_PATH",   "/opt/astro-science/data/science.db"))
LOG_DIR   = Path(os.environ.get("LOG_DIR",   "/opt/astro-science/logs"))
VENV_PY   = str(Path(os.environ.get("VIRTUAL_ENV", "/opt/astro-science-env")) / "bin/python3")

logger.remove()
logger.add(
    str(LOG_DIR / "pipeline.log"),
    level="DEBUG",
    rotation="100 MB",
    retention="30 days",
    format="{time:YYYY-MM-DD HH:mm:ss} | {level:<8} | {name}:{line} | {message}",
    enqueue=True
)
logger.add(sys.stdout, level="INFO",
           format="<green>{time:HH:mm:ss}</green> | <level>{level:<8}</level> | {message}")

# Estado del pipeline
shutdown_event = asyncio.Event()

def _handle_signal(sig):
    logger.info(f"Señal {sig.name} recibida — apagado limpio")
    shutdown_event.set()


# ── Etapas del pipeline ───────────────────────────────────────────────────────

class Etapa:
    def __init__(self, nombre: str, script: str,
                 intervalo_horas: int, descripcion: str):
        self.nombre       = nombre
        self.script       = SCI_HOME / "pipeline" / script
        self.intervalo    = timedelta(hours=intervalo_horas)
        self.descripcion  = descripcion
        self.ultima_ejec  = None
        self.en_ejecucion = False

    def es_hora(self) -> bool:
        if not self.ultima_ejec:
            return True
        return datetime.utcnow() - self.ultima_ejec >= self.intervalo

    async def ejecutar(self) -> bool:
        if self.en_ejecucion:
            logger.debug(f"[{self.nombre}] Ya en ejecución, saltando")
            return False

        self.en_ejecucion = True
        t0 = time.time()
        logger.info(f"[{self.nombre}] INICIO — {self.descripcion}")

        try:
            proc = await asyncio.create_subprocess_exec(
                VENV_PY, str(self.script),
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.STDOUT,
                env={**os.environ}
            )
            stdout, _ = await proc.communicate()

            if proc.returncode == 0:
                dur = time.time() - t0
                self.ultima_ejec = datetime.utcnow()
                logger.success(f"[{self.nombre}] COMPLETADO en {dur:.0f}s")
                self._registrar(True, dur, "")
                return True
            else:
                err = stdout.decode()[-500:] if stdout else ""
                logger.error(f"[{self.nombre}] ERROR (rc={proc.returncode}): {err}")
                self._registrar(False, time.time()-t0, err)
                return False

        except Exception as e:
            logger.error(f"[{self.nombre}] EXCEPCIÓN: {e}")
            self._registrar(False, time.time()-t0, str(e))
            return False
        finally:
            self.en_ejecucion = False

    def _registrar(self, exito: bool, dur: float, msg: str):
        try:
            con = duckdb.connect(str(DB_PATH))
            con.execute("""
                INSERT INTO log_pipeline
                (etapa, accion, exito, duracion_s, mensaje, timestamp)
                VALUES (?,?,?,?,?,?)
            """, [self.nombre, "ejecucion", exito, round(dur,1), msg[:500],
                  datetime.utcnow()])
            con.close()
        except: pass


# ── Definición de todas las etapas ───────────────────────────────────────────

ETAPAS = [
    # ─ Datos fuente ─────────────────────────────────────────────────────────
    # MPCORB se actualiza diariamente, pero su procesamiento lleva horas
    # Lo actualizamos semanalmente para no sobrecargar el servidor
    Etapa("01_datos",
          "01_datos/descargador.py",
          intervalo_horas=168,   # 7 días
          descripcion="Descarga MPCORB, NEAs, bólidos CNEOS, Sentry-II"),

    # ─ Análisis científicos ──────────────────────────────────────────────────
    # Después de la primera carga, estos se ejecutan automáticamente
    Etapa("02_sesgo",
          "02_sesgo/analisis_sesgo.py",
          intervalo_horas=168,
          descripcion="Análisis del sesgo astrométrico 20-40 mas → variación IP"),

    Etapa("03_poblacion",
          "03_poblacion/discrepancia_bolidos.py",
          intervalo_horas=720,   # 30 días (los datos de bólidos cambian poco)
          descripcion="Discrepancia bólidos CNEOS vs. modelos telescópicos"),

    # ─ Alta precisión (lento, ejecutar solo cuando hay candidatos) ───────────
    Etapa("04_orbitas",
          "04_orbitas/propagacion_alta_precision.py",
          intervalo_horas=336,   # 14 días
          descripcion="Propagación 200 años con GRSS/ASSIST para candidatos significativos"),

    # ─ Estadística y publicación ─────────────────────────────────────────────
    Etapa("05_estadistica",
          "05_estadistica/analisis_combinado.py",
          intervalo_horas=168,
          descripcion="Análisis estadístico combinado de ambos estudios"),

    Etapa("06_publicacion",
          "06_publicacion/generar_reportes.py",
          intervalo_horas=24,
          descripcion="Genera reportes, actualiza web y prepara publicaciones"),
]


# ── Bucle principal ───────────────────────────────────────────────────────────

async def scheduler():
    """
    Scheduler simple: comprueba cada hora qué etapas deben ejecutarse.
    Las etapas se ejecutan secuencialmente para no saturar recursos.
    La primera vez ejecuta 01_datos inmediatamente.
    """
    logger.info("Scheduler iniciado")

    # Primera ejecución: cargar datos
    primera_vez = not DB_PATH.exists() or (
        duckdb.connect(str(DB_PATH))
        .execute("SELECT COUNT(*) FROM mpcorb_neo")
        .fetchone()[0] == 0
        if DB_PATH.exists() else True
    )

    if primera_vez:
        logger.info("Primera ejecución — cargando datos iniciales")
        await ETAPAS[0].ejecutar()  # 01_datos

    while not shutdown_event.is_set():
        for etapa in ETAPAS:
            if shutdown_event.is_set():
                break
            if etapa.es_hora():
                await etapa.ejecutar()
                # Pequeña pausa entre etapas para no saturar
                await asyncio.sleep(30)

        # Esperar 30 minutos antes de la siguiente comprobación
        logger.debug("Scheduler durmiendo 30 min...")
        try:
            await asyncio.wait_for(shutdown_event.wait(), timeout=1800)
        except asyncio.TimeoutError:
            pass  # Normal: no hay señal de apagado


async def monitor():
    """Imprime estado cada hora."""
    while not shutdown_event.is_set():
        try:
            await asyncio.sleep(3600)
            if shutdown_event.is_set(): break

            con = duckdb.connect(str(DB_PATH), read_only=True)
            n_analisis   = con.execute("SELECT COUNT(*) FROM analisis_sesgo_orbital").fetchone()[0]
            n_sig        = con.execute("SELECT COUNT(*) FROM analisis_sesgo_orbital WHERE significativo").fetchone()[0]
            n_hallazgos  = con.execute("SELECT COUNT(*) FROM hallazgos_publicables").fetchone()[0]
            n_bolidos    = con.execute("SELECT COUNT(*) FROM bolidos_cneos").fetchone()[0]
            con.close()

            logger.info("═ ESTADO PIPELINE ═══════════════════")
            logger.info(f"  Objetos Sentry analizados:    {n_analisis}")
            logger.info(f"  Cambios significativos de IP: {n_sig}")
            logger.info(f"  Hallazgos publicables:        {n_hallazgos}")
            logger.info(f"  Bólidos CNEOS en DB:          {n_bolidos}")
        except Exception as e:
            logger.warning(f"Error en monitor: {e}")


async def main():
    logger.info("═" * 60)
    logger.info("ASTRO-SCIENCE v1.0 — Pipeline científico iniciado")
    logger.info(f"DB: {DB_PATH}")
    logger.info(f"SCI_HOME: {SCI_HOME}")
    logger.info(f"Etapas: {[e.nombre for e in ETAPAS]}")
    logger.info("═" * 60)

    loop = asyncio.get_event_loop()
    for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        loop.add_signal_handler(sig, _handle_signal, sig)

    await asyncio.gather(scheduler(), monitor())
    logger.info("Pipeline científico detenido correctamente")


if __name__ == "__main__":
    asyncio.run(main())
