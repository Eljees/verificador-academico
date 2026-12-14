"""Utilitários de normalização e tokenização de texto."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

_PALAVRA = re.compile(r"[^\W_]+", re.UNICODE)


@dataclass(frozen=True)
class Token:
    palavra: str  # forma normalizada (minúscula, sem acento)
    inicio: int   # posição do primeiro caractere no texto original
    fim: int      # posição após o último caractere


def remover_acentos(texto: str) -> str:
    decomposto = unicodedata.normalize("NFKD", texto)
    return "".join(c for c in decomposto if not unicodedata.combining(c))


def normalizar(texto: str) -> str:
    return remover_acentos(texto).casefold()


def tokenizar(texto: str) -> list[Token]:
    """Divide o texto em palavras, guardando a posição de cada uma no original."""
    return [Token(normalizar(m.group()), m.start(), m.end()) for m in _PALAVRA.finditer(texto)]


def chave(nome: str) -> str:
    """Chave de comparação para nomes de autores: sem acento, minúscula, só letras."""
    limpo = re.sub(r"[^a-z0-9 ]+", " ", normalizar(nome))
    return " ".join(limpo.split())


def linha_de(texto: str, posicao: int) -> int:
    return texto.count("\n", 0, posicao) + 1


def formatar_pct(valor: float) -> str:
    return f"{valor:.1f}%".replace(".", ",")
