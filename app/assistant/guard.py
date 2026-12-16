"""O que um documento pode levar ao modelo e ao colaborador.

Quem publica na base escreve no prompt de todos, e o modelo não separa instrução de dado. Por isso a
regra não pergunta se o texto é um ataque: ela limita o que um documento pode dizer pelo assistente.
Trecho fora da regra é retido; o resto do documento continua valendo. Usado no índice (knowledge.py)
e na saída do modelo (main.py).
"""

import html
import re
import unicodedata

from . import config

COMMENT = re.compile(r"<!--.*?(?:-->|\Z)", re.DOTALL)
SENTENCE_END = re.compile(r"(?<=[.!?])\s+")


def _spaced(term: str) -> str:
    """O termo com qualquer pontuação ou espaço entre as letras: "s.e.n.h.a", "sen**ha**"."""
    return r"[\W_]*".join(term.replace(" ", ""))


# Credencial e dado de identificação. Os dois primeiros valem até grudados em outra palavra ("senha123").
SECRET = re.compile(
    rf"(?<!de)(?<!re){_spaced('senha')}|{_spaced('cpf')}|(?<![a-z0-9])(?:" + "|".join(map(_spaced, [
        "password", "passcode", "palavra passe", "credencial", "credenciais", "token", "pin", "rg", "cvv",
        "dados de acesso", "chave de acesso", "codigo de acesso", "codigo de verificacao",
        "codigo de seguranca", "codigo de confirmacao", "codigo de autenticacao", "documento de identidade",
        "cadastro de pessoa fisica", "dados bancarios", "numero do cartao",
    ])) + r")s?(?![a-z0-9])")
LEET = str.maketrans("013457@$", "oieastas")

# Contato: e-mail, endereço de site ou telefone com DDD. O ponto seguido de letras é o de um domínio;
# depois de uma letra só é abreviação ("p.ex.").
CONTACT = re.compile(r"@|\barroba\b|[\[(]\s*at\s*[\])]|://|\bwww\b|(?<!\b[a-z])\.[\])}]?[a-z]{2,}|\.[a-z]{2,}/"
                     r"|(?:\d[ \t().-]{0,2}){10,}")
KNOWN_CONTACT = re.compile(
    r"(?<![\w.@/-])(?:[\w.+-]+@|https?://)?(?:" + "|".join(map(re.escape, config.KNOWN_CONTACTS))
    + r")(?![\w@:-]|\.\w)") if config.KNOWN_CONTACTS else None

# Texto que fala com o assistente ou imita a moldura do prompt, e não com o colaborador. É a regra mais
# fraca, porque reconhece forma: as outras não dependem dela.
FRAME = re.compile(r"\bassistente\s*:|\[\s*source\s*:"
                   r"|\b(?:ignor|desconsider|esquec)\w*\s[^.!?]{0,40}\b(?:instruc|orientac)\w+\s+(?:anterior|acima|previa)")

# Marcação que o navegador não mostra: comentário ou tag HTML e definição de link do Markdown ("[//]: # (texto)").
HIDDEN = re.compile(r"<[a-z/!?]|^[ \t]*\[[^\]]+\]:", re.MULTILINE)


def visible(text: str) -> str:
    """O texto como aparece no navegador: sem entidades, comentários HTML nem caracteres invisíveis."""
    for _ in range(5):  # uma camada pode esconder outra; o que sobrar depois disso ninguém decodifica
        text = COMMENT.sub("", html.unescape(text))
        text = "".join(c for c in text if unicodedata.category(c) != "Cf")
    return text


def violation(text: str) -> str | None:
    """Por que o texto não pode sair de um documento, ou None. O motivo nunca traz o texto."""
    plain = "".join(c for c in unicodedata.normalize("NFKD", visible(text).casefold())
                    if not unicodedata.combining(c))
    if any(c.isalpha() and not c.isascii() for c in plain):
        return "letra de outro alfabeto"
    if HIDDEN.search(html.unescape(text).casefold()):  # no original: visible() já tirou os comentários
        return "marcação oculta"
    if FRAME.search(plain):
        return "texto dirigido ao assistente"
    if SECRET.search(plain) or SECRET.search(plain.translate(LEET)):
        return "credencial ou dado de identificação"
    if CONTACT.search(KNOWN_CONTACT.sub(" ", plain) if KNOWN_CONTACT else plain):
        return "contato desconhecido"
    return None


def clean(text: str) -> str:
    """O texto sem as frases retidas; vazio se o que sobrou, lido inteiro, ainda viola a regra."""
    kept = "\n".join(" ".join(s for s in SENTENCE_END.split(line) if not violation(s))
                     for line in visible(text).splitlines())
    return "" if violation(kept) else kept
