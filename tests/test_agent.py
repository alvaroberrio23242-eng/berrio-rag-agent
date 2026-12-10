import itertools
import json
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "web"))
import agent
import requests
from app import app as app_real
from flask import Flask

PROHIBIDOS = ("commercial", "commercial_priority", "pricing_status",
              "service_available", "problem", "solution", "case_study", "cta")
PERMITIDOS = {"slug", "nombre", "status", "demo_url", "estado"}

APPS = [
    {"slug": "a", "name": "A", "status": "live", "demo_url": "https://a.example",
     "commercial": {"precio": 1}, "pricing_status": "x", "cta": "y"},
    {"slug": "b", "name": "B", "status": "live", "demo_url": "https://b.example", "problem": "p"},
    {"slug": "c", "name": "C", "status": "wip"},
]
ESTADOS = {"https://a.example": "online", "https://b.example": "sin_respuesta"}


def chequear(url):
    return ESTADOS[url]


class Resp:
    def __init__(self, data=None, codigo=200):
        self._d, self.status_code = data, codigo

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(str(self.status_code))

    def json(self):
        return self._d

    def close(self):
        pass


def texto(t):
    return Resp({"candidates": [{"content": {"parts": [{"text": t}]}}]})


def llamada(nombre, **args):
    return Resp({"candidates": [{"content": {"parts": [{"functionCall": {"name": nombre, "args": args}}]}}]})


def post_secuencia(respuestas):
    it, registro = iter(respuestas), []

    def post(url, **kw):
        registro.append(json.loads(json.dumps(kw["json"])))
        return next(it)
    post.registro = registro
    return post


class Herramientas(unittest.TestCase):
    def test_listar_todos_omite_sin_demo(self):
        r = agent.listar_proyectos(APPS, "todos", chequear)
        self.assertEqual(r["total"], 2)
        self.assertEqual({p["slug"] for p in r["proyectos"]}, {"a", "b"})

    def test_listar_caido(self):
        r = agent.listar_proyectos(APPS, "caido", chequear)
        self.assertEqual([p["slug"] for p in r["proyectos"]], ["b"])

    def test_listar_activo(self):
        r = agent.listar_proyectos(APPS, "activo", chequear)
        self.assertEqual([p["slug"] for p in r["proyectos"]], ["a"])

    def test_salida_sin_campos_comerciales(self):
        r = agent.listar_proyectos(APPS, "todos", chequear)
        texto_json = json.dumps(r)
        for campo in PROHIBIDOS:
            self.assertNotIn(campo, texto_json)
        for p in r["proyectos"]:
            self.assertLessEqual(set(p), PERMITIDOS)

    def test_estado_demo_usa_la_url_del_dato(self):
        llamadas = []

        def registrar(url):
            llamadas.append(url)
            return "online"
        self.assertEqual(agent.estado_demo(APPS, "a", registrar)["estado"], "online")
        self.assertEqual(llamadas, ["https://a.example"])
        self.assertIn("error", agent.estado_demo(APPS, "https://evil.example", registrar))
        self.assertEqual(llamadas, ["https://a.example"])

    def test_herramienta_desconocida(self):
        self.assertIn("error", agent.ejecutar("borrar_todo", {}, APPS, chequear))


class ComprobarUrl(unittest.TestCase):
    def setUp(self):
        agent._cache.clear()

    def test_online(self):
        self.assertEqual(agent.comprobar_url("https://x", get=lambda *a, **k: Resp(codigo=200), _validar=False), "online")

    def test_error_http(self):
        self.assertEqual(agent.comprobar_url("https://x", get=lambda *a, **k: Resp(codigo=503), _validar=False), "error")

    def test_timeout_es_sin_respuesta(self):
        def get(*a, **k):
            raise requests.Timeout()
        self.assertEqual(agent.comprobar_url("https://x", get=get, _validar=False), "sin_respuesta")

    def test_error_de_conexion(self):
        def get(*a, **k):
            raise requests.ConnectionError()
        self.assertEqual(agent.comprobar_url("https://x", get=get, _validar=False), "error")


    def test_fallo_cacheado_poco_tiempo(self):
        import time
        agent._cache["https://x"] = (time.monotonic() - 20, "sin_respuesta")
        self.assertEqual(agent.comprobar_url("https://x", get=lambda *a, **k: Resp(codigo=200), _validar=False), "online")

    def test_exito_cacheado_mas_tiempo(self):
        import time
        agent._cache["https://x"] = (time.monotonic() - 20, "online")

        def get(*a, **k):
            raise requests.ConnectionError()
        self.assertEqual(agent.comprobar_url("https://x", get=get, _validar=False), "online")


