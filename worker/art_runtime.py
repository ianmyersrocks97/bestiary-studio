from __future__ import annotations

import math
import copy
from contextlib import contextmanager
import json
import os
import threading
import time
import uuid
from dataclasses import dataclass, field, asdict
from pathlib import Path
from PIL import Image
from location_manager import LocationManager
from art_segmentation import segment_sheet
from art_rig import load_rigs, save_rig
from typing import Any, Literal

from art_catalog import (
    Catalog,
    AssetEntry,
    SceneEntry,
    PackageInfo,
    load_catalog,
    verify_catalog,
    import_packages,
    SCENE_SECTIONS,
)
from art_derivatives import (
    prepare_derivative,
    load_derivatives,
    resolve_artifact,
    import_custom_source,
    _load_custom_catalog,
    _MAX_FILE_BYTES,
    _validate_safe_rel,
    _sha256_file,
)

MAX_ASSET_FILE_BYTES = 16 * 1024 * 1024


@dataclass
class RuntimeCharacter:
    character_id: str
    name: str
    canonical_id: str
    source_id: str
    artifact_id: str
    body_url: str
    source_package: str
    source_filename: str
    limitations: str = "single view, no fabricated mouth/eyes/hidden anatomy"
    persona: str = ""


@dataclass
class RuntimeSceneLayer:
    section: str
    artifact_id: str
    url: str
    x: float
    y: float
    w: float
    h: float
    travel: float
    treatment: str = "behind_character"


@dataclass
class RuntimeScene:
    scene_id: str
    name: str
    canonical_id: str
    source_id: str
    layers: list[RuntimeSceneLayer]
    foreground: list[dict] = field(default_factory=list)
    environment: str = ""


@dataclass
class ArtRuntimeConfig:
    asset_dir: str
    source_mode: bool = False


@dataclass
class ArtRuntimeState:
    config: ArtRuntimeConfig
    characters: list[RuntimeCharacter] = field(default_factory=list)
    scene: RuntimeScene | None = None
    source_mode: bool = False
    version: int = 1


