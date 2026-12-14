"""Interface gráfica no navegador, para quem não usa o terminal.

Roda um pequeno servidor só no próprio computador (127.0.0.1): os arquivos enviados ficam numa pasta
temporária, apagada ao fechar. Comando: `verificador-app` (ou `verificador interface`).

Segurança: o servidor só aceita conexões locais e exige um token aleatório, gerado a cada execução,
em todas as chamadas. Assim, outros sites abertos no navegador não conseguem usá-lo.
"""

from __future__ import annotations

import json
import re
import secrets
import shutil
import tempfile
import threading
import traceback
import uuid
import webbrowser
from dataclasses import dataclass, field
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import __version__
from .leitor import EXTENSOES

_LIMITE_ARQUIVO = 60 * 1024 * 1024
_LIMITE_FONTES = 300


@dataclass
class Tarefa:
    pasta: Path
    trabalho: Path | None = None
    fontes: list[Path] = field(default_factory=list)
    log: list[str] = field(default_factory=list)
    rodando: bool = False
    pronto: bool = False
    erro: str | None = None
    resumo: dict | None = None
    relatorio: str | None = None


def _nome_seguro(nome: str) -> str:
    """Mantém só o nome do arquivo (sem pastas) e caracteres seguros, preservando a extensão."""
    nome = Path(nome.replace("\\", "/")).name
    nome = re.sub(r"[^\w\-. ()]", "_", nome).strip(" .")
    return nome[:150] or "arquivo"


class Servidor(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, porta: int):
        super().__init__(("127.0.0.1", porta), _Manipulador)
        self.token = secrets.token_urlsafe(24)
        self.temp = Path(tempfile.mkdtemp(prefix="verificador-"))
        self.tarefas: dict[str, Tarefa] = {}
        self.trava = threading.Lock()

    @property
    def endereco(self) -> str:
        return f"http://127.0.0.1:{self.server_address[1]}/?t={self.token}"

    def limpar(self) -> None:
        shutil.rmtree(self.temp, ignore_errors=True)


class _Manipulador(BaseHTTPRequestHandler):
    server: Servidor

    def log_message(self, formato, *args):  # silencia o log padrão no terminal
        pass

    # ------------------------------------------------------------------ utilidades

    def _responder(self, status: int, corpo: bytes, tipo: str = "application/json; charset=utf-8") -> None:
        self.send_response(status)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(corpo)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.end_headers()
        self.wfile.write(corpo)

    def _json(self, dados: dict, status: int = 200) -> None:
        self._responder(status, json.dumps(dados, ensure_ascii=False).encode("utf-8"))

    def _autorizado(self, consulta: dict) -> bool:
        token = self.headers.get("X-Token") or (consulta.get("t") or [""])[0]
        return secrets.compare_digest(token, self.server.token)

    def _tarefa(self, consulta: dict) -> Tarefa | None:
        return self.server.tarefas.get((consulta.get("job") or [""])[0])

    # ------------------------------------------------------------------ rotas

    def do_GET(self):
        url = urlparse(self.path)
        consulta = parse_qs(url.query)
        if not self._autorizado(consulta):
            return self._responder(403, "Acesso negado: abra o endereço exibido no terminal.".encode("utf-8"),
                                   "text/plain; charset=utf-8")
        if url.path == "/":
            from .parafrase import semantico_disponivel
            pagina = (_PAGINA.replace("__TOKEN__", self.server.token)
                      .replace("__VERSAO__", __version__)
                      .replace("__SEMANTICO__", "true" if semantico_disponivel() else "false"))
            return self._responder(200, pagina.encode("utf-8"), "text/html; charset=utf-8")
        if url.path == "/api/status":
            t = self._tarefa(consulta)
            if not t:
                return self._json({"erro": "tarefa não encontrada"}, 404)
            desde = int((consulta.get("desde") or ["0"])[0])
            return self._json({"log": t.log[desde:], "total": len(t.log), "rodando": t.rodando,
                               "pronto": t.pronto, "erro": t.erro, "resumo": t.resumo})
        if url.path == "/relatorio":
            t = self._tarefa(consulta)
            if not t or not t.relatorio:
                return self._responder(404, b"Relatorio ainda nao gerado.", "text/plain; charset=utf-8")
            return self._responder(200, t.relatorio.encode("utf-8"), "text/html; charset=utf-8")
        return self._responder(404, b"Nao encontrado.", "text/plain; charset=utf-8")

    def do_POST(self):
        url = urlparse(self.path)
        consulta = parse_qs(url.query)
        if not self._autorizado(consulta):
            return self._json({"erro": "acesso negado"}, 403)
        tamanho = int(self.headers.get("Content-Length") or 0)
        if tamanho > _LIMITE_ARQUIVO:
            return self._json({"erro": "arquivo maior que 60 MB"}, 413)
        corpo = self.rfile.read(tamanho) if tamanho else b""

        if url.path == "/api/tarefa":
            ident = uuid.uuid4().hex
            pasta = self.server.temp / ident
            (pasta / "fontes").mkdir(parents=True)
            with self.server.trava:
                self.server.tarefas[ident] = Tarefa(pasta)
            return self._json({"job": ident})

        t = self._tarefa(consulta)
        if not t:
            return self._json({"erro": "tarefa não encontrada"}, 404)
        if t.rodando:
            return self._json({"erro": "a análise já está em andamento"}, 409)

        if url.path == "/api/arquivo":
            tipo = (consulta.get("tipo") or [""])[0]
            nome = _nome_seguro((consulta.get("nome") or [""])[0])
            if Path(nome).suffix.lower() not in EXTENSOES:
                return self._json({"erro": f"formato não suportado: {nome}. "
                                           f"Use {', '.join(sorted(EXTENSOES))}."}, 400)
            if tipo == "trabalho":
                destino = t.pasta / nome
                t.trabalho = destino
            elif tipo == "fonte":
                if len(t.fontes) >= _LIMITE_FONTES:
                    return self._json({"erro": f"limite de {_LIMITE_FONTES} fontes"}, 400)
                destino = t.pasta / "fontes" / nome
                t.fontes.append(destino)
            else:
                return self._json({"erro": "tipo inválido"}, 400)
            destino.write_bytes(corpo)
            return self._json({"ok": True})

        if url.path == "/api/analisar":
            if not t.trabalho:
                return self._json({"erro": "envie o arquivo do trabalho"}, 400)
            try:
                opcoes = json.loads(corpo or b"{}")
            except json.JSONDecodeError:
                return self._json({"erro": "opções inválidas"}, 400)
            t.rodando, t.pronto, t.erro, t.log = True, False, None, []
            threading.Thread(target=_executar, args=(t, opcoes), daemon=True).start()
            return self._json({"ok": True})

        return self._json({"erro": "rota desconhecida"}, 404)


