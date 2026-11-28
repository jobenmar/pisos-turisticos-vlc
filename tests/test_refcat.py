import pytest

from vutvlc.normalize.refcat import clean_rc, is_valid_rc, rc14


@pytest.mark.parametrize(
    "rc",
    [
        "4818501YJ2741H0052FX",
        "7439912YJ4073N0001TY",
        "7240801YJ4074S0070YP",
        "002100400YJ40F0001BL",  # rústica
    ],
)
def test_valid_real_rcs(rc):
    assert is_valid_rc(rc)


def test_bad_control():
    assert not is_valid_rc("4818501YJ2741H0052FA")


def test_short():
    assert not is_valid_rc("4818501YJ2741H0052")


def test_clean():
    assert clean_rc(" 4818501 yj2741h 0052 fx ") == "4818501YJ2741H0052FX"


def test_clean_empty_is_none():
    assert clean_rc("  ") is None and clean_rc(None) is None


def test_rc14():
    assert rc14("4818501YJ2741H0052FX") == "4818501YJ2741H"
