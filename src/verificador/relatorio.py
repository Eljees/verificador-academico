"""Saída dos resultados: terminal, JSON e HTML."""

from __future__ import annotations

import html
import json
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

from .analise import Analise
from .plagio import SITUACOES, ParSimilar
from .texto import formatar_pct

_ICONES = {"erro": "[ERRO] ", "aviso": "[AVISO]", "info": "[INFO] "}
_GRAVIDADE_SITUACAO = {"sem_citacao": "erro", "citacao_divergente": "erro", "sem_aspas_com_fonte": "aviso",
                       "aspas_sem_fonte": "aviso", "citacao_direta": "ok", "parafrase_sem_fonte": "erro",
                       "parafrase_citacao_divergente": "erro", "parafrase_com_fonte": "ok"}


def _orientacao(item) -> str | None:
    """Frase dizendo qual é a fonte correta e o que fazer (trecho ou paráfrase)."""
    if not item.citacao_sugerida:
        return None
    if item.citacao and item.confere is False:
        return (f"Você citou ({item.citacao}), mas o texto é de {item.fonte_correta}. "
                f"Cite como {item.citacao_sugerida}.")
    if not item.citacao:
        return f"Fonte correta: {item.fonte_correta}. Cite como {item.citacao_sugerida}."
    if item.confere:
        return f"Citação confere com a fonte: {item.fonte_correta}."
    return None


def _orientacao_referencia(item) -> str | None:
    if not item.citacao_sugerida:
        return None
    if item.ja_nas_referencias:
        return "A obra já está nas suas referências."
    if item.referencia_sugerida:
        return f"A obra não está nas suas referências. Adicione: {item.referencia_sugerida}"
    return "A obra não está nas suas referências: inclua a referência completa dela."


def _curto(texto: str, limite: int = 160) -> str:
    texto = " ".join(texto.split())
    return texto if len(texto) <= limite else texto[:limite - 3] + "..."


def _contar_situacoes(analise: Analise) -> dict[str, int]:
    contagem = {s: 0 for s in SITUACOES}
    for f in analise.plagio.fontes:
        for t in f.trechos:
            contagem[t.situacao] += 1
    return contagem


# --------------------------------------------------------------------------- terminal


def imprimir(analise: Analise) -> None:
    print(f"\nArquivo: {analise.arquivo}")
    if analise.plagio:
        _imprimir_plagio(analise)
    if analise.bibliografia:
        _imprimir_bibliografia(analise)
    if analise.cobertura:
        print("\n=== O que foi verificado ===")
        for linha in analise.cobertura:
            print(f" - {linha}")
    print()


def _imprimir_plagio(analise: Analise) -> None:
    r = analise.plagio
    print("\n=== Similaridade (plágio) ===")
    print(f"Palavras analisadas: {r.total_palavras} | fontes comparadas: {r.fontes_analisadas}")
    print(f"Cópia literal SEM citação da fonte correta: {formatar_pct(r.percentual_sem_citacao)}"
          f"  -> nível {r.nivel.upper()}")
    print(f"Similaridade total: {formatar_pct(r.percentual)} | sem contar aspas/recuo: "
          f"{formatar_pct(r.percentual_sem_aspas)}")
    contagem = _contar_situacoes(analise)
    if any(contagem.values()):
        print("Trechos: " + " | ".join(f"{n} {SITUACOES[s]}" for s, n in contagem.items() if n))
    if not r.fontes:
        print("Nenhum trecho copiado literalmente.")
    for i, f in enumerate(r.fontes, 1):
        print(f"\n {i}. {f.fonte} - {formatar_pct(f.percentual)} ({len(f.trechos)} trecho(s))")
        if f.citacao_sugerida:
            print(f"    Autoria: {f.autoria} (identificada por: {f.origem_autoria}) -> cite como {f.citacao_sugerida}")
            ref = _orientacao_referencia(f)
            if ref:
                print(f"    {_curto(ref, 220)}")
        else:
            print("    Autoria não identificada: não foi possível conferir a citação nem sugerir a correta.")
        for t in f.trechos[:5]:
            cit = f", citado como ({t.citacao})" if t.citacao else ""
            print(f"    - [{SITUACOES[t.situacao]}{cit}] ({t.palavras} palavras) \"{_curto(t.texto)}\"")
            if t.citacao and t.confere is False:
                print(f"        -> {_orientacao(t)}")
        if len(f.trechos) > 5:
            print(f"    ... e mais {len(f.trechos) - 5} trecho(s). Use --html para ver todos.")

    problemas = [p for p in r.parafrases if p.problema]
    ok = len(r.parafrases) - len(problemas)
    print(f"\nPossíveis paráfrases: {len(problemas)} sem a fonte correta, {ok} com citação que confere (ok)")
    for p in problemas[:8]:
        print(f"    - ({p.metodo}, {formatar_pct(100 * p.similaridade)} parecida) \"{_curto(p.texto, 130)}\"")
        print(f"        fonte: {_curto(p.fonte, 90)}")
        print(f"        \"{_curto(p.texto_fonte, 130)}\"")
        for linha in (_orientacao(p), _orientacao_referencia(p)):
            if linha:
                print(f"        -> {_curto(linha, 220)}")
    if len(problemas) > 8:
        print(f"    ... e mais {len(problemas) - 8}. Use --html para ver todas.")


