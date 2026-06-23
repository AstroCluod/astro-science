"""
web/app.py — Servidor web de resultados científicos
Puerto 8080. Sirve la interfaz pública del proyecto.

Rutas:
  /              → Dashboard principal con estado del pipeline
  /resultados    → Tabla de objetos con cambio de IP
  /bolidos       → Análisis de discrepancia bólidos
  /api/results   → API JSON para consumo externo
  /api/status    → Estado del pipeline en JSON
"""

import json
import os
from datetime import datetime
from pathlib import Path
from flask import Flask, render_template, jsonify, send_from_directory

app = Flask(__name__)

SCI_HOME = Path(os.environ.get("SCI_HOME", "/opt/astro-science"))
WEB_DATA = SCI_HOME / "web" / "static" / "data" / "results.json"
DB_PATH  = Path(os.environ.get("DB_PATH", "/opt/astro-science/data/science.db"))


def _cargar_resultados() -> dict:
    try:
        if WEB_DATA.exists():
            return json.loads(WEB_DATA.read_text())
        return {"ultima_actualizacion": None, "resumen": {}, "objetos": [],
                "tasas_bolidos": [], "hallazgos": []}
    except Exception:
        return {}


@app.route("/")
def index():
    data = _cargar_resultados()
    return render_template("index.html", data=data)


@app.route("/resultados")
def resultados():
    data = _cargar_resultados()
    return render_template("resultados.html", data=data)


@app.route("/bolidos")
def bolidos():
    data = _cargar_resultados()
    return render_template("bolidos.html", data=data)


@app.route("/api/results")
def api_results():
    data = _cargar_resultados()
    return jsonify(data)


@app.route("/api/status")
def api_status():
    try:
        import duckdb
        con = duckdb.connect(str(DB_PATH), read_only=True)
        n_anal = con.execute("SELECT COUNT(*) FROM analisis_sesgo_orbital").fetchone()[0]
        n_sig  = con.execute("SELECT COUNT(*) FROM analisis_sesgo_orbital WHERE significativo").fetchone()[0]
        n_bol  = con.execute("SELECT COUNT(*) FROM bolidos_cneos").fetchone()[0]
        con.close()
        return jsonify({
            "estado": "activo",
            "timestamp": datetime.utcnow().isoformat(),
            "objetos_analizados": n_anal,
            "cambios_significativos": n_sig,
            "bolidos_cneos": n_bol
        })
    except Exception as e:
        return jsonify({"estado": "sin_datos", "error": str(e)})


@app.route("/figuras/<path:filename>")
def figuras(filename):
    fig_dir = SCI_HOME / "data" / "resultados" / "figuras"
    return send_from_directory(str(fig_dir), filename)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8080, debug=False)
