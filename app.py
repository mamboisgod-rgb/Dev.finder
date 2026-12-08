from flask import Flask, request, jsonify, render_template_string
import requests
import re

app = Flask(__name__)

PREFIXOS = ("dev.", "staging.")
DOMINIO_RE = re.compile(r"^(?:[a-z0-9-]+\.)+[a-z]{2,}$")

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
<input id="dominio" placeholder="exemplo.com">
<button onclick="buscar()">Buscar</button>
<p id="status"></p>
<ul id="lista"></ul>
<p class="aviso">Busca passiva: apenas dados públicos de certificados. Não acesse nem teste sistemas que você não tem autorização para testar.</p>
<script>
async function buscar() {
  const d = document.getElementById("dominio").value.trim();
  const s = document.getElementById("status");
  const l = document.getElementById("lista");
  l.innerHTML = ""; s.textContent = "Buscando...";
  try {
    const r = await fetch("/api/buscar?dominio=" + encodeURIComponent(d));
    const j = await r.json();
    if (!r.ok) { s.textContent = j.erro; return; }
    s.textContent = j.resultados.length + " encontrado(s)";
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


@app.route("/")
def index():
    return render_template_string(HTML)


@app.route("/api/buscar")
def buscar():
    dominio = request.args.get("dominio", "").strip().lower()
    if not DOMINIO_RE.match(dominio):
        return jsonify(erro="Domínio inválido."), 400

    try:
        r = requests.get(
            "https://crt.sh/",
            params={"q": f"%.{dominio}", "output": "json"},
            timeout=40,
        )
        r.raise_for_status()
        dados = r.json()
    except Exception:
        return jsonify(erro="Falha ao consultar o crt.sh. Tente de novo."), 502

    nomes = set()
    for item in dados:
        for n in item.get("name_value", "").split("\n"):
            n = n.strip().lower().lstrip("*.")
            if n.startswith(PREFIXOS) and n.endswith(dominio):
                nomes.add(n)

    return jsonify(resultados=sorted(nomes))


if __name__ == "__main__":
    app.run(debug=True)
