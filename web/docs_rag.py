"""Busqueda por palabras clave (BM25) sobre la documentacion publica de los proyectos.

El indice (web/data/docs_index.json) lo genera scripts/build_docs_index.py en local y solo
contiene README de repos publicos. Sin dependencias externas. La normalizacion quita tildes
y recorta cada palabra a sus primeras letras para que 'instalar' e 'instalacion' coincidan.
"""
import json
import math
import re
import unicodedata
from collections import Counter
from pathlib import Path

RUTA_INDICE = Path(__file__).resolve().parent / "data" / "docs_index.json"
K1 = 1.5
B = 0.75
LARGO_RAIZ = 6
MAX_RESULTADOS = 4
MAX_TEXTO = 700
# Si esta fraccion (o mas) de las palabras de la consulta no aparece en todo el indice, se abstiene.
UMBRAL_AUSENTES = 0.5
STOPWORDS = frozenset(
    "a al algo ante como con cual cuales cuando de del donde el ella en es esta este esto "
    "hay la las le lo los me mi muy no o para pero por que se si sin son su sus tiene tienen "
    "un una uno y ya".split()
)

_cache = {}


def tokens(texto):
    t = unicodedata.normalize("NFD", str(texto).lower())
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    return [w[:LARGO_RAIZ] for w in re.findall(r"[a-z0-9]+", t) if len(w) > 1 and w not in STOPWORDS]


class Indice:
    def __init__(self, chunks):
        self.chunks = chunks
        self.docs = [
            Counter(tokens(f"{c.get('proyecto', '')} {c.get('titulo', '')} {c.get('texto', '')}"))
            for c in chunks
        ]
        self.largos = [sum(d.values()) for d in self.docs]
        self.promedio = (sum(self.largos) / len(self.largos)) if self.largos else 0
        self.df = Counter()
        for d in self.docs:
            self.df.update(d.keys())

    def puntuar(self, consulta, i):
        d, largo, n = self.docs[i], self.largos[i], len(self.docs)
        total = 0.0
        for t in set(consulta):
            f = d.get(t, 0)
            if not f:
                continue
            idf = math.log(1 + (n - self.df[t] + 0.5) / (self.df[t] + 0.5))
            total += idf * f * (K1 + 1) / (f + K1 * (1 - B + B * largo / (self.promedio or 1)))
        return total


def _indice_defecto():
    if "indice" not in _cache:
        try:
            chunks = json.loads(RUTA_INDICE.read_text(encoding="utf-8"))["chunks"]
        except (OSError, ValueError, KeyError):
            chunks = []
        _cache["indice"] = Indice(chunks)
    return _cache["indice"]


def buscar(consulta, slug=None, indice=None, k=MAX_RESULTADOS):
    ind = _indice_defecto() if indice is None else indice
    if not ind.chunks:
        return {"error": "El índice de documentación no está disponible."}
    q = tokens(consulta)
    if not q:
        return {"resultados": [], "nota": "Consulta vacía o demasiado genérica."}
    distintas = set(q)
    ausentes = sum(1 for t in distintas if ind.df.get(t, 0) == 0)
    if ausentes / len(distintas) >= UMBRAL_AUSENTES:
        return {"resultados": [], "nota": "La documentación indexada no cubre varios términos de la consulta."}
    candidatos = [i for i, c in enumerate(ind.chunks) if not slug or c.get("slug") == slug]
    puntuados = sorted(((ind.puntuar(q, i), i) for i in candidatos), reverse=True)
    resultados = []
    for puntos, i in puntuados[:k]:
        if puntos <= 0:
            break
        c = ind.chunks[i]
        resultados.append({
            "slug": c.get("slug"),
            "proyecto": c.get("proyecto"),
            "archivo": c.get("archivo"),
            "seccion": c.get("titulo"),
            "texto": c.get("texto", "")[:MAX_TEXTO],
        })
    if not resultados:
        return {"resultados": [], "nota": "Sin fragmentos relevantes en la documentación."}
    return {"resultados": resultados}