"""Du genre d'un lieu public à la catégorie d'Iris, pour fabriquer le guide des commerces.

Overture range chaque lieu dans un genre précis et une famille ; le registre SIRENE, dans un code
de la nomenclature d'activités française (NAF, deuxième révision).
"""

from __future__ import annotations

# Une usine, un cabinet d'avocats, un parc : rien où l'on paie par carte tous les mois.
NOT_A_SHOP = "not_a_shop"
CATEGORIES = (
    "groceries",
    "health",
    "other",
    "outings",
    "shopping",
    "transport",
    "travel",
    "education",
    "housing",
    "insurance",
    "subscriptions",
    NOT_A_SHOP,
)

_FAMILIES = {
    "groceries": """
        food_and_beverage_store convenience_store superstore farmers_market market
        food_and_drink warehouse_club_store
    """,
    "outings": """
        restaurant casual_eatery bar fast_food_restaurant cafe coffee_shop dance_club
        movie_theater theatre_venue lounge non_alcoholic_beverage_venue food_truck_stand
        food_court smoothie_juice_bar comedy_club arcade amusement_park amusement_attraction
        gaming_venue casino nightlife_venue brewery music_venue food_service
        alcoholic_beverage_venue museum zoo aquarium skating_rink swimming_pool
        performing_arts_venue adult_entertainment_venue
    """,
    "transport": """
        automotive_service taxi_or_ride_share_service parking parking_garage parking_lot
        gas_station fueling_station ev_charging_station vehicle_parts_store vehicle_service
        train_station toll_station public_transit_facility_or_service
    """,
    "health": """
        specialized_health_care behavioral_or_mental_health_clinic
        diagnostics_imaging_or_lab_service complementary_and_alternative_medicine
        physical_medicine_and_rehabilitation dental_clinic pharmacy_and_drug_store health_care
        primary_care_or_general_clinic hospital reproductive_perinatal_and_womens_care
        outpatient_care_facility vision_or_eye_care_clinic surgery
        emergency_or_urgent_care_facility medical_service pediatric_clinic
        specialized_medical_facility specialty_hospital general_hospital walk_in_clinic
        urgent_care_clinic
    """,
    "shopping": """
        fashion_and_apparel_store hardware_home_and_garden_store shopping electronics_store
        sporting_goods_store flowers_and_gifts_store arts_crafts_and_hobby_store
        books_music_and_video_store specialty_store personal_care_and_beauty_store
        second_hand_store animal_and_pet_store discount_store toys_and_games_store shopping_mall
        office_supply_store musical_instrument_and_pro_audio_store department_store
    """,
    "other": """
        personal_or_beauty_service laundry_service printing_service kiosk
    """,
    "travel": """
        hotel private_lodging lodging bed_and_breakfast campground resort inn rv_park airport
        travel_service
    """,
    "education": """
        elementary_school middle_school high_school college_university preschool
        tutoring_service
    """,
    "subscriptions": """
        gym fitness_studio
    """,
    "housing": """
        electric_utility_provider water_utility_provider natural_gas_utility_provider
        public_utility real_estate_service condominium apartment
    """,
}
# Le genre précis passe avant la famille : une boulangerie est rangée avec les restaurants.
_KINDS = {
    "groceries": """
        bakery chocolatier candy_store delicatessen
    """,
    "health": """
        eyewear_store hearing_aid_store medical_supply_store osteopathic_medicine
    """,
    "other": """
        tobacco_shop veterinarian pet_groomer animal_hospital veterinary_care post_office
        massage_therapy spa day_spa shoe_repair sewing_and_alterations key_and_locksmith
        package_locker funeral_service courier_and_delivery_service
    """,
    "education": """
        driving_school language_school music_school school private_school public_school
        child_care_and_day_care day_care_preschool
    """,
    "insurance": """
        insurance_agency
    """,
    "outings": """
        bowling_alley paintball
    """,
    "travel": """
        car_rental_service travel_agent vehicle_rental_service
    """,
    "housing": """
        plumbing electrician hvac_service
    """,
    "transport": """
        bike_rental scooter_rental motorcycle_repair
    """,
    "subscriptions": """
        telecommunications_service internet_service_provider telephone_service
    """,
    NOT_A_SHOP: """
        auction_house wholesale_grocer
    """,
}
_NAF = {
    "groceries": """
        47.11A 47.11B 47.11C 47.11D 47.11E 47.11F 47.21Z 47.22Z 47.23Z 47.24Z 47.25Z 47.29Z
        47.81Z 10.71A 10.71B 10.71C 10.71D 10.13B 10.82Z
    """,
    "outings": """
        56.10A 56.10B 56.10C 56.30Z 59.14Z 93.21Z 93.29Z
    """,
    "transport": """
        47.30Z 45.20A 45.20B 45.32Z 45.40Z 52.21Z 49.32Z
    """,
    "health": """
        47.73Z 47.74Z 47.78A 86.10Z 86.21Z 86.22A 86.22B 86.22C 86.23Z 86.90B 86.90D 86.90E
        86.90F
    """,
    "shopping": """
        47.19A 47.19B 47.41Z 47.42Z 47.43Z 47.51Z 47.52A 47.52B 47.53Z 47.54Z 47.59A 47.59B
        47.61Z 47.63Z 47.64Z 47.65Z 47.71Z 47.72A 47.72B 47.75Z 47.76Z 47.77Z 47.78C 47.79Z
        47.82Z 47.89Z
    """,
    "other": """
        96.02A 96.02B 96.01A 96.01B 47.26Z 47.62Z 75.00Z 53.10Z 96.04Z
    """,
    "travel": """
        55.10Z 55.20Z 79.11Z 79.12Z
    """,
    "education": """
        85.10Z 85.20Z 85.31Z 85.32Z 85.42Z 85.51Z 85.52Z 85.53Z 85.59A 85.59B 88.91A
    """,
    "subscriptions": """
        93.13Z 61.10Z 61.20Z 61.90Z
    """,
    "insurance": """
        65.11Z 65.12Z 66.22Z
    """,
    "housing": """
        35.13Z 35.14Z 35.22Z 35.23Z 36.00Z 68.20A 68.31Z 68.32A 43.21A 43.22A 43.22B
    """,
}


def _by_word(lists: dict[str, str]) -> dict[str, str]:
    return {word: category for category, words in lists.items() for word in words.split()}


_BY_FAMILY, _BY_KIND, _BY_NAF = _by_word(_FAMILIES), _by_word(_KINDS), _by_word(_NAF)
# Les genres et les familles d'Overture qui sont des commerces.
SHOP_KINDS = [kind for kind, category in _BY_KIND.items() if category != NOT_A_SHOP]
SHOP_FAMILIES = list(_BY_FAMILY)


def of_overture(kind: str, family: str | None) -> str:
    """Donne la catégorie d'un lieu d'Overture.

    Args:
        kind: Son genre précis (`taxonomy.primary`).
        family: Sa famille (`basic_category`).
    """
    return _BY_KIND.get(kind) or _BY_FAMILY.get(family or "", NOT_A_SHOP)


def of_naf(code: str) -> str:
    """Donne la catégorie d'un code du registre SIRENE.

    Args:
        code: Le code, comme « 56.10A ».
    """
    return _BY_NAF.get(code, NOT_A_SHOP)
