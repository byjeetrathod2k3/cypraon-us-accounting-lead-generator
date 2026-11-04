"""Data structures and Excel column order."""
from dataclasses import dataclass, field, asdict
from typing import Dict, List


@dataclass
class Listing:
    name: str
    description: str = ""
    profile_url: str = ""
    website_url: str = ""
    services: List[str] = field(default_factory=list)
    location: str = ""
    is_cpa: bool = False
    source_url: str = ""
    date_collected: str = ""


@dataclass
class Lead:
    lead_id: str = ""
    company_name: str = ""
    description: str = ""
    services: str = ""
    industries: str = ""
    credentials: str = ""
    directory_location: str = ""
    service_area: str = ""
    remote_service: str = ""
    street: str = ""
    suite: str = ""
    city: str = ""
    state: str = ""
    zip_code: str = ""
    country: str = ""
    full_address: str = ""
    additional_addresses: str = ""
    phones: str = ""
    mobiles: str = ""
    business_phones: str = ""
    phone_types: str = ""
    emails: str = ""
    website: str = ""
    linkedin_company: str = ""
    linkedin_profiles: str = ""
    facebook: str = ""
    other_social: str = ""
    directory_profile_url: str = ""
    directory_listing_url: str = ""
    contact_page: str = ""
    about_page: str = ""
    locations_page: str = ""
    source_pages: str = ""
    collection_status: str = ""
    missing_fields: str = ""
    completeness: int = 0
    date_collected: str = ""
    date_checked: str = ""
    error_notes: str = ""

    def to_dict(self) -> Dict:
        return asdict(self)


# (attribute, Excel header) in required order
COLUMNS = [
    ("lead_id", "Lead ID"), ("company_name", "Company Name"),
    ("description", "Company Description"), ("services", "Services"),
    ("industries", "Industries Served"), ("credentials", "Credentials"),
    ("directory_location", "Directory Location"), ("service_area", "Service Area"),
    ("remote_service", "Remote Service"), ("street", "Street Address"),
    ("suite", "Suite / Unit"), ("city", "City"), ("state", "State"),
    ("zip_code", "ZIP Code"), ("country", "Country"), ("full_address", "Full Address"),
    ("phones", "Phone Numbers"), ("mobiles", "Mobile Numbers"),
    ("business_phones", "Business Phone Numbers"), ("phone_types", "Phone Types"),
    ("emails", "Email Addresses"), ("website", "Official Website"),
    ("linkedin_company", "LinkedIn Company URL"),
    ("linkedin_profiles", "LinkedIn Profile URLs"),
    ("other_social", "Other Social URLs"),
    ("directory_profile_url", "Directory Profile URL"),
    ("directory_listing_url", "Directory Listing URL"),
    ("contact_page", "Contact Page URL"), ("about_page", "About Page URL"),
    ("locations_page", "Locations Page URL"), ("source_pages", "Source Page URLs"),
    ("collection_status", "Collection Status"), ("missing_fields", "Missing Fields"),
    ("completeness", "Lead Completeness Score"),
    ("date_collected", "Date Collected"), ("date_checked", "Date Last Checked"),
    ("error_notes", "Error Notes"),
]

URL_COLUMNS = {
    "Official Website", "LinkedIn Company URL", "Directory Profile URL",
    "Directory Listing URL", "Contact Page URL", "About Page URL", "Locations Page URL",
}
