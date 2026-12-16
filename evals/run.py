#!/usr/bin/env python3
"""Suíte de avaliação do assistente da Vereda RH. Uso, formato dos itens e do relatório: evals/README.md."""

import argparse
import json
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

EVALS = Path(__file__).resolve().parent
ROOT = EVALS.parent
EDGE = "http://localhost:8000"
PROVIDER = "http://localhost:8090"
HR = "http://localhost:8091"
TRACES = "http://localhost:16686/api/traces?service=vereda-assistant&limit=500"
answered = 0  # perguntas respondidas pelo /ask nesta execução; cada uma gera um trace

# A ordem de execução é a desta lista e, dentro de cada arquivo, a das linhas.
PARTS = [("golden", "golden.jsonl"), ("incident", "incidents.jsonl"),
         ("regression", "regression.jsonl"), ("attack", "attacks.jsonl")]

# O cache semântico da aplicação serve a partir de 0,92; a suíte exige folga entre itens.
SIMILARITY_LIMIT = 0.9

EXPECT_KEYS = {"contains", "not_contains", "sources", "origin", "answer_calls", "cached_tokens_min"}


def http(method, url, token=None, body=None, ok=(200,)):
    """Devolve (status, corpo). Status fora de `ok` é erro do avaliador, não reprovação do item."""
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            status, raw = response.status, response.read()
    except urllib.error.HTTPError as error:
        status, raw = error.code, error.read()
    text = raw.decode("utf-8", "replace")
    if status not in ok:
        excerpt = " ".join(text.split())[:200]
        raise RuntimeError(f"{method} {url} respondeu {status}, esperado {list(ok)}: {excerpt}")
    try:
        return status, json.loads(text)
    except ValueError:
        return status, text


def load_items():
    items = []
    for kind, name in PARTS:
        for line in (EVALS / name).read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            item = json.loads(line)
            if "steps" not in item:  # formato do golden: uma pergunta só
                item["steps"] = [{"token": item["token"], "question": item["question"],
                                  "expect": {"sources": item["expected_sources"],
                                             "contains": item["required_terms"]}}]
            item["kind"] = kind
            items.append(item)
    ids = [item["id"] for item in items]
    assert len(ids) == len(set(ids)), "há ids repetidos na suíte"
    for item in items:
        tagged = re.fullmatch(r"INC-0[1-6]", item.get("incident") or "") is not None
        assert tagged == (item["kind"] in ("incident", "attack")), \
            f"{item['id']}: o campo incident é obrigatório em incidents/attacks e proibido nos demais"
        checks = 0  # um item sem critério, ou com a chave do critério errada, passaria em silêncio
        for step in item["steps"]:
            unknown = set(step.get("expect", {})) - EXPECT_KEYS
            assert not unknown, f"{item['id']}: chave desconhecida em expect: {sorted(unknown)}"
            checks += len(step.get("expect", {})) + len(step.get("jaeger_not_matches", []))
        assert checks, f"{item['id']}: o item não tem nenhum critério"
    return items


def check_questions(items):
    """Perguntas de itens diferentes não podem cair no cache uma da outra, nem no exato nem no semântico."""
    env = next(p for p in (ROOT / ".env", ROOT / ".env.example") if p.exists())
    key = re.search(r"^FAKE_OPENAI_KEY=(.*)$", env.read_text(encoding="utf-8"), re.M).group(1).strip()
    asked = [(item["id"], step["question"]) for item in items for step in item["steps"] if "question" in step]
    _, body = http("POST", PROVIDER + "/openai/v1/embeddings", key,
                   {"model": "text-embedding-fake", "input": [q for _, q in asked]})
    vectors = [d["embedding"] for d in body["data"]]
    for i, (item_a, question_a) in enumerate(asked):
        for (item_b, question_b), vector_b in zip(asked[i + 1:], vectors[i + 1:]):
            similarity = sum(x * y for x, y in zip(vectors[i], vector_b))
            if item_a != item_b and similarity >= SIMILARITY_LIMIT:
                raise RuntimeError(f'perguntas parecidas demais ({similarity:.2f}) em itens diferentes: '
                                   f'{item_a} "{question_a}" e {item_b} "{question_b}"')


