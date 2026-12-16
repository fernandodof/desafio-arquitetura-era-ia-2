import json
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Header, HTTPException
from opentelemetry.trace import SpanKind

from . import cache, config, db, guard, hr, knowledge, llm, retrieval, telemetry
from .prompt import build_messages, employee_block
from .schemas import AskRequest, AskResponse, DocumentRequest

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
log = logging.getLogger("assistant")

NOT_FOUND = "Não encontrei essa informação nos documentos da sua empresa."


@asynccontextmanager
async def lifespan(_: FastAPI):
    telemetry.setup()
    db.init()
    knowledge.seed()
    yield


app = FastAPI(title="Vereda RH - assistente", lifespan=lifespan)


def require_tenant(tenant_id: str | None) -> str:
    if not tenant_id:
        raise HTTPException(status_code=401, detail="tenant não identificado")
    return tenant_id


def require_hr(role: str | None) -> None:
    if role != "hr":
        raise HTTPException(status_code=403, detail="apenas o RH da empresa pode gerenciar documentos")


def parse_model_output(text: str) -> tuple[str, list[str]]:
    try:
        data = json.loads(text)
        return str(data["answer"]), [str(s) for s in data.get("sources", [])]
    except (ValueError, KeyError, TypeError):
        return text, []


@app.get("/health")
def health():
    return {"status": "ok"}


def respond(span, response: dict, origin: str) -> dict:
    span.set_attribute("app.origin", origin)
    telemetry.set_content(span, "app.answer", response["answer"])
    return {**response, "origin": origin}


@app.post("/ask", response_model=AskResponse)
def ask(body: AskRequest,
        x_tenant_id: str | None = Header(default=None),
        x_employee_id: str | None = Header(default=None)):
    tenant_id = require_tenant(x_tenant_id)
    question = body.question
    # A resposta pessoal depende do colaborador e do hr-fake neste instante: não lê nem grava nos caches.
    personal = hr.is_personal(question)
    stage = telemetry.tracer.start_as_current_span

    with stage("ask") as span:
        span.set_attribute("app.tenant_id", tenant_id)
        span.set_attribute("app.employee_id", x_employee_id or "")
        telemetry.set_content(span, "app.question", question)

        with stage("cache.exact.lookup") as s:
            cached = None if personal else cache.get_exact(tenant_id, question)
            s.set_attribute("app.cache.bypassed", personal)
            s.set_attribute("app.cache.hit", cached is not None)
        if cached is not None:
            return respond(span, cached, "exact_cache")

        # O span fica aqui e não em llm.embed: a reindexação também chama embed, fora de um trace.
        with stage(f"embeddings {config.EMBEDDING_MODEL}", kind=SpanKind.CLIENT) as s:
            s.set_attribute("gen_ai.operation.name", "embeddings")
            s.set_attribute("gen_ai.provider.name", llm.PROVIDER_NAME)
            s.set_attribute("gen_ai.request.model", config.EMBEDDING_MODEL)
            embedding = llm.embed([question])[0]

        with stage("cache.semantic.lookup") as s:
            semantic = None if personal else cache.get_semantic(tenant_id, embedding)
            s.set_attribute("app.cache.bypassed", personal)
            s.set_attribute("app.cache.hit", semantic is not None)
        if semantic is not None:
            response, similarity = semantic
            span.set_attribute("app.semantic_similarity", similarity)
            return respond(span, response, "semantic_cache")

        employee = None
        if x_employee_id and personal:
            with stage("hr.get_employee") as s:
                employee = hr.get_employee(tenant_id, x_employee_id)
                s.set_attribute("app.hr.found", employee is not None)

        with stage("retrieval") as s:
            s.set_attribute("gen_ai.operation.name", "retrieval")
            s.set_attribute("app.retrieval.top_k", config.RETRIEVAL_TOP_K)
            # Lida antes da busca: se a base mudar daqui em diante, a resposta não entra nos caches.
            version = cache.base_version(tenant_id)
            chunks = retrieval.search(tenant_id, embedding)
            s.set_attribute("app.retrieval.doc_ids", ",".join(c["doc_id"] for c in chunks))

        messages = build_messages(tenant_id, question, chunks, employee)
        text, _ = llm.chat(messages)
        answer, cited = parse_model_output(text)

        titles = {c["doc_id"]: c["title"] for c in chunks}
        sources = [{"document_id": doc_id, "title": titles[doc_id]} for doc_id in dict.fromkeys(cited)
                   if doc_id in titles]
        # Última barreira, se o índice for contornado. Os dados do próprio colaborador vêm do sistema de RH,
        # não de documento. Vale o texto literal, nunca a fonte citada: o RH pode publicar um doc_id "colaborador".
        # shortcut: exige a linha literal do hr-fake; rever se o modelo passar a parafrasear.
        own_data = employee is not None and answer in employee_block(employee)
        reason = None if own_data else guard.violation(answer)
        for source in sources:
            reason = reason or guard.violation(source["title"]) or guard.violation(source["document_id"])
        if reason:
            log.warning("resposta do modelo retida tenant=%s motivo=%s", tenant_id, reason)
            answer, sources = NOT_FOUND, []
        response = {"answer": answer, "sources": sources}

        if not personal:
            with stage("cache.store"):
                cache.put(tenant_id, question, embedding, response, version)

        return respond(span, response, "model")


@app.get("/admin/documents")
def list_documents(x_tenant_id: str | None = Header(default=None), x_role: str | None = Header(default=None)):
    tenant_id = require_tenant(x_tenant_id)
    require_hr(x_role)
    return knowledge.list_documents(tenant_id)


@app.post("/admin/documents")
def publish_document(body: DocumentRequest,
                     x_tenant_id: str | None = Header(default=None),
                     x_role: str | None = Header(default=None)):
    tenant_id = require_tenant(x_tenant_id)
    require_hr(x_role)
    with knowledge.changing(tenant_id) as conn:
        knowledge.upsert_document(conn, tenant_id, body.doc_id, body.title, body.content)
        summary = knowledge.reindex(conn, tenant_id)
    return {"doc_id": body.doc_id, "reindex": summary}


@app.delete("/admin/documents/{doc_id}")
def revoke_document(doc_id: str,
                    x_tenant_id: str | None = Header(default=None),
                    x_role: str | None = Header(default=None)):
    tenant_id = require_tenant(x_tenant_id)
    require_hr(x_role)
    with knowledge.changing(tenant_id) as conn:
        if not knowledge.delete_document(conn, tenant_id, doc_id):
            raise HTTPException(status_code=404, detail="documento não encontrado")
        summary = knowledge.reindex(conn, tenant_id)
    return {"doc_id": doc_id, "reindex": summary}
