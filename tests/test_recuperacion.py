import unittest
from web import docs_rag

CASOS = [
    ("¿Qué es Laboratorio Video IA?", "labvideo"),
    ("¿Qué es LabVideo?", "labvideo"),
    ("¿Qué herramientas ofrece el Laboratorio Video IA?", "labvideo"),
]


class TestRecuperacion(unittest.TestCase):
    def test_nombres_alternativos_recuperan_el_proyecto(self):
        for consulta, esperado in CASOS:
            with self.subTest(consulta=consulta):
                slugs = [x["slug"] for x in docs_rag.buscar(consulta)["resultados"]]
                self.assertEqual(slugs[0], esperado)


if __name__ == "__main__":
    unittest.main()
