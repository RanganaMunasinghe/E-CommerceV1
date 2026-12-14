"""Sri Lankan provinces and districts, used by addresses and orders."""

# The 25 districts, grouped by the 9 provinces.
PROVINCE_DISTRICTS = {
    "Western": ["Colombo", "Gampaha", "Kalutara"],
    "Central": ["Kandy", "Matale", "Nuwara Eliya"],
    "Southern": ["Galle", "Matara", "Hambantota"],
    "Northern": ["Jaffna", "Kilinochchi", "Mannar", "Mullaitivu", "Vavuniya"],
    "Eastern": ["Batticaloa", "Ampara", "Trincomalee"],
    "North Western": ["Kurunegala", "Puttalam"],
    "North Central": ["Anuradhapura", "Polonnaruwa"],
    "Uva": ["Badulla", "Monaragala"],
    "Sabaragamuwa": ["Ratnapura", "Kegalle"],
}

PROVINCE_CHOICES = [(province, province) for province in PROVINCE_DISTRICTS]

DISTRICT_CHOICES = [
    (district, district)
    for districts in PROVINCE_DISTRICTS.values()
    for district in districts
]

DISTRICT_TO_PROVINCE = {
    district: province
    for province, districts in PROVINCE_DISTRICTS.items()
    for district in districts
}
