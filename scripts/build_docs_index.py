"""Genera web/data/docs_index.json con documentacion PUBLICA de los proyectos.

Fuentes:
  1) README de repos publicos de GitHub (se comprueba con gh que no sean privados).
  2) Fichas del portafolio: lo que devuelve la funcion api_project del propio sitio,
     asi solo se indexa lo que el sitio ya publica (nunca campos comerciales).
Se descartan fragmentos con rutas locales o posibles claves.
Uso (desde la raiz del repo):  python scripts/build_docs_index.py
Hay que volver a ejecutarlo cuando cambie algun README o applications.json.
"""
import json
import os
import re
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
RAIZ = Path(os.environ.get("RAG_PROJECTS_ROOT") or REPO.parent)
SALIDA = REPO / "web" / "data" / "docs_index.json"
APPS_JSON = REPO / "web" / "data" / "applications.json"
ARCHIVO_FICHAS = "portafolio/applications.json"
MAX_CHUNK = 800
MIN_CHUNK = 40
FUENTES = [
    ("osint-search-pro", "OSINT Search Pro", "OSINT_Search_Pro", "alvaroberrio23242-eng/OSINT_Search_Pro"),
    ("edupack-builder", "EduPack Builder", "EduPack_Builder", "alvaroberrio23242-eng/EduPack-Builder"),
    ("salsaquest", "SalsaQuest", "ruta-salsera", "alvaroberrio23242-eng/salsaquest"),
    ("rockquest", "RockQuest", "rockquest", "alvaroberrio23242-eng/rockquest"),
    ("reviewtap", "ReviewTap", "reviewtap", "alvaroberrio23242-eng/reviewtap"),
]
RIESGO = re.compile(
    r"C:\\Users|D:\\Proyectos|AIza[0-9A-Za-z_-]{20,}|sk-[A-Za-z0-9]{20,}"
    r"|(api[_-]?key|secret|password|token)\s*[:=]\s*\S{8,}",
    re.I,
)


def es_publico(repo):
    r = subprocess.run(
        ["gh", "repo", "view", repo, "--json", "isPrivate", "--jq", ".isPrivate"],
        capture_output=True, text=True,
    )
    return r.returncode == 0 and r.stdout.strip() == "false"


def limpiar(texto):
    texto = re.sub(r"<!--.*?-->", "", texto, flags=re.S)
    texto = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", texto)
    texto = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", texto)
    texto = re.sub(r"<[^>]+>", "", texto)
    return texto


def trocear(texto):
    """Divide por encabezados y, si una seccion es larga, por parrafos."""
    secciones, titulo, buffer = [], "Introducción", []
    for linea in texto.splitlines():
        m = re.match(r"^#{1,4}\s+(.*)", linea)
        if m:
            secciones.append((titulo, "\n".join(buffer)))
            titulo, buffer = m.group(1).strip(), []
        else:
            buffer.append(linea)
    secciones.append((titulo, "\n".join(buffer)))
    for titulo, cuerpo in secciones:
        actual = ""
        for parrafo in re.split(r"\n\s*\n", cuerpo):
            parrafo = parrafo.strip()
            if not parrafo:
                continue
            while len(parrafo) > MAX_CHUNK:
                corte = parrafo.rfind(" ", 0, MAX_CHUNK)
                corte = corte if corte > 0 else MAX_CHUNK
                if actual:
                    yield titulo, actual
                    actual = ""
                yield titulo, parrafo[:corte].strip()
                parrafo = parrafo[corte:].strip()
            if actual and len(actual) + len(parrafo) + 2 > MAX_CHUNK:
                yield titulo, actual
                actual = ""
            actual = f"{actual}\n\n{parrafo}".strip()
        if actual:
            yield titulo, actual


def texto_de(valor):
    if valor is None:
        return ""
    if isinstance(valor, str):
        return valor.strip()
    if isinstance(valor, (list, tuple)):
        return ", ".join(t for t in (texto_de(x) for x in valor) if t)
    if isinstance(valor, dict):
        pares = ((k, texto_de(x)) for k, x in valor.items())
        return "; ".join(f"{k}: {t}" for k, t in pares if t)
    return str(valor)


def partir(cuerpo):
    for _, parte in trocear(cuerpo):
        yield parte


def fichas_portafolio():
    """Una ficha por proyecto, tal como la devuelve la API publica del sitio."""
    sys.path.insert(0, str(REPO))
    from web.app import app

    vista = app.view_functions.get("api_project")
    if vista is None:
        print("OMITIDAS las fichas: no encuentro la funcion api_project en web/app.py")
        return []
    apps = json.loads(APPS_JSON.read_text(encoding="utf-8"))["applications"]
    chunks = []
    for a in apps:
        slug = a.get("slug")
        with app.test_request_context():
            r = vista(slug)
        if isinstance(r, tuple):
            resp, codigo = r[0], r[1]
        else:
            resp, codigo = r, getattr(r, "status_code", 200)
        if codigo != 200:
            print(f"OMITIDA ficha {slug}: la API publica responde {codigo}")
            continue
        d = resp.get_json() or {}
        nombre = texto_de(d.get("name")) or slug
        estado = ("estado: " + texto_de(d.get("status"))) if d.get("status") else ""
        meta = [x for x in (texto_de(d.get("category")), estado, texto_de(d.get("year"))) if x]
        resumen = f"{nombre} ({', '.join(meta)}). {texto_de(d.get('description'))} {texto_de(d.get('highlight'))}"
        tecnologias = ", ".join(x for x in (texto_de(d.get("technologies")), texto_de(d.get("tags"))) if x)
        secciones = [
            ("Resumen", resumen),
            ("Descripción detallada", texto_de(d.get("long_description"))),
            ("Tecnologías", tecnologias),
            ("Funcionalidades", texto_de(d.get("features"))),
        ]
        n = 0
        for titulo, cuerpo in secciones:
            for parte in partir(cuerpo.strip()):
                if len(parte) < MIN_CHUNK or RIESGO.search(titulo + " " + parte):
                    continue
                chunks.append({"slug": slug, "proyecto": nombre, "archivo": ARCHIVO_FICHAS,
                               "titulo": titulo, "texto": parte})
                n += 1
        print(f"ficha {slug:20} fragmentos: {n}")
    return chunks


def main():
    chunks, resumen = [], []
    for slug, nombre, carpeta, repo in FUENTES:
        readme = RAIZ / carpeta / "README.md"
        if not readme.exists():
            print(f"OMITIDO {slug}: no hay README.md")
            continue
        if not es_publico(repo):
            print(f"OMITIDO {slug}: el repo no es público (o gh no respondió)")
            continue
        texto = limpiar(readme.read_text(encoding="utf-8-sig"))
        n = descartados = 0
        for titulo, cuerpo in trocear(texto):
            if len(cuerpo) < MIN_CHUNK:
                continue
            if RIESGO.search(titulo + " " + cuerpo):
                descartados += 1
                continue
            chunks.append({"slug": slug, "proyecto": nombre, "archivo": f"{repo}/README.md",
                           "titulo": titulo, "texto": cuerpo})
            n += 1
        resumen.append((slug, n, descartados))
    for slug, n, descartados in resumen:
        print(f"readme {slug:18} fragmentos: {n:3}  descartados por riesgo: {descartados}")
    chunks.extend(fichas_portafolio())
    SALIDA.parent.mkdir(parents=True, exist_ok=True)
    SALIDA.write_text(json.dumps({"version": 2, "chunks": chunks}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"Total: {len(chunks)} fragmentos -> {SALIDA}")
    return 0 if chunks else 1


if __name__ == "__main__":
    sys.exit(main())