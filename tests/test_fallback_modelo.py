import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "web"))
import agent
import requests

OK = {"candidates": [{"content": {"parts": [{"text": "ok"}]}}]}


class R:
    def __init__(self, codigo, data=None):
        self.status_code, self._d = codigo, data

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(str(self.status_code))

    def json(self):
        return self._d


def post_con(codigos):
    it, modelos = iter(codigos), []

    def post(url, **kw):
        modelos.append(url.split("/models/")[1].split(":")[0])
        c = next(it)
        return R(c, OK if c == 200 else None)

    post.modelos = modelos
    return post


def responder(post, clave="k"):
    return agent.responder("hola", [], clave, "primario", lambda u: "online", post)


class FallbackModelo(unittest.TestCase):
    def test_estados_de_disponibilidad_usan_respaldo(self):
        for codigo in (404, 429, 500, 503):
            with self.subTest(codigo=codigo):
                post = post_con([codigo, 200])
                self.assertEqual(responder(post), "ok")
                self.assertEqual(post.modelos, ["primario", agent.MODELOS_RESPALDO[0]])

    def test_error_400_no_usa_respaldo(self):
        post = post_con([400, 200])
        with self.assertRaises(requests.HTTPError):
            responder(post)
        self.assertEqual(len(post.modelos), 1)

    def test_si_ambos_fallan_lanza_error(self):
        post = post_con([503, 503])
        with self.assertRaises(requests.HTTPError):
            responder(post)
        self.assertEqual(len(post.modelos), 2)

    def test_log_no_contiene_la_clave(self):
        with self.assertLogs(agent.log, level="WARNING") as logs:
            responder(post_con([503, 200]), clave="CLAVE-X-123")
        self.assertNotIn("CLAVE-X-123", "\n".join(logs.output))

    def test_modelo_por_defecto(self):
        self.assertEqual(agent.MODELO_DEFECTO, "gemini-3.5-flash-lite")


if __name__ == "__main__":
    unittest.main()