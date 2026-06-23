#!/usr/bin/env python3
"""
salud_sistema.py - Verificacion de salud del sistema ASTRO-SCIENCE.
Ejecutado por cron periodicamente. Avisa a Telegram si:
  - Algun servicio esta caido
  - CPU, RAM o disco superan umbrales criticos
  - La base de datos no responde
  - Aparece un hallazgo critico nuevo (objeto peligroso)

No depende de librerias externas salvo requests (para Telegram) y psutil.
"""
import os
import sys
import json
import subprocess
import urllib.request
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path

# --- Configuracion ---
TELEGRAM_TOKEN = os.environ.get("TELEGRAM_TOKEN", "")
TELEGRAM_CHAT  = os.environ.get("TELEGRAM_CHAT_ID", "")
DB_PATH   = "/opt/astro-science/data/science.db"
VENV_PY   = "/opt/astro-science-env/bin/python3"
ESTADO_PREVIO = Path("/opt/astro-science/logs/salud_estado.json")

# Umbrales de alerta
RAM_CRITICA_PCT   = 90
DISCO_CRITICO_PCT = 90
CARGA_CRITICA     = 4.0   # load average por encima de n_nucleos


def enviar_telegram(mensaje):
    if not TELEGRAM_TOKEN or not TELEGRAM_CHAT:
        print("Telegram no configurado, mensaje:", mensaje)
        return False
    url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
    datos = urllib.parse.urlencode({
        "chat_id": TELEGRAM_CHAT,
        "text": mensaje,
        "parse_mode": "HTML",
        "disable_web_page_preview": "true",
    }).encode()
    try:
        with urllib.request.urlopen(url, data=datos, timeout=15) as r:
            return r.status == 200
    except Exception as e:
        print("Error enviando Telegram:", e)
        return False


def servicio_activo(nombre):
    try:
        r = subprocess.run(["systemctl", "is-active", nombre],
                           capture_output=True, text=True, timeout=10)
        return r.stdout.strip() == "active"
    except Exception:
        return False


def metricas_sistema():
    import psutil
    return {
        "ram_pct": psutil.virtual_memory().percent,
        "disco_pct": psutil.disk_usage("/").percent,
        "carga": os.getloadavg()[0],
        "cpu_pct": psutil.cpu_percent(interval=1),
    }


def consultar_db():
    """Devuelve estadisticas clave o None si la DB no responde."""
    codigo = (
        "import duckdb,json;"
        "c=duckdb.connect('%s',read_only=True);"
        "n=c.execute('SELECT COUNT(*) FROM analisis_sesgo_orbital').fetchone()[0];"
        "crit=c.execute('SELECT COUNT(*) FROM analisis_sesgo_orbital WHERE critico AND NOT caotico').fetchone()[0];"
        "peli=c.execute(\"SELECT des, ip_actual, dist_min_orig_ld FROM analisis_sesgo_orbital "
        "WHERE critico AND NOT caotico AND dist_min_orig_ld < 5 ORDER BY ip_actual DESC LIMIT 5\").fetchall();"
        "print(json.dumps({'n':n,'crit':crit,'peli':peli}));"
        "c.close()"
    ) % DB_PATH
    try:
        r = subprocess.run([VENV_PY, "-c", codigo],
                          capture_output=True, text=True, timeout=30)
        if r.returncode == 0 and r.stdout.strip():
            return json.loads(r.stdout.strip())
    except Exception as e:
        print("Error DB:", e)
    return None


def cargar_estado_previo():
    try:
        return json.loads(ESTADO_PREVIO.read_text())
    except Exception:
        return {"peligrosos_avisados": []}


def guardar_estado(estado):
    try:
        ESTADO_PREVIO.write_text(json.dumps(estado))
    except Exception:
        pass


def main():
    problemas = []
    ahora = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    # 1. Servicios
    for svc in ["astro-pipeline", "astro-web"]:
        if not servicio_activo(svc):
            problemas.append(f"⚠️ Servicio <b>{svc}</b> CAIDO")

    # 2. Recursos
    try:
        m = metricas_sistema()
        if m["ram_pct"] > RAM_CRITICA_PCT:
            problemas.append(f"⚠️ RAM al {m['ram_pct']:.0f}%")
        if m["disco_pct"] > DISCO_CRITICO_PCT:
            problemas.append(f"⚠️ Disco al {m['disco_pct']:.0f}%")
        if m["carga"] > CARGA_CRITICA:
            problemas.append(f"⚠️ Carga del sistema: {m['carga']:.1f}")
    except Exception as e:
        problemas.append(f"⚠️ No se pudieron leer metricas: {e}")
        m = {}

    # 3. Base de datos
    db = consultar_db()
    if db is None:
        problemas.append("⚠️ La base de datos no responde")

    # 4. Hallazgos peligrosos nuevos (objetos criticos con aproximacion < 5 LD)
    estado = cargar_estado_previo()
    avisados = set(estado.get("peligrosos_avisados", []))
    nuevos_peligrosos = []
    if db and db.get("peli"):
        for fila in db["peli"]:
            des = fila[0]
            if des not in avisados:
                nuevos_peligrosos.append(fila)
                avisados.add(des)

    # --- Enviar avisos ---
    if problemas:
        msg = f"🔴 <b>ASTRO-SCIENCE — Alerta de salud</b>\n{ahora}\n\n" + "\n".join(problemas)
        enviar_telegram(msg)

    if nuevos_peligrosos:
        lineas = ["🔭 <b>ASTRO-SCIENCE — Hallazgo importante</b>", ahora,
                  "\nObjetos criticos con aproximacion &lt; 5 distancias lunares:"]
        for des, ip, dist in nuevos_peligrosos:
            lineas.append(f"• <b>{des}</b>: IP={ip:.2e}, aprox={dist:.2f} LD")
        enviar_telegram("\n".join(lineas))

    # Guardar estado
    estado["peligrosos_avisados"] = list(avisados)
    estado["ultima_revision"] = ahora
    guardar_estado(estado)

    # Salida para el log del cron
    if problemas:
        print(f"[{ahora}] {len(problemas)} problema(s): " + "; ".join(problemas))
    else:
        extra = f"| DB: {db['n']} obj, {db['crit']} criticos" if db else ""
        cpu = f"CPU {m.get('cpu_pct','?')}%" if m else ""
        print(f"[{ahora}] Sistema OK {cpu} {extra}")


if __name__ == "__main__":
    main()
