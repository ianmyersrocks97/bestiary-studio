"""Create ranked 37-character suggestions and reverse fits for every registered location.

The package stores scene_id values, the same IDs accepted by art_runtime.activate_scene.
No source art or source manifest is written by this preparation step.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ASSET_ROOT = ROOT / "assets" / "bestiary"
OUT_PATH = ROOT / "packages" / "character-locations.json"

# Exact registered scene names, selected from existing location manifests only.
# The reviewed Big Ben and Jewel Changi scene variants are preferred when used.
ASSIGNMENTS = {
    "P-002": (["Paranal Observatory, Atacama","Burj Khalifa, Dubai","Great Wall of China"], "The fictional alien's moon-annexation and premium-branding pitch fits an observatory, a trophy tower, and an exaggerated territorial boundary."),
    "P-001": (["Capitol Hill, Washington, DC","TWA Hotel at JFK, New York","Burj Khalifa, Dubai"], "Campaign spectacle, hotel-bar boasting, and conspicuous luxury fit President Trumpet."),
    "P-003": (["Forbidden City","Great Wall of China","Temple of Heaven"], "Chinese imperial and state-power imagery supports the central-control satire."),
    "P-004": (["Edinburgh Castle","Forbidden City","Himeji Castle"], "Fortified seats of authority are visual substitutes for the prison-state persona; no Russian home location is supplied."),
    "P-005": (["Palace of Versailles", "Neuschwanstein Castle", "Edinburgh Castle"], "Royal palaces and castles fit King John Boom’s theatrical monarchy."),
    "P-006": (["Paranal Observatory, Atacama","Forbidden City","Jewel Changi Airport"], "Launch imagery, controlled ceremony, and futuristic travel fit the rocket ruler; the catalog has no Pyongyang scene."),
    "P-007": (["Dome of the Rock, Jerusalem","Wadi Rum, Jordan","London Parliamentary Office"], "Jerusalem provides regional context, desert terrain a security backdrop, and a parliamentary office a diplomatic visit."),
    "P-008": (["Capitol Hill, Washington, DC","London Parliamentary Office","Big Ben / Palace of Westminster"], "A U.S. political base comes first, followed by institutional and diplomatic settings."),
    "P-009": (["Capitol Hill, Washington, DC","London Parliamentary Office","Parisian Sidewalk Cafe - Paris"], "Government work, a diplomatic office, and a public-facing cafe fit the polished political-brand persona."),
    "P-011": (["Paranal Observatory, Atacama","CERN campus, Geneva area","Jewel Changi Airport"], "Space, science, and futuristic travel support the launch-and-technology satire."),
    "P-016": (["London Parliamentary Office","Big Ben / Palace of Westminster","Budapest Parliament"], "Meeting rooms and parliaments fit a negotiator seeking institutional compromise."),
    "P-017": (["Red Fort, Delhi", "Amber Fort, Jaipur", "Taj Mahal"], "Delhi and Jaipur landmarks ground the Saffron Strategist in Indian political history."),
    "P-018": (["Hagia Sophia, Istanbul","Pera Palace, Istanbul","Alhambra, Granada"], "Istanbul's monumental and courtly settings come first; the Alhambra supplies a historical court backdrop."),
    "P-019": (["TWA Hotel at JFK, New York","Capitol Hill, Washington, DC","Panama Canal, Gatun locks setting"], "An airport arrival point, federal politics, and controlled transit support border-enforcement satire."),
    "P-020": (["Capitol Hill, Washington, DC","London Parliamentary Office","Big Ben / Palace of Westminster"], "A U.S. legislative base and parliamentary interiors fit procedural obstruction."),
    "P-021": (["Capitol Hill, Washington, DC","London Parliamentary Office","Budapest Parliament"], "Legislative offices fit district-map bargaining."),
    "P-022": (["London Parliamentary Office","Capitol Hill, Washington, DC","Pera Palace, Istanbul"], "Private political meetings, access to legislators, and donor-hotel networking fit influence brokering."),
    "P-023": (["Capitol Hill, Washington, DC","Brandenburg Gate, Berlin","Big Ben / Palace of Westminster"], "A national political stage and grand civic monuments fit patriotic pageantry."),
    "P-028": (["Capitol Hill, Washington, DC","London Parliamentary Office","Big Ben / Palace of Westminster"], "Budget negotiations belong primarily in legislative and committee settings."),
    "P-029": (["Capitol Hill, Washington, DC", "Burj Khalifa, Dubai", "Pera Palace, Istanbul"], "A legislature, a conspicuous tower, and a finance-era hotel frame the deficit dragon’s grand borrowing."),
    "P-030": (["Capitol Hill, Washington, DC","Prague Old Town Square","London Parliamentary Office"], "Government briefings, a public crowd, and committee meetings fit polling and confident predictions."),
    "P-038": (["London Parliamentary Office","Capitol Hill, Washington, DC","Dome of the Rock, Jerusalem"], "Political approval-seeking and foreign-policy lobbying drive these choices; Jerusalem provides regional context."),
    "P-039": (["Dome of the Rock, Jerusalem","Capitol Hill, Washington, DC","London Parliamentary Office"], "Jerusalem's city context and procurement or diplomatic meetings fit the defense-budget persona."),
    "P-073": (["St. Peter’s Basilica","London Parliamentary Office","Colosseum, Rome"], "The Vatican comes first, followed by political access and nearby Roman ceremony."),
    "P-118": (["Ryman Auditorium vicinity, Nashville","St. Peter’s Basilica","Pera Palace, Istanbul"], "A performance-pulpit setting, religious spectacle, and a donor hotel fit monetized preaching."),
    "R-001": (["St. Peter’s Basilica","Meteora, Thessaly","Colosseum, Rome"], "Papal ceremony, a monastery, and Rome support the prophetess's institutional pageantry."),
    "R-005": (["Tiger’s Nest Monastery, Bhutan", "Borobudur Temple", "Bagan"], "Monasteries and temple complexes suit Guru Gullible’s spiritual-tourism setting."),
    "R-006": (["Pera Palace, Istanbul","Parisian Sidewalk Cafe - Paris","London Parliamentary Office"], "Discreet hotel and cafe meetings, then political access, suit polished persuasion."),
    "R-007": (["Stonehenge", "Northern Lights, Iceland", "Wadi Rum, Jordan"], "Ancient stones, an uncanny sky, and desert nightscapes fit doomsday prophecy."),
    "R-008": (["Ryman Auditorium vicinity, Nashville","St. Peter’s Basilica","Stonehenge"], "A sermon-friendly performance venue, religious spectacle, and ominous stones fit end-times preaching."),
    "R-009": (["Meteora, Thessaly","St. Peter’s Basilica","Tiger’s Nest Monastery, Bhutan"], "Enclosed religious institutions suit the fictional conditioning theme; alternate traditions are theatrical substitutes."),
    "R-010": (["Great Pyramids of Giza", "St. Peter’s Basilica", "Mount Everest / Sagarmatha"], "Pyramids, a basilica, and a towering peak serve Messiah Maximus’s grand claims."),
    "R-012": (["Pera Palace, Istanbul","Dome of the Rock, Jerusalem","London Parliamentary Office"], "Donor meetings, Jerusalem city context, and committee access fit fundraising; no synagogue interior is supplied."),
    "R-014": (["London Parliamentary Office","Capitol Hill, Washington, DC","St. Peter’s Basilica"], "The Holy Lobbyist belongs at the intersection of legislative access and religious institutions."),
    "R-015": (["Maldives overwater bungalows", "Burj Khalifa, Dubai", "Palace of Versailles"], "Luxury resorts, a showpiece tower, and a royal palace fit Guru Goldfinger’s indulgence."),
    "R-016": (["Jewel Changi Airport","Maldives overwater bungalows","TWA Hotel at JFK, New York"], "Premium travel hubs, a luxury retreat, and a designer airport hotel fit the wellness brand."),
    "R-019": (["Georgian Spa Hotel Room - Bath","Arashiyama Bamboo Grove, Kyoto","Lake Louise, Banff National Park"], "A spa room and tranquil nature backdrops fit wellness merchandising."),
}

# Every place is explicitly grouped; there is no silent keyword fallback.
LOCATION_GROUPS = [
    ("legislature", "Legislatures and committee rooms", ["P-020","P-016","R-014"],
     ["Big Ben / Palace of Westminster","London Parliamentary Office","Budapest Parliament","Capitol Hill, Washington, DC"]),
    ("palace", "Royal courts and state ceremony", ["P-005","P-018","P-003"],
     ["Forbidden City","Palace of Versailles","Grand Palace, Bangkok","Gyeongbokgung Palace, Seoul","Neuschwanstein Castle"]),
    ("fortress", "Fortresses and territorial power", ["P-004","P-005","P-023"],
     ["Great Wall of China","Cape Coast Castle, Ghana","Edinburgh Castle","Himeji Castle","Himeji","Castle Quay Walk - Conwy","Dubrovnik Old Town","Aït-Ben-Haddou"]),
    ("india", "Indian civic and ceremonial landmarks", ["P-017","R-005","P-030"],
     ["Red Fort, Delhi","Amber Fort, Jaipur","Taj Mahal","Agra, Taj Mahal view","Gateway of India, Mumbai","Hampi","Ajanta Caves"]),
    ("istanbul", "Courtly and diplomatic heritage", ["P-018","R-006","P-005"],
     ["Hagia Sophia, Istanbul","Alhambra, Granada","Sheikh Zayed Grand Mosque, Abu Dhabi","Badshahi Mosque, Lahore","Naqsh-e Jahan Square, Isfahan","Registan Square, Samarkand","Registan, Samarkand","Persepolis"]),
    ("jerusalem", "Jerusalem and regional diplomacy", ["P-007","P-039","R-012"],
     ["Dome of the Rock, Jerusalem"]),
    ("christian", "Religious ceremony and cloistered authority", ["R-001","P-073","R-009"],
     ["St. Peter’s Basilica","Meteora, Thessaly","Sagrada Família, Barcelona"]),
    ("temple", "Pilgrimage and spiritual tourism", ["R-005","R-009","R-019"],
     ["Tiger’s Nest Monastery, Bhutan","Borobudur Temple","Bagan","Angkor Wat","Prambanan","Temple of Heaven","Fushimi Inari Shrine, Kyoto","Temple of the Tooth, Kandy","Wat Arun, Bangkok","Itsukushima","Itsukushima Floating Torii","Kyoto Temple Approach - Kyoto","Luang Prabang","Djenné Great Mosque"]),
    ("ancient", "Ancient ruins and grand prophecy", ["R-010","R-007","R-008"],
     ["Great Pyramids of Giza","Giza plateau, Cairo region","Stonehenge","Abu Simbel","Karnak Temple, Luxor","Petra, Jordan","Petra, Wadi Musa","Hegra, Saudi Arabia","Ephesus Library of Celsus","Acropolis, Athens","Colosseum, Rome","Sigiriya Rock Fortress"]),
    ("science", "Science, space and technological spectacle", ["P-011","P-006","P-002"],
     ["Paranal Observatory, Atacama","CERN campus, Geneva area","Seattle Center vicinity, Washington","Taipei 101"]),
    ("airport", "Airports and controlled international travel", ["R-016","P-019","P-011"],
     ["Jewel Changi Airport","TWA Hotel at JFK, New York"]),
    ("luxury", "Luxury, donor networking and premium retreat", ["R-015","R-016","R-006"],
     ["Burj Khalifa, Dubai","Maldives overwater bungalows","Pera Palace, Istanbul","St Pancras hotel, London","Chateau Frontenac, Quebec City","Botafogo bay-facing guestroom, Rio de Janeiro","ICEHOTEL Winter, Jukkasjarvi","Santorini, Greece"]),
    ("spa", "Wellness treatments and secluded rest", ["R-019","R-016","R-005"],
     ["Georgian Spa Hotel Room - Bath","Arashiyama Bamboo Grove, Kyoto","Ha Long Bay boat cabin"]),
    ("performance", "Performance, sermons and publicity", ["P-118","R-008","P-009"],
     ["Ryman Auditorium vicinity, Nashville","Sydney Opera House","Eiffel Tower"]),
    ("civic", "Civic spectacle and public opinion", ["P-023","P-030","P-009"],
     ["Brandenburg Gate, Berlin","Genghis Khan Equestrian Statue, Mongolia","Hiroshima Peace Memorial","Gorée Island, Senegal"]),
    ("public_meeting", "Public conversations and crowd canvassing", ["P-030","R-006","P-009"],
     ["Parisian Sidewalk Cafe - Paris","Prague Old Town Square","Kraków Main Market Square","Jemaa el-Fnaa, Marrakesh","Historic Bazaar of Tabriz","Singapore neighbourhood hawker centre","Old Town Close - Edinburgh","George Town, Penang","Vigan heritage district","Antigua Guatemala","Arequipa historic center","Quito historic center","Old Havana","Zanzibar Stone Town","Willemstad","Chefchaouen Blue City"]),
    ("transit", "Bridges, transport and negotiated connections", ["P-016","P-019","P-028"],
     ["Panama Canal, Gatun locks setting","Charles Bridge, Prague","Sydney Harbour Bridge","Bridge Engineers Workroom - Ironbridge Gorge","Denver Union Station, Colorado","Melbourne Flinders Street Station","Star Ferry passenger cabin, Hong Kong","Belém Tower, Lisbon"]),
    ("waterfront", "Urban waterfront meetings and leisure", ["P-009","R-006","R-016"],
     ["Toronto waterfront, Ontario","Hobart waterfront, Tasmania","Saint Anthony Falls district, Minneapolis","Venice Grand Canal","Venice lagoon city","Amsterdam Canal Ring","Canal Ring, Amsterdam","Nyhavn, Copenhagen","Hallstatt"]),
    ("ominous", "Extreme landscapes and apocalyptic spectacle", ["R-007","R-008","R-010"],
     ["Northern Lights, Iceland","Wadi Rum, Jordan","Carlsbad Caverns, New Mexico","Namib Desert dunes","Uluru","Salar de Uyuni edge","Mount Everest / Sagarmatha","Mount Kilimanjaro","Grand Canyon South Rim, Arizona","Los Glaciares National Park","Cappadocia hot-air-balloon landscape","Goreme, Cappadocia"]),
    ("retreat", "Scenic retreats and wellness excursions", ["R-019","R-005","R-016"],
     ["Lake Louise, Banff National Park","Great Barrier Reef","El Nido, Palawan","Bali rice terraces","Banaue / Batad Rice Terraces","Hungduan, Ifugao","Fujisan lake region","Mount Fuji","Huangshan Mountains","Zhangjiajie National Forest Park","Geirangerfjord, Norway","Milford Sound","Ha Long Bay shore","Chocolate Hills, Bohol","Jeju Island / Seongsan Ilchulbong","Komodo National Park","Serengeti National Park","Table Mountain, Cape Town","Twelve Apostles, Great Ocean Road","Victoria Falls"]),
]

# Reviewed native scene IDs; all other scene variants remain source-backed drafts.
PREFERRED_SCENE_IDS = {
    ("Big Ben / Palace of Westminster", "scene_36348729fdc2"),
    ("Jewel Changi Airport", "scene_52db70f90d78"),
}


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_location_manifests(asset_root: Path) -> tuple[dict[str, dict], list[tuple[Path, str]]]:
    by_scene: dict[str, dict] = {}
    source_files: list[tuple[Path, str]] = []
    paths = sorted((asset_root / "locations").glob("*/manifest.json"))
    if len(paths) != 266:
        raise ValueError(f"expected 266 registered location manifests, found {len(paths)}")
    for path in paths:
        manifest = json.loads(path.read_text(encoding="utf-8"))
        scene_id, name = manifest.get("scene_id"), manifest.get("name")
        if not scene_id or not name or scene_id in by_scene:
            raise ValueError(f"invalid or duplicate scene registration in {path}")
        if path.parent.name != scene_id:
            raise ValueError(f"manifest directory and scene_id differ: {path}")
        by_scene[scene_id] = manifest
        for layer in manifest.get("layers", []):
            source = layer.get("source", {})
            relative, expected = source.get("path"), source.get("sha256")
            if not relative or not expected:
                continue
            full = (asset_root / relative).resolve()
            if not full.is_relative_to(asset_root.resolve()):
                raise ValueError(f"source path escapes asset root: {relative}")
            if not full.is_file():
                raise FileNotFoundError(full)
            actual = file_sha256(full)
            if actual != expected:
                raise ValueError(f"location source hash mismatch: {relative}")
            source_files.append((full, actual))
    return by_scene, source_files


def build_package(root: Path = ROOT) -> dict:
    callers = []
    for filename in ("character-calls.json", "featured-calls.json"):
        callers.extend(json.loads((root / "packages" / filename).read_text(encoding="utf-8"))["characters"])
    callers.sort(key=lambda c: c["canonical_id"])
    ids = [row["canonical_id"] for row in callers]
    if len(ids) != 37 or len(set(ids)) != 37 or set(ids) != set(ASSIGNMENTS):
        raise ValueError("location assignments must cover exactly the 37 registered callers")

    asset_root = (root / "assets" / "bestiary").resolve()
    locations, sources_before = load_location_manifests(asset_root)
    by_name = {}
    for scene_id, manifest in locations.items():
        by_name.setdefault(manifest["name"], []).append(scene_id)
    preferred = dict(PREFERRED_SCENE_IDS)
    for name, scene_ids in by_name.items():
        scene_ids.sort()
        preferred.setdefault(name, scene_ids[0])
        if preferred[name] not in scene_ids:
            raise ValueError(f"preferred scene registration mismatch: {name}")

    groups = {}
    for key, label, group_callers, names in LOCATION_GROUPS:
        if len(set(group_callers)) != 3 or not set(group_callers) <= set(ids):
            raise ValueError(f"invalid caller group: {key}")
        for name in names:
            if name in groups:
                raise ValueError(f"duplicate location group: {name}")
            groups[name] = (key, label, group_callers)
    if set(groups) != set(by_name):
        raise ValueError(f"location coverage differs: missing={sorted(set(by_name)-set(groups))}, unknown={sorted(set(groups)-set(by_name))}")

    characters, scores = {}, {name: {} for name in by_name}
    for name, (_, label, group_callers) in groups.items():
        for cid, score in zip(group_callers, (55, 40, 25)):
            scores[name][cid] = {"score": score, "reason": f"Thematic staging fit: {label.lower()}."}
    for caller in callers:
        cid = caller["canonical_id"]
        names, reason = ASSIGNMENTS[cid]
        if len(names) != 3 or len(set(names)) != 3 or not set(names) <= set(by_name):
            raise ValueError(f"{cid} must have three distinct registered location choices")
        characters[cid] = {"name": caller["name"], "character_id": caller["character_id"],
                           "location_ids": [preferred[name] for name in names],
                           "weights": [6, 3, 1], "reason": reason}
        for name, score in zip(names, (100, 85, 70)):
            scores[name][cid] = {"score": score, "reason": reason}

    reverse = {}
    for sid, scene in locations.items():
        name = scene["name"]
        key, label, _ = groups[name]
        reverse[sid] = {"name": name, "group": key, "reason": label,
                        "preferred_scene_id": preferred[name],
                        "callers": [{"canonical_id": cid, "name": characters[cid]["name"], **fit}
                                    for cid, fit in sorted(scores[name].items(), key=lambda item: (-item[1]["score"], item[0]))]}
    if any(file_sha256(path) != expected for path, expected in sources_before):
        raise RuntimeError("source location art changed during package generation")
    return {"schema_version": 1, "defaults": {"selection": "assigned_weighted"},
            "counts": {"characters": len(characters), "locations": len(by_name), "scene_versions": len(locations)},
            "interpretation": "Fictional staging likelihoods, not observed travel or real-world probabilities. Relative caller location weights 6:3:1 are renormalized when scenes are unavailable. Reverse scores rank narrative fit.",
            "characters": characters, "locations": reverse}


def main() -> None:
    package = build_package(ROOT)
    OUT_PATH.write_text(json.dumps(package, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(package["counts"]))


if __name__ == "__main__":
    main()