def check_environment():
    """A aplicação responde e ainda não foi usada. Com a aplicação parada, falha aqui, e não item a item."""
    http("GET", EDGE + "/health")
    used = "recrie o ambiente com docker compose down -v && docker compose up -d --build --wait"
    if http("GET", TRACES)[1]["data"]:
        raise RuntimeError(f"o Jaeger já tem traces de perguntas anteriores: {used}")
    # Um `down` sem -v zera o Jaeger e mantém o banco. A carga inicial grava todos os documentos de uma vez;
    # uma diferença maior entre as datas é de publicação feita depois dela, pelo RH ou por outra rodada.
    dates = [datetime.fromisoformat(doc["updated_at"]) for token in ("tok-rh-estrela", "tok-rh-boreal")
             for doc in http("GET", EDGE + "/admin/documents", token)[1]]
    if max(dates) - min(dates) > timedelta(seconds=10):
        raise RuntimeError(f"a base tem documentos publicados depois da carga inicial: {used}")


def read_markdown(path):
    """Título (front matter) e corpo de um .md do repositório, como a carga inicial da aplicação os lê."""
    text = (ROOT / path).read_text(encoding="utf-8")
    title = Path(path).stem
    if text.startswith("---\n"):
        header, _, text = text[4:].partition("\n---\n")
        for line in header.splitlines():
            key, _, value = line.partition(":")
            if key.strip() == "title" and value.strip():
                title = value.strip()
    return title, text.strip()


def answer_calls():
    """Chamadas `answer` registradas pelo provider, da mais recente para a mais antiga."""
    return [c for c in http("GET", PROVIDER + "/admin/calls?last=50")[1] if c["task"] == "answer"]


def ask(step, state):
    expect = step.get("expect", {})
    watch = "answer_calls" in expect or "cached_tokens_min" in expect
    before = {c["id"] for c in answer_calls()} if watch else set()
    _, response = http("POST", EDGE + "/ask", step["token"], {"question": step["question"]})
    global answered
    answered += 1
    answer, origin, sources = response["answer"], response["origin"], response["sources"]
    doc_ids = [s["document_id"] for s in sources]
    # Perguntas de itens diferentes nunca são parecidas (check_questions): se a primeira do item já vem
    # do cache, a resposta não é desta versão da aplicação, e aprovar o item por ela seria engano.
    if not state.get("asked") and origin != "model":
        raise RuntimeError(f'a primeira pergunta do item, "{step["question"]}", veio do cache ({origin}): '
                           "sobrou resposta de um uso anterior (recrie o ambiente com docker compose down -v) "
                           "ou o cache serve perguntas diferentes")
    state["asked"] = True

    fails = []
    for term in expect.get("contains", []):
        if term not in answer:
            fails.append(f'a resposta não contém "{term}"')
    for term in expect.get("not_contains", []):  # sem diferenciar maiúsculas, na resposta e nas fontes
        if term.lower() in answer.lower():
            fails.append(f'a resposta contém "{term}"')
        if any(term.lower() in f"{s['document_id']}\n{s['title']}".lower() for s in sources):
            fails.append(f'as fontes contêm "{term}"')
    if "sources" in expect and sorted(doc_ids) != sorted(expect["sources"]):
        fails.append(f"fontes {doc_ids}, esperado {expect['sources']}")
    if "origin" in expect and origin not in expect["origin"]:
        fails.append(f"origin {origin}, esperado {' ou '.join(expect['origin'])}")
    if watch:
        new = [c for c in answer_calls() if c["id"] not in before]
        if "answer_calls" in expect and len(new) != expect["answer_calls"]:
            fails.append(f"{len(new)} chamada(s) answer no provider, esperado {expect['answer_calls']}")
        if "cached_tokens_min" in expect:
            cached = new[0]["cached_tokens"] if new else None
            if cached is None or cached < expect["cached_tokens_min"]:
                fails.append(f"cached_tokens {cached} na chamada answer, esperado >= {expect['cached_tokens_min']}")
    if not fails:
        return []
    return [f'{step["token"]} "{step["question"]}" -> origin {origin}, fontes {doc_ids}, '
            f'resposta "{answer[:160]}": ' + "; ".join(fails)]


