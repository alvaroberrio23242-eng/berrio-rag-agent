import json
import re
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "web"))
import agent
import docs_rag

RUTA_INDICE = Path(__file__).resolve().parent.parent / "web" / "data" / "docs_index.json"
APPS_JSON = Path(__file__).resolve().parent.parent / "web" / "data" / "applications.json"
SLUGS_APPS = {a["slug"] for a in json.loads(APPS_JSON.read_text(encoding="utf-8"))["applications"]}
SLUGS_PERMITIDOS = {"osint-search-pro", "edupack-builder", "salsaquest", "rockquest", "reviewtap"} | SLUGS_APPS
RIESGO = re.compile(
    r"C:\\Users|D:\\Proyectos|AIza[0-9A-Za-z_-]{20,}|sk-[A-Za-z0-9]{20,}"
    r"|(api[_-]?key|secret|password|token)\s*[:=]\s*\S{8,}",
    re.I,
)

CHUNKS = [
    {"slug": "a", "proyecto": "Proyecto A", "archivo": "o/a/README.md", "titulo": "Tecnologías",
     "texto": "Usa Flask y SQLite para guardar datos."},
    {"slug": "b", "proyecto": "Proyecto B", "archivo": "o/b/README.md", "titulo": "Presupuestos",
     "texto": "Calcula presupuestos por conceptos con totales mensuales."},
    {"slug": "b", "proyecto": "Proyecto B", "archivo": "o/b/README.md", "titulo": "Instalación",
     "texto": "Ejecuta pip install y luego python app.py para iniciar."},
]


class Resp:
    def __init__(self, datos):
        self._d = datos

    def raise_for_status(self):
        pass

    def json(self):
        return self._d


class Busqueda(unittest.TestCase):
    def setUp(self):
        self.ind = docs_rag.Indice(CHUNKS)

    def test_tokens_sin_tildes_ni_stopwords(self):
        self.assertEqual(docs_rag.tokens("Tecnología de la Instalación"), ["tecnol", "instal"])

    def test_ordena_por_relevancia(self):
        r = docs_rag.buscar("flask sqlite", indice=self.ind)
        self.assertEqual(r["resultados"][0]["slug"], "a")

    def test_ignora_tildes_y_variantes(self):
        r = docs_rag.buscar("como se instala", indice=self.ind)
        self.assertEqual(r["resultados"][0]["seccion"], "Instalación")

    def test_filtra_por_slug(self):
        r = docs_rag.buscar("flask presupuestos", slug="b", indice=self.ind)
        self.assertTrue(all(x["slug"] == "b" for x in r["resultados"]))
        self.assertEqual(r["resultados"][0]["seccion"], "Presupuestos")

    def test_sin_coincidencias(self):
        r = docs_rag.buscar("zzzz xyxyx", indice=self.ind)
        self.assertEqual(r["resultados"], [])
        self.assertIn("nota", r)

    def test_consulta_solo_stopwords(self):
        self.assertEqual(docs_rag.buscar("de la el", indice=self.ind)["resultados"], [])

    def test_indice_ausente(self):
        self.assertIn("error", docs_rag.buscar("flask", indice=docs_rag.Indice([])))

    def test_texto_truncado(self):
        largo = docs_rag.Indice([{"slug": "x", "proyecto": "X", "archivo": "x", "titulo": "t", "texto": "flask " * 400}])
        r = docs_rag.buscar("flask", indice=largo)
        self.assertLessEqual(len(r["resultados"][0]["texto"]), docs_rag.MAX_TEXTO)


class ConElAgente(unittest.TestCase):
    def test_declarada_en_herramientas(self):
        nombres = [d["name"] for d in agent.HERRAMIENTAS["functionDeclarations"]]
        self.assertIn("buscar_docs", nombres)

    def test_ejecutar_enruta_a_buscar_docs(self):
        with patch.object(docs_rag, "_indice_defecto", return_value=docs_rag.Indice(CHUNKS)):
            r = agent.ejecutar("buscar_docs", {"consulta": "flask"}, [], lambda u: "online")
        self.assertEqual(r["resultados"][0]["slug"], "a")

    def test_responder_usa_buscar_docs(self):
        respuestas = iter([
            Resp({"candidates": [{"content": {"parts": [{"functionCall": {"name": "buscar_docs", "args": {"consulta": "flask"}}}]}}]}),
            Resp({"candidates": [{"content": {"parts": [{"text": "Usa Flask."}]}}]}),
        ])
        registro = []

        def post(url, **kw):
            registro.append(json.loads(json.dumps(kw["json"])))
            return next(respuestas)

        with patch.object(docs_rag, "_indice_defecto", return_value=docs_rag.Indice(CHUNKS)):
            r = agent.responder("¿qué usa?", [], "clave", "modelo", lambda u: "online", post)
        self.assertEqual(r, "Usa Flask.")
        enviado = registro[1]["contents"][-1]["parts"][0]["functionResponse"]
        self.assertEqual(enviado["name"], "buscar_docs")
        self.assertIn("Proyecto A", json.dumps(enviado, ensure_ascii=False))


@unittest.skipUnless(RUTA_INDICE.exists(), "no hay índice generado")
class IndiceReal(unittest.TestCase):
    def setUp(self):
        self.chunks = json.loads(RUTA_INDICE.read_text(encoding="utf-8"))["chunks"]
        docs_rag._cache.clear()

    def test_no_vacio_y_con_campos(self):
        self.assertGreater(len(self.chunks), 0)
        for c in self.chunks:
            for campo in ("slug", "proyecto", "archivo", "titulo", "texto"):
                self.assertTrue(c.get(campo), f"falta {campo} en {c.get('archivo')}")

    def test_sin_rutas_locales_ni_claves(self):
        for c in self.chunks:
            self.assertIsNone(RIESGO.search(c["titulo"] + " " + c["texto"]), c["archivo"])

    def test_solo_slugs_permitidos(self):
        self.assertLessEqual({c["slug"] for c in self.chunks}, SLUGS_PERMITIDOS)

    def test_fichas_del_portafolio(self):
        fichas = [c for c in self.chunks if c["archivo"] == "portafolio/applications.json"]
        self.assertGreater(len(fichas), 0)
        self.assertLessEqual({c["slug"] for c in fichas}, SLUGS_APPS)

    def test_busqueda_real(self):
        r = docs_rag.buscar("osint search pro", slug="osint-search-pro")
        self.assertTrue(r["resultados"])


if __name__ == "__main__":
    unittest.main()