def _executar(t: Tarefa, opcoes: dict) -> None:
    from .analise import analisar
    from .relatorio import gerar_html

    def log(msg: str) -> None:
        t.log.append(str(msg))

    try:
        log("Lendo o trabalho...")
        analise = analisar(
            str(t.trabalho),
            corpus=[str(t.pasta / "fontes")] if t.fontes else None,
            referencias=True,
            doi=bool(opcoes.get("doi")),
            online=bool(opcoes.get("online")),
            pasta_cache=None,
            semantico=None if opcoes.get("semantico", True) else False,
            log=log,
        )
        analise.arquivo = t.trabalho.name
        if analise.plagio:  # mostra só o nome do arquivo, não o caminho da pasta temporária
            pasta = str(t.pasta)
            for f in analise.plagio.fontes:
                if f.fonte.startswith(pasta):
                    f.fonte = Path(f.fonte).name
            for p in analise.plagio.parafrases:
                if p.fonte.startswith(pasta):
                    p.fonte = Path(p.fonte).name
        t.relatorio = gerar_html(analise)
        resumo: dict = {"cobertura": analise.cobertura}
        if analise.plagio:
            p = analise.plagio
            resumo["plagio"] = {
                "sem_citacao": round(p.percentual_sem_citacao, 1),
                "total": round(p.percentual, 1),
                "nivel": p.nivel,
                "parafrases": sum(1 for x in p.parafrases if x.problema),
                "fontes": len(p.fontes),
            }
        if analise.bibliografia:
            resumo["referencias"] = analise.bibliografia.contagem()
        t.resumo = resumo
        log("Pronto!")
        t.pronto = True
    except Exception as e:  # mostra o erro na tela em vez de derrubar o servidor
        t.erro = f"{type(e).__name__}: {e}"
        log("Erro: " + t.erro)
        traceback.print_exc()
    finally:
        t.rodando = False


