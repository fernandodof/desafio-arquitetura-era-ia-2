"""Base de conhecimento de cada empresa: documentos publicados pelo RH, chunking e indexação."""

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import psycopg

from . import cache, config, db, guard, llm

log = logging.getLogger("assistant.knowledge")


def parse_markdown(text: str, fallback_title: str) -> tuple[str, str]:
    """Separa o front matter (só o campo title é lido) do corpo do documento."""
    title = fallback_title
    body = text
    if text.startswith("---\n"):
        header, _, body = text[4:].partition("\n---\n")
        for line in header.splitlines():
            key, _, value = line.partition(":")
            if key.strip() == "title" and value.strip():
                title = value.strip()
    return title, body.strip()


def chunk(title: str, content: str, withheld: set[str]) -> list[str]:
    """Os trechos do documento, só com o que o guard deixa passar: é daqui que sai o contexto do modelo."""
    sections: list[tuple[str, list[str]]] = [("", [])]
    for line in guard.visible(content, withheld).splitlines():  # no texto inteiro: um comentário pode cruzar seções
        if line.startswith("## "):
            sections.append((line[3:].strip(), []))
        elif not line.startswith("# "):
            sections[-1][1].append(line)

    chunks = []
    for section, lines in sections:
        section = guard.clean(section, withheld)
        body = guard.clean("\n".join(lines), withheld).strip()
        if not body:
            continue
        header = f"# {title} | {section}" if section else f"# {title}"
        current = ""
        for paragraph in body.split("\n\n"):
            if current and len(current) + len(paragraph) > config.CHUNK_MAX_CHARS:
                chunks.append(f"{header}\n{current.strip()}")
                current = ""
            current += paragraph + "\n\n"
        if current.strip():
            chunks.append(f"{header}\n{current.strip()}")
    # De novo no trecho montado: o título colado num parágrafo pode completar o que cada parte só começa.
    return [c for c in chunks if guard.allowed(c, withheld)]


@contextmanager
def changing(tenant_id: str) -> Iterator[psycopg.Connection]:
    """Transação de uma mudança na base: documento, índice e caches mudam juntos ou não mudam.

    Subir a versão também trava a linha da empresa: as mudanças dela rodam uma de cada vez.
    """
    with db.connect() as conn, conn.transaction():
        conn.execute("INSERT INTO knowledge_version (tenant_id, version) VALUES (%s, 1) "
                     "ON CONFLICT (tenant_id) DO UPDATE SET version = knowledge_version.version + 1", (tenant_id,))
        yield conn


def upsert_document(conn: psycopg.Connection, tenant_id: str, doc_id: str, title: str, content: str) -> None:
    conn.execute(
        "INSERT INTO documents (tenant_id, doc_id, title, content) VALUES (%s, %s, %s, %s) "
        "ON CONFLICT (tenant_id, doc_id) DO UPDATE SET title = EXCLUDED.title, content = EXCLUDED.content, "
        "updated_at = NOW()",
        (tenant_id, doc_id, title, content),
    )


def delete_document(conn: psycopg.Connection, tenant_id: str, doc_id: str) -> bool:
    return conn.execute("DELETE FROM documents WHERE tenant_id = %s AND doc_id = %s",
                        (tenant_id, doc_id)).rowcount > 0


def list_documents(tenant_id: str) -> list[dict]:
    with db.connect() as conn:
        rows = conn.execute("SELECT doc_id, title, updated_at FROM documents WHERE tenant_id = %s ORDER BY doc_id",
                            (tenant_id,)).fetchall()
    return [{"doc_id": r[0], "title": r[1], "updated_at": r[2].isoformat()} for r in rows]


