"""The whole notice as JSON, and all a notice says of its organisations."""
import json
import re
from pathlib import Path

import pytest

from eforms.document import document, email_domain
from eforms.parser import parse

FIXTURES = Path(__file__).parent / "fixtures"
EFORMS = (
    b'<ContractAwardNotice'
    b' xmlns="urn:oasis:names:specification:ubl:schema:xsd:ContractAwardNotice-2"'
    b' xmlns:cac="urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2"'
    b' xmlns:cbc="urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2"'
    b' xmlns:ext="urn:oasis:names:specification:ubl:schema:xsd:CommonExtensionComponents-2"'
    b' xmlns:efac="http://data.europa.eu/p27/eforms-ubl-extension-aggregate-components/1"'
    b' xmlns:efext="http://data.europa.eu/p27/eforms-ubl-extensions/1"'
    b' xmlns:efbc="http://data.europa.eu/p27/eforms-ubl-extension-basic-components/1">'
    b'%s<cbc:ID schemeName="notice-id">n-1</cbc:ID>'
    b'<cbc:NoticeLanguageCode>FRA</cbc:NoticeLanguageCode>%s</ContractAwardNotice>')
ORGANIZATIONS = b"""<ext:UBLExtensions><ext:UBLExtension><ext:ExtensionContent>
<efext:EformsExtension><efac:Organizations>
 <efac:Organization>
  <efbc:ListedOnRegulatedMarketIndicator>true</efbc:ListedOnRegulatedMarketIndicator>
  <efac:UltimateBeneficialOwner><cbc:ID schemeName="ubo">UBO-1</cbc:ID>
   </efac:UltimateBeneficialOwner>
  <efac:Company>
   <efbc:CompanySizeCode listName="economic-operator-size">large</efbc:CompanySizeCode>
   <cbc:WebsiteURI>https://porr.cz</cbc:WebsiteURI>
   <cac:PartyIdentification><cbc:ID schemeName="organization">ORG-1</cbc:ID>
    </cac:PartyIdentification>
   <cac:PartyName><cbc:Name>PORR</cbc:Name></cac:PartyName>
   <cac:PostalAddress><cbc:StreetName>Dubecska 3238</cbc:StreetName>
    <cbc:CityName>Praha</cbc:CityName>
    <cbc:PostalZone>100 00</cbc:PostalZone></cac:PostalAddress>
   <cac:PartyLegalEntity><cbc:CompanyID schemeName="national">43005560</cbc:CompanyID>
    </cac:PartyLegalEntity>
   <cac:Contact><cbc:Name>Jan Novak</cbc:Name><cbc:JobTitle>Head</cbc:JobTitle>
    <cbc:Telephone>+420 267226111</cbc:Telephone>
    <cbc:ElectronicMail>jan.novak@PORR.cz</cbc:ElectronicMail></cac:Contact>
  </efac:Company></efac:Organization>
 <efac:Organization>
  <efbc:NaturalPersonIndicator>true</efbc:NaturalPersonIndicator>
  <efac:Company>
   <cac:PartyIdentification><cbc:ID schemeName="organization">ORG-2</cbc:ID>
    </cac:PartyIdentification>
   <cac:PartyName><cbc:Name>Marie Curie</cbc:Name></cac:PartyName>
   <cac:PostalAddress><cbc:StreetName>1 rue de la Maison</cbc:StreetName>
    <cbc:CityName>Sceaux</cbc:CityName></cac:PostalAddress>
  </efac:Company></efac:Organization>
 <efac:UltimateBeneficialOwner><cbc:ID schemeName="ubo">UBO-1</cbc:ID>
  <cbc:FamilyName>Strauss</cbc:FamilyName>
  <cac:ResidenceAddress><cbc:StreetName>Heimweg 1</cbc:StreetName>
   <cac:Country><cbc:IdentificationCode>AUT</cbc:IdentificationCode></cac:Country>
    </cac:ResidenceAddress>
  <efac:Nationality><cbc:NationalityID>AUT</cbc:NationalityID></efac:Nationality>
 </efac:UltimateBeneficialOwner>
</efac:Organizations></efext:EformsExtension></ext:ExtensionContent></ext:UBLExtension>
 </ext:UBLExtensions>"""


def _eforms(body=b"", extension=ORGANIZATIONS):
    return EFORMS % (extension, body)


def test_the_tree_is_kept_with_what_qualifies_a_value():
    got = document(_eforms(
        b'<cac:ProcurementProject><cbc:Name languageID="FRA">Pont</cbc:Name>'
        b'<cbc:ProcurementTypeCode listName="contract-nature">works</cbc:ProcurementTypeCode>'
        b'<cac:RequestedTenderTotal><cbc:EstimatedOverallContractAmount currencyID="EUR">12.50'
        b'</cbc:EstimatedOverallContractAmount></cac:RequestedTenderTotal></cac:ProcurementProject>'
        b'<cac:ProcurementProjectLot><cbc:ID schemeName="Lot">LOT-1</cbc:ID>'
        b'</cac:ProcurementProjectLot><cac:ProcurementProjectLot>'
        b'<cbc:ID schemeName="Lot">LOT-2</cbc:ID></cac:ProcurementProjectLot>'))
    assert got["ID"] == "n-1"
    assert got["ProcurementProject"] == {
        "Name": "Pont", "ProcurementTypeCode": {"#": "works", "@listName": "contract-nature"},
        "RequestedTenderTotal": {
            "EstimatedOverallContractAmount": {"#": "12.50", "@currencyID": "EUR"}}}
    assert got["ProcurementProjectLot"] == [{"ID": "LOT-1"}, {"ID": "LOT-2"}]


