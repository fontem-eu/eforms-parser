"""The fields a cleaning stage needs to tell an e-form's untouched template
from a real winner (0.16): an organisation's city and postcode on their
own, and the name the buyer gave the winning bid (the TenderingParty's
``cbc:Name``).

CP's 117-train award (TED 43688-2026, unmodified from ted.europa.eu) is
the case: the tenderer organisation ORG-0002 is the template -- name and
city "Preencher", registration 0000000, postcode 0000-000 -- and the only
real name is the TenderingParty's.
"""
from pathlib import Path

from eforms.parser import parse

_FIXTURES = Path(__file__).parent / "fixtures"
_CP = _FIXTURES / "eforms_can_placeholder_tenderer_pt_43688-2026.xml"
_LEGACY = _FIXTURES / "ted_export_f03_award_sole_winner_217109-2022.xml"

_ALSTOM = ("Alstom Ferroviária Portugal, S.A., Alstom Transporte S.A.U, "
           "Domingos da Silva teixeira, S.A.")


def _notice(path: Path):
    return parse(path.read_bytes())


def test_an_organisation_keeps_its_city_and_postcode_apart():
    org = _notice(_CP).organizations["ORG-0002"]
    assert (org.name, org.city, org.postal_zone) == ("Preencher", "Preencher", "0000-000")
    assert org.legal_id.value == "0000000"
    assert org.address == "Preencher, 0000-000"


def test_the_award_carries_the_name_given_to_the_winning_bid():
    notice = _notice(_CP)
    winners = [a for a in notice.awards if a.is_winner]
    assert [a.contractor_org_id for a in winners] == ["ORG-0002"]
    assert winners[0].tendering_party_id == "TPA-0001"
    assert winners[0].tendering_party_name == _ALSTOM


def test_a_bare_repeat_of_the_tendering_party_does_not_hide_its_name():
    """43688-2026 lists TPA-0001 twice, the first time without a name."""
    xml = _CP.read_text(encoding="utf-8")
    assert xml.count("<cbc:ID schemeName=\"tendering-party\">TPA-0001</cbc:ID>") == 2
    assert _notice(_CP).awards[0].tendering_party_name == _ALSTOM


def test_a_legacy_contractor_has_its_town_and_postcode():
    notice = _notice(_LEGACY)
    contractor = notice.organizations[notice.awards[0].contractor_org_id]
    assert (contractor.city, contractor.postal_zone, contractor.address) == (
        "Felcsút", "8086", "Fő Utca 65.")
