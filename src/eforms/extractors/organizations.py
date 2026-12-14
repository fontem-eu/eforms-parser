"""Extract organizations block → dict[org_id, Organization]."""
from __future__ import annotations

from lxml import etree

from ..document import email_domain
from ..models import LegalIdentifier, Organization
from ..namespaces import NS

_ORG_PATH = (
    ".//ext:UBLExtensions/ext:UBLExtension/ext:ExtensionContent/"
    "efext:EformsExtension/efac:Organizations/efac:Organization"
)


_OWNER_PATH = (
    ".//ext:UBLExtensions/ext:UBLExtension/ext:ExtensionContent/"
    "efext:EformsExtension/efac:Organizations/efac:UltimateBeneficialOwner"
)
#: Where a notice names an organisation by its id, and as what.
_ROLE_PATHS = (
    ("buyer", ".//cac:ContractingParty/cac:Party/cac:PartyIdentification/cbc:ID"),
    ("service_provider",
     ".//cac:ServiceProviderParty/cac:Party/cac:PartyIdentification/cbc:ID"),
    ("subcontractor", ".//efac:TenderingParty/efac:SubContractor/cbc:ID"),
    ("signatory", ".//cac:SignatoryParty/cac:PartyIdentification/cbc:ID"),
    ("review", ".//cac:AppealReceiverParty/cac:PartyIdentification/cbc:ID"),
    ("review_information", ".//cac:AppealInformationParty/cac:PartyIdentification/cbc:ID"),
    ("mediation", ".//cac:MediationParty/cac:PartyIdentification/cbc:ID"),
    ("information", ".//cac:AdditionalInformationParty/cac:PartyIdentification/cbc:ID"),
    ("documents", ".//cac:DocumentProviderParty/cac:PartyIdentification/cbc:ID"),
    ("financing", ".//cac:FinancingParty/cac:PartyIdentification/cbc:ID"),
    ("payer", ".//cac:PayerParty/cac:PartyIdentification/cbc:ID"),
)


def _read(element: etree._Element, path: str) -> str | None:
    found = element.find(path, NS)
    return (found.text.strip() or None) if found is not None and found.text else None


def _flag(element: etree._Element, path: str) -> bool | None:
    return {"true": True, "1": True, "false": False, "0": False}.get(
        (_read(element, path) or "").lower())


def _owner_countries(root: etree._Element) -> dict[str, list[str]]:
    """Beneficial owner id -> the nationalities published for them."""
    return {
        owner_id: [e.text.strip() for e in owner.findall("{*}Nationality/cbc:NationalityID", NS)
                   if e.text and e.text.strip()]
        for owner in root.findall(_OWNER_PATH, NS)
        if (owner_id := _read(owner, "cbc:ID"))
    }


def _touchpoints(root: etree._Element) -> dict[str, str]:
    """A touch point's id -> the organisation it belongs to."""
    found = {}
    for org in root.findall(_ORG_PATH, NS):
        org_id = _read(org, "efac:Company/cac:PartyIdentification/cbc:ID")
        for point in org.findall("efac:TouchPoint/cac:PartyIdentification/cbc:ID", NS):
            if org_id and point.text:
                found[point.text.strip()] = org_id
    return found


def add_roles(root: etree._Element, organizations: dict[str, Organization], awards) -> None:
    """What each organisation does in the notice. Who won is read off the
    awards: naming a tenderer is not naming a winner (Award.is_winner)."""
    points = _touchpoints(root)
    roles: dict[str, list[str]] = {}
    for role, path in _ROLE_PATHS:
        for element in root.findall(path, NS):
            said = (element.text or "").strip()
            roles.setdefault(points.get(said, said), []).append(role)
    for award in awards:
        roles.setdefault(award.contractor_org_id, []).append(
            "winner" if award.is_winner else "tenderer")
    for org_id, held in roles.items():
        if org_id in organizations:
            organizations[org_id].roles = tuple(dict.fromkeys(held))


