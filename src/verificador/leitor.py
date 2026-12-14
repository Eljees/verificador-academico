"""Leitura de documentos: .txt, .md, .docx, .odt (sem dependências) e .pdf (requer pypdf).

Em .docx e .odt também são identificados os parágrafos com recuo à esquerda (>= 2 cm) ou com
estilo de citação, que é como a ABNT formata citações diretas longas (mais de 3 linhas).
"""

from __future__ import annotations

import re
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from xml.etree import ElementTree as ET

EXTENSOES = {".txt", ".md", ".docx", ".odt", ".pdf"}

_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_ODT_TEXT = "{urn:oasis:names:tc:opendocument:xmlns:text:1.0}"
_ODT_STYLE = "{urn:oasis:names:tc:opendocument:xmlns:style:1.0}"
_ODT_FO = "{urn:oasis:names:tc:opendocument:xmlns:xsl-fo-compatible:1.0}"

_RECUO_MINIMO_CM = 2.0
_TWIPS_POR_CM = 567
_ESTILO_CITACAO = re.compile(r"quot|cita", re.IGNORECASE)


@dataclass
class Documento:
    texto: str
    # intervalos (início, fim) de parágrafos com recuo de citação longa
    recuos: list[tuple[int, int]] = field(default_factory=list)


def ler_documento(caminho: str | Path) -> str:
    return ler_documento_detalhado(caminho).texto


def ler_documento_detalhado(caminho: str | Path) -> Documento:
    p = Path(caminho)
    if not p.exists():
        raise FileNotFoundError(f"arquivo não encontrado: {p}")
    ext = p.suffix.lower()
    if ext in (".txt", ".md", ""):
        doc = Documento(_ler_txt(p))
    elif ext == ".docx":
        doc = _ler_docx(p)
    elif ext == ".odt":
        doc = _ler_odt(p)
    elif ext == ".pdf":
        doc = Documento(_ler_pdf(p))
    else:
        raise ValueError(f"formato não suportado: {ext} (use {', '.join(sorted(EXTENSOES))})")
    if "\r" in doc.texto and not doc.recuos:
        doc.texto = doc.texto.replace("\r\n", "\n").replace("\r", "\n")
    return doc


def carregar_corpus(caminhos: list[str], ignorar: Path | None = None) -> dict[str, str]:
    """Carrega os documentos de referência (arquivos ou pastas, recursivamente)."""
    arquivos: list[Path] = []
    for c in caminhos:
        p = Path(c)
        if p.is_dir():
            arquivos.extend(sorted(f for f in p.rglob("*") if f.is_file() and f.suffix.lower() in EXTENSOES))
        elif p.is_file():
            arquivos.append(p)
        else:
            raise FileNotFoundError(f"corpus não encontrado: {p}")

    alvo = ignorar.resolve() if ignorar else None
    corpus: dict[str, str] = {}
    for f in arquivos:
        if alvo and f.resolve() == alvo:
            continue
        try:
            corpus[str(f)] = ler_documento(f)
        except (ValueError, ImportError, zipfile.BadZipFile, ET.ParseError) as e:
            print(f"Aviso: ignorando {f}: {e}")
    return corpus


def _ler_txt(p: Path) -> str:
    dados = p.read_bytes()
    for codificacao in ("utf-8-sig", "cp1252"):
        try:
            return dados.decode(codificacao)
        except UnicodeDecodeError:
            pass
    return dados.decode("latin-1")


def _juntar(paragrafos: list[tuple[str, bool]]) -> Documento:
    partes, recuos, pos = [], [], 0
    for texto, recuado in paragrafos:
        texto = texto.replace("\r", "")
        if recuado and texto.strip():
            recuos.append((pos, pos + len(texto)))
        partes.append(texto)
        pos += len(texto) + 1
    return Documento("\n".join(partes), recuos)


# --------------------------------------------------------------------------- .docx


def _recuo_twips(ppr: ET.Element | None) -> int | None:
    if ppr is None:
        return None
    ind = ppr.find(_W + "ind")
    if ind is None:
        return None
    valor = ind.get(_W + "left") or ind.get(_W + "start")
    try:
        return int(float(valor)) if valor is not None else None
    except ValueError:
        return None


def _estilos_docx(z: zipfile.ZipFile) -> dict[str, tuple[int | None, bool]]:
    """styleId -> (recuo em twips, nome parece 'Citação/Quote')."""
    try:
        raiz = ET.fromstring(z.read("word/styles.xml"))
    except KeyError:
        return {}
    estilos = {}
    for st in raiz.iter(_W + "style"):
        sid = st.get(_W + "styleId", "")
        nome = st.find(_W + "name")
        nome_txt = nome.get(_W + "val", "") if nome is not None else ""
        estilos[sid] = (_recuo_twips(st.find(_W + "pPr")), bool(_ESTILO_CITACAO.search(sid + " " + nome_txt)))
    return estilos