def test_of_several_languages_the_notices_own():
    both = (b'<cac:ProcurementProject><cbc:Name languageID="%s">A bridge</cbc:Name>'
            b'<cbc:Name languageID="%s">Un pont</cbc:Name></cac:ProcurementProject>')
    assert document(_eforms(both % (b"ENG", b"FRA")))["ProcurementProject"] == {"Name": "Un pont"}
    assert document(_eforms(both % (b"ENG", b"NLD")))["ProcurementProject"] == {"Name": "A bridge"}
    # two names in one language are two names
    assert document(_eforms(both % (b"FRA", b"FRA")))["ProcurementProject"] == {
        "Name": ["A bridge", "Un pont"]}


def test_contact_persons_and_home_addresses_stay_out():
    got = document(_eforms(b"<cbc:Note>Write to jan.novak@porr.cz or call</cbc:Note>"))
    text = json.dumps(got)
    for personal in ("Novak", "Head", "267226111", "jan.novak", "1 rue de la Maison", "Heimweg"):
        assert personal not in text, personal
    company, person = (o["Company"] for o in got["eforms"]["Organizations"]["Organization"])
    assert company["Contact"] == {"EmailDomain": "porr.cz"}
    assert company["PostalAddress"]["StreetName"] == "Dubecska 3238"
    assert person["PostalAddress"] == {"CityName": "Sceaux"}
    owner = got["eforms"]["Organizations"]["UltimateBeneficialOwner"]
    assert owner["ResidenceAddress"] == {"Country": "AUT"} and owner["FamilyName"] == "Strauss"
    assert got["Note"] == "Write to @porr.cz or call"


def test_a_legacy_notice_keeps_its_original_form_only():
    got = document(
        b'<TED_EXPORT xmlns="x"><TECHNICAL_SECTION><A>1</A></TECHNICAL_SECTION>'
        b'<CODED_DATA_SECTION><NOTICE_DATA><LG_ORIG>DE</LG_ORIG></NOTICE_DATA></CODED_DATA_SECTION>'
        b'<FORM_SECTION>'
        b'<F03_2014 CATEGORY="TRANSLATION" LG="EN"><TITLE><P>Bridge</P></TITLE></F03_2014>'
        b'<F03_2014 CATEGORY="ORIGINAL" LG="DE"><TITLE><P>Br\xc3\xbccke</P><P>Los 2</P></TITLE>'
        b'<CA_TYPE VALUE="MINISTRY"/><PT_OPEN/><PHONE>1</PHONE><E_MAIL>a@b.de</E_MAIL>'
        b'</F03_2014></FORM_SECTION></TED_EXPORT>')
    assert got == {
        "CODED_DATA_SECTION": {"NOTICE_DATA": {"LG_ORIG": "DE"}},
        "FORM_SECTION": {"F03_2014": {
            "@CATEGORY": "ORIGINAL", "@LG": "DE", "TITLE": "Brücke\nLos 2",
            "CA_TYPE": {"@VALUE": "MINISTRY"}, "PT_OPEN": True, "EmailDomain": "b.de"}}}


@pytest.mark.parametrize("path", sorted(FIXTURES.glob("*.xml")), ids=lambda p: p.stem[:40])
def test_every_real_notice_becomes_json_without_addresses_of_persons(path):
    text = json.dumps(document(path.read_bytes()), ensure_ascii=False)
    assert len(text) > 1000
    assert not re.search(r"[\w.+-]+@[\w-]+\.\w", text)


def test_the_domain_of_an_address():
    assert email_domain(" Info@Porr.CZ ") == "porr.cz"
    assert email_domain("www.porr.cz") is None and email_domain(None) is None
    assert email_domain("nobody@nowhere") is None


def test_all_a_notice_says_of_an_organisation():
    porr = parse(_eforms(
        b'<cac:ContractingParty><cac:Party><cac:PartyIdentification><cbc:ID>ORG-1</cbc:ID>'
        b'</cac:PartyIdentification></cac:Party></cac:ContractingParty>')).organizations["ORG-1"]
    assert (porr.street, porr.city, porr.postal_zone) == ("Dubecska 3238", "Praha", "100 00")
    assert (porr.website, porr.email_domain) == ("https://porr.cz", "porr.cz")
    assert (porr.size, porr.listed, porr.natural_person) == ("large", True, None)
    assert porr.owner_countries == ("AUT",) and porr.roles == ("buyer",)


def test_roles_come_from_where_a_notice_names_an_organisation():
    notice = parse((FIXTURES / "eforms_can_many_tenders_few_named_324192-2024.xml").read_bytes())
    won = {a.contractor_org_id for a in notice.awards if a.is_winner}
    assert won and all("winner" in notice.organizations[org].roles for org in won)
    assert "buyer" in notice.buyer().roles
    assert not won & {o for o, org in notice.organizations.items() if "winner" not in org.roles}


def test_a_legacy_supplier_has_its_region_and_size():
    notice = parse((FIXTURES / "ted_export_f03_award_sole_winner_217109-2022.xml").read_bytes())
    supplier = notice.organizations["contractor-0"]
    assert supplier.roles == ("winner",) and supplier.size in ("sme", "large")
    assert supplier.nuts and supplier.city and notice.buyer().city
    assert notice.buyer().roles == ("buyer",)
