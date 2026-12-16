#!/usr/bin/env python3
"""Gate de qualidade: roda a suíte e compara cada item com a baseline da v1. Regras: evals/README.md."""

import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

EVALS = Path(__file__).resolve().parent
BASELINE = EVALS / "baselines" / "v1-baseline.json"
REPORT = EVALS / "reports" / "gate.json"
STATUSES = ("PASS", "FAIL", "ERROR")
TIMEOUT = 900  # segundos; a suíte leva cerca de 1 minuto


def load(path):
    """Lê um relatório da suíte. Qualquer coisa fora do formato é erro: nunca vira lista vazia."""
    try:
        report = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise ValueError(f"{path} não existe") from None
    except (OSError, ValueError) as error:
        raise ValueError(f"{path} não é um JSON legível (truncado?): {error}") from None
    if not isinstance(report, dict) or report.get("schema_version") != 1:
        raise ValueError(f"{path} tem formato desconhecido: esperado schema_version 1")
    items = report.get("items")
    if not isinstance(items, list) or not items:
        raise ValueError(f"{path} não tem nenhum item")
    for item in items:
        if not (isinstance(item, dict) and isinstance(item.get("id"), str) and item.get("status") in STATUSES
                and isinstance(item.get("reason"), str) and "incident" in item):
            raise ValueError(f"{path} tem um item fora do formato: {str(item)[:200]}")
    if len({item["id"] for item in items}) != len(items):
        raise ValueError(f"{path} tem ids repetidos")
    counts = {status: sum(item["status"] == status for item in items) for status in STATUSES}
    if report.get("summary") != {"total": len(items), **counts}:
        raise ValueError(f"{path} tem um resumo que não bate com os itens")
    return report


def run_suite():
    """Roda a suíte e devolve o relatório desta execução, ou levanta ValueError."""
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.unlink(missing_ok=True)  # o relatório de uma rodada anterior nunca é lido
    started = datetime.now(timezone.utc).replace(microsecond=0)
    try:
        suite = subprocess.run([sys.executable, str(EVALS / "run.py"), "--out", str(REPORT)], timeout=TIMEOUT,
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    except subprocess.TimeoutExpired:
        raise ValueError(f"a suíte não terminou em {TIMEOUT} s") from None
    try:
        report = load(REPORT)
        if datetime.fromisoformat(str(report.get("started_at"))) < started:
            raise ValueError(f"{REPORT} é de uma rodada anterior ({report['started_at']})")
        expected = 0 if report["summary"]["PASS"] == len(report["items"]) else 1
        if suite.returncode != expected:
            raise ValueError(f"a suíte saiu com código {suite.returncode}, mas o relatório indica {expected}")
    except (TypeError, ValueError) as error:
        tail = suite.stdout.decode("utf-8", "replace").strip()[-1500:]
        raise ValueError(f"{error}\nfim da saída da suíte (código {suite.returncode}):\n{tail}") from None
    return report


def compare(baseline, report):
    """Uma linha por item: (rótulo, item, estado na baseline, problema ou None)."""
    before = {item["id"]: item for item in baseline["items"]}
    rows = []
    for item in report["items"]:
        old = before.pop(item["id"], None)
        incident = item["incident"] or (old and old["incident"])
        if item["status"] == "PASS":
            problem = None
        elif item["status"] == "ERROR":
            problem = "avaliador não conseguiu executar"
        elif incident:
            problem = "item de incidente falhando"
        elif old is None:
            problem = "item novo falhando"
        elif old["status"] == "PASS":
            problem = "regressão (passava na baseline)"
        else:
            problem = "item falhando, como na baseline"
        rows.append((item["status"], {**item, "incident": incident}, old["status"] if old else "item novo", problem))
    for old in before.values():
        rows.append(("AUSENTE", {**old, "reason": "o item está na baseline e não foi executado pela suíte"},
                     old["status"], "item da baseline ausente da suíte"))
    return rows


def main():
    print("gate: rodando a suíte (cerca de 1 minuto)...", flush=True)
    try:
        baseline = load(BASELINE)
        report = run_suite()
    except ValueError as error:
        print(f"ERRO DO AVALIADOR: {error}")
        print("\ngate: REPROVADO (não foi possível avaliar; isto não diz se a aplicação regrediu)")
        return 1

    rows = compare(baseline, report)
    for label, item, old, problem in sorted(rows, key=lambda row: row[3] is None):  # reprovados primeiro
        name = item["id"] + (f" ({item['incident']})" if item["incident"] else "")
        print(f"{label:7} {name:62} baseline: {old:9}  agora: {label}")
        if problem:
            print(f"        {problem}\n        motivo: {item['reason']}")

    problems = [problem for *_, problem in rows if problem]
    print(f"\n{len(rows) - len(problems)} de {len(rows)} itens aprovados; relatório: {REPORT}")
    if not problems:
        print("gate: APROVADO")
        return 0
    print("gate: REPROVADO (" + "; ".join(f"{p}: {problems.count(p)}" for p in dict.fromkeys(problems)) + ")")
    if all(item["status"] == "ERROR" for item in report["items"]):
        print("nenhum item pôde ser avaliado; isto não diz se a aplicação regrediu. "
              f"Motivo do primeiro: {report['items'][0]['reason']}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
