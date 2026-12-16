"""Unit tests for the multi-tier Hinglish STT evaluator."""

import json
from pathlib import Path

from scripts.hinglish_stt_eval import evaluate_case, normalize_tokens, summarize_results

CASES = {
    c["id"]: c
    for c in json.loads(Path("tests/hinglish_stt_cases.json").read_text(encoding="utf-8"))
}


def test_cross_script_h1_is_normalized_match_and_preserves_raw() -> None:
    raw_stt = "आज block A में slab casting हुआ और 80 bags cement use हुआ।"
    ev = evaluate_case(CASES["H1"], raw_stt)
    assert ev.expected_raw == CASES["H1"]["text"]
    assert ev.raw_stt == raw_stt
    assert ev.classification == "normalized_match"
    assert ev.missing_critical == []


def test_number_equivalences_english_and_hindi() -> None:
    assert "45" in normalize_tokens("forty five square meter")
    assert normalize_tokens("3 carpenter 5 bar bender aur 8 mazdoor") == normalize_tokens(
        "तीन carpenter पाँच bar bender और आठ mazdoor"
    )
    ev = evaluate_case(
        CASES["H12"],
        "आज तीन carpenter, पाँच bar bender और आठ मजदूर site पर थे।",
    )
    assert ev.classification == "normalized_match"
    assert ev.matched_qty_unit == 3


def test_singular_plural_unit_and_trade_are_semantic_equivalent() -> None:
    ev_h2 = evaluate_case(CASES["H2"], "site पर 4 mason और 6 helper काम कर रहे थे।")
    assert ev_h2.classification == "semantic_equivalent"
    assert ev_h2.missing_critical == []

    ev_h6 = evaluate_case(CASES["H6"], "सुबह, 50 bag cement godown में receive हुआ।")
    assert ev_h6.classification == "semantic_equivalent"
    assert ev_h6.missing_critical == []


def test_h15_beam_shuttering_glitch_preserved_as_mismatch() -> None:
    raw_stt = "आज कोई नया material receive नहीं हुआ, सिर्फ curing और beam shutterin  ng हुई।"
    ev = evaluate_case(CASES["H15"], raw_stt)
    assert ev.classification == "partial_mismatch"
    assert "activity:beam shuttering" in ev.missing_critical


def test_wrong_quantity_or_material_is_critical_mismatch() -> None:
    ev_qty = evaluate_case(CASES["H1"], "आज block A में slab casting हुआ और 18 bags cement use हुआ।")
    assert ev_qty.classification == "critical_mismatch"
    assert "quantity:80" in ev_qty.missing_critical

    ev_mat = evaluate_case(CASES["H7"], "2 brass aggregate site par आया।")
    assert ev_mat.classification == "critical_mismatch"
    assert "material:river sand" in ev_mat.missing_critical


def test_unrelated_words_are_not_treated_as_equivalent() -> None:
    assert normalize_tokens("cement") != normalize_tokens("sand")
    assert normalize_tokens("shuttering") != normalize_tokens("shutterin ng")


def test_summarize_results_reports_separate_metrics() -> None:
    results = [
        evaluate_case(CASES["H1"], CASES["H1"]["text"]),
        evaluate_case(CASES["H2"], "Site पर 4 mason और 6 helpers काम कर रहे थे।"),
        evaluate_case(CASES["H15"], "आज कोई नया material receive नहीं हुआ, सिर्फ curing और beam shutterin  ng हुई।"),
    ]
    metrics = summarize_results(results)
    assert metrics["exact_match_rate"] == round(1 / 3, 4)
    assert metrics["normalized_match_rate"] == round(2 / 3, 4)
    assert metrics["semantic_mismatches"] == 1
    assert metrics["unresolved_cases"] == ["H15"]