class ArtRuntime:
    """Source identities, reviewed preparation, and the existing call engine share one registry."""
    def __init__(self, engine_root: Path, data_dir: Path):
        self.engine_root, self.data_dir = Path(engine_root).resolve(), Path(data_dir).resolve()
        self.runtime_file = self.data_dir / "art" / "runtime.json"
        self._lock, self._job_lock = threading.RLock(), threading.RLock()
        self._engine = None
        self._asset_root = None
        self._catalog = None
        self._catalog_mtime = None
        self._rig_cache_lock = threading.Lock()
        self._rig_cache_key = None
        self._rig_cache = ([], "")
        self._state = ArtRuntimeState(config=ArtRuntimeConfig(asset_dir=""))
        self._locations = None
        self._location_ids = set()
        self._scenes: dict[str, RuntimeScene] = {}
        self._valid_callers: dict[str, dict] = {}
        self._valid_scenes: dict[str, RuntimeScene] = {}
        self._issues: list[str] = []
        self._load_error = ""
        self._job_running = False
        self._job = {"status": "idle", "progress": 0, "message": "", "error": ""}
        self._load_persisted()

    @contextmanager
    def _guard(self):
        if self._engine:
            with self._engine.lock, self._lock:
                yield
        else:
            with self._lock:
                yield

    def _get_asset_root(self) -> Path:
        if self._asset_root is None:
            configured = self._state.config.asset_dir or os.environ.get("BESTIARY_ASSET_DIR")
            self._asset_root = Path(configured).resolve() if configured else self.engine_root / "assets" / "bestiary"
        return self._asset_root

    def _load_catalog_if_needed(self) -> Catalog:
        path = self._get_asset_root() / "catalog.json"
        if not path.exists():
            return Catalog()
        signature = (str(path), path.stat().st_mtime_ns, path.stat().st_size)
        if signature != self._catalog_mtime:
            raw = load_catalog(self._get_asset_root())
            self._catalog = Catalog(schema_version=raw.get("schema_version", 1),
                assets=[AssetEntry(**a) for a in raw.get("assets", [])],
                scenes=[SceneEntry(**s) for s in raw.get("scenes", [])],
                packages=[PackageInfo(**p) for p in raw.get("packages", [])], metadata=raw.get("metadata", {}))
            self._catalog_mtime = signature
        return self._catalog

    @staticmethod
    def _scene_record(data: dict) -> RuntimeScene:
        return RuntimeScene(scene_id=data["scene_id"], name=data["name"], canonical_id=data["canonical_id"],
            source_id=data["source_id"], layers=[RuntimeSceneLayer(**layer) for layer in data["layers"]], foreground=data.get("foreground", []), environment=data.get("environment", ""))

    def _load_persisted(self):
        if not self.runtime_file.exists():
            return
        try:
            data = json.loads(self.runtime_file.read_text(encoding="utf-8"))
            config = data["config"]
            if not isinstance(config.get("asset_dir", ""), str) or type(config.get("source_mode", False)) is not bool:
                raise ValueError("invalid runtime configuration")
            state = ArtRuntimeState(config=ArtRuntimeConfig(**config))
            state.source_mode = state.config.source_mode
            state.characters = [RuntimeCharacter(**c) for c in data.get("characters", [])]
            state.scene = self._scene_record(data["scene"]) if data.get("scene") else None
            scenes = {s["scene_id"]: self._scene_record(s) for s in data.get("prepared_scenes", [])}
            if state.scene and not (Path(config.get("asset_dir") or os.environ.get("BESTIARY_ASSET_DIR") or self.engine_root / "assets" / "bestiary") / "locations" / state.scene.scene_id / "manifest.json").exists():
                scenes.setdefault(state.scene.scene_id, state.scene)
            self._state, self._scenes = state, scenes
        except Exception as error:
            # Leave the file intact and fail closed instead of restoring unrelated art.
            self._load_error = f"Runtime registry could not be read: {error}"
            self._state.source_mode = True

    def _persist(self):
        if self._load_error:
            raise ValueError(self._load_error)
        self.runtime_file.parent.mkdir(parents=True, exist_ok=True)
        data = {"version": 2, "config": asdict(self._state.config),
            "characters": [asdict(c) for c in self._state.characters],
            "scene": asdict(self._state.scene) if self._state.scene else None,
            "prepared_scenes": [asdict(s) for s in self._scenes.values()]}
        temporary = self.runtime_file.with_name(f".{uuid.uuid4().hex}.tmp")
        temporary.write_text(json.dumps(data, ensure_ascii=False, allow_nan=False), encoding="utf-8")
        # Windows scanners can briefly hold a freshly written registry open.
        for attempt in range(6):
            try:
                temporary.replace(self.runtime_file)
                break
            except PermissionError:
                if attempt == 5:
                    raise
                time.sleep(.02 * 2 ** attempt)

    def _assets(self) -> dict[str, dict]:
        assets = {a.asset_id: asdict(a) for a in self._load_catalog_if_needed().assets}
        assets.update({a["asset_id"]: a for a in _load_custom_catalog(self._get_asset_root()).get("assets", [])})
        return assets

    def _derivative(self, derivative_id: str, kind: str, transparent=False, expected_source=None) -> tuple[dict, dict]:
        derivative = next((d for d in load_derivatives(self._get_asset_root()) if d.get("derivative_id") == derivative_id), None)
        if not derivative:
            raise KeyError(f"Derivative not found: {derivative_id}")
        if expected_source is not None and derivative.get("source_asset_id") != expected_source:
            raise ValueError("Override derivative must map to source asset for its section")
        source = self._assets().get(derivative.get("source_asset_id"))
        if source is None:
            raise ValueError("Derivative source is not in the catalog")
        for key in ("canonical_id", "display_name", "source_id", "source_package", "source_filename"):
            if source.get(key) != derivative.get(key):
                raise ValueError(f"Derivative {key} does not match its indexed source")
        if derivative.get("kind") != kind or derivative.get("source_sha256") != source["sha256"]:
            raise ValueError("Derivative kind or source hash is invalid")
        resolve_artifact(self._get_asset_root(), source["asset_id"])
        path = resolve_artifact(self._get_asset_root(), derivative_id)
        with Image.open(path) as image:
            alpha = image.convert("RGBA").getchannel("A")
            count = alpha.histogram()[0]
            if count != derivative.get("transparent_pixel_count"):
                raise ValueError("Derivative alpha does not match its recorded pixels")
            if transparent and count == 0:
                raise ValueError("Derivative must have transparent pixels")
            if kind == "character":
                if source["source_package"] not in {"Bestiary_Characters.zip", "user-upload"}:
                    raise ValueError("Caller must come from a character source or custom sheet")
                bbox = alpha.getbbox()
                if derivative.get("boundary_touch") or not bbox or bbox[0] == 0 or bbox[1] == 0 or bbox[2] == image.width or bbox[3] == image.height:
                    raise ValueError("Derivative touches boundary; review its crop and mask")
        return derivative, source

    @staticmethod
    def _number(value, lo, hi, exclusive=False):
        if type(value) not in (int, float) or not math.isfinite(value) or value > hi or (value <= lo if exclusive else value < lo):
            raise ValueError("Layer values must be finite numbers within their allowed bounds")
        return float(value)

    def _validate_scene(self, prepared: RuntimeScene):
        indexed = next((s for s in self._load_catalog_if_needed().scenes if s.scene_id == prepared.scene_id), None)
        if not indexed or not indexed.complete or (indexed.canonical_id, indexed.source_id, indexed.display_name) != (prepared.canonical_id, prepared.source_id, prepared.name):
            raise ValueError("Scene identity or source version does not match the catalog")
        if len(prepared.layers) != 4 or {l.section for l in prepared.layers} != set(SCENE_SECTIONS):
            raise ValueError("Scene requires exactly four distinct sections")
        assets = self._assets()
        for layer in prepared.layers:
            original = assets[indexed.sections[layer.section]]
            if (original["canonical_id"], original["source_id"], original["section"]) != (indexed.canonical_id, indexed.source_id, layer.section):
                raise ValueError("Scene section identity or source variant mismatch")
            if layer.artifact_id != original["asset_id"]:
                derivative, _ = self._derivative(layer.artifact_id, "environment", layer.section == "B_Foreground_Sides", original["asset_id"])
                if derivative["source_asset_id"] != original["asset_id"]:
                    raise ValueError("Override derivative must map to source asset for its section")
            elif layer.section == "B_Foreground_Sides":
                raise ValueError("B_Foreground_Sides requires a transparent derivative override")
            else:
                resolve_artifact(self._get_asset_root(), layer.artifact_id)
            self._number(layer.x, -2, 2); self._number(layer.y, -2, 2)
            self._number(layer.w, 0, 4, True); self._number(layer.h, 0, 4, True); self._number(layer.travel, 0, 2)

    def _refresh_locations(self):
        root = self._get_asset_root()
        if self._locations is None or self._locations.root != root:
            self._locations = LocationManager(root)
            self._location_ids = set()
        if not self._locations.refresh(self._load_catalog_if_needed()):
            return
        previous_ids = self._location_ids
        for sid in self._location_ids:
            if sid not in self._scenes:
                self._valid_scenes.pop(sid, None)
        self._location_ids = set(self._locations.scenes)
        for sid, record in self._locations.scenes.items():
            if sid not in self._scenes:
                self._valid_scenes[sid] = self._scene_record(record)
            elif sid in self._valid_scenes:
                self._valid_scenes[sid].foreground = record["foreground"]
                self._valid_scenes[sid].environment = record["environment"]
        if self._engine and (previous_ids or self._location_ids):
            with self._guard():
                self._sync_engine()

    def bind_engine(self, engine):
        self._engine = engine
        self._legacy_characters = list(engine.characters)
        self._legacy_art = dict(engine.performance.characters)
        self._legacy_scenes = list(engine.performance.scenes)
        self._legacy_scene = engine.performance.scene
        with self._guard():
            self._issues = [self._load_error] if self._load_error else []
            for caller in self._state.characters:
                try:
                    derivative, source = self._derivative(caller.artifact_id, "character", True)
                    if (caller.canonical_id, caller.source_id, caller.name) != (source.get("canonical_id"), source["source_id"], source["display_name"]):
                        raise ValueError("Persisted caller identity changed")
                    self._valid_callers[caller.character_id] = self._engine_character(caller)
                except Exception as error:
                    self._issues.append(f"Caller {caller.name}: {error}")
            for scene in self._scenes.values():
                try:
                    self._validate_scene(scene); self._valid_scenes[scene.scene_id] = scene
                except Exception as error:
                    self._issues.append(f"Scene {scene.name}: {error}")
            self._refresh_locations()
            self._sync_engine()

    @staticmethod
    def _engine_character(caller):
        return {"character_id": caller.character_id, "name": caller.name, "aliases": [],
            "source_sheet_id": caller.canonical_id or caller.source_id, "canonical_id": caller.canonical_id,
            "source_id": caller.source_id, "roster_position": None, "persona": caller.persona,
            "source_preview_path": caller.body_url, "asset_status": "source_preview_only",
            "voice_status": "unconfigured", "approved_rig": False}

    def _sync_engine(self, selected_scene=None):
        if self._engine is None:
            return
        e = self._engine
        with e.store.lock:
            for c in self._valid_callers.values():
                e.store.db.execute("INSERT INTO characters VALUES(?,?,?,?,?,?,?) ON CONFLICT(character_id) DO UPDATE SET name=excluded.name,source_sheet_id=excluded.source_sheet_id,persona=excluded.persona", (c["character_id"], c["name"], c["source_sheet_id"], None, c["persona"], "source_preview_only", "unconfigured"))
            e.store.db.commit()
        legacy = {c["character_id"]: c for c in self._legacy_characters}
        e.by_id = dict(self._valid_callers) if self._state.source_mode else {**legacy, **self._valid_callers}
        e.characters = list(e.by_id.values())
        art = {cid: {"character_id": cid} for cid in self._valid_callers}
        e.performance.characters = art if self._state.source_mode else {**self._legacy_art, **art}
        if self._state.source_mode:
            e.performance.scenes = [{"scene_id": s.scene_id, "name": s.name, "description": s.name, "resource": "", "environment": s.environment} for s in self._valid_scenes.values()]
            active_id = selected_scene or e.performance.scene.get("scene_id")
            active_id = active_id if active_id in self._valid_scenes else (self._state.scene.scene_id if self._state.scene else None)
            e.performance.scene = next((s for s in e.performance.scenes if s["scene_id"] == active_id), {"scene_id": "", "name": "Source scene unavailable", "resource": ""})
        else:
            e.performance.scenes = list(self._legacy_scenes)
            e.performance.scene = self._legacy_scene
        e.performance.cast_bag.clear(); e.performance.scene_bag.clear(); e.performance.pair_bag.clear()
        e.performance.line_bags.clear(); e.performance.pair_signature = ()
        e.arm_eligible = [cid for cid in e.arm_eligible if cid in e.by_id]

    def _end_mode_call(self):
        if not self._engine:
            return
        e = self._engine
        e.performance.stop()
        call_id, _ = e._invalidate()
        if call_id:
            with e.store.lock:
                e.store.db.execute("UPDATE calls SET ended_at=? WHERE call_id=?", (time.time(), call_id)); e.store.db.commit()
        e.queue.clear(); e._refresh_pending_state()

    def status(self):
        catalog = self._load_catalog_if_needed()
        issues = list(self._issues)
        if self._load_error and self._load_error not in issues:
            issues.append(self._load_error)
        return {"asset_dir": str(self._get_asset_root()), "png_count": len(catalog.assets),
            "scene_count": sum(s.complete for s in catalog.scenes),
            "import_status": "error" if issues else "catalog_ready" if catalog.assets else "not_imported",
            "error": "; ".join(issues), "source_mode": self._state.source_mode,
            "verification": "Catalog counts; full PNG/hash verification runs at import or with the verification CLI."}

    def catalog(self):
        catalog = self._load_catalog_if_needed()
        derivatives = load_derivatives(self._get_asset_root())
        assets = list(self._assets().values())
        for asset in assets:
            asset["derivatives"] = [d["derivative_id"] for d in derivatives if d["source_asset_id"] == asset["asset_id"]]
        rigs, rig_error = self._rig_snapshot()
        scenes = [asdict(s) for s in catalog.scenes]
        if self._engine:
            for scene in scenes:
                scene["location_matches"] = self._engine.performance.locations.likely_callers(scene["scene_id"])
        return {"assets": assets, "scenes": scenes, "derivatives": derivatives,
            "rigs": rigs, "rig_error": rig_error}

    def _rig_signature(self, root):
        # Polling may reuse a fully validated snapshot, but edits to a source,
        # derivative, mouth library or binding must trigger full hash validation.
        paths = [root / name for name in ("catalog.json", "derivatives/manifest.json",
                 "rigs/manifest.json", "rigs/mouth-libraries.json", "custom/catalog.json")]
        paths.extend(p for p in root.rglob("*") if p.suffix.lower() == ".png")
        signature = []
        for path in sorted(set(paths)):
            try:
                stat = path.stat()
                signature.append((str(path), stat.st_mtime_ns, stat.st_ctime_ns, stat.st_size))
            except FileNotFoundError:
                signature.append((str(path), None))
        return tuple(signature)

    def _rig_snapshot(self):
        with self._rig_cache_lock:
            root = self._get_asset_root()
            try:
                signature = self._rig_signature(root)
                if signature != self._rig_cache_key:
                    try:
                        result = (load_rigs(root), "")
                    except (ValueError, KeyError, OSError) as error:
                        result = ([], f"Facial rig unavailable: {error}")
                    if self._rig_signature(root) != signature:
                        return [], "Facial rig unavailable: Artwork changed during validation; retrying."
                    self._rig_cache, self._rig_cache_key = result, signature
                return copy.deepcopy(self._rig_cache)
            except OSError as error:
                return [], f"Facial rig unavailable: {error}"

    def segment(self, asset_id, **options):
        with self._guard():
            return segment_sheet(self._get_asset_root(), asset_id, **options)

    def save_facial_rig(self, derivative_id, **options):
        with self._guard():
            self._derivative(derivative_id, "character", transparent=True)
            return save_rig(self._get_asset_root(), derivative_id, **options)

    def runtime_dto(self):
        # Hashing the cast must never block state/audio/interrupt on engine.lock.
        rigs, rig_error = self._rig_snapshot()
        self._refresh_locations()
        with self._guard():
            by_derivative = {rig["derivative_id"]: rig for rig in rigs}
            performance = getattr(self._engine, "performance", None)
            locations = getattr(performance, "locations", None)
            available = {s["scene_id"] for s in performance.scenes} if performance else set()
            scene = self._state.scene
            if performance and self._state.source_mode:
                scene = self._valid_scenes.get(performance.scene.get("scene_id"))
            return {"source_mode": self._state.source_mode,
                "characters": [{**{k: v for k, v in asdict(c).items() if k != "persona"},
                    "location_suggestions": locations.suggestions(c.canonical_id, available) if locations else "",
                    "rig": by_derivative.get(c.artifact_id)} for c in self._state.characters],
                "scene": asdict(scene) if scene else None,
                "issues": list(self._issues) + ([rig_error] if rig_error else [])}

    def configure(self, asset_dir: str):
        if not isinstance(asset_dir, str) or not asset_dir.strip():
            raise ValueError("Asset directory is required")
        with self._guard(), self._job_lock:
            if self._job_running:
                raise RuntimeError("Import job is running")
            path = Path(asset_dir).resolve()
            if path != self._get_asset_root():
                self._end_mode_call()
                self._state.characters.clear(); self._state.scene = None; self._scenes.clear()
                self._valid_callers.clear(); self._valid_scenes.clear()
                self._state.source_mode = self._state.config.source_mode = False
            path.mkdir(parents=True, exist_ok=True)
            self._asset_root = path; self._catalog_mtime = None
            self._state.config.asset_dir = str(path)
            self._sync_engine(); self._persist()
        return self.status()

    def import_packages_job(self, characters_path, locations_path, interiors_path, expected_counts=None):
        with self._job_lock:
            if self._job_running:
                raise RuntimeError("Import already running")
            self._job_running = True
            job_id = str(uuid.uuid4())
            self._job = {"job_id": job_id, "status": "running", "progress": 0, "message": "Verifying packages", "error": ""}
            root = self._get_asset_root()
        def run():
            try:
                packages = dict(zip(("Bestiary_Characters.zip", "Bestiary_Locations.zip", "Bestiary_Interiors_01-50.zip"), map(Path, (characters_path, locations_path, interiors_path))))
                import_packages(packages, root, expected_counts=expected_counts)
                verification = verify_catalog(root)
                if not verification["ok"]:
                    raise ValueError("; ".join(verification["issues"]))
                result = {"asset_count": verification["asset_count"], "scene_count": verification["complete_scene_count"]}
                with self._job_lock:
                    self._job.update(status="completed", progress=100, message="Imported and verified", result=result, **result)
            except Exception as error:
                with self._job_lock:
                    self._job.update(status="failed", error=str(error))
            finally:
                with self._job_lock:
                    self._job_running = False
        threading.Thread(target=run, daemon=True).start()
        return job_id

    def import_status(self):
        with self._job_lock:
            return dict(self._job)

    def add_custom(self, source_path, display_name):
        return import_custom_source(self._get_asset_root(), Path(source_path), display_name)

    def derive(self, asset_id, crop, mask, kind):
        return prepare_derivative(self._get_asset_root(), asset_id, crop=crop, mask=mask, kind=kind)

    def add_caller(self, derivative_id, persona, reviewed):
        if reviewed is not True:
            raise ValueError("reviewed must be true")
        if not isinstance(persona, str) or len(persona) > 1200:
            raise ValueError("Persona must be at most 1200 characters")
        with self._guard():
            derivative, source = self._derivative(derivative_id, "character", True)
            name = "|".join(("caller", source.get("canonical_id") or "", source["source_id"], derivative_id))
            cid = str(uuid.uuid5(uuid.NAMESPACE_DNS, name))
            prior = next((c for c in self._state.characters if c.character_id == cid), None)
            persona = persona.strip() or (prior.persona if prior else f"You are {source['display_name']}. Preserve this supplied character identity and respond conversationally.")
            caller = RuntimeCharacter(character_id=cid, name=source["display_name"], canonical_id=source.get("canonical_id"),
                source_id=source["source_id"], artifact_id=derivative_id, body_url=f"/v1/art/file/{derivative_id}",
                source_package=source["source_package"], source_filename=source["source_filename"], persona=persona)
            self._state.characters = [c for c in self._state.characters if c.character_id != cid] + [caller]
            self._valid_callers[cid] = self._engine_character(caller)
            self._sync_engine()
            if self._engine:
                context = self._engine.store.context(cid, persona)
                self._engine.store.save_context(cid, persona, context["memory"], context["episode_brief"])
            self._persist()
            return {k: v for k, v in asdict(caller).items() if k != "persona"}

    def activate_scene(self, scene_id, overrides):
        with self._guard():
            self._refresh_locations()
            if not overrides and scene_id in self._valid_scenes:
                scene = self._valid_scenes[scene_id]
                self._state.scene = scene
                self._sync_engine(selected_scene=scene_id); self._persist()
                return asdict(scene)
            indexed = next((s for s in self._load_catalog_if_needed().scenes if s.scene_id == scene_id), None)
            if indexed is None:
                raise KeyError(f"Scene not found: {scene_id}")
            if not indexed.complete:
                raise ValueError("Scene is incomplete")
            if not isinstance(overrides, list) or any(not isinstance(o, dict) or o.get("section") not in SCENE_SECTIONS for o in overrides) or len({o["section"] for o in overrides}) != len(overrides):
                raise ValueError("Scene overrides need distinct, known section roles")
            default = {"D_Sky_Ceiling": (0, 0, 1, .25, .08), "A_Background": (0, .14, 1, .72, .3),
                "C_Ground_Floor": (0, .82, 1, .18, .75), "B_Foreground_Sides": (0, .72, 1, .28, 1.1)}
            by_role = {o["section"]: o for o in overrides}
            layers = []
            for role in SCENE_SECTIONS:
                override = by_role.get(role, {})
                artifact = override.get("artifact_id", indexed.sections[role])
                if not isinstance(artifact, str):
                    raise ValueError("Artifact ID is required")
                x, y, w, h, travel = default[role]
                values = [override.get(k, v) for k, v in zip(("x", "y", "w", "h", "travel"), (x, y, w, h, travel))]
                layers.append(RuntimeSceneLayer(role, artifact, f"/v1/art/file/{artifact}", *values))
            scene = RuntimeScene(indexed.scene_id, indexed.display_name, indexed.canonical_id, indexed.source_id, layers)
            self._validate_scene(scene)
            self._state.scene = scene; self._scenes[scene_id] = scene; self._valid_scenes[scene_id] = scene
            self._sync_engine(selected_scene=scene_id); self._persist()
            return asdict(scene)

    def set_source_mode(self, enabled):
        if type(enabled) is not bool:
            raise ValueError("enabled must be a boolean")
        with self._guard():
            if enabled:
                if not self._state.characters:
                    raise ValueError("At least one caller must be prepared")
                if not self._state.scene:
                    raise ValueError("A scene must be activated before source mode")
                for c in self._state.characters:
                    self._derivative(c.artifact_id, "character", True)
                for s in self._scenes.values():
                    self._validate_scene(s)
            if self._state.source_mode != enabled:
                self._end_mode_call()
            self._state.source_mode = self._state.config.source_mode = enabled
            self._sync_engine(); self._persist()
            return self.runtime_dto()

    def serve_file(self, artifact_id):
        self._refresh_locations()
        if self._locations and artifact_id in self._locations.files:
            path, digest = self._locations.files[artifact_id]
            if _sha256_file(path) != digest:
                raise ValueError("Location artifact hash mismatch")
        else:
            path = resolve_artifact(self._get_asset_root(), artifact_id)
        size = path.stat().st_size
        if size > MAX_ASSET_FILE_BYTES:
            raise ValueError("File exceeds 16 MB limit")
        return path, size

    def bootstrap_demo(self):
        """Opt-in native first-run rehearsal from a reviewed, portable source manifest."""
        path = self.engine_root / "packages" / "art-demo.json"
        if self.runtime_file.exists() or not path.exists():
            return False
        try:
            if path.stat().st_size > 128 * 1024:
                raise ValueError("Demo manifest is too large")
            manifest = json.loads(path.read_text(encoding="utf-8"))
            if manifest.get("schema_version") != 1:
                raise ValueError("Unknown source demo schema")
            callers = manifest["callers"]
            scenes = [self._scene_record(s) for s in manifest["scenes"]]
            if not callers or not scenes:
                raise ValueError("Source demo needs a caller and a scene")
            # Validate every binding before writing any first-run preparation.
            for caller in callers:
                _, source = self._derivative(caller["derivative_id"], "character", True)
                if caller.get("reviewed") is not True or (caller.get("canonical_id"), caller.get("source_id")) != (source.get("canonical_id"), source["source_id"]):
                    raise ValueError("Source demo caller identity or review is invalid")
            for scene in scenes:
                self._validate_scene(scene)
            for caller in callers:
                self.add_caller(caller["derivative_id"], caller.get("persona", ""), True)
            scenes.sort(key=lambda s: s.scene_id == manifest.get("initial_scene_id"))
            for scene in scenes:
                self.activate_scene(scene.scene_id, [asdict(l) for l in scene.layers])
            self.set_source_mode(True)
            return True
        except Exception as error:
            self._issues.append(f"Source demo is unavailable: {error}")
            self._state.source_mode = self._state.config.source_mode = True
            self._sync_engine()  # Missing source art never triggers legacy substitution.
            return False


def create_art_runtime(engine_root, data_dir):
    return ArtRuntime(engine_root, data_dir)


