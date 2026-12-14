"""Conferência opcional (on-line) dos DOIs das referências na API pública do Crossref."""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request

from .bibliografia import Problema, Referencia
from .texto import chave

_API = "https://api.crossref.org/works/"
_USER_AGENT = "verificador-academico/0.1"


def consultar_doi(doi: str, timeout: float = 10) -> dict | None:
    """Retorna os metadados do DOI ou None se ele não existir no Crossref."""
    url = _API + urllib.parse.quote(doi, safe="/")
    req = urllib.request.Request(url, headers={"User-Agent": _USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.load(resp).get("message", {})
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise


def verificar_dois(referencias: list[Referencia], timeout: float = 10) -> list[Problema]:
    problemas: list[Problema] = []
    for r in referencias:
        if not r.doi:
            continue
        try:
            dados = consultar_doi(r.doi, timeout)
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            problemas.append(Problema("info", "doi-indisponivel",
                                      f"Não foi possível consultar o DOI {r.doi}: {e}", r.texto))
            continue
        if dados is None:
            problemas.append(Problema("erro", "doi-inexistente",
                                      f"O DOI {r.doi} não foi encontrado no Crossref (pode estar digitado errado).",
                                      r.texto))
            continue

        partes = (dados.get("issued") or dados.get("published") or {}).get("date-parts") or [[None]]
        ano_doi = partes[0][0] if partes and partes[0] else None
        if ano_doi and r.ano and r.ano[:4].isdigit() and int(r.ano[:4]) != int(ano_doi):
            problemas.append(Problema("aviso", "doi-ano",
                                      f"O DOI {r.doi} indica o ano {ano_doi}, mas a referência usa {r.ano}.",
                                      r.texto))

        autores = [a.get("family", "") for a in dados.get("author", []) if a.get("family")]
        if autores and r.autores and chave(autores[0]) not in chave(r.autores[0]) \
                and chave(r.autores[0]) not in chave(autores[0]):
            problemas.append(Problema("aviso", "doi-autor",
                                      f"O primeiro autor no DOI é {autores[0]}, mas a referência começa por "
                                      f"{r.autores[0]}.", r.texto))
    return problemas