class Responder(unittest.TestCase):
    def test_usa_herramienta_y_devuelve_texto(self):
        post = post_secuencia([llamada("listar_proyectos", estado="caido"), texto("B está sin respuesta.")])
        r = agent.responder("¿qué está caído?", APPS, "clave", "modelo", chequear, post)
        self.assertEqual(r, "B está sin respuesta.")
        ultimo = post.registro[1]["contents"][-1]["parts"][0]["functionResponse"]
        self.assertEqual(ultimo["name"], "listar_proyectos")
        self.assertIn("b", json.dumps(ultimo))

    def test_limite_de_pasos(self):
        post = post_secuencia(itertools.repeat(llamada("listar_proyectos", estado="todos")))
        r = agent.responder("hola", APPS, "clave", "modelo", chequear, post)
        self.assertIn("No pude", r)
        self.assertEqual(len(post.registro), agent.MAX_PASOS)


class Ruta(unittest.TestCase):
    def cliente(self, post=None, limitador=None):
        app = Flask("prueba")
        agent.register_agent(app, lambda: APPS, chequear, post or post_secuencia([texto("ok")] * 10), limitador)
        return app.test_client()

    def test_desactivada_por_defecto(self):
        with patch.dict(os.environ, {"AGENT_ENABLED": "", "GOOGLE_API_KEY": "k"}):
            self.assertEqual(self.cliente().post("/api/agent", json={"pregunta": "hola"}).status_code, 404)

    def test_sin_clave(self):
        with patch.dict(os.environ, {"AGENT_ENABLED": "true", "GOOGLE_API_KEY": ""}):
            self.assertEqual(self.cliente().post("/api/agent", json={"pregunta": "hola"}).status_code, 503)

    def test_pregunta_invalida(self):
        with patch.dict(os.environ, {"AGENT_ENABLED": "true", "GOOGLE_API_KEY": "k"}):
            c = self.cliente()
            self.assertEqual(c.post("/api/agent", json={"pregunta": ""}).status_code, 400)
            self.assertEqual(c.post("/api/agent", json={"pregunta": "x" * 301}).status_code, 400)
            self.assertEqual(c.post("/api/agent", json={"pregunta": 5}).status_code, 400)

    def test_respuesta_correcta(self):
        with patch.dict(os.environ, {"AGENT_ENABLED": "true", "GOOGLE_API_KEY": "k"}):
            r = self.cliente().post("/api/agent", json={"pregunta": "hola"})
            self.assertEqual(r.status_code, 200)
            self.assertEqual(r.get_json()["respuesta"], "ok")

    def test_limite_por_ip(self):
        with patch.dict(os.environ, {"AGENT_ENABLED": "true", "GOOGLE_API_KEY": "k"}):
            c = self.cliente(limitador=agent.Limitador(por_ip=2))
            codigos = [c.post("/api/agent", json={"pregunta": "hola"}).status_code for _ in range(3)]
            self.assertEqual(codigos, [200, 200, 429])

    def test_modelo_caido(self):
        def post(url, **kw):
            raise requests.ConnectionError()
        with patch.dict(os.environ, {"AGENT_ENABLED": "true", "GOOGLE_API_KEY": "k"}):
            r = self.cliente(post=post).post("/api/agent", json={"pregunta": "hola"})
            self.assertEqual(r.status_code, 502)

    def test_502_registra_tipo_y_codigo(self):
        llamadas = []
        def post(url, **kw):
            llamadas.append(url)
            r = requests.Response()
            r.status_code = 429
            return r
        with patch.dict(os.environ, {"AGENT_ENABLED": "true", "GOOGLE_API_KEY": "k"}):
            with self.assertLogs("berrio.agent", level="WARNING") as cap:
                r = self.cliente(post=post).post("/api/agent", json={"pregunta": "hola"})
        self.assertEqual(r.status_code, 502)
        self.assertEqual(len(llamadas), 2)
        self.assertTrue(any("http=429" in l and "probando respaldo" in l for l in cap.output))
        self.assertTrue(any("HTTPError" in l for l in cap.output))
    def test_respuesta_sin_candidates_es_502(self):
        class R:
            def raise_for_status(self): pass
            def json(self): return {}
        with patch.dict(os.environ, {"AGENT_ENABLED": "true", "GOOGLE_API_KEY": "k"}):
            with self.assertLogs("berrio.agent", level="WARNING") as cap:
                r = self.cliente(post=lambda url, **kw: R()).post("/api/agent", json={"pregunta": "hola"})
        self.assertEqual(r.status_code, 502)
        self.assertIn("KeyError", cap.output[0])

    def test_app_real_la_trae_apagada(self):
        with patch.dict(os.environ, {"AGENT_ENABLED": ""}):
            r = app_real.test_client().post("/api/agent", json={"pregunta": "hola"})
            self.assertEqual(r.status_code, 404)



