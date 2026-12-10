"""Agente de solo lectura sobre los proyectos del portafolio.

Herramientas: listar_proyectos y estado_demo. Solo consultan las URLs que vienen
de applications.json: el modelo nunca elige una URL. La ruta POST /api/agent
esta apagada por defecto (AGENT_ENABLED=true la activa).
"""
import os
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor

import requests
from flask import jsonify, request, Response, stream_with_context

try:
    import docs_rag
except ImportError:
    from web import docs_rag

import logging
log = logging.getLogger("berrio.agent")

# === SSRF_GUARD_BERRÍO_AI v5 ===
import socket
import ipaddress
from urllib.parse import urlparse

_REDES_BLOQUEADAS = [
    ipaddress.ip_network('0.0.0.0/8'),
    ipaddress.ip_network('10.0.0.0/8'),
    ipaddress.ip_network('100.64.0.0/10'),
    ipaddress.ip_network('127.0.0.0/8'),
    ipaddress.ip_network('169.254.0.0/16'),
    ipaddress.ip_network('172.16.0.0/12'),
    ipaddress.ip_network('192.0.0.0/24'),
    ipaddress.ip_network('192.0.2.0/24'),
    ipaddress.ip_network('192.168.0.0/16'),
    ipaddress.ip_network('198.18.0.0/15'),
    ipaddress.ip_network('198.51.100.0/24'),
    ipaddress.ip_network('203.0.113.0/24'),
    ipaddress.ip_network('224.0.0.0/4'),
    ipaddress.ip_network('240.0.0.0/4'),
    ipaddress.ip_network('::1/128'),
    ipaddress.ip_network('::ffff:0:0/96'),
    ipaddress.ip_network('fc00::/7'),
    ipaddress.ip_network('fe80::/10'),
    ipaddress.ip_network('ff00::/8'),
]
_HOSTS_BLOQUEADOS = {'localhost', 'localhost.localdomain', 'ip6-localhost',
                     'ip6-loopback', 'metadata.google.internal'}
_PUERTOS_PERMITIDOS = {80, 443, 8080, 8443, 5000}


def _es_url_segura(url):
    """True solo si la URL es http/https, sin credenciales, puerto permitido,
    host no reservado, y resuelve SOLO a IPs publicas.
    Deuda tecnica: no protege contra DNS rebinding (requiere HTTPAdapter).
    """
    try:
        partes = urlparse(url)
    except (ValueError, AttributeError):
        return False
    if partes.scheme not in ('http', 'https'):
        return False
    if partes.username or partes.password:
        return False
    host = partes.hostname
    if not host:
        return False
    if host.lower() in _HOSTS_BLOQUEADOS:
        return False
    try:
        puerto = partes.port
    except ValueError:
        return False
    if puerto is not None and puerto not in _PUERTOS_PERMITIDOS:
        return False
    try:
        infos = socket.getaddrinfo(host, None)
    except (socket.gaierror, UnicodeError, OSError):
        return False
    for familia, _, _, _, sockaddr in infos:
        try:
            ip = ipaddress.ip_address(sockaddr[0])
        except ValueError:
            return False
        for red in _REDES_BLOQUEADAS:
            if ip in red:
                return False
    return True
# === FIN SSRF_GUARD_BERRÍO_AI v5 ===


MODELO_DEFECTO = "gemini-3.5-flash-lite"
API_BASE = "https://generativelanguage.googleapis.com/v1beta"
MAX_PREGUNTA = 300
MAX_PASOS = 3
TIMEOUT_DEMO = 12
LENTA_SEG = 6
CACHE_SEG = 120
CACHE_FALLO_SEG = 15
LIMITE_IP_MIN = 5
LIMITE_GLOBAL_HORA = 30

ESTADOS_CAIDOS = ("sin_respuesta", "error")
ESTADOS_ACTIVOS = ("online", "lenta")

SISTEMA = (
    "Eres el asistente del portafolio de Álvaro Berrío. Responde en español, breve y directo. "
    "Usa solo las herramientas para saber el estado de los proyectos y no inventes datos. "
    "'sin_respuesta' puede significar que la demo está dormida (plan gratuito) o caída; no afirmes que está caída y sugiere volver a preguntar en un minuto. Solo 'error' es un fallo confirmado. "
    "Para preguntas sobre qué hace un proyecto, su tecnología o cómo funciona, usa buscar_docs y cita el proyecto y el archivo de origen; si no hay fragmentos relevantes, dilo sin inventar."
)

