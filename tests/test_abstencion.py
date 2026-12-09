import unittest

from web import docs_rag

CON_EVIDENCIA = [
    "¿Qué es Laboratorio Video IA?",
    "¿Qué es LabVideo?",
    "¿Qué tecnologías usa OSINT Search Pro?",
    "¿Qué hace CodeAudit?",
    "¿Qué es SalsaQuest?",
    "¿Qué proyecto audita repositorios de GitHub?",
    "¿Qué proyecto arma paquetes educativos con licencia libre?",
    "¿Qué proyecto busca en varios motores de búsqueda?",
    "¿Qué proyecto usa Leaflet para un mapa de salsa?",
    "¿Qué proyecto sirve para editar videos?",
    "¿Qué proyecto es un juego educativo hecho con pygame?",
    "¿Qué proyecto analiza código sin ejecutarlo?",
    "¿Qué proyecto recoge imágenes de Wikimedia Commons?",
    "¿Qué proyecto tiene una línea del tiempo de la salsa?",
    "¿Qué proyecto usa DuckDuckGo y Bing?",
    "¿Qué proyecto trata sobre la historia del rock?",
    "¿Qué proyecto es un juego con preguntas sobre Antioquia?",
]

SIN_EVIDENCIA = [
    "¿Cuánto cuesta el plan premium de CodeAudit?",
    "¿Qué es Berrío Budget?",
    "¿Cuál es la capital de Francia?",
]


class TestAbstencion(unittest.TestCase):
    def test_preguntas_con_evidencia_no_se_abstienen(self):
        for q in CON_EVIDENCIA:
            with self.subTest(q=q):
                self.assertTrue(docs_rag.buscar(q)["resultados"])

    def test_preguntas_sin_evidencia_se_abstienen(self):
        for q in SIN_EVIDENCIA:
            with self.subTest(q=q):
                self.assertEqual(docs_rag.buscar(q)["resultados"], [])

    def test_consulta_con_todas_las_palabras_desconocidas(self):
        self.assertEqual(docs_rag.buscar("zzxqv wwkjh")["resultados"], [])


if __name__ == "__main__":
    unittest.main()