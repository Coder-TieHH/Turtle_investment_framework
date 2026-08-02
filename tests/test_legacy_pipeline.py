from app.database import Database
from app.documents import ArtifactStore
from app.legacy_pipeline import PdfStrategyExtraction, render_pdf_strategy_data_pack
from app.services import AnalysisService
from app.turtle import TurtleSnapshot, calculate_turtle


def test_legacy_pdf_data_pack_renders_uncertainty_without_fabrication():
    extraction = PdfStrategyExtraction.model_validate({
        "document_kind": "annual_report",
        "sections": [{
            "key": "P2", "title": "受限现金", "status": "available",
            "values": [{"label": "保证金存款", "value": "12.3", "unit": "百万元",
                        "evidence_id": "evidence-1", "quote": "保证金存款12.3百万元"}],
        }, {"key": "P3", "title": "应收账款账龄", "status": "missing"}],
    })
    text = render_pdf_strategy_data_pack(extraction)
    assert "保证金存款" in text
    assert "P3. 应收账款账龄" in text
    assert "未提取" in text


def test_pdf_value_accepts_the_prompted_uncertain_status():
    extraction = PdfStrategyExtraction.model_validate({
        "sections": [{"key": "P13", "title": "非经常性损益", "status": "uncertain",
                      "values": [{"label": "政府补助", "value": "不明", "evidence_id": "e1",
                                  "quote": "政府补助的具体现金影响未单独披露", "status": "uncertain"}]}],
    })
    assert extraction.sections[0].values[0].status == "uncertain"


def test_pdf_strategy_extraction_is_a_separate_evidence_bound_task(tmp_path, monkeypatch):
    db = Database(tmp_path / "agent.sqlite3")
    db.initialize()
    service = AnalysisService(db, ArtifactStore(tmp_path / "artifacts"))
    run = db.create_run(stock_code="000651.SZ", market="CN", holding_channel=None, prompt=None)
    source = db.add_source(run["id"], kind="filing", title="年报", url=None, captured_at=None,
                           sha256="a" * 64, storage_path="annual-report.pdf", is_primary=True)
    evidence = db.add_evidence(run["id"], source["id"], page=100, char_start=0, char_end=30,
                               text="保证金存款12.3百万元，为受限资金。", extraction_quality="high")
    db.set_setting("model", {"schema_version": "1.0", "provider": "openai_compatible", "api_base": None,
                             "api_key_env": "IGNORED", "primary_model": "test", "verifier_model": ""})

    class Provider:
        def generate_json(self, **kwargs):
            return {"document_kind": "annual_report", "sections": [{
                "key": "P2", "title": "受限现金", "status": "available", "summary": "存在保证金存款。",
                "values": [{"label": "保证金存款", "value": "12.3", "unit": "百万元",
                            "evidence_id": evidence["id"], "quote": "保证金存款12.3百万元"}],
            }]}

    monkeypatch.setattr("app.services.build_provider", lambda _: Provider())
    output = service.run_pdf_strategy_extraction(run["id"])
    assert output is not None
    assert (tmp_path / "artifacts" / str(run["id"]) / "data_pack_report.md").exists()
    assert db.latest_research_output(run["id"], "pdf_strategy_extraction") is not None


def test_extended_turtle_cash_surplus_and_sensitivity_are_deterministic():
    snapshot = TurtleSnapshot.model_validate({
        "company_name": "Test", "currency": "CNY", "market_cap_mm": 1000, "current_price": 10,
        "total_shares_mm": 100, "risk_free_rate_pct": 2, "cash_mm": 500, "short_investments_mm": 50,
        "restricted_cash_mm": 20, "dedicated_cash_mm": 10, "parent_cash_mm": 300,
        "supporting_fact_ids": ["fact"],
        "annuals": [
            {"year": 2025, "revenue_mm": 1000, "net_profit_mm": 100, "operating_cash_flow_mm": 150, "capex_mm": 30,
             "depreciation_amortization_mm": 20, "dividend_cash_mm": 50, "real_cash_revenue_mm": 900,
             "operating_cash_expense_mm": 700, "asset_disposal_cash_mm": 10, "government_subsidy_cash_mm": 5,
             "investment_outflow_mm": 20},
            {"year": 2024, "revenue_mm": 900, "net_profit_mm": 90, "operating_cash_flow_mm": 130, "capex_mm": 30,
             "depreciation_amortization_mm": 18, "dividend_cash_mm": 45, "real_cash_revenue_mm": 850,
             "operating_cash_expense_mm": 680},
            {"year": 2023, "revenue_mm": 800, "net_profit_mm": 80, "operating_cash_flow_mm": 120, "capex_mm": 25,
             "depreciation_amortization_mm": 15, "dividend_cash_mm": 40, "real_cash_revenue_mm": 760,
             "operating_cash_expense_mm": 620},
        ],
    })
    result = calculate_turtle(snapshot, "CN", None)
    assert result.annual_rows[0]["residual_mm"] == 155
    assert result.aa_variants["aa_2y"] == 147.5
    assert result.cash_reserve_breakdown["upstream_barrier_mm"] == 200
    assert result.cash_reserve_breakdown["free_cash_mm"] == 320
    assert len(result.sensitivity_rows) == 4