HERRAMIENTAS = {"functionDeclarations": [
    {"name": "listar_proyectos",
     "description": "Lista los proyectos con demo y su estado, comprobado ahora.",
     "parameters": {"type": "OBJECT",
                    "properties": {"estado": {"type": "STRING", "description": "caido, activo o todos"}},
                    "required": ["estado"]}},
    {"name": "estado_demo",
     "description": "Comprueba ahora si la demo de un proyecto responde, a partir de su slug.",
     "parameters": {"type": "OBJECT",
                    "properties": {"slug": {"type": "STRING", "description": "slug del proyecto"}},
                    "required": ["slug"]}},
    {"name": "buscar_docs",
     "description": "Busca en la documentación pública de los proyectos (README y fichas del portafolio) y devuelve fragmentos con su archivo de origen.",
     "parameters": {"type": "OBJECT",
                    "properties": {"consulta": {"type": "STRING", "description": "palabras clave de lo que se quiere saber"},
                                   "slug": {"type": "STRING", "description": "slug del proyecto para limitar la búsqueda (opcional)"}},
                    "required": ["consulta"]}},
]}

_cache = {}


def comprobar_url(url, get=requests.get, _validar=True):
    """online / lenta / sin_respuesta / error. Una peticion GET, sin leer el cuerpo."""
    if _validar and not _es_url_segura(url):
        return "error"
    previo = _cache.get(url)
    if previo and time.monotonic() - previo[0] < (CACHE_SEG if previo[1] in ESTADOS_ACTIVOS else CACHE_FALLO_SEG):
        return previo[1]
    inicio = time.monotonic()
    try:
        r = get(url, timeout=TIMEOUT_DEMO, stream=True, allow_redirects=False, headers={"User-Agent": "berrio-agent/1.0"})
        codigo = r.status_code
        r.close()
        if codigo >= 400:
            estado = "error"
        else:
            estado = "online" if time.monotonic() - inicio < LENTA_SEG else "lenta"
    except requests.Timeout:
        estado = "sin_respuesta"
    except requests.RequestException:
        estado = "error"
    _cache[url] = (time.monotonic(), estado)
    return estado


def _fila(a, estado):
    return {"slug": a.get("slug"), "nombre": a.get("name"), "status": a.get("status"),
            "demo_url": a.get("demo_url"), "estado": estado}


def listar_proyectos(apps, estado, chequear):
    con_demo = [a for a in apps if a.get("demo_url")]
    if not con_demo:
        return {"total": 0, "proyectos": []}
    with ThreadPoolExecutor(max_workers=min(10, len(con_demo))) as pool:
        estados = list(pool.map(lambda a: chequear(a["demo_url"]), con_demo))
    filas = [_fila(a, e) for a, e in zip(con_demo, estados)]
    filtro = {"caido": ESTADOS_CAIDOS, "activo": ESTADOS_ACTIVOS}.get(str(estado or "").lower())
    if filtro:
        filas = [f for f in filas if f["estado"] in filtro]
    return {"total": len(filas), "proyectos": filas}


def estado_demo(apps, slug, chequear):
    for a in apps:
        if a.get("slug") == slug and a.get("demo_url"):
            return _fila(a, chequear(a["demo_url"]))
    return {"error": "No hay un proyecto con demo y ese slug."}


def ejecutar(nombre, args, apps, chequear):
    args = args or {}
    if nombre == "listar_proyectos":
        return listar_proyectos(apps, args.get("estado"), chequear)
    if nombre == "estado_demo":
        return estado_demo(apps, str(args.get("slug", "")), chequear)
    if nombre == "buscar_docs":
        return docs_rag.buscar(str(args.get("consulta", "")), args.get("slug"))
    return {"error": "Herramienta desconocida."}


MODELOS_RESPALDO = ("gemini-3.5-flash",)
ESTADOS_REINTENTABLES = (404, 429, 500, 503)


