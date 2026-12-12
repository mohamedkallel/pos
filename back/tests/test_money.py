from app.money import format_minor_amount, minor_fraction_digits, minor_unit_factor


def test_tnd_amounts_use_millimes_exactly():
    assert minor_unit_factor("tnd") == 1000
    assert minor_fraction_digits("TND") == 3
    assert format_minor_amount(12345, "TND") == "12.345"
    assert format_minor_amount(-1, "TND") == "-0.001"


def test_other_minor_unit_scales_remain_unchanged():
    assert format_minor_amount(12345, "EUR") == "123.45"
    assert format_minor_amount(12345, "JPY") == "12345"
