import unittest

from app import app


class AppPublicaTest(unittest.TestCase):
    def setUp(self):
        self.c = app.test_client()

    def test_health_responde_200(self):
        r = self.c.get("/health")
        self.assertEqual(r.status_code, 200)
        self.assertIn("agent_enabled", r.get_json())

    def test_catalogo_publico(self):
        r = self.c.get("/api/projects")
        self.assertEqual(r.status_code, 200)
        d = r.get_json()
        self.assertEqual(d["total"], len(d["projects"]))
        self.assertGreater(d["total"], 0)

    def test_ficha_existente_y_desconocida(self):
        self.assertEqual(self.c.get("/api/projects/salsaquest").status_code, 200)
        self.assertEqual(self.c.get("/api/projects/no-existe").status_code, 404)

    def test_sin_paginas_ni_datos_personales(self):
        for ruta in ("/", "/gilberto", "/family", "/dashboard", "/propuestas"):
            self.assertEqual(self.c.get(ruta).status_code, 404, ruta)

    def test_ningun_enlace_a_repos_privados(self):
        privados = ("codeaudit", "portfolio-engine", "ProyectoGatico")
        for p in self.c.get("/api/projects").get_json()["projects"]:
            url = p.get("github_url") or ""
            for n in privados:
                self.assertFalse(url.endswith("/" + n), url)


if __name__ == "__main__":
    unittest.main()