def _gemini(post, clave, modelo, contenido):
    candidatos = [modelo] + [m for m in MODELOS_RESPALDO if m != modelo]
    for i, m in enumerate(candidatos):
        r = post(f"{API_BASE}/models/{m}:generateContent",
                 headers={"x-goog-api-key": clave}, timeout=35,
                 json={"systemInstruction": {"parts": [{"text": SISTEMA}]},
                       "contents": contenido, "tools": [HERRAMIENTAS]})
        if getattr(r, "status_code", 200) in ESTADOS_REINTENTABLES and i < len(candidatos) - 1:
            log.warning("gemini modelo=%s http=%s: probando respaldo", m, r.status_code)
            continue
        r.raise_for_status()
        if i:
            log.info("gemini respondio con el modelo de respaldo=%s", m)
        return r.json()


def responder(pregunta, apps, clave, modelo, chequear=comprobar_url, post=requests.post):
    contenido = [{"role": "user", "parts": [{"text": pregunta}]}]
    for _ in range(MAX_PASOS):
        partes = _gemini(post, clave, modelo, contenido)["candidates"][0]["content"]["parts"]
        llamadas = [p["functionCall"] for p in partes if "functionCall" in p]
        if not llamadas:
            return "".join(p.get("text", "") for p in partes).strip()
        contenido.append({"role": "model", "parts": partes})
        contenido.append({"role": "user", "parts": [
            {"functionResponse": {"name": ll["name"],
                                  "response": {"result": ejecutar(ll["name"], ll.get("args"), apps, chequear)}}}
            for ll in llamadas
        ]})
    return "No pude completar la consulta. Prueba con una pregunta más concreta."



# === STREAMING SSE ===
import json as _json


def _gemini_stream(clave, modelo, contenido):
    """Llama a Gemini en modo stream y devuelve un generador de chunks."""
    url = f"{API_BASE}/models/{modelo}:streamGenerateContent?alt=sse"
    payload = {
        "systemInstruction": {"parts": [{"text": SISTEMA}]},
        "contents": contenido,
        "tools": [HERRAMIENTAS],
    }
    with requests.post(url, json=payload, headers={"x-goog-api-key": clave}, stream=True, timeout=120) as r:
        r.raise_for_status()
        for linea in r.iter_lines():
            if not linea:
                continue
            if isinstance(linea, bytes):
                linea = linea.decode("utf-8")
            if linea.startswith("data: "):
                payload_str = linea[6:].strip()
                if payload_str and payload_str != "[DONE]":
                    try:
                        yield _json.loads(payload_str)
                    except _json.JSONDecodeError:
                        continue


def responder_stream(pregunta, apps, clave, modelo, chequear=comprobar_url):
    """Generador que produce eventos SSE para el frontend."""
    contenido = [{"role": "user", "parts": [{"text": pregunta}]}]

    for _paso in range(MAX_PASOS):
        yield {"type": "status", "content": "Pensando..."}
        function_calls_pendientes = []

        for chunk in _gemini_stream(clave, modelo, contenido):
            candidates = chunk.get("candidates", [])
            if not candidates:
                continue
            parts = candidates[0].get("content", {}).get("parts", [])
            for p in parts:
                if "functionCall" in p:
                    function_calls_pendientes.append(p["functionCall"])
                elif "text" in p:
                    yield {"type": "token", "content": p["text"]}

        if not function_calls_pendientes:
            yield {"type": "done", "content": ""}
            return

        contenido.append({"role": "model", "parts": [
            {"functionCall": fc} for fc in function_calls_pendientes
        ]})

        responses = []
        for fc in function_calls_pendientes:
            yield {"type": "tool_call", "content": f"Ejecutando {fc['name']}..."}
            resultado = ejecutar(fc["name"], fc.get("args"), apps, chequear)
            yield {"type": "tool_result", "content": _json.dumps(resultado, ensure_ascii=False)[:200]}
            responses.append({
                "functionResponse": {
                    "name": fc["name"],
                    "response": {"result": resultado},
                }
            })
        contenido.append({"role": "user", "parts": responses})

    yield {"type": "done", "content": "Limite de pasos alcanzado."}
# === FIN STREAMING SSE ===

