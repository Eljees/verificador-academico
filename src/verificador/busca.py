"""Busca on-line de fontes no OpenAlex (base acadêmica aberta com mais de 250 milhões de obras).

Duas estratégias, que se completam:
  1. Obras das REFERÊNCIAS do trabalho: localiza cada uma (pelo DOI ou pelo título) e baixa o texto
     completo quando ele é de acesso aberto, senão usa o resumo. É a forma mais eficaz, porque quem
     copia normalmente copia do que leu.
  2. FRASES do trabalho: procura trechos exatos no OpenAlex para achar fontes que NÃO estão nas
     referências.

Privacidade: só são enviados títulos/DOIs das referências e trechos curtos (~10 palavras) de algumas
frases. O texto completo do trabalho nunca sai do computador.

Sem chave, o OpenAlex oferece uma cota diária pequena compartilhada por IP. Uma chave gratuita
(https://openalex.org/settings/api) aumenta a cota: defina a variável de ambiente OPENALEX_API_KEY.
"""

from __future__ import annotations

import html
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

from .bibliografia import Referencia, _bloco_autoria_abnt, extrair_citacoes
from .texto import chave

_API = "https://api.openalex.org"
_USER_AGENT = "verificador-academico/0.2 (ferramenta educacional de codigo aberto)"
_CAMPOS = ("id,doi,display_name,publication_year,authorships,best_oa_location,"
           "locations,open_access,abstract_inverted_index,primary_location,biblio")
_LIMITE_DOWNLOAD = 25 * 1024 * 1024


@dataclass
class EstatisticaBusca:
    referencias_procuradas: int = 0
    referencias_localizadas: int = 0
    frases_pesquisadas: int = 0
    obras_por_frase: int = 0
    textos_completos: int = 0
    so_resumo: int = 0
    sem_texto: int = 0
    falhas: list[str] = field(default_factory=list)