def _imprimir_bibliografia(analise: Analise) -> None:
    b = analise.bibliografia
    c = b.contagem()
    print("\n=== Citações e referências ===")
    print(f"Citações encontradas: {len(b.citacoes)} | referências: {len(b.referencias)}")
    print(f"Erros: {c['erro']} | avisos: {c['aviso']} | informações: {c['info']}")
    for p in b.problemas:
        local = f" (linha {p.linha})" if p.linha else ""
        print(f"\n {_ICONES[p.gravidade]} {p.mensagem}{local}")
        if p.trecho:
            print(f"          > {_curto(p.trecho, 140)}")


def imprimir_comparacao(pares: list[ParSimilar], limite: float) -> None:
    print("\n=== Comparação entre documentos ===")
    if not pares:
        print("São necessários pelo menos 2 documentos.")
        return
    acima = [p for p in pares if max(p.a_em_b, p.b_em_a) >= limite]
    for p in pares:
        alerta = "  <-- ATENÇÃO" if p in acima else ""
        print(f" {formatar_pct(p.a_em_b):>7} / {formatar_pct(p.b_em_a):>7}  {p.a}  x  {p.b}{alerta}")
    print(f"\n(% de A encontrado em B / % de B encontrado em A; alerta a partir de {formatar_pct(limite)})")


# --------------------------------------------------------------------------- JSON


def salvar_json(analise: Analise, caminho: str) -> None:
    dados = asdict(analise)
    dados.pop("texto_analisado", None)
    Path(caminho).write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8")


# --------------------------------------------------------------------------- HTML

