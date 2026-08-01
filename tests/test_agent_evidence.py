"""Regression tests for the non-negotiable evidence and approval gates."""

from __future__ import annotations

from pathlib import Path

from app.database import Database
from app.documents import ArtifactStore
from app.evidence import is_whitelisted_url, verify_citation
from app.gates import evaluate_gate
from app.services import AnalysisService


def _service(tmp_path: Path) -> tuple[Database, AnalysisService]:
    database = Database(tmp_path / "agent.sqlite3")
    database.initialize()
    return database, AnalysisService(database, ArtifactStore(tmp_path / "artifacts"))


def _evidence_run(tmp_path: Path):
    database, service = _service(tmp_path)
    run = database.create_run(stock_code="600887.SH", market="CN", holding_channel=None, prompt=None)
    source = database.add_source(run["id"], kind="filing", title="年度报告", url=None, captured_at=None,
                                 sha256="f" * 64, storage_path="/immutable/report.pdf", is_primary=True)
    evidence = database.add_evidence(run["id"], source["id"], page=10, char_start=0, char_end=30,
                                    text="营业收入为123.45亿元，归母净利润为20亿元。", extraction_quality="high")
    return database, service, run, source, evidence


def test_official_source_policy_accepts_and_rejects_domains():
    assert is_whitelisted_url("CN", "https://static.cninfo.com.cn/report.pdf").ok
    assert is_whitelisted_url("HK", "https://www.hkexnews.hk/listedco/listconews").ok
    assert is_whitelisted_url("US", "https://www.sec.gov/Archives/edgar/data/1").ok
    assert not is_whitelisted_url("CN", "https://random-finance-blog.example/claim").ok


def test_citation_must_contain_quote_and_value():
    evidence = "营业收入为123.45亿元，归母净利润为20亿元。"
    assert verify_citation(evidence, "营业收入为123.45亿元", "123.45").ok
    assert not verify_citation(evidence, "不存在的数字", "999").ok
    assert not verify_citation(evidence, "营业收入为123.45亿元", "999").ok


def test_gate_blocks_empty_evidence_workflow(tmp_path):
    database, _, run, _, _ = _evidence_run(tmp_path)
    gate = evaluate_gate(sources=database.list_sources(run["id"]), evidence=database.list_evidence(run["id"]),
                         facts=[], claims=[], reviews=[])
    assert gate.status == "blocked"
    assert any("研究声明" in reason for reason in gate.reasons)


def test_unverified_fact_blocks_publication(tmp_path):
    database, service, run, source, evidence = _evidence_run(tmp_path)
    service.add_fact(run["id"], {"name": "收入", "value": "999", "value_type": "number", "source_id": source["id"],
                                  "evidence_id": evidence["id"], "quote": "营业收入为123.45亿元", "confidence": "high"})
    gate = service.refresh_gate(run["id"])
    assert gate.status == "blocked"
    assert any("未验证事实" in reason for reason in gate.reasons)


def test_claim_requires_evidence_then_human_approval_to_finalize(tmp_path):
    database, service, run, source, evidence = _evidence_run(tmp_path)
    fact = service.add_fact(run["id"], {"name": "收入", "value": "123.45", "value_type": "number", "source_id": source["id"],
                                         "evidence_id": evidence["id"], "quote": "营业收入为123.45亿元", "confidence": "high"})
    claim = service.add_claim(run["id"], {"text": "公司披露的营业收入为123.45亿元。", "claim_type": "observation", "confidence": "high",
                                           "fact_ids": [fact["id"]], "evidence_ids": [evidence["id"]], "calculation_ids": []})
    assert service.refresh_gate(run["id"]).status == "review_required"
    database.add_review(run["id"], "claim", claim["id"], "approve", "证据与表述一致。")
    assert service.refresh_gate(run["id"]).status == "ready"
    report = service.finalize(run["id"])
    assert report.exists()
    assert "非自动交易指令" in report.read_text(encoding="utf-8")


def test_model_output_is_independently_verified_before_human_review(tmp_path, monkeypatch):
    database, service, run, _, evidence = _evidence_run(tmp_path)
    database.set_setting("model", {"schema_version": "1.0", "provider": "openai_compatible", "api_base": None,
                                    "api_key_env": "IGNORED_IN_TEST", "primary_model": "primary", "verifier_model": "verifier"})

    class FakeProvider:
        def __init__(self, verifier=False):
            self.verifier = verifier

        def generate_json(self, **kwargs):
            if not self.verifier:
                return {"facts": [{"name": "收入", "value": "123.45", "value_type": "number", "evidence_id": evidence["id"],
                                   "quote": "营业收入为123.45亿元", "confidence": "high"}],
                        "claims": [{"text": "公司披露营业收入为123.45亿元。", "claim_type": "observation", "confidence": "high",
                                    "evidence_ids": [evidence["id"]], "fact_indexes": [0]}]}
            import re
            claim_id = re.search(r"CLAIM ([\w-]+):", kwargs["prompt"]).group(1)
            return {"items": [{"claim_id": claim_id, "verdict": "supported"}]}

    monkeypatch.setattr("app.services.build_provider", lambda settings, verifier=False: FakeProvider(verifier))
    service.run_model_analysis(run["id"])
    facts, claims = database.list_facts(run["id"]), database.list_claims(run["id"])
    assert facts[0]["verified"] == 1
    assert claims[0]["verification_status"] == "verified"
    assert service.refresh_gate(run["id"]).status == "review_required"