class BuscaOnline:
    def __init__(self, pasta_cache: str | Path, api_key: str | None = None, timeout: float = 20, log=print):
        self.cache = Path(pasta_cache)
        self.cache.mkdir(parents=True, exist_ok=True)
        self.api_key = api_key or os.environ.get("OPENALEX_API_KEY")
        self.timeout = timeout
        self.log = log
        self.stats = EstatisticaBusca()
        self._sem_pypdf_avisado = False

    # ------------------------------------------------------------------ HTTP

    def _abrir(self, url: str):
        req = urllib.request.Request(url, headers={"User-Agent": _USER_AGENT, "Accept": "*/*"})
        return urllib.request.urlopen(req, timeout=self.timeout)

    def _api(self, caminho: str, params: dict | None = None) -> dict | None:
        params = dict(params or {})
        if self.api_key:
            params["api_key"] = self.api_key
        url = f"{_API}{caminho}" + ("?" + urllib.parse.urlencode(params) if params else "")
        for tentativa in range(3):
            try:
                with self._abrir(url) as resp:
                    return json.load(resp)
            except urllib.error.HTTPError as e:
                if e.code == 404:
                    return None
                if e.code == 429 and tentativa < 2:
                    time.sleep(2 * (tentativa + 1))
                    continue
                if e.code in (402, 429):
                    raise CotaEsgotada("cota diária do OpenAlex esgotada; tente amanhã ou use uma chave "
                                       "gratuita (variável OPENALEX_API_KEY)") from e
                self.stats.falhas.append(f"OpenAlex respondeu {e.code}")
                return None
            except (urllib.error.URLError, TimeoutError, OSError) as e:
                self.stats.falhas.append(f"falha de conexão: {e}")
                return None
        return None

    def _baixar(self, url: str) -> tuple[bytes, str] | None:
        try:
            with self._abrir(url) as resp:
                tipo = resp.headers.get("Content-Type", "")
                dados = resp.read(_LIMITE_DOWNLOAD + 1)
                if len(dados) > _LIMITE_DOWNLOAD:
                    return None
                return dados, tipo
        except (urllib.error.URLError, TimeoutError, OSError, ValueError):
            return None

    # ------------------------------------------------------------------ obras

    def obra_por_doi(self, doi: str) -> dict | None:
        return self._api(f"/works/doi:{urllib.parse.quote(doi, safe='/')}", {"select": _CAMPOS})

    def obra_por_titulo(self, titulo: str, ano: str | None = None) -> dict | None:
        dados = self._api("/works", {"search": titulo[:250], "per-page": 5, "select": _CAMPOS})
        alvo = set(chave(titulo).split())
        melhor, melhor_nota = None, 0.0
        for obra in (dados or {}).get("results", []):
            candidato = set(chave(obra.get("display_name") or "").split())
            if not alvo or not candidato:
                continue
            nota = 2 * len(alvo & candidato) / (len(alvo) + len(candidato))
            if ano and ano[:4].isdigit() and obra.get("publication_year") and \
                    abs(int(ano[:4]) - obra["publication_year"]) > 1:
                nota -= 0.2
            if nota > melhor_nota:
                melhor, melhor_nota = obra, nota
        return melhor if melhor_nota >= 0.75 else None

    def obras_por_frase(self, frase: str) -> list[dict]:
        dados = self._api("/works", {"search": f'"{frase}"', "per-page": 3, "select": _CAMPOS})
        return (dados or {}).get("results", [])

    def texto_da_obra(self, obra: dict) -> tuple[str, str] | None:
        """Retorna (texto, 'completo' | 'resumo') usando o cache local quando possível."""
        ident = (obra.get("id") or "").rsplit("/", 1)[-1] or "sem-id"
        arquivo = self.cache / f"{ident}.txt"
        meta = self.cache / f"{ident}.json"
        if arquivo.exists() and meta.exists():
            return arquivo.read_text(encoding="utf-8"), json.loads(meta.read_text(encoding="utf-8"))["tipo"]

        texto, tipo = None, None
        for url in self._urls_pdf(obra):
            baixado = self._baixar(url)
            if not baixado:
                continue
            texto = self._extrair_texto(*baixado)
            if texto and len(texto.split()) > 300:
                tipo = "completo"
                break
            texto = None
        if texto is None:
            texto = _reconstruir_resumo(obra.get("abstract_inverted_index"))
            tipo = "resumo" if texto else None
        if not texto:
            return None
        arquivo.write_text(texto, encoding="utf-8")
        meta.write_text(json.dumps({"tipo": tipo, "titulo": obra.get("display_name")}, ensure_ascii=False),
                        encoding="utf-8")
        return texto, tipo

    @staticmethod
    def _urls_pdf(obra: dict) -> list[str]:
        urls = []
        locais = [obra.get("best_oa_location") or {}] + [l for l in obra.get("locations") or [] if l and l.get("is_oa")]
        for local in locais:
            url = (local or {}).get("pdf_url")
            if url and url not in urls:
                urls.append(url)
        oa_url = (obra.get("open_access") or {}).get("oa_url")
        if oa_url and oa_url not in urls:
            urls.append(oa_url)   # pode ser a página HTML do artigo
        return urls[:4]

    def _extrair_texto(self, dados: bytes, tipo: str) -> str | None:
        if dados[:5] == b"%PDF-":
            try:
                from .leitor import texto_de_pdf_bytes
                return texto_de_pdf_bytes(dados)
            except ImportError:
                if not self._sem_pypdf_avisado:
                    self.log("  Aviso: instale o pypdf (pip install pypdf) para ler os PDFs baixados; "
                             "por enquanto só os resumos serão usados.")
                    self._sem_pypdf_avisado = True
                return None
            except Exception:  # PDF corrompido ou protegido
                return None
        if "html" in tipo.lower():
            bruto = dados.decode("utf-8", errors="ignore")
            bruto = re.sub(r"(?is)<(script|style|nav|header|footer)\b.*?</\1>", " ", bruto)
            return html.unescape(re.sub(r"(?s)<[^>]+>", " ", bruto))
        return None


class CotaEsgotada(RuntimeError):
    pass


def _reconstruir_resumo(indice_invertido: dict | None) -> str:
    if not indice_invertido:
        return ""
    posicoes = [(pos, palavra) for palavra, lista in indice_invertido.items() for pos in lista]
    return " ".join(palavra for _, palavra in sorted(posicoes))


def _rotulo(obra: dict, tipo: str) -> str:
    autores = obra.get("authorships") or []
    autor = (autores[0].get("author") or {}).get("display_name", "") if autores else ""
    sobrenome = autor.split()[-1] if autor else "s/ autor"
    titulo = (obra.get("display_name") or "sem título")[:70]
    ident = obra.get("doi") or obra.get("id") or ""
    sufixo = "" if tipo == "completo" else ", só resumo"
    return f"[on-line{sufixo}] {sobrenome} ({obra.get('publication_year') or 's.d.'}). {titulo} - {ident}"


