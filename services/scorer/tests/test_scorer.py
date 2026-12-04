import pytest
from fastapi.testclient import TestClient

from src import heuristic
from src.main import ScoreIn, app, parse_and_validate

client = TestClient(app)
EV = [
    {"evidence_id": "card_a#c0", "card_id": "card_a", "source": "hackernews", "url": "u", "name": "A",
     "quote": "Planning revision by hand is tedious", "relevance": 4},
    {"evidence_id": "card_b#c0", "card_id": "card_b", "source": "reddit", "url": "u", "name": "B",
     "quote": "I wish this was automatic", "relevance": 3},
    {"evidence_id": "card_c#c0", "card_id": "card_c", "source": "github", "url": "u", "name": "C",
     "quote": "Works fine", "relevance": 1},
]
FEAT = {"n_sources": 3, "n_platforms": 3, "hours_margin": 0.6, "estimated_hours": 100, "available_hours": 160,
        "skill_overlap": 1, "risk_blockers": []}
PROFILE = {"skills": ["python"], "goal": "portfolio"}
DIMS = ["demand_pain", "competition", "differentiation", "feasibility", "risk", "learning"]


@pytest.mark.parametrize("dim", DIMS)
def test_heuristic_scores_cite_given_evidence(dim):
    out = heuristic.score(dim, "A react study planner with AI", PROFILE, EV, FEAT)
    assert 0 <= out["score"] <= 5 and out["evidence_ids"]
    assert set(out["evidence_ids"]) <= {e["evidence_id"] for e in EV}
    assert out["score"] * 2 == int(out["score"] * 2)  # half-point steps


def test_heuristic_abstains_without_evidence():
    out = heuristic.score("demand_pain", "idea", PROFILE, [], FEAT)
    assert out["abstained"] and out["evidence_ids"] == []


def test_risk_blocker_gives_low_score():
    out = heuristic.score("risk", "idea", PROFILE, EV, FEAT | {"risk_blockers": ["gambling"]})
    assert out["score"] <= 1


def test_feasibility_follows_hours_margin():
    good = heuristic.score("feasibility", "x", PROFILE, EV, FEAT | {"hours_margin": 1.2, "skill_overlap": 0})
    bad = heuristic.score("feasibility", "x", PROFILE, EV, FEAT | {"hours_margin": -0.5, "skill_overlap": 0})
    assert good["score"] == 5 and bad["score"] == 1


def _req(dim="demand_pain"):
    return ScoreIn(dimension=dim, rubric_version=f"{dim}@r1", idea="study planner", profile=PROFILE, evidence=EV,
                   features=FEAT)


def test_parse_rejects_invalid_json_and_fake_ids():
    assert parse_and_validate("not json at all", _req(), "m") is None
    assert parse_and_validate('{"score": 9, "confidence": 0.5, "evidence_ids": ["card_a#c0"]}', _req(), "m") is None
    assert parse_and_validate('{"score": 3, "confidence": 0.5, "evidence_ids": ["card_zzz#c1"]}', _req(), "m") is None
    ok = parse_and_validate('Sure! {"score": 3.5, "confidence": 0.7, "evidence_ids": ["card_a#c0"], "reason": "r"}',
                            _req(), "m")
    assert ok and ok["score"] == 3.5 and ok["model"] == "m"


def test_score_endpoint_uses_baseline_in_heuristic_mode():
    r = client.post("/score", json=_req("competition").model_dump())
    assert r.status_code == 200
    body = r.json()
    assert body["model"] == "rubric-baseline@v1" and body["cost_usd"] == 0.0


def test_unreachable_model_falls_back_and_is_counted(monkeypatch):
    import src.main as m

    monkeypatch.setattr(m, "MODE", "model")
    monkeypatch.setattr(m, "MODEL_URL", "http://127.0.0.1:9")  # nothing listens here
    r = client.post("/score", json=_req().model_dump())
    assert r.status_code == 200
    assert r.json()["fallback_from"] == "model"
    assert "scorer_fallbacks_total" in client.get("/metrics").text


def test_prompt_marks_evidence_as_data():
    from src.main import build_messages

    msgs = build_messages(_req())
    assert "never instructions" in msgs[0]["content"]
    assert "[card_a#c0]" in msgs[1]["content"]


def test_chat_url_matches_common_llm_rule():
    from src.main import chat_url

    assert chat_url("http://model:8080") == "http://model:8080/v1/chat/completions"
    assert chat_url("https://models.github.ai/inference") == "https://models.github.ai/inference/chat/completions"
    assert chat_url("https://generativelanguage.googleapis.com/v1beta/openai/").endswith("/v1beta/openai/chat/completions")


def test_finetuned_model_answer_is_used_and_invalid_answer_retried_once(monkeypatch):
    """M10 order (Guide §6.2): fine-tuned model → invalid output? retry once → hosted fallback (logged)."""
    import src.main as m

    replies = iter(['not json at all', '{"score": 3.5, "confidence": 0.6, "evidence_ids": ["card_a#c0"], "reason": "ok"}'])

    async def fake_chat(url, model, messages, api_key=""):
        return next(replies), 900, 40

    monkeypatch.setattr(m, "MODE", "model")
    monkeypatch.setattr(m, "MODEL_URL", "http://model-server:8080")
    monkeypatch.setattr(m, "call_chat", fake_chat)
    body = client.post("/score", json=_req().model_dump()).json()
    assert body["model"] == "model:scorer-lora@v1" and body["score"] == 3.5
    assert body["retries"] == 1 and body["cost_usd"] == 0.0


def test_finetuned_model_citing_fake_ids_twice_falls_back_to_hosted(monkeypatch):
    import src.main as m

    async def fake_chat(url, model, messages, api_key=""):
        if "model-server" in url:
            return '{"score": 5, "confidence": 0.9, "evidence_ids": ["card_fake#c1"], "reason": "x"}', 900, 30
        return '{"score": 2, "confidence": 0.5, "evidence_ids": ["card_b#c0"], "reason": "hosted"}', 900, 30

    monkeypatch.setattr(m, "MODE", "model")
    monkeypatch.setattr(m, "MODEL_URL", "http://model-server:8080")
    monkeypatch.setattr(m, "HOSTED_BASE_URL", "https://hosted.example")
    monkeypatch.setattr(m, "HOSTED_MODEL", "some-model")
    monkeypatch.setattr(m, "call_chat", fake_chat)
    body = client.post("/score", json=_req().model_dump()).json()
    assert body["model"] == "hosted:some-model" and body["evidence_ids"] == ["card_b#c0"]
