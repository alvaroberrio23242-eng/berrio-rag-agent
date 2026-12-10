import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "web"))
import agent
import requests
from flask import Flask

CLAVE = "CLAVE-SECRETA-PRUEBA-123"
ENTORNO = {"AGENT_ENABLED": "true", "GOOGLE_API_KEY": CLAVE}


class RespStream:
    status_code = 200

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def raise_for_status(self):
        pass

    def iter_lines(self):
        return iter([])


class StreamSeguridad(unittest.TestCase):
    def test_clave_va_en_header_y_no_en_url(self):
        capturado = {}

        def post(url, **kw):
            capturado["url"] = url
            capturado["headers"] = kw.get("headers") or {}
            return RespStream()

        with patch.object(agent.requests, "post", post):
            list(agent._gemini_stream(CLAVE, "modelo", []))
        self.assertNotIn("key=", capturado["url"])
        self.assertNotIn(CLAVE, capturado["url"])
        self.assertEqual(capturado["headers"].get("x-goog-api-key"), CLAVE)

    def _stream_con_fallo(self):
        def post(url, **kw):
            raise requests.ConnectionError(f"https://x.example/m?key={CLAVE}")

        app = Flask("prueba")
        agent.register_agent(app, lambda: [], lambda u: "online", requests.post, None)
        with patch.dict(os.environ, ENTORNO), patch.object(agent.requests, "post", post):
            with self.assertLogs(agent.log, level="ERROR") as logs:
                cuerpo = app.test_client().post("/api/agent/stream", json={"pregunta": "hola"}).get_data(as_text=True)
        return cuerpo, "\n".join(logs.output)

    def test_evento_error_no_contiene_la_clave(self):
        cuerpo, _ = self._stream_con_fallo()
        self.assertIn('"type": "error"', cuerpo)
        self.assertNotIn(CLAVE, cuerpo)

    def test_log_no_contiene_la_clave(self):
        _, log = self._stream_con_fallo()
        self.assertNotIn(CLAVE, log)


if __name__ == "__main__":
    unittest.main()