def titulo_da_referencia(r: Referencia) -> str:
    texto = r.texto
    if r.estilo == "apa":
        m = re.search(r"\)\.\s*(.+?)(?:[.?!](?:\s|$))", texto)
        return m.group(1) if m else ""
    bloco = _bloco_autoria_abnt(texto)
    resto = texto[len(bloco):].lstrip(" .") if bloco != texto else texto
    if re.match(r"^_{2,}", resto):
        resto = re.sub(r"^_{2,}\.?\s*", "", resto)
    return re.split(r"[.:?](?:\s|$)", resto, maxsplit=1)[0].strip()


def escolher_frases(texto: str, maximo: int) -> list[str]:
    """Escolhe frases longas e espalhadas pelo trabalho; de cada uma, ~10 palavras do meio."""
    candidatas = []
    for m in re.finditer(r"[^.!?\n]{80,400}[.!?]", texto):
        frase = m.group().strip()
        palavras = re.findall(r"[^\W\d_]+(?:-[^\W\d_]+)*", frase)
        if len(palavras) < 15:
            continue
        com_citacao = bool(extrair_citacoes(frase))
        meio = max(0, len(palavras) // 2 - 5)
        candidatas.append((com_citacao, " ".join(palavras[meio:meio + 10])))
    # prioriza as frases sem citação (onde uma cópia seria mais grave), mantendo a ordem do texto
    sem = [f for c, f in candidatas if not c]
    com = [f for c, f in candidatas if c]
    escolhidas = _espalhar(sem, maximo)
    if len(escolhidas) < maximo:
        escolhidas += _espalhar(com, maximo - len(escolhidas))
    return escolhidas


def _espalhar(itens: list[str], quantidade: int) -> list[str]:
    if quantidade <= 0 or not itens:
        return []
    if len(itens) <= quantidade:
        return list(itens)
    passo = len(itens) / quantidade
    return [itens[int(i * passo)] for i in range(quantidade)]


def buscar_fontes(corpo: str, referencias: list[Referencia], pasta_cache: str | Path,
                  max_frases: int = 20, api_key: str | None = None, log=print,
                  busca: BuscaOnline | None = None) -> tuple[dict[str, str], EstatisticaBusca, dict[str, dict]]:
    """Retorna (nome -> texto, estatísticas, nome -> metadados da obra no OpenAlex)."""
    if busca is None:
        busca = BuscaOnline(pasta_cache, api_key=api_key, log=log)
    fontes: dict[str, str] = {}
    obras: dict[str, dict] = {}
    vistas: set[str] = set()

    def adicionar(obra: dict | None) -> bool:
        if not obra or obra.get("id") in vistas:
            return bool(obra)
        vistas.add(obra.get("id"))
        resultado = busca.texto_da_obra(obra)
        if not resultado:
            busca.stats.sem_texto += 1
            return True
        texto, tipo = resultado
        if tipo == "completo":
            busca.stats.textos_completos += 1
        else:
            busca.stats.so_resumo += 1
        nome = _rotulo(obra, tipo)
        fontes[nome] = texto
        obras[nome] = obra
        return True

    try:
        log(f"Buscando on-line {len(referencias)} referência(s) do trabalho...")
        for r in referencias:
            busca.stats.referencias_procuradas += 1
            obra = busca.obra_por_doi(r.doi) if r.doi else None
            if obra is None:
                titulo = titulo_da_referencia(r)
                if len(titulo.split()) >= 3:
                    obra = busca.obra_por_titulo(titulo, r.ano)
            if adicionar(obra):
                busca.stats.referencias_localizadas += 1

        frases = escolher_frases(corpo, max_frases)
        log(f"Pesquisando {len(frases)} trecho(s) do texto em busca de fontes não citadas...")
        for frase in frases:
            busca.stats.frases_pesquisadas += 1
            for obra in busca.obras_por_frase(frase):
                if obra.get("id") not in vistas:
                    busca.stats.obras_por_frase += 1
                adicionar(obra)
    except CotaEsgotada as e:
        busca.stats.falhas.append(str(e))
        log(f"  Aviso: {e}")
    return fontes, busca.stats, obras
