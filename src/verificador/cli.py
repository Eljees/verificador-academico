"""Interface de linha de comando: `verificador <comando> ...`."""

from __future__ import annotations

import argparse
import sys
import zipfile
from xml.etree import ElementTree as ET

from . import __version__
from .analise import analisar
from .leitor import carregar_corpus
from .plagio import comparar_entre_si
from .relatorio import imprimir, imprimir_comparacao, salvar_html, salvar_json

_DESCRICAO = """\
Verifica plágio (contra um acervo de documentos) e a coerência entre citações e
referências em artigos, TCCs, monografias e dissertações.

Exemplos:
  verificador completo meu_tcc.docx --corpus fontes/ --html relatorio.html
  verificador completo meu_tcc.docx --online --html relatorio.html
  verificador referencias meu_artigo.pdf
  verificador plagio meu_tcc.docx --corpus artigos_lidos/
  verificador comparar trabalhos_da_turma/
"""


def _opcoes_plagio(p: argparse.ArgumentParser, busca: bool = True) -> None:
    p.add_argument("-n", type=int, default=5,
                   help="tamanho das sequências de palavras comparadas (padrão: 5)")
    p.add_argument("--min-palavras", type=int, default=8,
                   help="tamanho mínimo de um trecho coincidente para ser contado (padrão: 8)")
    if not busca:
        return
    p.add_argument("--online", action="store_true",
                   help="busca fontes no OpenAlex: as obras das suas referências e trechos do texto")
    p.add_argument("--max-frases", type=int, default=20,
                   help="quantos trechos do texto pesquisar on-line (padrão: 20)")
    p.add_argument("--cache", metavar="PASTA",
                   help="onde guardar os textos baixados (padrão: ~/.verificador-academico/cache)")
    grupo = p.add_mutually_exclusive_group()
    grupo.add_argument("--semantico", dest="semantico", action="store_true", default=None,
                       help="exige o modo semântico (paráfrases profundas e traduções); "
                            "por padrão ele é usado sempre que estiver instalado")
    grupo.add_argument("--sem-semantico", dest="semantico", action="store_false",
                       help="desliga o modo semântico (análise mais rápida)")


def _opcoes_saida(p: argparse.ArgumentParser) -> None:
    p.add_argument("--html", metavar="ARQUIVO", help="salva um relatório HTML com os trechos destacados")
    p.add_argument("--json", metavar="ARQUIVO", help="salva o resultado em JSON")


def _criar_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="verificador", description=_DESCRICAO,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="comando", required=True, metavar="comando")

    p = sub.add_parser("completo", help="plágio + citações/referências")
    p.add_argument("trabalho", help="arquivo do trabalho (.docx, .odt, .pdf, .txt, .md)")
    p.add_argument("-c", "--corpus", nargs="+", metavar="CAMINHO",
                   help="arquivos ou pastas com as fontes para comparar (sem isso, pula o plágio)")
    p.add_argument("--doi", action="store_true", help="confere os DOIs on-line no Crossref")
    p.add_argument("--incluir-referencias", action="store_true",
                   help="inclui a seção de referências na verificação de plágio")
    _opcoes_plagio(p)
    _opcoes_saida(p)
    p.set_defaults(func=_cmd_analise, fazer_referencias=True)

    p = sub.add_parser("plagio", help="só a verificação de plágio")
    p.add_argument("trabalho")
    p.add_argument("-c", "--corpus", nargs="+", metavar="CAMINHO",
                   help="arquivos ou pastas com as fontes para comparar (e/ou use --online)")
    p.add_argument("--incluir-referencias", action="store_true",
                   help="inclui a seção de referências na verificação")
    _opcoes_plagio(p)
    _opcoes_saida(p)
    p.set_defaults(func=_cmd_analise, fazer_referencias=False, doi=False)

    p = sub.add_parser("referencias", help="só citações x referências")
    p.add_argument("trabalho")
    p.add_argument("--doi", action="store_true", help="confere os DOIs on-line no Crossref")
    _opcoes_saida(p)
    p.set_defaults(func=_cmd_analise, fazer_referencias=True, corpus=None, n=5, min_palavras=8,
                   incluir_referencias=False, online=False, max_frases=20, cache=None, semantico=None)

    p = sub.add_parser("interface", help="abre a interface gráfica no navegador")
    p.add_argument("--porta", type=int, default=0, help="porta local (padrão: uma porta livre qualquer)")
    p.add_argument("--nao-abrir", action="store_true", help="não abre o navegador automaticamente")
    p.set_defaults(func=_cmd_interface)

    p = sub.add_parser("comparar", help="compara vários trabalhos entre si (ex.: uma turma)")
    p.add_argument("arquivos", nargs="+", metavar="CAMINHO", help="arquivos ou pastas")
    p.add_argument("--limite", type=float, default=20.0,
                   help="destaca pares com similaridade a partir deste %% (padrão: 20)")
    _opcoes_plagio(p, busca=False)
    p.set_defaults(func=_cmd_comparar)
    return parser


def _cmd_analise(args: argparse.Namespace) -> int:
    if args.comando == "plagio" and not (args.corpus or args.online):
        raise ValueError("informe as fontes com --corpus e/ou use --online")
    analise = analisar(
        args.trabalho,
        corpus=args.corpus,
        referencias=args.fazer_referencias,
        doi=args.doi,
        n=args.n,
        min_palavras=args.min_palavras,
        incluir_referencias=args.incluir_referencias,
        online=args.online,
        pasta_cache=args.cache,
        max_frases=args.max_frases,
        semantico=args.semantico,
    )
    imprimir(analise)
    if args.html:
        salvar_html(analise, args.html)
        print(f"Relatório HTML salvo em: {args.html}")
    if args.json:
        salvar_json(analise, args.json)
        print(f"Resultado JSON salvo em: {args.json}")
    return 0


def _cmd_interface(args: argparse.Namespace) -> int:
    from .interface import iniciar
    iniciar(porta=args.porta, abrir=not args.nao_abrir)
    return 0


def _cmd_comparar(args: argparse.Namespace) -> int:
    documentos = carregar_corpus(args.arquivos)
    pares = comparar_entre_si(documentos, n=args.n, min_palavras=args.min_palavras)
    imprimir_comparacao(pares, args.limite)
    return 0


def main(argv: list[str] | None = None) -> int:
    for fluxo in (sys.stdout, sys.stderr):
        try:
            fluxo.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
    args = _criar_parser().parse_args(argv)
    try:
        return args.func(args)
    except (FileNotFoundError, ValueError, ImportError, zipfile.BadZipFile, ET.ParseError) as e:
        print(f"Erro: {e}", file=sys.stderr)
        return 2
