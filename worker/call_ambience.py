import json
import re
from pathlib import Path


_WORD = re.compile(r"[\w]+", re.UNICODE)
_WATER = {"dock", "docks", "harbor", "harbour", "waterfront", "canal", "lagoon", "fjord", "geirangerfjord", "bay", "reef", "ferry", "lake", "sound", "falls", "waterfall", "ocean", "coast", "coastal", "beach", "island", "maldives", "overwater", "nyhavn", "hallstatt", "santorini", "nido", "itsukushima", "torii", "jeju", "zanzibar", "quay"}
_DESERT = {"desert", "dune", "dunes", "wadi", "uluru", "sahara", "giza", "hegra", "petra", "uyuni"}
_NATURE = {"forest", "forests", "wood", "woods", "grove", "groves", "retreat", "rooftop", "mountain", "mountains", "mount", "everest", "kilimanjaro", "fuji", "bamboo", "serengeti", "wilderness", "monastery", "stonehenge", "atacama", "antarctica", "glacier", "glaciares", "canyon", "terraces", "hills", "komodo", "cappadocia", "northern", "aurora"} | _DESERT

# Small, restrained color tints that can be applied by the call renderer.
_LIGHTING = {
    "warm_indoor": {"tint": (1.0, 0.86, 0.70), "exposure": 0.92, "fog": 0.0},
    "daylight": {"tint": (0.91, 0.96, 1.0), "exposure": 1.0, "fog": 0.02},
    "desert_warm": {"tint": (1.0, 0.84, 0.65), "exposure": 1.04, "fog": 0.04},
    "watery_cool": {"tint": (0.72, 0.88, 1.0), "exposure": 0.96, "fog": 0.12},
    "rain_muted": {"tint": (0.76, 0.84, 0.91), "exposure": 0.82, "fog": 0.22},
    "moon_cool": {"tint": (0.68, 0.77, 1.0), "exposure": 0.72, "fog": 0.08},
}


def _tokens(value):
    return set(_WORD.findall(str(value or "").casefold()))


class CallAmbience:
    def __init__(self, root, asset_root=None):
        self.root = Path(root).resolve()
        self.asset_root = Path(asset_root or self.root / "assets" / "bestiary").resolve()
        self.package = json.loads((self.root / "packages/call-ambience.json").read_text(encoding="utf-8"))
        self.items = {x["id"]: x for x in self.package["items"]}
        if len(self.items) != len(self.package["items"]):
            raise ValueError("duplicate ambience id")

    def file(self, id):
        row = self.items.get(id)
        if row is None:
            raise LookupError("unknown ambience")
        relative = Path(row["path"])
        # Package paths are portable from the project, including custom art roots.
        if relative.parts[:2] == ("assets", "bestiary"):
            relative = Path(*relative.parts[2:])
        path = (self.asset_root / relative).resolve()
        if not path.is_relative_to(self.asset_root) or not path.is_file():
            raise LookupError("ambience unavailable")
        return path

    @staticmethod
    def _environment(scene_type, name_tokens):
        type_tokens = _tokens(scene_type)
        if "interior" in type_tokens:
            return True
        if "exterior" in type_tokens:
            return False
        # Some callers pass a manifest-like description instead of the exact enum.
        if "interior" in name_tokens:
            return True
        if "exterior" in name_tokens:
            return False
        return False

    @staticmethod
    def _lighting(tokens, interior):
        # Place names can express a clear visual identity; never infer local time
        # from a real-world city, landmark, or its current clock.
        if tokens & {"rain", "rainy", "storm", "stormy"}:
            profile, night = "rain_muted", False
        elif tokens & {"observatory", "aurora", "moon", "moonlight", "night", "northern"}:
            profile, night = "moon_cool", True
        elif tokens & _DESERT:
            profile, night = "desert_warm", False
        elif tokens & (_WATER | {"icehotel", "glacier", "glaciares", "antarctica"}):
            profile, night = "watery_cool", False
        elif interior:
            profile, night = "warm_indoor", False
        else:
            profile, night = "daylight", False
        values = _LIGHTING[profile]
        return {
            "profile": profile,
            "tint": list(values["tint"]),
            "exposure": values["exposure"],
            "fog": values["fog"],
            "interior": bool(interior),
            "night": bool(night),
        }

    @staticmethod
    def _ambience_id(tokens, interior):
        # Order specific places before weather and broad urban descriptions so
        # "rainy docks" stays waterfront ambience and Airport never becomes port.
        if tokens & _WATER:
            return "docks"
        if not interior and tokens & _NATURE:
            return "wind"
        if tokens & {"rain", "rainy", "storm", "stormy"}:
            return "rain"
        if tokens & {"cafe", "café", "coffee", "restaurant", "hotel", "airport", "station", "market", "bazaar", "hawker"}:
            return "cafe"
        if tokens & {"elevator", "lift"}:
            return "elevator"
        if not interior and tokens & {"city", "street", "urban", "square", "district", "parliament", "capitol", "government"}:
            return "city"
        # The existing cafe bed is low-volume and reads as restrained indoor
        # activity; it avoids imposing street noise or elevator music on temples,
        # monasteries, hotels, and civic interiors.
        if interior:
            return "cafe"
        return "city"

    def select(self, scene_name, scene_type=""):
        name_tokens = _tokens(scene_name)
        context_tokens = name_tokens | _tokens(scene_type)
        interior = self._environment(scene_type, name_tokens)
        id = self._ambience_id(context_tokens, interior) or self.package.get("default")
        if not id:
            return {}
        row = self.items[id]
        self.file(id)
        return {
            "id": id,
            "url": "/v1/character-call/ambience/" + id,
            "volume": row.get("volume", 0.1),
            "duck_volume": row.get("duck_volume", 0.025),
            "loop": row.get("loop", True),
            "lighting": self._lighting(context_tokens, interior),
        }

    def cue(self, id):
        if id not in self.package.get("cues", []):
            raise LookupError("unknown cue")
        self.file(id)
        return {"id": id, "url": "/v1/character-call/ambience/" + id, "volume": self.items[id].get("volume", 0.1), "loop": False}
