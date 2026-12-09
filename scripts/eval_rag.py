import sys
sys.path.insert(0, "web")
import docs_rag

QUIET = len(sys.argv) > 1

# (grupo, pregunta, fragmentos de slug aceptados | None si no hay evidencia)
CASOS = [
    ("nombre", "¿Qué es Laboratorio Video IA?", ("labvideo",)),
    ("nombre", "¿Qué es LabVideo?", ("labvideo",)),
    ("nombre", "¿Qué tecnologías usa OSINT Search Pro?", ("osint",)),
    ("nombre", "¿Qué hace CodeAudit?", ("codeaudit",)),
    ("nombre", "¿Qué es SalsaQuest?", ("salsaquest",)),
    ("ajuste", "¿Qué proyecto audita repositorios de GitHub?", ("codeaudit",)),
    ("ajuste", "¿Qué proyecto arma paquetes educativos con licencia libre?", ("edupack",)),
    ("ajuste", "¿Qué proyecto busca en varios motores de búsqueda?", ("osint",)),
    ("ajuste", "¿Qué proyecto usa Leaflet para un mapa de salsa?", ("salsaquest", "rockquest")),
    ("ajuste", "¿Qué proyecto sirve para editar videos?", ("labvideo",)),
    ("ajuste", "¿Qué proyecto es un juego educativo hecho con pygame?", ("aventura",)),
    ("held", "¿Qué proyecto analiza código sin ejecutarlo?", ("codeaudit",)),
    ("held", "¿Qué proyecto recoge imágenes de Wikimedia Commons?", ("edupack",)),
    ("held", "¿Qué proyecto tiene una línea del tiempo de la salsa?", ("salsaquest",)),
    ("held", "¿Qué proyecto usa DuckDuckGo y Bing?", ("osint",)),
    ("held", "¿Qué proyecto trata sobre la historia del rock?", ("rockquest",)),
    ("held", "¿Qué proyecto es un juego con preguntas sobre Antioquia?", ("aventura",)),
    ("sin", "¿Cuánto cuesta el plan premium de CodeAudit?", None),
    ("sin", "¿Qué es Berrío Budget?", None),
    ("sin", "¿Cuál es la capital de Francia?", None),
]

def buscar(q):
    r = docs_rag.buscar(q)
    return r.get("resultados", []) if isinstance(r, dict) else r

def orden(res):
    out = []
    for x in res:
        s = x.get("slug", "")
        if s not in out:
            out.append(s)
    return out

stats = {}
for grupo, q, esp in CASOS:
    o = orden(buscar(q))
    if esp:
        pos = next((i + 1 for i, s in enumerate(o) if any(e in s for e in esp)), None)
        st = stats.setdefault(grupo, {"n": 0, "p1": 0, "r3": 0, "rr": 0.0})
        st["n"] += 1
        st["p1"] += pos == 1
        st["r3"] += bool(pos and pos <= 3)
        st["rr"] += 1 / pos if pos else 0.0
        if not QUIET:
            print(f"[{'OK ' if pos == 1 else 'MAL'}] {grupo} pos={pos} top3={o[:3]} | {q}")
    elif not QUIET:
        print(f"[SIN EVIDENCIA] top3={o[:3]}{'' if o else ' (vacio)'} | {q}")

for g in ("nombre", "ajuste", "held"):
    st = stats[g]
    print(f"{g}: n={st['n']} P@1={st['p1']}/{st['n']} Recall@3={st['r3']}/{st['n']} MRR={st['rr'] / st['n']:.3f}")
print("RESUMEN " + " ".join(f"{g}={stats[g]['p1']}/{stats[g]['n']}" for g in ("nombre", "ajuste", "held")))
if not QUIET:
    print("Mide solo recuperacion BM25 (sin Gemini). Muestra pequena: no es un benchmark.")
