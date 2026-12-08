from flask import Flask, request, jsonify, render_template_string
import requests
import re
import time

app = Flask(__name__)

PREFIXOS = ("dev.", "staging.")
DOMINIO_RE = re.compile(r"^(?:[a-z0-9-]+\.)*[a-z0-9-]+$")
MAX_RESULTADOS = 1000

HTML = """
<!doctype html>
<html lang="pt-br">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Dev Finder</title>
<style>
  body { font-family: system-ui, sans-serif; max-width: 640px; margin: 24px auto; padding: 0 16px; }
  input, button { font-size: 16px; padding: 10px; }
  input { width: 100%; box-sizing: border-box; margin-bottom: 8px; }
  button { width: 100%; cursor: pointer; }
  li { padding: 4px 0; word-break: break-all; }
  .aviso { font-size: 13px; color: #666; margin-top: 16px; }
</style>
</head>
<body>
<h1>Dev Finder</h1>
<p>Busca subdomínios <b>dev.</b> e <b>staging.</b> nos logs públicos de certificados.</p>
<input id="dominio" value="ai" placeholder="ai  ou  exemplo.com">
<p class="aviso">Digite só a extensão (ex.: <b>ai</b>) para varrer tudo que começa com dev. ou staging. nela, ou um domínio específico (ex.: exemplo.com).</p>
<button onclick="buscar()">Buscar</button>
<p id="status"></p>
<ul id="lista"></ul>
<p class="aviso">Busca passiva: apenas dados públicos de certificados. Não acesse nem teste sistemas que você não tem autorização para testar.</p>
<script>
async function buscar() {
  const d = document.getElementById("dominio").value.trim();
  const s = document.getElementById("status");
  const l = document.getElementById("lista");
  l.innerHTML = ""; s.textContent = "Buscando... pode levar até 1 minuto.";
  try {
    const r = await fetch("/api/buscar?dominio=" + encodeURIComponent(d));
    const j = await r.json();
    if (!r.ok) { s.textContent = j.erro; return; }
    s.textContent = j.resultados.length + " encontrado(s)" + (j.cortado ? " (lista cortada)" : "") + " [fonte: " + j.fonte + "]";
    j.resultados.forEach(n => {
      const li = document.createElement("li");
      li.textContent = n;
      l.appendChild(li);
    });
  } catch (e) { s.textContent = "Erro na busca."; }
}
</script>
</body>
</html>
"""


def limpar(entrada):
    d = entrada.strip().lower()
    d = re.sub(r"^[a-z]+://", "", d)
    d = d.split("/")[0].split("?")[0]
    d = d.lstrip("*.").lstrip(".")
    if d.startswith("www."):
        d = d[4:]
    return d


def consultar_sql(padroes):
    """Banco público do crt.sh (rápido, usa índice de nome invertido)."""
    import psycopg2

    conn = psycopg2.connect(
        host="crt.sh", port=5432, dbname="certwatch", user="guest",
        connect_timeout=15,
    )
    conn.autocommit = True
    nomes = []
    try:
        cur = conn.cursor()
        cur.execute("SET statement_timeout = 45000")
        for p in padroes:
            cur.execute(
                "SELECT DISTINCT lower(NAME_VALUE) FROM certificate_identity "
                "WHERE reverse(lower(NAME_VALUE)) LIKE reverse(%s) LIMIT 3000",
                (p,),
            )
            nomes.extend(r[0] for r in cur.fetchall())
    finally:
        conn.close()
    return nomes


def consultar_api(padroes):
    """Reserva: API JSON do crt.sh, com algumas tentativas."""
    nomes = []
    for p in padroes:
        ultimo = None
        for _ in range(3):
            try:
                r = requests.get(
                    "https://crt.sh/",
                    params={"q": p, "output": "json", "deduplicate": "Y"},
                    timeout=50,
                )
                r.raise_for_status()
                for item in r.json():
                    nomes.extend(item.get("name_value", "").split("\n"))
                ultimo = None
                break
            except Exception as e:
                ultimo = e
                time.sleep(2)
        if ultimo is not None:
            raise ultimo
    return nomes


@app.route("/")
def index():
    return render_template_string(HTML)


@app.route("/api/buscar")
def buscar():
    entrada = limpar(request.args.get("dominio", ""))
    if not entrada or not DOMINIO_RE.match(entrada):
        return jsonify(erro="Domínio inválido."), 400

    if "." not in entrada:
        # Extensão inteira (ex.: ai) -> dev.%.ai e staging.%.ai
        padroes = [f"{p}%.{entrada}" for p in PREFIXOS]
        padroes_api = padroes
    else:
        padroes = [f"{p}%{entrada}" for p in PREFIXOS]
        padroes_api = [f"%.{entrada}"]

    fonte = "banco crt.sh"
    try:
        brutos = consultar_sql(padroes)
    except Exception as e1:
        fonte = "API crt.sh"
        try:
            brutos = consultar_api(padroes_api)
        except Exception as e2:
            return jsonify(
                erro=f"crt.sh falhou. Banco: {type(e1).__name__}: {str(e1)[:120]} | API: {type(e2).__name__}: {str(e2)[:120]}"
            ), 502

    nomes = set()
    for n in brutos:
        n = n.strip().lower().lstrip("*.")
        if n.startswith(PREFIXOS) and n.endswith("." + entrada):
            nomes.add(n)

    lista = sorted(nomes)
    cortado = len(lista) > MAX_RESULTADOS
    return jsonify(resultados=lista[:MAX_RESULTADOS], cortado=cortado, fonte=fonte)


if __name__ == "__main__":
    app.run(debug=True)