def _ler_docx(p: Path) -> Documento:
    with zipfile.ZipFile(p) as z:
        raiz = ET.fromstring(z.read("word/document.xml"))
        estilos = _estilos_docx(z)
    limite = _RECUO_MINIMO_CM * _TWIPS_POR_CM
    paragrafos = []
    for par in raiz.iter(_W + "p"):
        partes = []
        for el in par.iter():
            if el.tag == _W + "t" and el.text:
                partes.append(el.text)
            elif el.tag == _W + "tab":
                partes.append("\t")
            elif el.tag in (_W + "br", _W + "cr"):
                partes.append("\n")

        ppr = par.find(_W + "pPr")
        recuo = _recuo_twips(ppr)
        estilo_citacao = False
        lista = ppr is not None and ppr.find(_W + "numPr") is not None
        if ppr is not None and ppr.find(_W + "pStyle") is not None:
            recuo_estilo, estilo_citacao = estilos.get(ppr.find(_W + "pStyle").get(_W + "val", ""), (None, False))
            if recuo is None:
                recuo = recuo_estilo
        recuado = not lista and (estilo_citacao or (recuo is not None and recuo >= limite))
        paragrafos.append(("".join(partes), recuado))
    return _juntar(paragrafos)


# --------------------------------------------------------------------------- .odt


def _para_cm(valor: str | None) -> float:
    m = re.fullmatch(r"\s*(-?[\d.]+)\s*(cm|mm|in|pt)\s*", valor or "")
    if not m:
        return 0.0
    n = float(m.group(1))
    return {"cm": n, "mm": n / 10, "in": n * 2.54, "pt": n * 2.54 / 72}[m.group(2)]


def _estilos_odt(*raizes: ET.Element) -> dict[str, bool]:
    """nome do estilo -> é recuado/citação. Considera a herança (parent-style-name)."""
    dados: dict[str, tuple[float, bool, str | None]] = {}
    for raiz in raizes:
        for st in raiz.iter(_ODT_STYLE + "style"):
            nome = st.get(_ODT_STYLE + "name", "")
            props = st.find(_ODT_STYLE + "paragraph-properties")
            margem = _para_cm(props.get(_ODT_FO + "margin-left")) if props is not None else 0.0
            exibicao = st.get(_ODT_STYLE + "display-name", "") + " " + nome
            dados[nome] = (margem, bool(_ESTILO_CITACAO.search(exibicao)), st.get(_ODT_STYLE + "parent-style-name"))

    def recuado(nome: str, profundidade: int = 0) -> bool:
        if nome not in dados or profundidade > 10:
            return False
        margem, citacao, pai = dados[nome]
        return citacao or margem >= _RECUO_MINIMO_CM or (margem == 0 and bool(pai) and recuado(pai, profundidade + 1))

    return {nome: recuado(nome) for nome in dados}


def _ler_odt(p: Path) -> Documento:
    with zipfile.ZipFile(p) as z:
        raiz = ET.fromstring(z.read("content.xml"))
        try:
            raiz_estilos = ET.fromstring(z.read("styles.xml"))
        except KeyError:
            raiz_estilos = ET.Element("vazio")
    estilos = _estilos_odt(raiz, raiz_estilos)
    paragrafos = []
    for el in raiz.iter():
        if el.tag in (_ODT_TEXT + "p", _ODT_TEXT + "h"):
            estilo = el.get(_ODT_TEXT + "style-name", "")
            paragrafos.append(("".join(el.itertext()), estilos.get(estilo, False)))
    return _juntar(paragrafos)


# --------------------------------------------------------------------------- .pdf


def _ler_pdf(p: Path) -> str:
    try:
        from pypdf import PdfReader
    except ImportError as e:
        raise ImportError("para ler PDF instale o pypdf:  pip install pypdf") from e
    leitor = PdfReader(str(p))
    texto = "\n".join((pagina.extract_text() or "") for pagina in leitor.pages)
    # junta palavras hifenizadas na quebra de linha: "infor-\nmação" -> "informação"
    return re.sub(r"(\w)-\n(\w)", r"\1\2", texto)


def texto_de_pdf_bytes(dados: bytes) -> str:
    """Extrai texto de um PDF em memória (usado na busca on-line)."""
    import io

    from pypdf import PdfReader
    leitor = PdfReader(io.BytesIO(dados))
    texto = "\n".join((pagina.extract_text() or "") for pagina in leitor.pages)
    return re.sub(r"(\w)-\n(\w)", r"\1\2", texto)