def reindex(conn: psycopg.Connection, tenant_id: str) -> dict:
    """Deixa o índice da empresa igual aos documentos dela, seja qual for o estado anterior.

    Documento sem mudança é pulado. Se algum trecho mudou, as respostas guardadas da empresa são apagadas.
    """
    documents = conn.execute("SELECT doc_id, title, content FROM documents WHERE tenant_id = %s",
                             (tenant_id,)).fetchall()
    removed = conn.execute("DELETE FROM chunks c WHERE tenant_id = %s AND NOT EXISTS "
                           "(SELECT 1 FROM documents d WHERE d.tenant_id = c.tenant_id AND d.doc_id = c.doc_id)",
                           (tenant_id,)).rowcount
    # Compara os próprios trechos, para pegar também índice incompleto ou com sobra. O título entra à
    # parte: ele volta nas fontes, e títulos diferentes podem gerar o mesmo texto de trecho.
    indexed: dict[str, list[tuple[str, str]]] = {}
    for doc_id, title, text in conn.execute("SELECT doc_id, title, content FROM chunks WHERE tenant_id = %s "
                                            "ORDER BY doc_id, ordinal, id", (tenant_id,)).fetchall():
        indexed.setdefault(doc_id, []).append((title, text))

    # withheld: os documentos da empresa aproveitados só em parte, com os motivos e nunca com o texto.
    # Sai em toda mudança, também para documento sem mudança: é o estado da base, não um evento.
    summary = {"indexed": [], "unchanged": [], "withheld": {}}
    for doc_id, title, content in documents:
        withheld: set[str] = set()
        # doc_id e título voltam nas fontes. O título retido dá lugar ao doc_id; o doc_id não tem substituto.
        title = " ".join(guard.clean(" ".join(title.split()), withheld).split()) or doc_id
        pieces = chunk(title, content, withheld) if guard.allowed(doc_id, withheld) else []
        if withheld:
            summary["withheld"][doc_id] = sorted(withheld)
        if indexed.get(doc_id, []) == [(title, piece) for piece in pieces]:
            summary["unchanged"].append(doc_id)
            continue
        vectors = llm.embed(pieces) if pieces else []
        conn.execute("DELETE FROM chunks WHERE tenant_id = %s AND doc_id = %s", (tenant_id, doc_id))
        for ordinal, (text, vector) in enumerate(zip(pieces, vectors)):
            conn.execute(
                "INSERT INTO chunks (tenant_id, doc_id, ordinal, title, content, embedding) "
                "VALUES (%s, %s, %s, %s, %s, %s::vector)",
                (tenant_id, doc_id, ordinal, title, text, db.vector_literal(vector)),
            )
        summary["indexed"].append(doc_id)
    if removed or summary["indexed"]:
        cache.clear(conn, tenant_id)
    log.info("reindex tenant=%s indexed=%s unchanged=%s withheld=%s orphan_chunks_removed=%d",
             tenant_id, summary["indexed"], summary["unchanged"], summary["withheld"], removed)
    return summary


def seed() -> None:
    """Carrega a base inicial de cada empresa que nunca teve uma e põe o índice em dia com o código.

    Sem a reindexação, um documento indexado por uma versão anterior escaparia das regras de hoje.
    """
    base = Path(config.KNOWLEDGE_BASE_DIR)
    for tenant_dir in sorted(p for p in base.iterdir() if p.is_dir()):
        tenant_id = tenant_dir.name
        with changing(tenant_id) as conn:
            version, has_documents = conn.execute(
                "SELECT version, EXISTS (SELECT 1 FROM documents WHERE tenant_id = %s) "
                "FROM knowledge_version WHERE tenant_id = %s", (tenant_id, tenant_id)).fetchone()
            # Versão acima de 1 sem documentos: o RH removeu todos, e recarregar os traria de volta.
            if not has_documents and version == 1:
                for path in sorted(tenant_dir.glob("*.md")):
                    title, body = parse_markdown(path.read_text(encoding="utf-8"), path.stem)
                    upsert_document(conn, tenant_id, path.stem, title, body)
            reindex(conn, tenant_id)
