"""Identificação da autoria das fontes e conferência das citações.

Para cada fonte comparada, tenta descobrir QUEM escreveu e QUANDO, nesta ordem:
  1. ligando a fonte a uma referência do próprio trabalho (DOI ou título encontrados no texto da fonte);
  2. pelos metadados do OpenAlex (fontes achadas on-line, ou arquivos locais que trazem um DOI);
  3. pelos metadados do PDF (autor e título);
  4. pelo nome do arquivo, ex.: "Silva_2020.pdf", "Silva e Souza (2019) - título.pdf".

Com isso é possível:
  * conferir se a citação ao lado de um trecho copiado aponta para a obra de onde ele veio;
  * sugerir a citação e a referência ABNT corretas quando o trecho não tem citação.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from .bibliografia import Citacao, Referencia, _DOI, _mesmo_autor
from .texto import chave, normalizar

_SUFIXOS_NOME = {"filho", "filha", "junior", "júnior", "jr", "neto", "neta", "sobrinho", "segundo"}
_PARTICULAS = {"da", "de", "do", "das", "dos", "e", "van", "von", "der", "del", "la", "le", "di"}


def sobrenome(nome: str) -> str:
    partes = [p for p in re.split(r"\s+", nome.strip()) if p]
    if not partes:
        return ""
    if "," in nome:                       # "Silva, João" -> Silva
        return nome.split(",")[0].strip()
    if len(partes) >= 2 and partes[-1].lower().strip(".") in _SUFIXOS_NOME:
        return " ".join(partes[-2:])
    return partes[-1]


def _prenome(nome: str) -> str:
    if "," in nome:
        return nome.split(",", 1)[1].strip()
    sob = sobrenome(nome)
    return nome.strip()[: len(nome.strip()) - len(sob)].strip()


@dataclass
class InfoFonte:
    autores: list[str] = field(default_factory=list)   # nomes completos ("Fábio do Vale") ou sobrenomes
    ano: str | None = None
    titulo: str | None = None
    doi: str | None = None
    veiculo: str | None = None          # revista, editora ou repositório
    volume: str | None = None
    numero: str | None = None
    paginas: str | None = None
    origem: str = "desconhecida"        # como a autoria foi descoberta
    referencia_texto: str | None = None     # referência correspondente no próprio trabalho
    referencia_numero: int | None = None    # número dela (sistema numérico)
    referencia_sobrenomes: list[str] = field(default_factory=list)

    @property
    def sobrenomes(self) -> list[str]:
        if self.referencia_sobrenomes:
            return self.referencia_sobrenomes
        return [sobrenome(a) for a in self.autores if a.strip()]

    @property
    def identificada(self) -> bool:
        return bool(self.sobrenomes)

    def citacao_abnt(self) -> str | None:
        """Citação autor-data ABNT (NBR 10520:2023): (VALE, 2021), (VALE; LIMA, 2021), (VALE et al., 2021)."""
        if self.referencia_numero is not None:
            return f"[{self.referencia_numero}]"
        sob = [s.upper() for s in self.sobrenomes]
        if not sob:
            return None
        ano = self.ano or "[s.d.]"
        nomes = f"{sob[0]} et al." if len(sob) >= 4 else "; ".join(sob)
        return f"({nomes}, {ano})"

    def referencia_abnt(self) -> str | None:
        """Referência ABNT (NBR 6023:2018). Se a obra já está na lista do trabalho, usa a do trabalho."""
        if self.referencia_texto:
            return self.referencia_texto
        if not self.autores or not self.titulo:
            return None

        def autor(nome: str) -> str:
            pre = _prenome(nome)
            return f"{sobrenome(nome).upper()}, {pre}" if pre else sobrenome(nome).upper()

        autores = "; ".join(autor(a) for a in self.autores[:3])
        if len(self.autores) > 3:
            autores = f"{autor(self.autores[0])} et al"
        partes = [f"{autores}. {self.titulo.strip().rstrip('.:;,').strip()}."]
        detalhes = []
        if self.veiculo:
            detalhes.append(self.veiculo)
        if self.volume:
            detalhes.append(f"v. {self.volume}")
        if self.numero:
            detalhes.append(f"n. {self.numero}")
        if self.paginas:
            detalhes.append(f"p. {self.paginas}")
        detalhes.append(self.ano or "[s.d.]")
        partes.append(", ".join(detalhes) + ".")
        if self.doi:
            partes.append(f"DOI: {self.doi}.")
        return " ".join(partes)

    def rotulo(self) -> str:
        if not self.identificada:
            return "autoria não identificada"
        sob = self.sobrenomes
        nomes = f"{sob[0]} et al." if len(sob) >= 4 else " e ".join(sob)
        return f"{nomes} ({self.ano or 's.d.'})"


# --------------------------------------------------------------------------- conferência


@dataclass
class Conferencia:
    confere: bool | None          # True: citação aponta para a fonte; False: não aponta; None: não dá pra saber
    fonte_correta: str            # ex.: "Vale (2021)"
    citacao_sugerida: str | None  # ex.: "(VALE, 2021)"
    referencia_sugerida: str | None
    ja_nas_referencias: bool


def conferir(info: InfoFonte | None, citacao: Citacao | None) -> Conferencia:
    if info is None or not info.identificada:
        return Conferencia(None, "autoria não identificada", None, None, False)
    conf = Conferencia(None, info.rotulo(), info.citacao_abnt(), info.referencia_abnt(),
                       info.referencia_texto is not None)
    if citacao is None:
        return conf
    if citacao.numeros:
        if info.referencia_numero is not None:
            conf.confere = info.referencia_numero in citacao.numeros
        return conf
    if not citacao.autores:
        return conf
    citado = chave(citacao.autores[0])
    autor_ok = any(_mesmo_autor(citado, chave(s)) for s in info.sobrenomes)
    ano_ok = not info.ano or not citacao.ano or citacao.ano[:4] == info.ano[:4] or citacao.ano == "s.d."
    conf.confere = autor_ok and ano_ok
    return conf


# --------------------------------------------------------------------------- identificação


def _ligar_referencia(info: InfoFonte, r: Referencia) -> InfoFonte:
    info.referencia_texto = r.texto
    info.referencia_numero = r.numero
    info.referencia_sobrenomes = list(r.autores)
    if r.ano and r.ano != "s.d.":
        # a conferência usa o ano da lista do trabalho, que é o que o aluno usa nas citações
        # (o ano de outra base pode diferir, ex.: publicação on-line x edição impressa)
        info.ano = r.ano
    if r.et_al and len(info.referencia_sobrenomes) < 4:
        info.referencia_sobrenomes += ["et al."] * (4 - len(info.referencia_sobrenomes))
    if info.origem == "desconhecida":
        info.origem = "referência do trabalho"
    return info


def referencia_correspondente(texto_fonte: str, doi: str | None, titulo: str | None,
                              referencias: list[Referencia]) -> Referencia | None:
    """Acha a referência do trabalho que corresponde a uma fonte (pelo DOI ou pelo título)."""
    from .busca import titulo_da_referencia

    inicio = chave(texto_fonte[:8000])
    inicio_bruto = texto_fonte[:8000].lower()
    titulo_fonte = chave(titulo or "")
    for r in referencias:
        if r.doi and ((doi and r.doi.lower() == doi.lower()) or r.doi.lower() in inicio_bruto):
            return r
    for r in referencias:
        tit = chave(titulo_da_referencia(r))
        if len(tit.split()) < 3:
            continue
        if tit in inicio or (titulo_fonte and (tit in titulo_fonte or titulo_fonte in tit)):
            return r
    return None


def info_de_obra(obra: dict) -> InfoFonte:
    """Converte os metadados de uma obra do OpenAlex."""
    autores = [((a.get("author") or {}).get("display_name") or "") for a in obra.get("authorships") or []]
    biblio = obra.get("biblio") or {}
    fonte = ((obra.get("primary_location") or {}).get("source") or {})
    paginas = None
    if biblio.get("first_page"):
        paginas = biblio["first_page"] + (f"-{biblio['last_page']}" if biblio.get("last_page") else "")
    doi = (obra.get("doi") or "").replace("https://doi.org/", "") or None
    return InfoFonte(
        autores=[a for a in autores if a],
        ano=str(obra["publication_year"]) if obra.get("publication_year") else None,
        titulo=obra.get("display_name"),
        doi=doi,
        veiculo=fonte.get("display_name"),
        volume=biblio.get("volume"),
        numero=biblio.get("issue"),
        paginas=paginas,
        origem="OpenAlex",
    )


def _info_pdf(caminho: Path) -> InfoFonte | None:
    try:
        from pypdf import PdfReader
        meta = PdfReader(str(caminho)).metadata or {}
    except Exception:
        return None
    autor = (meta.get("/Author") or "").strip()
    titulo = (meta.get("/Title") or "").strip()
    if not autor or len(autor) > 200 or re.search(r"\d|microsoft|user|admin|autor", autor, re.I):
        return None
    autores = [a.strip() for a in re.split(r";|&|\band\b|\be\b|,(?=\s*[A-ZÀ-Þ][a-zà-ÿ]+\s)", autor) if a.strip()]
    return InfoFonte(autores=autores, titulo=titulo or None, origem="metadados do PDF")


def _info_nome_arquivo(caminho: Path) -> InfoFonte | None:
    """Silva_2020.pdf | Silva e Souza (2019) - titulo.pdf | SILVA, 2020 - titulo.docx"""
    nome = caminho.stem.replace("_", " ")
    m = re.match(r"^\s*([A-Za-zÀ-ÿ'\- ]+?)(?:\s+et\s+al\.?)?\s*[,(\- ]\s*((?:1[5-9]|20)\d{2}[a-z]?)\b", nome)
    if not m:
        return None
    autores = [a.strip() for a in re.split(r"\s+(?:e|and|&)\s+|;", m.group(1)) if a.strip()]
    if not autores or any(normalizar(a) in {"artigo", "texto", "documento", "arquivo", "fonte", "livro"}
                          for a in autores):
        return None
    return InfoFonte(autores=autores, ano=m.group(2), origem="nome do arquivo")


def identificar_local(caminho: str, texto: str, referencias: list[Referencia], buscador=None) -> InfoFonte:
    """Identifica a autoria de um arquivo do acervo local."""
    p = Path(caminho)
    doi_m = _DOI.search(texto[:8000])
    doi = doi_m.group(1).rstrip(".,;)") if doi_m else None

    info: InfoFonte | None = None
    if doi and buscador is not None:
        obra = buscador.obra_por_doi(doi)
        if obra:
            info = info_de_obra(obra)
    if info is None and p.suffix.lower() == ".pdf":
        info = _info_pdf(p)
    if info is None:
        info = _info_nome_arquivo(p)
    if info is None:
        info = InfoFonte(doi=doi)

    ref = referencia_correspondente(texto, doi or info.doi, info.titulo, referencias)
    if ref is not None:
        _ligar_referencia(info, ref)
    return info


def ligar_obra_online(obra: dict, texto: str, referencias: list[Referencia]) -> InfoFonte:
    info = info_de_obra(obra)
    ref = referencia_correspondente(texto, info.doi, info.titulo, referencias)
    if ref is not None:
        _ligar_referencia(info, ref)
    return info
