"""The THI calendar entry names the value first, then the parcel (AgStack Farm Calendar #135)."""
from src.openagri_services.farmcalendar_service import thi_title


def test_value_first_then_the_parcel():
    assert thi_title("North field", 68.456) == "THI 68.46: North field"


def test_a_long_parcel_name_is_cut_as_before():
    assert thi_title("PU-01 Primitivo vineyard", 70.0) == "THI 70.0: PU-01 Primit..."
