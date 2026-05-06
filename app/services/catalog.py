import json
from pathlib import Path

from app.domain.candidate import Candidate
from app.domain.trait import TraitDefinition, TraitType


# ---------------------------------------------------------------------------
# Character Catalog
# ---------------------------------------------------------------------------

class CharacterCatalog:
    def __init__(self, data_path: str) -> None:
        raw = json.loads(Path(data_path).read_text(encoding="utf-8"))
        self._characters: dict[str, Candidate] = {
            item["id"]: Candidate(
                candidate_id=item["id"],
                display_name=item.get("name", ""),
                image_path=item.get("image", ""),
                traits=item.get("traits", {}),
            )
            for item in raw
        }

    def get_all_characters(self) -> list[Candidate]:
        return [self._characters[k] for k in sorted(self._characters)]

    def get_character_by_id(self, char_id: str) -> Candidate | None:
        return self._characters.get(char_id)

    @property
    def character_ids(self) -> list[str]:
        return sorted(self._characters.keys())


# ---------------------------------------------------------------------------
# Trait Catalog
# ---------------------------------------------------------------------------

class TraitCatalog:
    def __init__(self) -> None:
        self._traits: dict[str, TraitDefinition] = _initialize_traits()

    def get_all_traits(self) -> list[TraitDefinition]:
        return [self._traits[k] for k in sorted(self._traits)]

    def get_trait_by_id(self, question_id: str) -> TraitDefinition | None:
        return self._traits.get(question_id)

    def get_trait_by_key(self, trait_key: str) -> TraitDefinition | None:
        return next((t for t in self._traits.values() if t.trait_key == trait_key), None)


def _t(qid: str, key: str, question: str, type_: TraitType, values: list[str] | None = None) -> TraitDefinition:
    return TraitDefinition(question_id=qid, trait_key=key, question=question, type=type_, values=values or [])


