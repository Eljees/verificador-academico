"""Detecção de trechos coincidentes entre o trabalho e um acervo de documentos.

Método: o texto é normalizado (minúsculas, sem acentos, sem pontuação) e dividido em
sequências de N palavras ("n-gramas"). Toda sequência do trabalho que também aparece
em uma fonte marca suas palavras como coincidentes; palavras coincidentes consecutivas
formam um trecho. Trechos menores que `min_palavras` são descartados para evitar
falsos positivos com expressões comuns ("de acordo com o", "por outro lado").

Cada trecho é então classificado conforme a forma como foi (ou não) citado:
  * citacao_direta       - entre aspas ou com recuo de citação longa E com a fonte certa: correto;
  * aspas_sem_fonte      - entre aspas/recuo, mas sem (AUTOR, ano) na frase;
  * sem_aspas_com_fonte  - cópia literal com a fonte certa, mas sem aspas nem recuo;
  * citacao_divergente   - há citação, mas ela aponta para OUTRA obra, não para a fonte do trecho;
  * sem_citacao          - cópia literal sem aspas e sem fonte: o caso mais grave.
Quando a autoria da fonte é conhecida (ver fontes.py), cada trecho também diz qual é a fonte
correta e como citá-la.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from itertools import combinations

from .bibliografia import citacao_da_frase
from .fontes import InfoFonte, conferir
from .texto import Token, tokenizar

# Citações diretas curtas entre aspas: "..." “...” «...»
_ASPAS = re.compile(r"“[^”]{5,}?”|\"[^\"]{5,}?\"|«[^»]{5,}?»", re.S)

# em ordem de gravidade
SITUACOES = {
    "sem_citacao": "sem aspas e sem citação da fonte",
    "citacao_divergente": "a citação aponta para outra obra",
    "sem_aspas_com_fonte": "com citação da fonte, mas sem aspas/recuo",
    "aspas_sem_fonte": "entre aspas/recuo, mas sem indicar a fonte",
    "citacao_direta": "citação direta correta (aspas/recuo + fonte)",
}
_GRAVIDADE = list(SITUACOES)


@dataclass
class Trecho:
    inicio: int          # posição (caractere) no trabalho
    fim: int
    texto: str
    palavras: int
    entre_aspas: bool    # trecho está majoritariamente entre aspas ou em parágrafo com recuo de citação
    texto_fonte: str     # trecho correspondente na fonte
    citacao: str | None = None   # citação encontrada na frase do trecho, ex.: "SILVA, 2020"
    situacao: str = "sem_citacao"
    fonte_correta: str | None = None        # ex.: "Vale (2021)"
    citacao_sugerida: str | None = None     # ex.: "(VALE, 2021)"
    referencia_sugerida: str | None = None  # referência ABNT da fonte
    ja_nas_referencias: bool = False        # a fonte já está na lista de referências do trabalho
    confere: bool | None = None             # a citação usada aponta para a fonte? (None: não dá pra saber)


@dataclass
class ResultadoFonte:
    fonte: str
    percentual: float            # % das palavras do trabalho que coincidem com esta fonte
    palavras_coincidentes: int
    trechos: list[Trecho] = field(default_factory=list)
    autoria: str | None = None           # ex.: "Vale (2021)"
    origem_autoria: str | None = None    # como a autoria foi descoberta
    citacao_sugerida: str | None = None
    referencia_sugerida: str | None = None
    ja_nas_referencias: bool = False


@dataclass
class ResultadoPlagio:
    total_palavras: int
    palavras_coincidentes: int
    palavras_coincidentes_sem_aspas: int
    percentual: float                 # tudo que coincide
    percentual_sem_aspas: float       # desconsiderando aspas/recuo
    percentual_sem_citacao: float     # sem citação, ou com citação de outra obra (o mais grave)
    nivel: str
    n: int
    min_palavras: int
    fontes_analisadas: int
    fontes: list[ResultadoFonte] = field(default_factory=list)
    parafrases: list = field(default_factory=list)   # preenchido por parafrase.py
    observacoes: list[str] = field(default_factory=list)


def nivel_de(percentual: float) -> str:
    if percentual < 5:
        return "baixo"
    if percentual < 15:
        return "moderado"
    return "alto"


def _ngramas(palavras: list[str], n: int) -> list[tuple[str, ...]]:
    return [tuple(palavras[i:i + n]) for i in range(len(palavras) - n + 1)]


def _mascara(intervalos: list[tuple[int, int]], tokens: list[Token]) -> list[bool]:
    intervalos = sorted(intervalos)
    mascara = [False] * len(tokens)
    k = 0
    for i, t in enumerate(tokens):
        while k < len(intervalos) and intervalos[k][1] <= t.inicio:
            k += 1
        if k < len(intervalos) and intervalos[k][0] <= t.inicio < intervalos[k][1]:
            mascara[i] = True
    return mascara


def _situacao(entre_aspas: bool, tem_citacao: bool, confere: bool | None) -> str:
    if tem_citacao and confere is False:
        return "citacao_divergente"
    if entre_aspas:
        return "citacao_direta" if tem_citacao else "aspas_sem_fonte"
    return "sem_aspas_com_fonte" if tem_citacao else "sem_citacao"


def comparar(texto: str, fontes: dict[str, str], n: int = 5, min_palavras: int = 8,
             recuos: list[tuple[int, int]] | None = None,
             autorias: dict[str, InfoFonte] | None = None) -> ResultadoPlagio:
    """Compara `texto` com cada documento de `fontes` (nome -> conteúdo).

    `recuos`: intervalos de parágrafos com recuo de citação longa (lidos do .docx/.odt).
    `autorias`: autoria de cada fonte (nome -> InfoFonte), para conferir as citações.
    """
    if n < 2:
        raise ValueError("n deve ser pelo menos 2")
    min_palavras = max(min_palavras, n)
    autorias = autorias or {}

    tokens = tokenizar(texto)
    palavras = [t.palavra for t in tokens]
    aspas = _mascara([(m.start(), m.end()) for m in _ASPAS.finditer(texto)] + list(recuos or []), tokens)
    ngramas_trabalho = _ngramas(palavras, n)

    # 1ª etapa: trechos coincidentes de cada fonte (com o intervalo de palavras de cada um)
    por_fonte: list[tuple[str, list[tuple[int, int, Trecho]]]] = []
    for nome, conteudo in fontes.items():
        ftokens = tokenizar(conteudo)
        indice: dict[tuple[str, ...], int] = {}
        for j, g in enumerate(_ngramas([t.palavra for t in ftokens], n)):
            indice.setdefault(g, j)

        coberto = [False] * len(tokens)
        inicio_na_fonte: dict[int, int] = {}
        for i, g in enumerate(ngramas_trabalho):
            j = indice.get(g)
            if j is not None:
                for k in range(i, i + n):
                    coberto[k] = True
                inicio_na_fonte[i] = j

        trechos = []
        i = 0
        while i < len(tokens):
            if not coberto[i]:
                i += 1
                continue
            j = i
            while j < len(tokens) and coberto[j]:
                j += 1
            if j - i >= min_palavras:
                ini, fim = tokens[i].inicio, tokens[j - 1].fim
                fj = inicio_na_fonte.get(i, 0)
                ffim = min(len(ftokens), fj + (j - i)) - 1
                citacao = citacao_da_frase(texto, ini, fim)
                conf = conferir(autorias.get(nome), citacao)
                trechos.append((i, j, Trecho(
                    inicio=ini, fim=fim, texto=texto[ini:fim], palavras=j - i,
                    entre_aspas=sum(aspas[i:j]) * 2 > j - i,
                    texto_fonte=conteudo[ftokens[fj].inicio:ftokens[ffim].fim] if ftokens else "",
                    citacao=citacao.rotulo if citacao else None,
                    fonte_correta=conf.fonte_correta, citacao_sugerida=conf.citacao_sugerida,
                    referencia_sugerida=conf.referencia_sugerida, ja_nas_referencias=conf.ja_nas_referencias,
                    confere=conf.confere,
                )))
            i = j
        if trechos:
            por_fonte.append((nome, trechos))

    # 2ª etapa: se o mesmo texto está em várias fontes (ex.: PDF local e versão on-line), basta a
    # citação conferir com uma delas
    conferidos = [(i, j) for _, trechos in por_fonte for i, j, t in trechos if t.confere]
    situacao_palavra: list[str | None] = [None] * len(tokens)
    resultados: list[ResultadoFonte] = []
    for nome, trechos in por_fonte:
        for i, j, t in trechos:
            if t.confere is False and any(a < j and i < b for a, b in conferidos):
                t.confere = None
            t.situacao = _situacao(t.entre_aspas, t.citacao is not None, t.confere)
            for k in range(i, j):
                if situacao_palavra[k] is None or _GRAVIDADE.index(t.situacao) < _GRAVIDADE.index(situacao_palavra[k]):
                    situacao_palavra[k] = t.situacao
        info = autorias.get(nome)
        conf = conferir(info, None)
        resultados.append(ResultadoFonte(
            fonte=nome,
            percentual=100 * sum(j - i for i, j, _ in trechos) / len(tokens),
            palavras_coincidentes=sum(j - i for i, j, _ in trechos),
            trechos=[t for _, _, t in trechos],
            autoria=conf.fonte_correta,
            origem_autoria=info.origem if info and info.identificada else None,
            citacao_sugerida=conf.citacao_sugerida,
            referencia_sugerida=conf.referencia_sugerida,
            ja_nas_referencias=conf.ja_nas_referencias,
        ))

    total = len(tokens)
    cobertas = sum(1 for s in situacao_palavra if s)
    sem_aspas = sum(1 for s, a in zip(situacao_palavra, aspas) if s and not a)
    graves = sum(1 for s in situacao_palavra if s in ("sem_citacao", "citacao_divergente"))

    def pct(x: int) -> float:
        return 100 * x / total if total else 0.0

    resultados.sort(key=lambda r: r.percentual, reverse=True)
    return ResultadoPlagio(
        total_palavras=total,
        palavras_coincidentes=cobertas,
        palavras_coincidentes_sem_aspas=sem_aspas,
        percentual=pct(cobertas),
        percentual_sem_aspas=pct(sem_aspas),
        percentual_sem_citacao=pct(graves),
        nivel=nivel_de(pct(graves)),
        n=n,
        min_palavras=min_palavras,
        fontes_analisadas=len(fontes),
        fontes=resultados,
    )


@dataclass
class ParSimilar:
    a: str
    b: str
    a_em_b: float   # % do documento A encontrado em B
    b_em_a: float   # % do documento B encontrado em A


def comparar_entre_si(documentos: dict[str, str], n: int = 5, min_palavras: int = 8) -> list[ParSimilar]:
    """Compara todos os documentos entre si (útil para professores conferirem uma turma)."""
    pares = []
    for a, b in combinations(documentos, 2):
        ab = comparar(documentos[a], {b: documentos[b]}, n, min_palavras).percentual
        ba = comparar(documentos[b], {a: documentos[a]}, n, min_palavras).percentual
        pares.append(ParSimilar(a, b, ab, ba))
    pares.sort(key=lambda p: max(p.a_em_b, p.b_em_a), reverse=True)
    return pares