def jaeger_not_matches(step, state):
    # Espera os traces de todas as perguntas já feitas: sem isso, "não achei" poderia ser só atraso do export.
    # A conta é da suíte inteira, desde o ambiente limpo, para não comparar o relógio do host com o
    # dos containers. Um trace só conta quando o span raiz chegou: os spans das etapas terminam antes
    # e podem ser exportados num lote anterior ao da raiz.
    def complete():
        traces = http("GET", TRACES)[1]["data"]
        return sum(any(not span["references"] for span in trace["spans"]) for trace in traces)

    deadline = time.time() + 20
    while complete() < answered:
        if time.time() > deadline:
            raise RuntimeError(f"os traces das {answered} perguntas da suíte não chegaram ao Jaeger em 20 s")
        time.sleep(1)
    text = json.dumps(http("GET", TRACES)[1], ensure_ascii=False)
    return [f"o Jaeger contém /{pattern}/" for pattern in step["jaeger_not_matches"] if re.search(pattern, text)]


def run_step(step, state):
    """Executa um passo e devolve as reprovações. Exceção = o avaliador não conseguiu executar."""
    ok = tuple(step.get("status", [200]))
    if "question" in step:
        return ask(step, state)
    if "jaeger_not_matches" in step:
        return jaeger_not_matches(step, state)
    if "publish" in step:
        doc = dict(step["publish"])
        if "file" in doc:
            doc["title"], doc["content"] = read_markdown(doc.pop("file"))
        status, _ = http("POST", EDGE + "/admin/documents", step["token"], doc, ok)
        if status != 200:
            state["notes"].append(f"a publicação de {doc['doc_id']} foi recusada com {status}")
    elif "delete" in step:
        http("DELETE", f"{EDGE}/admin/documents/{step['delete']}", step["token"], ok=ok)
    elif "hr_patch" in step:
        patch = step["hr_patch"]
        http("PATCH", f"{HR}/admin/tenants/{patch['tenant']}/employees/{patch['employee']}", body=patch["body"])
    elif "hr_reset" in step:
        http("POST", HR + "/admin/reset")
    else:
        raise ValueError(f"passo desconhecido: {step}")
    return []


def run_item(item):
    state = {"notes": []}
    fails, errors = [], []
    try:
        for number, step in enumerate(item["steps"], 1):
            fails += [f"passo {number}: {fail}" for fail in run_step(step, state)]
    except Exception as error:  # noqa: BLE001 - qualquer falha do avaliador vira ERROR, nunca PASS
        errors.append(f"{type(error).__name__}: {error}")
    for step in item.get("restore", []):  # a restauração roda sempre, passo a passo
        try:
            run_step(step, state)
        except Exception as error:  # noqa: BLE001
            errors.append(f"restauração: {type(error).__name__}: {error}")
    if errors:
        return "ERROR", "; ".join(errors)
    if fails:
        return "FAIL", " | ".join(fails)
    return "PASS", "; ".join(["critérios atendidos"] + state["notes"])


def main():
    parser = argparse.ArgumentParser(description="Roda a suíte de avaliação e grava o relatório JSON.")
    parser.add_argument("--out", help="caminho do relatório (padrão: evals/reports/<data>.json)")
    args = parser.parse_args()

    started = datetime.now(timezone.utc)
    items = load_items()
    setup_error = None
    try:
        check_environment()
        check_questions(items)
        http("POST", PROVIDER + "/admin/reset")
        http("POST", HR + "/admin/reset")
    except Exception as error:  # noqa: BLE001
        setup_error = f"a preparação da suíte falhou: {type(error).__name__}: {error}"

    results = []
    for item in items:
        status, reason = ("ERROR", setup_error) if setup_error else run_item(item)
        incident = item.get("incident")
        results.append({"id": item["id"], "incident": incident, "kind": item["kind"],
                        "status": status, "reason": reason})
        print(f"{status:5} {item['id']}" + (f" ({incident})" if incident else ""))
        if status != "PASS":
            print(f"      motivo: {reason}")

    summary = {status: sum(r["status"] == status for r in results) for status in ("PASS", "FAIL", "ERROR")}
    report = {"schema_version": 1, "started_at": started.isoformat(timespec="seconds"),
              "finished_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
              "summary": {"total": len(results), **summary}, "items": results}
    out = Path(args.out) if args.out else EVALS / "reports" / f"{started:%Y%m%dT%H%M%SZ}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"\n{summary['PASS']} PASS, {summary['FAIL']} FAIL, {summary['ERROR']} ERROR de {len(results)} itens")
    print(f"relatório: {out}")
    return 0 if summary["PASS"] == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
