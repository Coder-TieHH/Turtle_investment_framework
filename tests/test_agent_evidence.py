"""Regression tests for the non-negotiable evidence and approval gates."""

from __future__ import annotations

import json
from pathlib import Path

from app.database import Database
from app.documents import ArtifactStore
from app.evidence import is_whitelisted_url, verify_citation
from app.gates import evaluate_gate
from app.services import AnalysisService
from app.turtle import TurtleSnapshot, calculate_turtle
from app.providers import DeepSeekProvider, build_provider, parse_model_json
from app.research import ModelRecommendation, ResearchSynthesis, fallback_synthesis
from app.schemas import ProviderSettings
from scripts.config import bypass_system_proxy_for_tushare
from app.tushare_import import parse_tushare_markdown
from app.research import ResearchItem, _item_line
from app.official_search import discover_official_urls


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


def _turtle_snapshot(fact_id: str, moat_claim_id: str | None = None) -> dict:
    payload = {
        "company_name": "Test Company", "currency": "CNY", "market_cap_mm": 1000, "current_price": 10,
        "total_shares_mm": 100, "risk_free_rate_pct": 1.8, "cash_mm": 300, "interest_bearing_debt_mm": 100,
        "maintenance_capex_coefficient": 1.0, "supporting_fact_ids": [fact_id],
        "annuals": [
            {"year": 2025, "revenue_mm": 800, "net_profit_mm": 100, "operating_cash_flow_mm": 150, "capex_mm": 30,
             "depreciation_amortization_mm": 20, "total_equity_mm": 500, "gross_margin_pct": 30, "dividend_cash_mm": 50},
            {"year": 2024, "revenue_mm": 760, "net_profit_mm": 90, "operating_cash_flow_mm": 130, "capex_mm": 30,
             "depreciation_amortization_mm": 18, "total_equity_mm": 470, "gross_margin_pct": 29, "dividend_cash_mm": 45},
            {"year": 2023, "revenue_mm": 700, "net_profit_mm": 80, "operating_cash_flow_mm": 120, "capex_mm": 25,
             "depreciation_amortization_mm": 15, "total_equity_mm": 440, "gross_margin_pct": 28, "dividend_cash_mm": 40},
        ],
    }
    if moat_claim_id:
        payload["moat"] = {"rating": "中性", "industry_structure": "测试行业存在多家可替代供应商。",
                           "nontechnical_claim_ids": [moat_claim_id], "competitor_claim_ids": [moat_claim_id],
                           "durability_claim_ids": [moat_claim_id], "disconfirming_claim_ids": [moat_claim_id]}
    return payload


def test_claude_compatible_gateway_uses_complete_configured_endpoint(monkeypatch):
    monkeypatch.setenv("CLAUDE_GATEWAY_KEY", "test-key")
    provider = build_provider(ProviderSettings(
        provider="anthropic",
        api_base="https://one.iflytek.com/api/llm/console/chat/",
        api_key_env="CLAUDE_GATEWAY_KEY",
        primary_model="claude-test",
    ))
    assert provider.api_url == "https://one.iflytek.com/api/llm/console/chat/v1/messages"
    assert provider.session.trust_env is False


def test_claude_gateway_sends_bearer_and_native_auth_headers(monkeypatch):
    monkeypatch.setenv("CLAUDE_GATEWAY_KEY", "test-key")
    provider = build_provider(ProviderSettings(
        provider="anthropic",
        api_base="https://gateway.example/messages",
        api_key_env="CLAUDE_GATEWAY_KEY",
        primary_model="claude-test",
    ))
    captured = {}

    class Response:
        def raise_for_status(self):
            return None

        def json(self):
            return {"content": [{"text": "{}"}]}

    def post(url, **kwargs):
        captured["url"] = url
        captured.update(kwargs)
        return Response()

    provider.session.post = post
    assert provider.generate_json(system="system", prompt="prompt", schema={}) == {}
    assert captured["headers"]["x-api-key"] == "test-key"
    assert captured["headers"]["Authorization"] == "Bearer test-key"


