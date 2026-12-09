import json
import os

from dotenv import load_dotenv
from flask import Flask, jsonify

load_dotenv()

app = Flask(__name__)

DATA_DIR = os.path.join(app.root_path, "data")

CAMPOS_PUBLICOS = ("id", "slug", "name", "category", "description", "status",
                   "demo_url", "github_url", "technologies", "tags", "year", "featured")


def load_data(filename):
    filepath = os.path.join(DATA_DIR, filename)
    if not os.path.exists(filepath):
        return {}
    with open(filepath, "r", encoding="utf-8") as f:
        return json.load(f)


def get_applications():
    return load_data("applications.json").get("applications", [])


def publico(a):
    return {k: a[k] for k in CAMPOS_PUBLICOS if k in a}


@app.route("/api/projects")
def api_projects():
    apps = get_applications()
    return jsonify({
        "total": len(apps),
        "projects": [publico(a) for a in apps],
    })


@app.route("/api/projects/<slug>")
def api_project(slug):
    apps = get_applications()
    app_data = next((a for a in apps if a.get("slug") == slug), None)
    if not app_data:
        return jsonify({"error": "Not found"}), 404
    return jsonify(publico(app_data))


# Agente de solo lectura (apagado salvo AGENT_ENABLED=true)
try:
    from agent import register_agent
except ImportError:
    from web.agent import register_agent
register_agent(app, get_applications)


@app.route("/health")
def health_check():
    activo = os.getenv("AGENT_ENABLED", "").lower() in ("1", "true", "yes")
    return jsonify({
        "status": "ok",
        "agent_enabled": activo,
        "api_key_configured": bool(os.getenv("GOOGLE_API_KEY")),
    }), 200