class Limitador:
    """Limite en memoria: por IP (por minuto) y global (por hora)."""

    def __init__(self, por_ip=LIMITE_IP_MIN, global_hora=LIMITE_GLOBAL_HORA, reloj=time.monotonic):
        self.por_ip, self.global_hora, self.reloj = por_ip, global_hora, reloj
        self.ips, self.todos = {}, deque()

    def permitir(self, ip):
        ahora = self.reloj()
        while self.todos and ahora - self.todos[0] > 3600:
            self.todos.popleft()
        if len(self.ips) > 1000:
            self.ips.clear()
        cola = self.ips.setdefault(ip, deque())
        while cola and ahora - cola[0] > 60:
            cola.popleft()
        if len(cola) >= self.por_ip or len(self.todos) >= self.global_hora:
            return False
        cola.append(ahora)
        self.todos.append(ahora)
        return True


def register_agent(app, get_apps, chequear=comprobar_url, post=requests.post, limitador=None):
    limitador = limitador or Limitador()

    @app.route("/api/agent", methods=["POST"])
    def api_agent():
        if os.environ.get("AGENT_ENABLED", "").lower() not in ("1", "true", "yes"):
            return jsonify({"error": "Agente desactivado"}), 404
        clave = os.environ.get("GOOGLE_API_KEY")
        if not clave:
            return jsonify({"error": "Agente sin configurar"}), 503
        ip = request.headers.get("X-Forwarded-For", "").split(",")[0].strip() or request.remote_addr or "?"
        if not limitador.permitir(ip):
            return jsonify({"error": "Demasiadas consultas, intenta más tarde"}), 429
        datos = request.get_json(silent=True) or {}
        pregunta = datos.get("pregunta")
        if not isinstance(pregunta, str) or not pregunta.strip() or len(pregunta) > MAX_PREGUNTA:
            return jsonify({"error": f"La pregunta debe tener entre 1 y {MAX_PREGUNTA} caracteres"}), 400
        modelo = os.environ.get("GEMINI_MODEL") or MODELO_DEFECTO
        t0 = time.monotonic()
        try:
            texto = responder(pregunta.strip(), get_apps(), clave, modelo, chequear, post)
        except requests.RequestException as e:
            resp = getattr(e, "response", None)
            log.warning("gemini externo: %s http=%s dur=%.1fs", type(e).__name__, getattr(resp, "status_code", "-"), time.monotonic() - t0)
            return jsonify({"error": "El modelo no respondi\u00f3"}), 502
        except (KeyError, IndexError, ValueError) as e:
            log.warning("gemini respuesta inesperada: %s dur=%.1fs", type(e).__name__, time.monotonic() - t0)
            return jsonify({"error": "El modelo no respondió"}), 502
        return jsonify({"respuesta": texto})

    @app.route("/api/agent/stream", methods=["POST"])
    def api_agent_stream():
        if os.environ.get("AGENT_ENABLED", "").lower() not in ("1", "true", "yes"):
            return jsonify({"error": "Agente desactivado"}), 404
        clave = os.environ.get("GOOGLE_API_KEY")
        if not clave:
            return jsonify({"error": "Agente sin configurar"}), 503
        ip = request.headers.get("X-Forwarded-For", "").split(",")[0].strip() or request.remote_addr or "?"
        if not limitador.permitir(ip):
            return jsonify({"error": "Demasiadas consultas, intenta mas tarde"}), 429
        datos = request.get_json(silent=True) or {}
        pregunta = datos.get("pregunta")
        if not isinstance(pregunta, str) or not pregunta.strip() or len(pregunta) > MAX_PREGUNTA:
            return jsonify({"error": f"La pregunta debe tener entre 1 y {MAX_PREGUNTA} caracteres"}), 400
        modelo = os.environ.get("GEMINI_MODEL") or MODELO_DEFECTO

        def generar_eventos():
            try:
                for evento in responder_stream(pregunta.strip(), get_apps(), clave, modelo, chequear):
                    yield f"data: {_json.dumps(evento, ensure_ascii=False)}\n\n"
            except Exception as e:
                log.error("stream error: %s", type(e).__name__)
                yield f"data: {_json.dumps({'type': 'error', 'content': 'El modelo no respondio'})}\n\n"

        return Response(
            stream_with_context(generar_eventos()),
            mimetype="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "X-Accel-Buffering": "no",
                "Connection": "keep-alive",
            },
        )


