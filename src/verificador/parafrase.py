"""Detecção de paráfrases: frases com o mesmo conteúdo de uma fonte, mas reescritas.

Dois métodos:
  * lexical (padrão, sem dependências): compara as frases pelos radicais das palavras de conteúdo,
    com peso maior para palavras raras (TF-IDF). Pega troca de ordem, sinônimos pontuais,
    mudança de tempo verbal/plural e frases "picotadas".
  * semântico (opcional, `pip install ".[semantico]"`): usa um modelo de linguagem multilíngue
    (sentence-transformers) que compara o SIGNIFICADO das frases. Pega reescritas mais profundas
    e também TRADUÇÕES (ex.: frase em português traduzida de um artigo em inglês).

Paráfrase com citação da fonte é citação indireta, o que é permitido; o problema é
paráfrase SEM indicar a fonte.
"""

from __future__ import annotations

import math
import re
from collections import defaultdict
from dataclasses import dataclass

from .bibliografia import citacao_da_frase, citacao_proxima
from .fontes import InfoFonte, conferir
from .texto import normalizar

MODELO_PADRAO = "paraphrase-multilingual-MiniLM-L12-v2"

_STOPWORDS = set("""
a o as os um uma uns umas de do da dos das no na nos nas em por para pelo pela pelos pelas com sem sob
sobre entre ate apos ante e ou mas nem que se ja nao sim mais menos muito muita muitos muitas pouco
como quando onde porque pois porem contudo entretanto todavia assim tambem ainda so apenas este esta
estes estas esse essa esses essas aquele aquela aqueles aquelas isto isso aquilo seu sua seus suas
meu minha nosso nossa ele ela eles elas eu tu nos vos lhe lhes me te ser estar ter haver foi era sao
esta estao tem sido sendo seja sejam pode podem deve devem cada qual quais todo toda todos todas outro
outra outros outras mesmo mesma tal tais ao aos the of and to in is are was were be been for on with as
by at from that this these those it its an or not but which their there have has had can may will
""".split())


@dataclass
class Frase:
    inicio: int
    fim: int
    texto: str
    radicais: dict[str, int]


@dataclass
class Parafrase:
    inicio: int
    fim: int
    texto: str
    fonte: str
    texto_fonte: str
    similaridade: float      # 0 a 1
    metodo: str              # "lexical" ou "semântico"
    citacao: str | None = None
    fonte_correta: str | None = None
    citacao_sugerida: str | None = None
    referencia_sugerida: str | None = None
    ja_nas_referencias: bool = False
    confere: bool | None = None

    @property
    def situacao(self) -> str:
        if self.citacao and self.confere is False:
            return "parafrase_citacao_divergente"
        return "parafrase_com_fonte" if self.citacao else "parafrase_sem_fonte"

    @property
    def problema(self) -> bool:
        return self.situacao != "parafrase_com_fonte"


def _radical(palavra: str) -> str:
    return palavra[:5]


def dividir_frases(texto: str, minimo: int = 6) -> list[Frase]:
    frases = []
    for m in re.finditer(r"[^.!?\n]+(?:[.!?]+|$)", texto):
        bruto = m.group()
        inicio = m.start() + (len(bruto) - len(bruto.lstrip()))
        fim = m.start() + len(bruto.rstrip())
        conteudo: dict[str, int] = defaultdict(int)
        for p in re.findall(r"[^\W\d_]+", normalizar(bruto)):
            if len(p) > 2 and p not in _STOPWORDS:
                conteudo[_radical(p)] += 1
        if sum(conteudo.values()) >= minimo:
            frases.append(Frase(inicio, fim, texto[inicio:fim], dict(conteudo)))
    return frases


def _coberta(frase: Frase, ignorar: list[tuple[int, int]]) -> bool:
    """A frase já foi apontada como cópia literal (mais da metade dela)?"""
    dentro = sum(max(0, min(frase.fim, b) - max(frase.inicio, a)) for a, b in ignorar)
    return dentro * 2 > (frase.fim - frase.inicio)


def detectar_lexical(texto: str, fontes: dict[str, str], ignorar: list[tuple[int, int]] | None = None,
                     limiar: float = 0.5) -> list[Parafrase]:
    ignorar = ignorar or []
    frases_doc = [f for f in dividir_frases(texto) if not _coberta(f, ignorar)]
    frases_fonte: list[tuple[str, Frase]] = [(nome, f) for nome, c in fontes.items() for f in dividir_frases(c)]
    if not frases_doc or not frases_fonte:
        return []

    total = len(frases_doc) + len(frases_fonte)
    df: dict[str, int] = defaultdict(int)
    for f in frases_doc + [f for _, f in frases_fonte]:
        for r in f.radicais:
            df[r] += 1
    idf = {r: math.log(total / d) + 1 for r, d in df.items()}

    def vetor(f: Frase) -> dict[str, float]:
        return {r: (1 + math.log(n)) * idf[r] for r, n in f.radicais.items()}

    indice: dict[str, list[int]] = defaultdict(list)
    vetores_fonte = []
    normas_fonte = []
    for k, (_, f) in enumerate(frases_fonte):
        v = vetor(f)
        vetores_fonte.append(v)
        normas_fonte.append(math.sqrt(sum(x * x for x in v.values())))
        for r in v:
            indice[r].append(k)

    resultados = []
    for f in frases_doc:
        v = vetor(f)
        norma = math.sqrt(sum(x * x for x in v.values()))
        produto: dict[int, float] = defaultdict(float)
        comuns: dict[int, int] = defaultdict(int)
        for r, peso in v.items():
            for k in indice.get(r, ()):
                produto[k] += peso * vetores_fonte[k][r]
                comuns[k] += 1
        melhor, melhor_sim = None, 0.0
        for k, p in produto.items():
            if comuns[k] < 4:
                continue
            # média entre a similaridade com peso por raridade (TF-IDF) e a sem peso (conjuntos):
            # a primeira valoriza palavras incomuns; a segunda é estável em acervos pequenos
            sem_peso = comuns[k] / math.sqrt(len(v) * len(vetores_fonte[k]))
            sim = (p / (norma * normas_fonte[k]) + sem_peso) / 2
            if sim > melhor_sim:
                melhor, melhor_sim = k, sim
        if melhor is not None and melhor_sim >= limiar:
            nome, ff = frases_fonte[melhor]
            resultados.append(Parafrase(f.inicio, f.fim, f.texto, nome, ff.texto, round(melhor_sim, 3), "lexical",
                                        citacao_proxima(texto, f.inicio, f.fim)))
    return resultados