def iniciar(porta: int = 0, abrir: bool = True) -> None:
    servidor = Servidor(porta)
    print(f"Verificador Acadêmico {__version__} — interface aberta em:\n  {servidor.endereco}\n")
    print("Deixe esta janela aberta enquanto usa. Para encerrar, feche-a ou pressione Ctrl+C.")
    if abrir:
        threading.Timer(0.5, webbrowser.open, args=(servidor.endereco,)).start()
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        servidor.server_close()
        servidor.limpar()
        print("\nEncerrado. Os arquivos temporários foram apagados.")


def main() -> int:
    iniciar()
    return 0


# --------------------------------------------------------------------------- página

_PAGINA = r"""<!DOCTYPE html>
<html lang="pt-BR"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Verificador Acadêmico</title>
<style>
:root { --fundo:#f6f5f1; --papel:#fff; --texto:#1c1c1e; --suave:#67676d; --borda:#e1dfd8; --acento:#1f4fd1;
        --erro:#b42318; --aviso:#b54708; --ok:#067647; }
* { box-sizing: border-box; }
body { margin: 0; font: 15px/1.55 system-ui, -apple-system, "Segoe UI", Roboto, sans-serif; color: var(--texto);
       background: var(--fundo); }
header { padding: 28px 24px 8px; max-width: 1080px; margin: 0 auto; }
header h1 { font-size: 24px; margin: 0; letter-spacing: -0.01em; }
header p { margin: 4px 0 0; color: var(--suave); }
main { max-width: 1080px; margin: 0 auto; padding: 16px 24px 64px; }
.grade { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; }
@media (max-width: 760px) { .grade { grid-template-columns: 1fr; } }
.caixa { background: var(--papel); border: 1px solid var(--borda); border-radius: 12px; padding: 18px 20px; }
.caixa h2 { font-size: 15px; margin: 0 0 4px; }
.caixa .dica { color: var(--suave); font-size: 13px; margin: 0 0 12px; }
.zona { border: 2px dashed var(--borda); border-radius: 10px; padding: 22px 16px; text-align: center; cursor: pointer;
        color: var(--suave); transition: border-color .15s, background .15s; }
.zona:hover, .zona.ativa { border-color: var(--acento); background: #f3f6ff; color: var(--texto); }
.zona strong { color: var(--acento); }
.lista { list-style: none; padding: 0; margin: 10px 0 0; font-size: 13px; max-height: 150px; overflow: auto; }
.lista li { display: flex; justify-content: space-between; gap: 8px; padding: 4px 0; border-bottom: 1px solid #f0efea; }
.lista button { border: 0; background: none; color: var(--suave); cursor: pointer; font-size: 13px; }
.opcoes { margin-top: 16px; display: grid; gap: 10px; }
.opcao { display: flex; gap: 10px; align-items: flex-start; }
.opcao input { margin-top: 4px; width: 16px; height: 16px; accent-color: var(--acento); }
.opcao small { display: block; color: var(--suave); }
.acoes { margin-top: 18px; display: flex; gap: 12px; align-items: center; flex-wrap: wrap; }
.botao { background: var(--acento); color: #fff; border: 0; border-radius: 10px; padding: 12px 22px; font-size: 15px;
         font-weight: 600; cursor: pointer; }
.botao:disabled { opacity: .5; cursor: not-allowed; }
.botao.sec { background: var(--papel); color: var(--texto); border: 1px solid var(--borda); text-decoration: none;
             font-weight: 500; }
#progresso { display: none; margin-top: 16px; }
#log { font: 13px/1.5 ui-monospace, Consolas, monospace; background: #fbfbf9; border: 1px solid var(--borda);
       border-radius: 8px; padding: 10px 12px; max-height: 160px; overflow: auto; white-space: pre-wrap; }
.barra { height: 4px; background: var(--borda); border-radius: 4px; overflow: hidden; margin-bottom: 10px; }
.barra div { height: 100%; width: 30%; background: var(--acento); animation: correr 1.2s infinite ease-in-out; }
@keyframes correr { from { margin-left: -30%; } to { margin-left: 100%; } }
#resultado { display: none; margin-top: 20px; }
.cartoes { display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 12px; margin-bottom: 14px; }
.cartao { background: var(--papel); border: 1px solid var(--borda); border-radius: 12px; padding: 14px 16px; }
.cartao b { display: block; font-size: 26px; }
.cartao span { color: var(--suave); font-size: 13px; }
.baixo b { color: var(--ok); } .moderado b { color: var(--aviso); } .alto b { color: var(--erro); }
iframe { width: 100%; height: 78vh; border: 1px solid var(--borda); border-radius: 12px; background: #fff; }
.erro { color: var(--erro); font-weight: 600; }
footer { text-align: center; color: var(--suave); font-size: 12px; padding: 0 0 24px; }
</style></head>
<body>
<header>
  <h1>Verificador Acadêmico</h1>
  <p>Plágio, paráfrase, fonte correta de cada trecho e coerência entre citações e referências (ABNT).
     Tudo roda no seu computador.</p>
</header>
<main>
  <div class="grade">
    <section class="caixa">
      <h2>1. Seu trabalho</h2>
      <p class="dica">TCC, artigo, monografia… Prefira .docx ou .odt (assim as citações longas com recuo são reconhecidas).</p>
      <div class="zona" id="zonaTrabalho" tabindex="0"><strong>Clique</strong> ou arraste o arquivo aqui
        <br><small>.docx · .odt · .pdf · .txt</small></div>
      <ul class="lista" id="listaTrabalho"></ul>
      <input type="file" id="arqTrabalho" accept=".docx,.odt,.pdf,.txt,.md" hidden>
    </section>
    <section class="caixa">
      <h2>2. Fontes para comparar <span style="font-weight:400;color:var(--suave)">(opcional)</span></h2>
      <p class="dica">PDFs dos artigos e livros que você leu. Nomeie como <code>Sobrenome_ano.pdf</code> para a
        ferramenta saber de quem é cada um.</p>
      <div class="zona" id="zonaFontes" tabindex="0"><strong>Clique</strong> ou arraste vários arquivos aqui</div>
      <ul class="lista" id="listaFontes"></ul>
      <input type="file" id="arqFontes" accept=".docx,.odt,.pdf,.txt,.md" multiple hidden>
    </section>
  </div>

  <section class="caixa opcoes">
    <label class="opcao"><input type="checkbox" id="optOnline">
      <span><b>Buscar fontes na internet</b> (recomendado)
      <small>Procura no OpenAlex as obras das suas referências e trechos do seu texto. São enviados só os títulos
        das referências e trechos curtos (~10 palavras); o texto completo não sai do seu computador.</small></span></label>
    <label class="opcao"><input type="checkbox" id="optSemantico" checked>
      <span><b>Detectar paráfrases profundas e traduções</b>
      <small id="dicaSemantico">Usa um modelo de IA que roda no seu computador. Na primeira vez baixa ~500 MB; a análise fica mais lenta.</small></span></label>
    <label class="opcao"><input type="checkbox" id="optDoi">
      <span><b>Conferir os DOIs das referências</b>
      <small>Consulta o Crossref para ver se cada DOI existe e se o ano e o autor batem.</small></span></label>
    <div class="acoes">
      <button class="botao" id="verificar" disabled>Verificar trabalho</button>
      <span id="aviso" class="dica"></span>
    </div>
    <div id="progresso"><div class="barra" id="barra"><div></div></div><div id="log"></div></div>
  </section>

  <section id="resultado">
    <div class="cartoes" id="cartoes"></div>
    <div class="acoes" style="margin:0 0 12px">
      <a class="botao sec" id="abrir" target="_blank" rel="noopener">Abrir o relatório em outra aba</a>
      <a class="botao sec" id="baixar" download="relatorio.html">Baixar relatório (.html)</a>
    </div>
    <iframe id="quadro" title="Relatório" sandbox="allow-same-origin allow-popups"></iframe>
  </section>
</main>
<footer>Verificador Acadêmico __VERSAO__ · código aberto (licença MIT). Os resultados são indícios: revise cada apontamento.</footer>

<script>
const TOKEN = "__TOKEN__", SEMANTICO = __SEMANTICO__;
const H = {"X-Token": TOKEN};
let trabalho = null, fontes = [];
const $ = id => document.getElementById(id);

if (!SEMANTICO) {
  $("optSemantico").checked = false; $("optSemantico").disabled = true;
  $("dicaSemantico").textContent = "Não instalado neste computador (pip install sentence-transformers).";
}

function zona(zonaId, inputId, aoEscolher) {
  const z = $(zonaId), i = $(inputId);
  z.onclick = () => i.click();
  z.onkeydown = e => { if (e.key === "Enter" || e.key === " ") i.click(); };
  i.onchange = () => { aoEscolher([...i.files]); i.value = ""; };
  z.ondragover = e => { e.preventDefault(); z.classList.add("ativa"); };
  z.ondragleave = () => z.classList.remove("ativa");
  z.ondrop = e => { e.preventDefault(); z.classList.remove("ativa"); aoEscolher([...e.dataTransfer.files]); };
}
const ok = f => /\.(docx|odt|pdf|txt|md)$/i.test(f.name);
const kb = n => n > 1048576 ? (n / 1048576).toFixed(1) + " MB" : Math.max(1, Math.round(n / 1024)) + " KB";

function desenhar() {
  $("listaTrabalho").innerHTML = trabalho ? `<li><span>${esc(trabalho.name)}</span><span>${kb(trabalho.size)}</span></li>` : "";
  $("listaFontes").innerHTML = fontes.map((f, n) =>
    `<li><span>${esc(f.name)}</span><span>${kb(f.size)} <button data-n="${n}" title="Remover">✕</button></span></li>`).join("");
  $("listaFontes").querySelectorAll("button").forEach(b => b.onclick = () => { fontes.splice(+b.dataset.n, 1); desenhar(); });
  $("verificar").disabled = !trabalho;
  $("aviso").textContent = trabalho ? "" : "Escolha o arquivo do trabalho para começar.";
}
function esc(s) { return s.replace(/[&<>"]/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c])); }

zona("zonaTrabalho", "arqTrabalho", arqs => { const f = arqs.find(ok); if (f) trabalho = f; desenhar(); });
zona("zonaFontes", "arqFontes", arqs => { fontes.push(...arqs.filter(ok)); desenhar(); });
desenhar();

async function api(caminho, opcoes = {}) {
  const r = await fetch(caminho, {...opcoes, headers: {...H, ...(opcoes.headers || {})}});
  const d = await r.json();
  if (!r.ok) throw new Error(d.erro || r.statusText);
  return d;
}
const enviar = (job, tipo, f) =>
  api(`/api/arquivo?job=${job}&tipo=${tipo}&nome=${encodeURIComponent(f.name)}`, {method: "POST", body: f});

$("verificar").onclick = async () => {
  $("verificar").disabled = true; $("resultado").style.display = "none";
  $("progresso").style.display = "block"; $("barra").style.display = "block"; $("log").textContent = "";
  const escrever = t => { $("log").textContent += t + "\n"; $("log").scrollTop = 1e9; };
  try {
    const {job} = await api("/api/tarefa", {method: "POST"});
    escrever("Enviando arquivos...");
    await enviar(job, "trabalho", trabalho);
    for (const f of fontes) await enviar(job, "fonte", f);
    await api(`/api/analisar?job=${job}`, {method: "POST", body: JSON.stringify({
      online: $("optOnline").checked, semantico: $("optSemantico").checked, doi: $("optDoi").checked})});
    let desde = 0;
    while (true) {
      await new Promise(r => setTimeout(r, 1000));
      const s = await api(`/api/status?job=${job}&desde=${desde}`);
      s.log.forEach(escrever); desde = s.total;
      if (s.erro) throw new Error(s.erro);
      if (s.pronto) { mostrar(job, s.resumo); break; }
    }
  } catch (e) {
    escrever("");
    $("log").insertAdjacentHTML("beforeend", `<span class="erro">${esc(String(e.message || e))}</span>`);
  } finally {
    $("barra").style.display = "none"; $("verificar").disabled = !trabalho;
  }
};

function mostrar(job, r) {
  const url = `/relatorio?job=${job}&t=${TOKEN}`;
  let html = "";
  if (r.plagio) {
    const p = r.plagio, pct = v => v.toFixed(1).replace(".", ",") + "%";
    html += `<div class="cartao ${p.nivel}"><b>${pct(p.sem_citacao)}</b><span>cópia sem citação da fonte correta (nível ${p.nivel})</span></div>`
         +  `<div class="cartao"><b>${p.parafrases}</b><span>paráfrases sem a fonte correta</span></div>`
         +  `<div class="cartao"><b>${pct(p.total)}</b><span>similaridade total (inclui citações corretas)</span></div>`;
  }
  if (r.referencias) {
    html += `<div class="cartao ${r.referencias.erro ? "alto" : "baixo"}"><b>${r.referencias.erro}</b><span>erros de citação/referência</span></div>`
         +  `<div class="cartao"><b>${r.referencias.aviso}</b><span>avisos de citação/referência</span></div>`;
  }
  $("cartoes").innerHTML = html;
  $("abrir").href = url; $("baixar").href = url;
  $("baixar").download = "relatorio-" + trabalho.name.replace(/\.[^.]+$/, "") + ".html";
  $("quadro").src = url;
  $("resultado").style.display = "block";
  $("resultado").scrollIntoView({behavior: "smooth"});
}
</script>
</body></html>
"""
