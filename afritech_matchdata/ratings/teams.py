"""The 54 CAF member associations that are FIFA members, spelled as in martj42/international_results.

Every one of them has played in the African Cup of Nations or its qualifiers in the source file
(tests/test_ratings.py checks this). CAF associate members outside FIFA (Zanzibar, Réunion) are not
flagged African for the ratings tables and the Africa test groups.
"""
from __future__ import annotations

CAF = frozenset({
    "Algeria", "Angola", "Benin", "Botswana", "Burkina Faso", "Burundi", "Cameroon", "Cape Verde",
    "Central African Republic", "Chad", "Comoros", "Congo", "DR Congo", "Djibouti", "Egypt",
    "Equatorial Guinea", "Eritrea", "Eswatini", "Ethiopia", "Gabon", "Gambia", "Ghana", "Guinea",
    "Guinea-Bissau", "Ivory Coast", "Kenya", "Lesotho", "Liberia", "Libya", "Madagascar", "Malawi",
    "Mali", "Mauritania", "Mauritius", "Morocco", "Mozambique", "Namibia", "Niger", "Nigeria", "Rwanda",
    "Senegal", "Seychelles", "Sierra Leone", "Somalia", "South Africa", "South Sudan", "Sudan",
    "São Tomé and Príncipe", "Tanzania", "Togo", "Tunisia", "Uganda", "Zambia", "Zimbabwe",
})

# "Africa v Africa, AFCON + World Cup qualifiers" test group
AFRICA_COMPETITIVE = frozenset({
    "African Cup of Nations", "African Cup of Nations qualification", "FIFA World Cup qualification",
})


def is_african(team: str) -> bool:
    return team in CAF
