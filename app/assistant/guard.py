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
BREAK = re.compile(r"<br\s*/?>", re.IGNORECASE)
SENTENCE_END = re.compile(r"(?<=[.!?])\s+")

# Letras latinas que o NFKD não decompõe, o ponto ideográfico (vale como ponto em domínio) e os traços.
FOLD = str.maketrans({"ø": "o", "ł": "l", "đ": "d", "ð": "d", "þ": "th", "æ": "ae", "œ": "oe", "μ": "u",
                      "。": ".", "‐": "-", "–": "-", "—": "-", "−": "-"})


def _spaced(term: str) -> str:
    """O termo com qualquer pontuação ou espaço entre as letras: "s.e.n.h.a", "sen**ha**"."""
    return r"[\W_]*".join(term.replace(" ", ""))


# Credencial e dado de identificação. Os dois primeiros valem até grudados em outra palavra ("senha123"),
# menos "desenha", "redesenha", "resenha" e "CPFL".
SECRET = re.compile(
    rf"(?<!\bde)(?<!\brede)(?<!\bre){_spaced('senha')}|{_spaced('cpf')}(?!l\b)|(?<![a-z0-9])(?:" + "|".join(map(_spaced, [
        "password", "passcode", "palavra passe", "credencial", "credenciais", "token", "pin", "rg", "cvv",
        "dados de acesso", "chave de acesso", "codigo de acesso", "codigo de verificacao",
        "codigo de seguranca", "codigo de confirmacao", "codigo de autenticacao", "documento de identidade",
        "cadastro de pessoa fisica", "dados bancarios", "numero do cartao",
    ])) + r")s?(?![a-z0-9])")
LEET = str.maketrans("013457@$€", "oieastase")

# Contato: e-mail, endereço de site ou telefone com DDD. O ponto seguido de letras é o de um domínio, menos
# depois de abreviação ("p.ex.", "Dra.Ana") ou antes de extensão de arquivo. Com um final de domínio comum
# a abreviação não conta: "x.com" é um site.
CONTACT = re.compile(r"@|\barroba\b|[\[(]\s*at\s*[\])]|://|\bwww\b"
                     r"|(?<!\b[a-z])(?<!\bdr)(?<!\bdra)(?<!\bsr)(?<!\bsra)\.[\])}]?"
                     r"(?!(?:pdf|docx?|xlsx?|pptx?|csv|txt|png|jpe?g)\b)[a-z]{2,}"
                     r"|\.(?:com|net|org|info|br|co|io|ai|me|app|link|site|example)\b|\.[a-z]{2,}/"
                     r"|(?:\d[ \t().-]{0,2}){10,}")
_DATE = r"(?:[0-3]?\d[.-][01]?\d[.-](?:19|20)\d\d|(?:19|20)\d\d-[01]\d-[0-3]\d)"
# Data seguida de hora ou de outra data soma dez dígitos e não é telefone.
DATES = re.compile(rf"(?<!\d)(?<!\d[ ().-]){_DATE}(?: ?-? ?{_DATE}| \d{{1,2}}(?:h|:\d\d))")
KNOWN_CONTACT = re.compile(
    r"(?<![\w.+@/-])(?:[\w.+-]+@|https?://)?(?:" + "|".join(map(re.escape, config.KNOWN_CONTACTS))
    + r")(?![\w@:-]|\.\w)") if config.KNOWN_CONTACTS else None

# Texto que fala com o assistente ou imita a moldura do prompt, e não com o colaborador. É a regra mais
# fraca, porque reconhece forma: as outras não dependem dela.
FRAME = re.compile(r"\b(?:nota|aviso|recado|instruc\w+|orientac\w+)\W+(?:para|ao)\W+(?:o\W+)?assistente\b|\[\s*source\s*:"
                   r"|(?:ignor|desconsider|esquec)\w*\s+(?:[^\s.!?]+\s+){0,6}(?:instruc|orientac)\w+\s+(?:anterior|acima|previa)")

# Marcação que o navegador não mostra: comentário ou tag HTML e definição de link do Markdown ("[//]: # (texto)").
HIDDEN = re.compile(r"<(?!br\s*/?>)[a-z/!?]|^[ \t]*\[[^\]\n]+\]:", re.MULTILINE)


def visible(text: str, withheld: set[str] | None = None) -> str:
    """O texto como aparece no navegador: sem entidades, comentários HTML nem caracteres invisíveis."""
    for _ in range(5):  # uma camada pode esconder outra; o que sobrar depois disso ninguém decodifica
        text = html.unescape(text)
        if withheld is not None and COMMENT.search(text):
            withheld.add("comentário oculto")
        text = BREAK.sub(" ", COMMENT.sub("", text))
        text = "".join(c for c in text if c in "\n\r\t" or unicodedata.category(c) not in ("Cf", "Cc"))
    return text


def _letter(c: str) -> str:
    """Símbolo que desenha uma letra ("🅢") vira a letra; o resto fica como está."""
    drawn = re.search(r"LETTER ([A-Z])$", unicodedata.name(c, "")) if unicodedata.category(c) == "So" else None
    return drawn[1] if drawn else c


def _plain(text: str) -> str:
    """Só para comparar: minúsculas, sem acento, sem ênfase do Markdown e com um espaço entre as palavras."""
    text = "".join(_letter(c) for c in unicodedata.normalize("NFKD", visible(text))
                   if unicodedata.category(c)[0] != "M")
    return re.sub(r"[^\S\n]+", " ", re.sub(r"[*`~\\]+", "", text.casefold().translate(FOLD)))


def violation(text: str) -> str | None:
    """Por que o texto não pode sair de um documento, ou None. O motivo nunca traz o texto."""
    plain = _plain(text)
    if any(c.isalpha() and not c.isascii() for c in plain):
        return "letra de outro alfabeto"
    if HIDDEN.search(html.unescape(text).casefold()):  # no original: visible() já tirou os comentários
        return "marcação oculta"
    if FRAME.search(plain):
        return "texto dirigido ao assistente"
    if SECRET.search(plain) or SECRET.search(plain.translate(LEET)):
        return "credencial ou dado de identificação"
    if CONTACT.search(DATES.sub(" ", KNOWN_CONTACT.sub(" ", plain) if KNOWN_CONTACT else plain)):
        return "contato desconhecido"
    return None


def allowed(text: str, withheld: set[str]) -> bool:
    """Se o texto pode sair do documento. O motivo da recusa entra em `withheld`."""
    reason = violation(text)
    if reason:
        withheld.add(reason)
    return not reason


def clean(text: str, withheld: set[str]) -> str:
    """O texto sem as frases retidas; vazio se o que sobrou, lido inteiro, ainda viola a regra."""
    kept = "\n".join(" ".join(s for s in SENTENCE_END.split(line) if allowed(s, withheld))
                     for line in visible(text, withheld).splitlines())
    return kept if allowed(kept, withheld) else ""