# === SSRF_GUARD_BERRÍO_AI v5 ===
class SSRFProteccion(unittest.TestCase):
    """15 vectores SSRF criticos. Si falla alguno, NO mergear."""

    def setUp(self):
        agent._cache.clear()

    def _get_que_falla(self):
        def get(*a, **k):
            raise AssertionError("get() no debe llamarse en URL bloqueada")
        return get

    def test_esquema_no_permitido(self):
        self.assertEqual(agent.comprobar_url("ftp://x", get=self._get_que_falla()), "error")

    def test_loopback_ipv4(self):
        self.assertEqual(agent.comprobar_url("http://127.0.0.1/", get=self._get_que_falla()), "error")

    def test_localhost(self):
        self.assertEqual(agent.comprobar_url("http://localhost/", get=self._get_que_falla()), "error")

    def test_rfc1918_10(self):
        self.assertEqual(agent.comprobar_url("http://10.0.0.1/", get=self._get_que_falla()), "error")

    def test_rfc1918_172(self):
        self.assertEqual(agent.comprobar_url("http://172.16.0.1/", get=self._get_que_falla()), "error")

    def test_rfc1918_192(self):
        self.assertEqual(agent.comprobar_url("http://192.168.1.1/", get=self._get_que_falla()), "error")

    def test_link_local(self):
        self.assertEqual(agent.comprobar_url("http://169.254.1.1/", get=self._get_que_falla()), "error")

    def test_metadata_cloud(self):
        self.assertEqual(agent.comprobar_url("http://169.254.169.254/latest/meta-data/", get=self._get_que_falla()), "error")

    def test_ipv6_loopback(self):
        self.assertEqual(agent.comprobar_url("http://[::1]/", get=self._get_que_falla()), "error")

    def test_url_malformada(self):
        self.assertEqual(agent.comprobar_url("no es url", get=self._get_que_falla()), "error")

    def test_puerto_no_permitido(self):
        self.assertEqual(agent.comprobar_url("http://example.com:22/", get=self._get_que_falla()), "error")

    def test_credenciales_embebidas(self):
        self.assertEqual(agent.comprobar_url("http://user:pass@example.com/", get=self._get_que_falla()), "error")

    def test_ipv4_mapeada_ipv6(self):
        self.assertEqual(agent.comprobar_url("http://[::ffff:127.0.0.1]/", get=self._get_que_falla()), "error")

    def test_host_reservado(self):
        self.assertEqual(agent.comprobar_url("http://metadata.google.internal/", get=self._get_que_falla()), "error")

    def test_allow_redirects_false(self):
        capturado = {}
        def get(url, **kw):
            capturado.update(kw)
            return Resp(codigo=200)
        agent.comprobar_url("https://example.com", get=get, _validar=False)
        self.assertFalse(capturado.get("allow_redirects", True))


# === FIN SSRF_GUARD_BERRÍO_AI v5 ===

if __name__ == "__main__":
    unittest.main()
