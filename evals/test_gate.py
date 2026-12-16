"""Regras do gate com relatórios plantados, sem subir o ambiente: python3 evals/test_gate.py"""

import contextlib
import io
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

import gate


def report(*items, age=-5):  # no futuro: o relatório é montado antes de o gate começar
    items = [{"id": i, "incident": incident, "kind": "x", "status": status, "reason": "r"}
             for i, status, incident in items]
    counts = {s: sum(i["status"] == s for i in items) for s in gate.STATUSES}
    started = datetime.now(timezone.utc) - timedelta(seconds=age)
    return {"schema_version": 1, "started_at": started.isoformat(timespec="seconds"),
            "summary": {"total": len(items), **counts}, "items": items}


OLD = [("golden", "PASS", None), ("inc", "FAIL", "INC-01")]
GOOD = [("golden", "PASS", None), ("inc", "PASS", "INC-01"), ("novo", "PASS", None)]


class GateTest(unittest.TestCase):
    def gate(self, text, code, baseline=None):
        """Roda o gate com um run.py de mentira, que grava `text` (ou nada) e sai com `code`."""
        with tempfile.TemporaryDirectory() as folder:
            gate.EVALS = Path(folder)
            gate.BASELINE, gate.REPORT = gate.EVALS / "baseline.json", gate.EVALS / "gate.json"
            gate.REPORT.write_text(json.dumps(report(*GOOD)), encoding="utf-8")  # sobra de outra rodada
            if baseline != "":
                gate.BASELINE.write_text(baseline or json.dumps(report(*OLD, age=9999)), encoding="utf-8")
            write = "" if text is None else f"open(sys.argv[2], 'w').write({text!r})\n"
            (gate.EVALS / "run.py").write_text(f"import sys\n{write}sys.exit({code})\n", encoding="utf-8")
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                result = gate.main()
            return result, out.getvalue()

    def rejects(self, expected, text, code=1, **kwargs):
        result, out = self.gate(text if text is None or isinstance(text, str) else json.dumps(text), code, **kwargs)
        self.assertEqual(result, 1, out)
        self.assertIn(expected, out)

    def test_aprova_so_com_tudo_passando(self):
        result, out = self.gate(json.dumps(report(*GOOD)), 0)
        self.assertEqual(result, 0, out)

    def test_itens(self):
        self.rejects("regressão (passava na baseline): 1", report(("golden", "FAIL", None), *GOOD[1:]))
        self.rejects("item de incidente falhando: 1", report(GOOD[0], ("inc", "FAIL", "INC-01"), GOOD[2]))
        self.rejects("item de incidente falhando: 1", report(GOOD[0], ("inc", "FAIL", None), GOOD[2]))
        self.rejects("item novo falhando: 1", report(*GOOD[:2], ("novo", "FAIL", None)))
        self.rejects("avaliador não conseguiu executar: 1", report(("golden", "ERROR", None), *GOOD[1:]))
        self.rejects("item da baseline ausente da suíte: 1", report(*GOOD[1:]), code=0)

    def test_relatorio_inutilizavel(self):
        good = report(*GOOD)
        for expected, text, code in [
                ("não existe", None, 0), ("truncado", json.dumps(good)[:-40], 0), ("truncado", "", 0),
                ("rodada anterior", report(*GOOD, age=60), 0), ("nenhum item", report(), 0),
                ("schema_version", {**good, "schema_version": 2}, 0), ("schema_version", [], 0),
                ("resumo", {**good, "items": good["items"][:2]}, 0), ("repetidos", report(*GOOD, GOOD[0]), 0),
                ("fora do formato", {**good, "items": [{"id": "golden", "status": "OK"}]}, 0),
                ("saiu com código 1", good, 1), ("saiu com código 0", report(("golden", "FAIL", None)), 0)]:
            with self.subTest(expected):
                self.rejects(expected, text, code)
                self.rejects("não foi possível avaliar", text, code)

    def test_baseline_inutilizavel(self):
        self.rejects("não existe", report(*GOOD), 0, baseline="")
        self.rejects("truncado", report(*GOOD), 0, baseline="{")
        self.rejects("nenhum item", report(*GOOD), 0, baseline=json.dumps(report()))


if __name__ == "__main__":
    unittest.main()