_CSS = """
:root { --fundo:#f7f7f5; --texto:#1d1d1f; --suave:#6b6b70; --borda:#e2e2de;
        --erro:#b42318; --aviso:#b54708; --info:#175cd3; --ok:#067647; }
* { box-sizing: border-box; }
body { font: 15px/1.6 system-ui, -apple-system, "Segoe UI", Roboto, sans-serif; color: var(--texto);
       background: var(--fundo); margin: 0; }
main { max-width: 980px; margin: 0 auto; padding: 40px 24px 80px; }
h1 { font-size: 26px; margin: 0 0 4px; }
h2 { font-size: 19px; margin: 40px 0 12px; padding-top: 8px; border-top: 1px solid var(--borda); }
.sub { color: var(--suave); margin: 0 0 24px; }
.cards { display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); gap: 12px; }
.card { background: #fff; border: 1px solid var(--borda); border-radius: 10px; padding: 14px 16px; }
.card b { display: block; font-size: 24px; }
.card span { color: var(--suave); font-size: 13px; }
.nivel-baixo b { color: var(--ok); } .nivel-moderado b { color: var(--aviso); } .nivel-alto b { color: var(--erro); }
table { width: 100%; border-collapse: collapse; background: #fff; border: 1px solid var(--borda); }
th, td { text-align: left; padding: 8px 12px; border-bottom: 1px solid var(--borda); vertical-align: top; }
th { font-size: 13px; color: var(--suave); font-weight: 600; background: #fafaf8; }
.tag { display: inline-block; font-size: 12px; font-weight: 600; padding: 1px 8px; border-radius: 99px;
       color: #fff; white-space: nowrap; }
.tag.erro { background: var(--erro); } .tag.aviso { background: var(--aviso); }
.tag.info { background: var(--info); } .tag.ok { background: var(--ok); }
.trecho { color: var(--suave); font-size: 13px; margin-top: 4px; }
.fonte { background: #fff; border: 1px solid var(--borda); border-radius: 10px; padding: 12px 16px; margin: 10px 0; }
.fonte h3 { font-size: 15px; margin: 0 0 6px; word-break: break-word; }
.par { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; font-size: 13px; margin: 8px 0;
       padding-top: 8px; border-top: 1px dashed var(--borda); }
.par .rot { display: block; font-weight: 600; color: var(--suave); }
.documento { background: #fff; border: 1px solid var(--borda); border-radius: 10px; padding: 20px 24px;
             white-space: pre-wrap; font-family: Georgia, serif; max-height: 640px; overflow: auto; }
mark { padding: 0 1px; }
mark.erro { background: #fecaca; } mark.aviso { background: #fde68a; } mark.ok { background: #bbf7d0; }
mark.par-erro { background: none; border-bottom: 2px dashed var(--erro); }
details { margin-top: 12px; } summary { cursor: pointer; font-weight: 600; }
.legenda { font-size: 13px; color: var(--suave); }
.autoria { font-size: 14px; margin: 4px 0 8px; }
.orientacao { margin-top: 6px; padding: 6px 10px; background: #eff4ff; border-left: 3px solid var(--info);
              font-size: 13px; }
code { background: #f2f2ef; padding: 1px 5px; border-radius: 4px; }
ul.cob { background: #fff; border: 1px solid var(--borda); border-radius: 10px; padding: 12px 16px 12px 32px; }
"""


def _destacar(texto: str, analise: Analise) -> str:
    prioridade = {"erro": 3, "aviso": 2, "par-erro": 1, "ok": 0}
    intervalos = []
    for f in analise.plagio.fontes:
        for t in f.trechos:
            intervalos.append((t.inicio, t.fim, _GRAVIDADE_SITUACAO[t.situacao],
                               f"{Path(f.fonte).name}: {SITUACOES[t.situacao]}"))
    literais = [(a, b) for a, b, _, _ in intervalos]
    for p in analise.plagio.parafrases:
        if not p.problema or any(a < p.fim and p.inicio < b for a, b in literais):
            continue
        intervalos.append((p.inicio, p.fim, "par-erro", f"possível paráfrase de {Path(p.fonte).name}"))
    intervalos.sort()
    unidos: list[list] = []
    for ini, fim, classe, titulo in intervalos:
        if unidos and ini < unidos[-1][1]:
            u = unidos[-1]
            u[1] = max(u[1], fim)
            if prioridade[classe] > prioridade[u[2]]:
                u[2] = classe
            u[3].add(titulo)
        else:
            unidos.append([ini, fim, classe, {titulo}])
    partes, pos = [], 0
    for ini, fim, classe, titulos in unidos:
        partes.append(html.escape(texto[pos:ini]))
        partes.append(f'<mark class="{classe}" title="{html.escape(" | ".join(sorted(titulos)))}">'
                      f"{html.escape(texto[ini:fim])}</mark>")
        pos = fim
    partes.append(html.escape(texto[pos:]))
    return "".join(partes)