def detectar_semantico(texto: str, fontes: dict[str, str], ignorar: list[tuple[int, int]] | None = None,
                       limiar: float = 0.85, modelo: str = MODELO_PADRAO, codificador=None) -> list[Parafrase]:
    """Usa embeddings multilíngues. `codificador` permite injetar outro modelo (usado nos testes)."""
    if codificador is None:
        import os
        import warnings
        os.environ.setdefault("TRANSFORMERS_VERBOSITY", "error")
        os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
        warnings.filterwarnings("ignore", module=r"(transformers|sentence_transformers|torch|huggingface_hub).*")
        try:
            from sentence_transformers import SentenceTransformer
        except ImportError as e:
            raise ImportError("o modo semântico precisa de:  pip install sentence-transformers  "
                              "(na primeira vez o modelo, ~500 MB, é baixado)") from e
        modelo_st = SentenceTransformer(modelo)

        def codificador(frases: list[str]):
            return modelo_st.encode(frases, batch_size=64, normalize_embeddings=True, show_progress_bar=False)

    import numpy as np

    ignorar = ignorar or []
    frases_doc = [f for f in dividir_frases(texto, minimo=6) if not _coberta(f, ignorar)]
    if not frases_doc:
        return []
    emb_doc = np.asarray(codificador([f.texto for f in frases_doc]), dtype="float32")
    melhor_sim = np.zeros(len(frases_doc), dtype="float32")
    melhor_ref: list[tuple[str, str] | None] = [None] * len(frases_doc)

    for nome, conteudo in fontes.items():
        frases_fonte = dividir_frases(conteudo, minimo=6)
        if not frases_fonte:
            continue
        emb_fonte = np.asarray(codificador([f.texto for f in frases_fonte]), dtype="float32")
        sims = emb_doc @ emb_fonte.T
        idx = sims.argmax(axis=1)
        valores = sims[np.arange(len(frases_doc)), idx]
        for i, (v, j) in enumerate(zip(valores, idx)):
            if v > melhor_sim[i]:
                melhor_sim[i] = v
                melhor_ref[i] = (nome, frases_fonte[int(j)].texto)

    resultados = []
    for f, sim, ref in zip(frases_doc, melhor_sim, melhor_ref):
        if ref and sim >= limiar:
            resultados.append(Parafrase(f.inicio, f.fim, f.texto, ref[0], ref[1], round(float(sim), 3),
                                        "semântico", citacao_proxima(texto, f.inicio, f.fim)))
    return resultados


def semantico_disponivel() -> bool:
    try:
        import sentence_transformers  # noqa: F401
        return True
    except ImportError:
        return False


def detectar_parafrases(texto: str, fontes: dict[str, str], ignorar: list[tuple[int, int]] | None = None,
                        semantico: bool = False, autorias: dict[str, InfoFonte] | None = None,
                        codificador=None) -> list[Parafrase]:
    """Junta os métodos; para cada frase do trabalho fica o resultado de maior similaridade.

    Com `autorias`, confere se a citação de cada paráfrase aponta para a fonte e sugere a correta.
    """
    achados = detectar_lexical(texto, fontes, ignorar)
    if semantico:
        achados += detectar_semantico(texto, fontes, ignorar, codificador=codificador)
    melhores: dict[int, Parafrase] = {}
    for p in achados:
        atual = melhores.get(p.inicio)
        # o semântico tem prioridade: ele também confirma paráfrases que o lexical achou
        if atual is None or (p.metodo == "semântico" and atual.metodo != "semântico") or \
                (p.metodo == atual.metodo and p.similaridade > atual.similaridade):
            melhores[p.inicio] = p

    autorias = autorias or {}
    for p in melhores.values():
        conf = conferir(autorias.get(p.fonte), citacao_da_frase(texto, p.inicio, p.fim))
        p.confere = conf.confere
        p.fonte_correta = conf.fonte_correta
        p.citacao_sugerida = conf.citacao_sugerida
        p.referencia_sugerida = conf.referencia_sugerida
        p.ja_nas_referencias = conf.ja_nas_referencias
    return sorted(melhores.values(), key=lambda p: p.inicio)
