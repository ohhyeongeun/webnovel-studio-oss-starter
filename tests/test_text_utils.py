from webnovel_studio.text_utils import analyze_manuscript


def test_analyze_korean_manuscript_counts() -> None:
    sample = '"오늘 던전은 이상해."\n\n강현이 검을 쥐었다.'
    result = analyze_manuscript(sample, target_chars=100)

    assert result["chars_with_spaces"] == len('"오늘 던전은 이상해."강현이 검을 쥐었다.')
    assert result["chars_without_spaces"] == len('"오늘던전은이상해."강현이검을쥐었다.')
    assert result["paragraphs"] == 2
    assert result["dialogue_ratio"] > 40.0
    assert result["target_progress"] > 0.0