def gerar_html(analise: Analise) -> str:
    e = html.escape
    corpo: list[str] = [
        "<h1>Relatório de verificação</h1>",
        f'<p class="sub">{e(Path(analise.arquivo).name)} · gerado em {datetime.now():%d/%m/%Y %H:%M}</p>',
        '<div class="cards">',
    ]
    if analise.plagio:
        r = analise.plagio
        par_sem = sum(1 for p in r.parafrases if p.problema)
        corpo.append(f'<div class="card nivel-{r.nivel}"><b>{formatar_pct(r.percentual_sem_citacao)}</b>'
                     f'<span>cópia literal sem citação da fonte correta (nível {r.nivel})</span></div>')
        corpo.append(f'<div class="card"><b>{formatar_pct(r.percentual)}</b><span>similaridade total '
                     "(inclui citações corretas)</span></div>")
        corpo.append(f'<div class="card"><b>{par_sem}</b><span>possíveis paráfrases sem a fonte correta</span></div>')
    if analise.bibliografia:
        c = analise.bibliografia.contagem()
        corpo.append(f'<div class="card"><b>{c["erro"]}</b><span>erros de citação/referência</span></div>')
        corpo.append(f'<div class="card"><b>{c["aviso"]}</b><span>avisos de citação/referência</span></div>')
    corpo.append("</div>")

    if analise.cobertura:
        corpo.append("<h2>O que foi verificado</h2><ul class=\"cob\">")
        corpo.extend(f"<li>{e(linha)}</li>" for linha in analise.cobertura)
        corpo.append("</ul>")

    if analise.plagio:
        r = analise.plagio
        corpo.append("<h2>Cópias literais</h2>")
        corpo.append(f'<p class="legenda">{r.total_palavras} palavras comparadas com {r.fontes_analisadas} '
                     f'fonte(s), em sequências de {r.n} palavras; trechos com menos de {r.min_palavras} '
                     'palavras são ignorados.</p>')
        if not r.fontes:
            corpo.append("<p>Nenhum trecho copiado literalmente.</p>")
        for f in r.fontes:
            corpo.append(f'<div class="fonte"><h3>{e(f.fonte)} — {formatar_pct(f.percentual)} '
                         f'({len(f.trechos)} trecho(s))</h3>')
            if f.citacao_sugerida:
                ref = _orientacao_referencia(f)
                corpo.append(f'<div class="autoria"><b>Fonte correta:</b> {e(f.autoria)} · cite como '
                             f'<code>{e(f.citacao_sugerida)}</code> <span class="trecho">(autoria identificada por: '
                             f'{e(f.origem_autoria or "")})</span>'
                             + (f'<div class="trecho">{e(ref)}</div>' if ref else "") + "</div>")
            else:
                corpo.append('<div class="autoria trecho">Autoria não identificada: não foi possível conferir a '
                             'citação nem sugerir a correta. Nomeie o arquivo como "Sobrenome_ano.pdf".</div>')
            for t in f.trechos:
                grav = _GRAVIDADE_SITUACAO[t.situacao]
                cit = f" — citado como ({e(t.citacao)})" if t.citacao else ""
                orient = _orientacao(t) if (t.confere is False or not t.citacao) else None
                orient_html = f'<div class="orientacao">{e(orient)}</div>' if orient else ""
                corpo.append(f'<div class="par"><div><span class="rot">Trabalho <span class="tag {grav}">'
                             f'{e(SITUACOES[t.situacao])}</span>{cit}</span>{e(t.texto)}{orient_html}</div>'
                             f'<div><span class="rot">Fonte</span>{e(t.texto_fonte)}</div></div>')
            corpo.append("</div>")

        corpo.append("<h2>Possíveis paráfrases</h2>")
        corpo.append('<p class="legenda">Frases com o mesmo conteúdo de uma fonte, mas reescritas. Com citação é '
                     "citação indireta (permitida); sem citação, é preciso indicar a fonte ou reescrever com "
                     "as próprias ideias.</p>")
        if not r.parafrases:
            corpo.append("<p>Nenhuma paráfrase suspeita encontrada.</p>")
        else:
            corpo.append("<table><tr><th>Situação</th><th>Trabalho</th><th>Fonte</th></tr>")
            for p in sorted(r.parafrases, key=lambda x: (not x.problema, -x.similaridade)):
                grav = _GRAVIDADE_SITUACAO[p.situacao]
                if p.situacao == "parafrase_citacao_divergente":
                    rotulo = f"citou outra obra ({e(p.citacao)})"
                elif p.citacao:
                    rotulo = f"com fonte ({e(p.citacao)})"
                else:
                    rotulo = "sem fonte"
                orient = [x for x in (_orientacao(p), _orientacao_referencia(p) if p.problema else None) if x]
                orient_html = "".join(f'<div class="orientacao">{e(x)}</div>' for x in orient)
                corpo.append(f'<tr><td><span class="tag {grav}">{rotulo}</span><div class="trecho">'
                             f'{p.metodo}, {formatar_pct(100 * p.similaridade)}</div></td>'
                             f'<td>{e(p.texto)}{orient_html}</td><td>{e(p.texto_fonte)}'
                             f'<div class="trecho">{e(p.fonte)}</div></td></tr>')
            corpo.append("</table>")

        if r.fontes or r.parafrases:
            corpo.append("<h2>Texto com trechos destacados</h2>")
            corpo.append('<p class="legenda"><mark class="erro">vermelho</mark>: cópia sem fonte, ou citando outra '
                         'obra · '
                         '<mark class="aviso">amarelo</mark>: falta aspas/recuo ou falta a fonte · '
                         '<mark class="ok">verde</mark>: citação direta correta · '
                         '<mark class="par-erro">sublinhado</mark>: possível paráfrase sem fonte. '
                         "Passe o mouse sobre um trecho para ver a fonte.</p>")
            corpo.append(f'<div class="documento">{_destacar(analise.texto_analisado, analise)}</div>')

    if analise.bibliografia:
        b = analise.bibliografia
        corpo.append("<h2>Citações e referências</h2>")
        corpo.append(f'<p class="legenda">{len(b.citacoes)} citação(ões) no texto · '
                     f'{len(b.referencias)} referência(s) na lista.</p>')
        if b.problemas:
            corpo.append("<table><tr><th>Tipo</th><th>Problema</th><th>Linha</th></tr>")
            for p in b.problemas:
                trecho = f'<div class="trecho">{e(_curto(p.trecho, 300))}</div>' if p.trecho else ""
                corpo.append(f'<tr><td><span class="tag {p.gravidade}">{p.gravidade}</span></td>'
                             f'<td>{e(p.mensagem)}{trecho}</td><td>{p.linha or ""}</td></tr>')
            corpo.append("</table>")
        else:
            corpo.append("<p>Nenhum problema encontrado.</p>")

        corpo.append("<details><summary>Citações encontradas</summary><table>"
                     "<tr><th>Linha</th><th>Autor(es), ano</th><th>Tipo</th><th>Trecho</th></tr>")
        for c in b.citacoes:
            tipo = c.tipo + (" (apud)" if c.apud else "")
            corpo.append(f"<tr><td>{c.linha}</td><td>{e(c.rotulo)}</td><td>{tipo}</td><td>{e(c.texto)}</td></tr>")
        corpo.append("</table></details>")

        corpo.append("<details><summary>Referências lidas</summary><table>"
                     "<tr><th>#</th><th>1º autor</th><th>Ano</th><th>Referência</th></tr>")
        for r in b.referencias:
            autor = e(r.autores[0]) if r.autores else "—"
            num = r.numero if r.numero is not None else r.indice + 1
            corpo.append(f"<tr><td>{num}</td><td>{autor}</td><td>{e(r.ano or '—')}</td>"
                         f"<td>{e(r.texto)}</td></tr>")
        corpo.append("</table></details>")

    corpo.append('<h2>Como interpretar</h2><p class="legenda">Esta ferramenta aponta indícios, não veredictos. '
                 "O número mais importante é o de cópia literal sem aspas e sem citação. Similaridade com "
                 "citação correta é normal em trabalhos acadêmicos. Veja em \"O que foi verificado\" o alcance "
                 "desta análise e revise cada apontamento antes de alterar o trabalho.</p>")

    return ("<!DOCTYPE html>\n<html lang=\"pt-BR\"><head><meta charset=\"utf-8\">"
            "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">"
            f"<title>Relatório — {e(Path(analise.arquivo).name)}</title><style>{_CSS}</style></head>"
            f"<body><main>{''.join(corpo)}</main></body></html>")


def salvar_html(analise: Analise, caminho: str) -> None:
    Path(caminho).write_text(gerar_html(analise), encoding="utf-8")