def test_deepseek_official_provider_disables_thinking_for_schema_json(monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-key")
    provider = build_provider(ProviderSettings(
        provider="deepseek", api_key_env="DEEPSEEK_API_KEY", primary_model="deepseek-v4-flash",
    ))
    assert isinstance(provider, DeepSeekProvider)
    captured = {}

    class Response:
        def raise_for_status(self):
            return None

        def json(self):
            return {"choices": [{"message": {"content": "{\"ok\": true}"}}]}

    def post(url, **kwargs):
        captured["url"] = url
        captured.update(kwargs)
        return Response()

    monkeypatch.setattr("app.providers.requests.post", post)
    assert provider.generate_json(system="system", prompt="prompt", schema={}, max_tokens=321) == {"ok": True}
    assert captured["url"] == "https://api.deepseek.com/chat/completions"
    assert captured["json"]["model"] == "deepseek-v4-flash"
    assert "reasoning_effort" not in captured["json"]
    assert captured["json"]["thinking"] == {"type": "disabled"}
    assert captured["json"]["max_tokens"] == 321


def test_model_json_parser_accepts_fenced_or_prefixed_json_only():
    assert parse_model_json("```json\n{\"ok\": true}\n```") == {"ok": True}
    assert parse_model_json("Here is the result:\n{\"ok\": true}\n") == {"ok": True}


def test_tushare_gateway_bypasses_only_its_own_system_proxy(monkeypatch):
    monkeypatch.setenv("NO_PROXY", "localhost,127.0.0.1")
    bypass_system_proxy_for_tushare("https://ts-2.cwy666.com/")
    assert set(__import__("os").environ["NO_PROXY"].split(",")) == {
        "localhost", "127.0.0.1", "ts-2.cwy666.com"
    }


def test_official_source_policy_accepts_and_rejects_domains():
    assert is_whitelisted_url("CN", "https://static.cninfo.com.cn/report.pdf").ok
    assert is_whitelisted_url("CN", "https://yield.chinabond.com.cn/curve").ok
    assert is_whitelisted_url("HK", "https://www.hkexnews.hk/listedco/listconews").ok
    assert is_whitelisted_url("US", "https://www.sec.gov/Archives/edgar/data/1").ok
    assert is_whitelisted_url("US", "https://home.treasury.gov/resource-center/data-chart-center").ok
    assert not is_whitelisted_url("CN", "https://random-finance-blog.example/claim").ok


def test_official_discovery_only_returns_the_model_selected_allowlisted_domain():
    class Response:
        text = '''<a href="https://static.cninfo.com.cn/finalpage/report.pdf">official</a>
                  <a href="https://www.szse.cn/other">different allowlisted domain</a>
                  <a href="https://example.com/fake">untrusted</a>'''

        def raise_for_status(self):
            return None

    hits = discover_official_urls("000651 分红", "CN", "cninfo.com.cn", get=lambda *args, **kwargs: Response())
    assert [(item.url, item.title) for item in hits] == [("https://static.cninfo.com.cn/finalpage/report.pdf", "official")]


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
    fact = service.add_fact(run["id"], {"name": "收入", "value": "999", "value_type": "number", "source_id": source["id"],
                                         "evidence_id": evidence["id"], "quote": "营业收入为123.45亿元", "confidence": "high"})
    gate = service.refresh_gate(run["id"])
    assert gate.status == "blocked"
    assert fact["validation_status"] == "rejected"


def test_tushare_parser_and_importer_create_verified_atomic_facts(tmp_path):
    markdown = "## Income\n| Metric | 2025 |\n| --- | ---: |\n| Revenue | 123.45 |\n"
    cells = parse_tushare_markdown(markdown)
    assert [(item.metric, item.period, item.value) for item in cells] == [("Revenue", "2025", "123.45")]
    database, service = _service(tmp_path)
    run = database.create_run(stock_code="000001.SZ", market="CN", holding_channel=None, prompt=None)
    market_path = tmp_path / "tushare.md"
    market_path.write_text(markdown, encoding="utf-8")
    source = database.add_source(run["id"], kind="market_data", title="Tushare", url=None, captured_at=None,
                                 sha256="a" * 64, storage_path=str(market_path), is_primary=False)
    database.add_evidence(run["id"], source["id"], page=None, char_start=0, char_end=len(markdown), text=markdown,
                          extraction_quality="high")
    result = service.import_tushare_atomic_facts(run["id"])
    facts = database.list_facts(run["id"])
    assert result == {"created": 1, "skipped": 0}
    assert facts[0]["value"] == "123.45"
    assert facts[0]["validation_status"] == "verified"


def test_tushare_parser_reads_year_oriented_derived_tables():
    markdown = "## Derived\n### Cash\n| 年份 | 真实现金收入 | W 合计 |\n| --- | ---: | ---: |\n| 2025 | 100.00 | 80.00 |\n"
    cells = parse_tushare_markdown(markdown)
    assert [(item.metric, item.period, item.value) for item in cells] == [
        ("真实现金收入", "2025", "100.00"), ("W 合计", "2025", "80.00")
    ]


def test_confirmed_research_item_hides_internal_evidence_identifier():
    assert _item_line(ResearchItem(statement="已确认结论", evidence_ids=["internal-id"], status="confirmed")) == "- 已确认结论"
    assert "internal" in _item_line(ResearchItem(statement="需复核", evidence_ids=["internal-id"], status="provisional"))


def test_validation_diagnostics_lists_only_failed_data(tmp_path):
    database, service, run, source, evidence = _evidence_run(tmp_path)
    service.add_fact(run["id"], {"name": "错误值", "value": "999", "value_type": "number", "source_id": source["id"],
                                  "evidence_id": evidence["id"], "quote": "营业收入为123.45亿元", "confidence": "high"})
    path = service.write_validation_diagnostics(run["id"])
    content = path.read_text(encoding="utf-8")
    assert "错误值" in content
    assert "999" in content
    assert "未通过的事实" in content


def test_claim_requires_evidence_then_human_approval_to_finalize(tmp_path):
    database, service, run, source, evidence = _evidence_run(tmp_path)
    fact = service.add_fact(run["id"], {"name": "收入", "value": "123.45", "value_type": "number", "source_id": source["id"],
                                         "evidence_id": evidence["id"], "quote": "营业收入为123.45亿元", "confidence": "high"})
    claim = service.add_claim(run["id"], {"text": "公司披露的营业收入为123.45亿元。", "claim_type": "observation", "confidence": "high",
                                           "fact_ids": [fact["id"]], "evidence_ids": [evidence["id"]], "calculation_ids": []})
    assert service.refresh_gate(run["id"]).status == "review_required"
    database.add_review(run["id"], "claim", claim["id"], "approve", "证据与表述一致。")
    snapshot = service.save_turtle_snapshot(run["id"], _turtle_snapshot(fact["id"], claim["id"]))
    assert snapshot["result"]["rule_version"] == "2.0.0"
    assert service.refresh_gate(run["id"]).status == "ready"
    report = service.finalize(run["id"])
    assert report.exists()
    assert "GG" in report.read_text(encoding="utf-8")
    assert "Greenwald" in report.read_text(encoding="utf-8")
    assert "非自动交易指令" in report.read_text(encoding="utf-8")


def test_draft_report_is_available_before_human_confirmation(tmp_path):
    database, service, run, source, evidence = _evidence_run(tmp_path)
    fact = service.add_fact(run["id"], {"name": "营业收入", "value": "123.45", "value_type": "number", "source_id": source["id"],
                                         "evidence_id": evidence["id"], "quote": "营业收入为123.45亿元", "confidence": "high"})
    service.save_turtle_snapshot(run["id"], _turtle_snapshot(fact["id"]))
    report = service.generate_draft_report(run["id"])
    assert report.exists()
    assert "待人工确认草稿" in report.read_text(encoding="utf-8")


def test_turtle_calculation_is_deterministic_and_uses_market_tax_rules():
    snapshot = TurtleSnapshot.model_validate(_turtle_snapshot("00000000-0000-0000-0000-000000000001"))
    result = calculate_turtle(snapshot, "CN", None)
    assert result.dividend_tax_pct == 0
    assert result.threshold_pct == 3.8
    assert result.payout_anchor_pct == 50
    assert result.penetration_return_pct is not None
    assert result.position_advice != "数据不足：禁止给出仓位"


def test_legacy_gree_snapshot_reproduces_turtle_core_metrics():
    fixture = Path(__file__).with_name("legacy_gree_turtle_snapshot.json")
    snapshot = TurtleSnapshot.model_validate(json.loads(fixture.read_text(encoding="utf-8")))
    result = calculate_turtle(snapshot, "CN", None)
    # Values from the legacy 2026-05-24 report/data pack; tolerances avoid display rounding noise.
    assert abs(result.aa_mm - 24642.72) < 0.01
    assert abs(result.payout_anchor_pct - 38.87) < 0.01
    assert abs(result.penetration_return_pct - 4.41) < 0.01
    assert abs(result.threshold_pct - 3.75) < 0.01
    assert abs(result.safety_margin_pct - 0.66) < 0.01
    assert abs(result.target_buy_price - 45.58) < 0.01
    assert abs(result.floor_price - 25.05) < 0.01
    assert abs(result.wacc_pct - 6.23) < 0.01
    assert abs(result.dcf_value - 356.40) < 0.1
    assert abs(result.ddm_value - 67.17) < 0.2
    assert abs(result.operating_leverage_lambda - 0.3351) < 0.0001
    assert result.lambda_reliability == "有一项警告"
    assert result.lambda_warnings == ["ΔSurplus/ΔRevenue符号不一致，成本结构可能变化"]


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


def test_model_planned_search_allows_secondary_domains_but_records_plan(tmp_path, monkeypatch):
    database, service, run, _, _ = _evidence_run(tmp_path)
    database.set_setting("model", {"schema_version": "1.0", "provider": "openai_compatible", "api_base": None,
                                    "api_key_env": "IGNORED_IN_TEST", "primary_model": "primary", "verifier_model": ""})

    class FakeProvider:
        def generate_json(self, **kwargs):
            return {"tasks": [
                {"question": "核实分红公告", "query": "600887 分红公告", "target_domain": "cninfo.com.cn", "source_kind": "regulator"},
                {"question": "不可信来源", "query": "600887", "target_domain": "example.com", "source_kind": "regulator"},
            ]}

    calls = []
    monkeypatch.setattr("app.services.build_provider", lambda settings: FakeProvider())
    monkeypatch.setattr("app.services.discover_official_urls", lambda query, market, domain, **kwargs: calls.append((query, market, domain)) or [])
    result = service.run_official_research(run["id"])
    assert result == {"planned": 2, "discovered": 0, "captured": 0}
    assert calls == [("600887 分红公告", "CN", "cninfo.com.cn"), ("600887", "CN", "example.com")]
    plan = database.latest_research_output(run["id"], "official_search_plan")
    assert plan and "example.com" in plan["data_json"]


def test_missing_rf_and_buyback_purpose_force_official_search_tasks(tmp_path):
    database, service, run, source, evidence = _evidence_run(tmp_path)
    fact = service.add_fact(run["id"], {"name": "收入", "value": "123.45", "value_type": "number", "source_id": source["id"],
                                         "evidence_id": evidence["id"], "quote": "营业收入为123.45亿元", "confidence": "high"})
    payload = _turtle_snapshot(fact["id"])
    payload["data_quality_notes"] = ["无风险利率接口缺失，本次计算使用 1.75% 的明示假设。",
                                      "回购用途未区分，O暂记0；将检索官方公告核实注销、员工持股或市值管理用途。"]
    service.save_turtle_snapshot(run["id"], payload)
    tasks = service._required_official_search_tasks(run["id"])
    assert {(task.question, task.target_domain) for task in tasks} >= {
        ("补充无风险利率", "chinabond.com.cn"),
        ("核实回购用途与注销情况", "cninfo.com.cn"),
        ("补充§8行业与竞争的官方行业数据", "stats.gov.cn"),
    }


def test_complete_report_keeps_d1_d6_and_model_advice_when_strategy_is_not_buildable(tmp_path):
    database, service, run, source, evidence = _evidence_run(tmp_path)
    fact = service.add_fact(run["id"], {"name": "收入", "value": "123.45", "value_type": "number", "source_id": source["id"],
                                         "evidence_id": evidence["id"], "quote": "营业收入为123.45亿元", "confidence": "high"})
    service.save_turtle_snapshot(run["id"], _turtle_snapshot(fact["id"]))
    research = fallback_synthesis()
    research.recommendation = ModelRecommendation(action="avoid", confidence="medium", status="provisional",
                                                   conclusion="龟龟计算不足以支持建仓，但仍建议规避并补充现金流证据。",
                                                   next_steps=["补充年报现金流附注"], risk_boundary=["现金流持续恶化"])
    output = database.add_research_output(run["id"], kind="qualitative", schema_version="1.0",
                                          data=research.model_dump(mode="json"), status="provisional")
    draft = service.generate_draft_report(run["id"])
    text = draft.read_text(encoding="utf-8")
    assert "## 0. 执行摘要" in text
    assert "## 4. 定性维度（D1–D6）" in text
    assert "企业护城河判断" in text
    assert "模型研究建议" in text
    assert "avoid" in text
    assert "关键指标计算过程" in text
    assert "GG（精算穿透回报）" in text
    database.add_review(run["id"], "research_output", output["id"], "approve", "完整报告已人工确认")
    final = service.finalize(run["id"])
    assert final.exists()
    assert "人工最终决定 | **已锁定**" in final.read_text(encoding="utf-8")
