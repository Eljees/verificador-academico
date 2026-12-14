"""Junta leitura, verificação de plágio/paráfrase e de referências em uma única análise."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from .bibliografia import ResultadoBibliografia, analisar_bibliografia, separar_referencias
from .leitor import carregar_corpus, ler_documento_detalhado
from .plagio import ResultadoPlagio, comparar

PASTA_CACHE_PADRAO = Path.home() / ".verificador-academico" / "cache"


@dataclass
class Analise:
    arquivo: str
    texto_analisado: str                    # texto usado na verificação de plágio
    plagio: ResultadoPlagio | None = None
    bibliografia: ResultadoBibliografia | None = None
    cobertura: list[str] = field(default_factory=list)   # o que foi e o que NÃO foi verificado


def analisar(
    caminho: str,
    corpus: list[str] | None = None,
    referencias: bool = True,
    doi: bool = False,
    n: int = 5,
    min_palavras: int = 8,
    incluir_referencias: bool = False,
    online: bool = False,
    pasta_cache: str | Path | None = None,
    max_frases: int = 20,
    semantico: bool | None = None,          # None: usa se estiver instalado
    log=print,
) -> Analise:
    doc = ler_documento_detalhado(caminho)
    texto = doc.texto
    corpo, _ = separar_referencias(texto)
    alvo = texto if incluir_referencias else corpo
    analise = Analise(arquivo=caminho, texto_analisado=alvo)
    cob = analise.cobertura

    bib = analisar_bibliografia(texto)
    if referencias:
        analise.bibliografia = bib
        if doi:
            from .doi import verificar_dois
            bib.problemas.extend(verificar_dois(bib.referencias))
        cob.append(f"Citações x referências: {len(bib.citacoes)} citação(ões) autor-data e "
                   f"{len(bib.referencias)} referência(s) lidas"
                   + (" (DOIs conferidos no Crossref)." if doi else "."))

    if not (corpus or online):
        return analise

    from .fontes import identificar_local, ligar_obra_online

    buscador = None
    if online:
        from .busca import BuscaOnline
        buscador = BuscaOnline(pasta_cache or PASTA_CACHE_PADRAO, log=log)

    fontes: dict[str, str] = {}
    autorias = {}
    if corpus:
        locais = carregar_corpus(corpus, ignorar=Path(caminho))
        fontes.update(locais)
        for nome, conteudo in locais.items():
            autorias[nome] = identificar_local(nome, conteudo, bib.referencias, buscador)
        identificadas = sum(1 for i in autorias.values() if i.identificada)
        cob.append(f"Acervo local: {len(locais)} documento(s); autoria identificada em {identificadas}. "
                   "Para identificar as demais, nomeie o arquivo como \"Sobrenome_ano.pdf\" ou garanta que o "
                   "título dele esteja nas suas referências.")
    if online:
        from .busca import buscar_fontes
        log("Aviso de privacidade: serão enviados ao OpenAlex os títulos/DOIs das referências e trechos "
            f"curtos de até {max_frases} frases. O texto completo não é enviado.")
        achadas, st, obras = buscar_fontes(corpo, bib.referencias, None, max_frases, log=log, busca=buscador)
        fontes.update(achadas)
        for nome, obra in obras.items():
            autorias[nome] = ligar_obra_online(obra, achadas[nome], bib.referencias)
        cob.append(f"Busca on-line (OpenAlex): {st.referencias_localizadas} de {st.referencias_procuradas} "
                   f"referência(s) localizadas; {st.frases_pesquisadas} trecho(s) do texto pesquisados, que "
                   f"revelaram {st.obras_por_frase} outra(s) obra(s); {st.textos_completos} texto(s) completo(s) e "
                   f"{st.so_resumo} só com resumo (texto completo não é de acesso aberto).")
        for falha in sorted(set(st.falhas))[:3]:
            cob.append(f"Problema na busca on-line: {falha}")
    else:
        cob.append("Busca on-line NÃO usada: só o acervo local foi comparado (use --online para ampliar).")

    if not fontes:
        cob.append("Nenhuma fonte disponível para comparar: a verificação de plágio não foi feita.")
        return analise

    analise.plagio = comparar(alvo, fontes, n=n, min_palavras=min_palavras, recuos=doc.recuos, autorias=autorias)

    from .parafrase import detectar_parafrases, semantico_disponivel
    if semantico is None:
        semantico = semantico_disponivel()
    if semantico:
        log("Comparando o significado das frases (modo semântico)...")
    literais = [(t.inicio, t.fim) for f in analise.plagio.fontes for t in f.trechos]
    analise.plagio.parafrases = detectar_parafrases(alvo, fontes, literais, semantico=semantico, autorias=autorias)

    ext = Path(caminho).suffix.lower()
    if ext in (".docx", ".odt"):
        cob.append(f"Citações longas com recuo: {len(doc.recuos)} parágrafo(s) com recuo/estilo de citação "
                   "foram tratados como citação direta.")
    else:
        cob.append(f"Arquivo {ext or 'de texto'}: não há informação de recuo, então citações longas sem aspas "
                   "aparecem como coincidência. Prefira enviar o .docx ou .odt.")
    cob.append("Paráfrase: método lexical (radicais das palavras)"
               + (" + semântico (modelo de IA multilíngue, também detecta tradução)." if semantico
                  else ". O modo semântico (reescritas profundas e traduções) não está instalado: "
                       "pip install sentence-transformers"))
    sem_autoria = [Path(r.fonte).name for r in analise.plagio.fontes if r.autoria == "autoria não identificada"]
    if sem_autoria:
        cob.append("Fontes com trechos coincidentes, mas sem autoria identificada (não foi possível conferir a "
                   f"citação nem sugerir a correta): {', '.join(sem_autoria)}.")
    return analise
