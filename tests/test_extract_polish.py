"""Small reading improvements: decimal commas, and height and weight written as sentences."""
from prana.risk.extract import _num, extract


def vals(text):
    return {o["param"]: o["value"] for o in extract("d.txt", text.encode(), use_ai=False).observations}


def test_a_decimal_comma_is_read_as_a_decimal_and_a_thousands_comma_is_not():
    assert _num("6,1") == 6.1 and _num("12,500") == 12500 and _num("1,234,567") == 1234567 and _num("98.6") == 98.6
    v = vals("HbA1c 6,1 %\nFasting glucose 5,8 mmol/L\nLDL cholesterol 3,8 mmol/L\nDaily steps 12,500 steps\n")
    assert v["hba1c"] == 6.1 and abs(v["fasting_glucose"] - 104.5) < 0.2 and abs(v["ldl"] - 146.9) < 0.2 and v["steps"] == 12500


def test_height_and_weight_written_as_sentences_give_a_bmi():
    assert vals("He weighs 94 kg and stands 174 cm tall.\nHbA1c 6.1 %\n")["bmi"] == 31.0
    assert vals("Weight: 82 kg\nHeight: 1,65 m\nHbA1c 6.1 %\n")["bmi"] == 30.1
    assert vals("The patient is 165 cm tall and her weight was 58 kg.\nHbA1c 6.1 %\n")["bmi"] == 21.3
    assert "bmi" not in vals("Weight 82 kg\nHbA1c 6.1 %\n")