def _initialize_traits() -> dict[str, TraitDefinition]:
    B = TraitType.BOOLEAN
    E = TraitType.ENUM
    return {
        # A) Appearance
        "T01": _t("T01", "hair_color", "Hair color?", E, ["black", "brown", "blonde", "red"]),
        "T02": _t("T02", "hair_length", "Hair length?", E, ["short", "medium", "long"]),
        "T03": _t("T03", "eye_color", "Eye color?", E, ["brown", "blue", "green", "gray"]),
        "T04": _t("T04", "wears_glasses", "Wearing glasses?", B),
        "T05": _t("T05", "has_beard", "Has beard?", B),
        "T06": _t("T06", "has_moustache", "Has moustache?", B),
        "T07": _t("T07", "has_freckles", "Has freckles?", B),
        "T08": _t("T08", "has_dimples", "Has dimples?", B),
        "T09": _t("T09", "skin_tone", "Skin tone category?", E, ["A", "B", "C", "D"]),
        "T10": _t("T10", "face_shape", "Face shape?", E, ["oval", "round", "square", "heart"]),
        "T11": _t("T11", "eyebrow_style", "Eyebrow style?", E, ["straight", "arched", "thick", "thin"]),
        "T12": _t("T12", "smile", "Smiling in photo?", B),
        # B) Clothing
        "T13": _t("T13", "top_color", "Top color?", E, ["black", "white", "blue", "green", "red", "gray"]),
        "T14": _t("T14", "wears_hoodie", "Wearing hoodie?", B),
        "T15": _t("T15", "wears_jacket", "Wearing jacket?", B),
        "T16": _t("T16", "wears_shirt_collar", "Collar visible?", B),
        "T17": _t("T17", "bottom_type", "Bottom type?", E, ["jeans", "chinos", "shorts", "skirt"]),
        "T18": _t("T18", "shoe_type", "Shoe type?", E, ["trainers", "boots", "formal", "sandals"]),
        "T19": _t("T19", "hat_type", "Wearing a hat?", E, ["none", "cap", "beanie"]),
        "T20": _t("T20", "pattern", "Clothing pattern?", E, ["plain", "striped", "checked"]),
        "T21": _t("T21", "primary_style", "Style?", E, ["casual", "sporty", "smart", "alt"]),
        "T22": _t("T22", "wears_uniform", "Wearing uniform?", B),
        # C) Accessories
        "T23": _t("T23", "wears_watch", "Wearing watch?", B),
        "T24": _t("T24", "wears_ring", "Wearing ring?", B),
        "T25": _t("T25", "wears_necklace", "Wearing necklace?", B),
        "T26": _t("T26", "wears_earrings", "Wearing earrings?", B),
        "T27": _t("T27", "carries_backpack", "Has backpack?", B),
        "T28": _t("T28", "carries_laptop", "Has laptop?", B),
        "T29": _t("T29", "phone_os", "Phone OS?", E, ["iOS", "Android", "other"]),
        "T30": _t("T30", "headphone_type", "Headphones?", E, ["none", "in_ear", "over_ear"]),
        # D) Academic
        "T31": _t("T31", "year_group", "Year group?", E, ["1", "2", "3", "4"]),
        "T32": _t("T32", "faculty", "Faculty?", E, ["Eng", "Sci", "Biz", "Arts"]),
        "T33": _t("T33", "timetable_morning", "Has morning class today?", B),
        "T34": _t("T34", "lab_user", "Has a lab module?", B),
        "T35": _t("T35", "group_project", "In a group project?", B),
        "T36": _t("T36", "preferred_editor", "Preferred editor?", E, ["VSCode", "IntelliJ", "Vim", "Other"]),
        "T37": _t("T37", "os_primary", "Primary OS?", E, ["Windows", "macOS", "Linux"]),
        "T38": _t("T38", "attends_society", "In a society?", B),
        "T39": _t("T39", "commute_type", "Commute type?", E, ["walk", "bike", "bus", "train", "car"]),
        "T40": _t("T40", "library_frequency", "Library use?", E, ["low", "medium", "high"]),
        "T41": _t("T41", "caffeine", "Drinks caffeine?", B),
        "T42": _t("T42", "part_time_job", "Has part-time job?", B),
        # E) Tech
        "T43": _t("T43", "favorite_language", "Favorite language?", E, ["Python", "JS", "Java", "C#", "Other"]),
        "T44": _t("T44", "git_user", "Uses git daily?", B),
        "T45": _t("T45", "cloud_interest", "Interested in cloud?", B),
        "T46": _t("T46", "ai_interest", "Interested in AI?", B),
        "T47": _t("T47", "gaming", "Plays games weekly?", B),
        "T48": _t("T48", "keyboard_layout", "Keyboard layout?", E, ["QWERTY", "AZERTY", "Other"]),
        "T49": _t("T49", "two_factor", "Uses 2FA?", B),
        "T50": _t("T50", "password_manager", "Uses password manager?", B),
        # F) Lifestyle
        "T51": _t("T51", "sport", "Plays a sport?", B),
        "T52": _t("T52", "music_genre", "Music genre?", E, ["pop", "rock", "hiphop", "jazz", "edm", "other"]),
        "T53": _t("T53", "food_pref", "Food preference?", E, ["veg", "nonveg", "vegan", "other"]),
        "T54": _t("T54", "sleep_pattern", "Sleep pattern?", E, ["early", "normal", "nightowl"]),
        "T55": _t("T55", "pet_person", "Likes pets?", B),
        "T56": _t("T56", "coffee_order", "Coffee order?", E, ["latte", "americano", "tea", "none"]),
        "T57": _t("T57", "weekend_style", "Weekend style?", E, ["chill", "study", "outdoors", "work"]),
        "T58": _t("T58", "travel", "Traveled this year?", B),
        "T59": _t("T59", "reading", "Reads books monthly?", B),
        "T60": _t("T60", "social_media", "Uses social daily?", B),
        # G) Security
        "T61": _t("T61", "training_provider", "Training provider?", E, ["A", "B", "C", "D"]),
        "T62": _t("T62", "id_verified", "Identity verified?", B),
        "T63": _t("T63", "eligibility", "Eligible for withdrawal?", B),
        "T64": _t("T64", "risk_band", "Risk band?", E, ["low", "medium", "high"]),
    }