def extract_organizations(
    root: etree._Element,
) -> dict[str, Organization]:
    """Parse all organizations and return a dict keyed by org ID."""
    # pylint: disable=too-many-locals
    # Organization extraction reads ~15 optional UBL/EFAC subfields
    # (id, name, address parts, legal id + scheme, contact); the
    # locals correspond 1-to-1 to schema fields, splitting them off
    # buys no clarity.
    result: dict[str, Organization] = {}
    owners = _owner_countries(root)
    for org_el in root.findall(_ORG_PATH, NS):
        company = org_el.find("efac:Company", NS)
        if company is None:
            continue

        org_id_el = company.find("cac:PartyIdentification/cbc:ID", NS)
        if org_id_el is None or not org_id_el.text:
            continue
        org_id = org_id_el.text.strip()

        name_el = company.find("cac:PartyName/cbc:Name", NS)
        name = name_el.text.strip() if name_el is not None and name_el.text else ""

        country_el = company.find(
            "cac:PostalAddress/cac:Country/cbc:IdentificationCode", NS
        )
        country = (
            country_el.text.strip()
            if country_el is not None and country_el.text
            else None
        )

        # Preserve both the text content and the `@schemeName` attribute
        # (which may label the value as "VAT", "national", "EORI", etc.).
        # Consumers route on scheme_name; we don't interpret it here.
        legal_id_el = company.find(
            "cac:PartyLegalEntity/cbc:CompanyID", NS
        )
        if legal_id_el is not None and legal_id_el.text:
            legal_id: LegalIdentifier | None = LegalIdentifier(
                value=legal_id_el.text.strip(),
                scheme_name=legal_id_el.get("schemeName"),
            )
        else:
            legal_id = None

        address_fields: dict[str, str] = {}
        for tag in ("cbc:StreetName", "cbc:CityName", "cbc:PostalZone"):
            el = company.find(f"cac:PostalAddress/{tag}", NS)
            if el is not None and el.text and el.text.strip():
                address_fields[tag] = el.text.strip()
        address = ", ".join(address_fields.values()) or None

        # eForms tags the NUTS code with listName='nuts' on the address's
        # CountrySubentityCode element. Buyers (contracting authorities)
        # almost always carry one; contractors' addresses sometimes do.
        nuts_el = company.find(
            "cac:PostalAddress/cbc:CountrySubentityCode[@listName='nuts']",
            NS,
        )
        nuts = (
            nuts_el.text.strip()
            if nuts_el is not None and nuts_el.text
            else None
        )

        result[org_id] = Organization(
            org_id=org_id,
            name=name,
            country=country,
            legal_id=legal_id,
            address=address,
            nuts=nuts,
            city=address_fields.get("cbc:CityName"),
            postal_zone=address_fields.get("cbc:PostalZone"),
            street=address_fields.get("cbc:StreetName"),
            website=_read(company, "cbc:WebsiteURI"),
            email_domain=email_domain(_read(company, "cac:Contact/cbc:ElectronicMail")),
            size=_read(company, "efbc:CompanySizeCode"),
            listed=_flag(org_el, "efbc:ListedOnRegulatedMarketIndicator"),
            natural_person=_flag(org_el, "efbc:NaturalPersonIndicator"),
            owner_countries=tuple(dict.fromkeys(
                country
                for e in org_el.findall("efac:UltimateBeneficialOwner/cbc:ID", NS) if e.text
                for country in owners.get(e.text.strip(), ()))),
        )
    return result


def extract_buyer_org_id(root: etree._Element) -> str | None:
    """The contracting party's org id — the key into
    :func:`extract_organizations`' result that names the buyer."""
    el = root.find(
        ".//cac:ContractingParty/cac:Party/cac:PartyIdentification/cbc:ID",
        NS,
    )
    return el.text.strip() if el is not None and el.text else None
