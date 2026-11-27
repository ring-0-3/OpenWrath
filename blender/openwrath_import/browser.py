"""In-Blender asset browser — search → one-click import, a THIN front-end over the openwrath CLI.

The vision (builder brief): a modder searches for a unit/texture *by name from inside Blender*, clicks it,
and it is decompiled + imported automatically (model with textures) — no manual CLI steps, no hunting for a
decompiled .xml on disk.

THE boundary this module holds (blender-integration.md §3 — "single source of truth at ecosystem scale"):
it forks NO format / stream / decompile / search logic into the add-on. Every list of assets, every
live-stream status, and every decode comes from the openwrath CLI's machine-readable ``--json`` output
(the Phase-0 seam). This module only:
  1. shells out to ``openwrath find/streams/blender model --json`` and json.loads the result, and
  2. drives Blender's UI + the EXISTING ``import_file`` / ``AssetResolver`` path (nothing new in import).
A grep of this file for big / manifest / .version / RefPack *parsing* must find none — only subprocess
calls to ``openwrath …``. If it needs data, it ASKS the CLI.

Threading discipline: the decode is one dotnet process per asset (seconds), so the import operator runs it
in a background thread and only touches ``bpy.data`` (the actual import) back on the main thread when the
thread finishes — Blender's UI never freezes, and we never mutate scene data off the main thread.
"""
# NOTE: deliberately NO `from __future__ import annotations` — Blender evaluates PropertyGroup/Operator
# property annotations (e.g. `name: StringProperty()`) via typing.get_type_hints against the module globals;
# stringized annotations would fail to resolve the locally-imported bpy.props names (register NameError).

import json
import os
import subprocess
import threading

from . import cli


# --------------------------------------------------------------------------- #
# Pure backend: shell out to the CLI's --json seam and parse it. No bpy here, so
# these are unit-testable headless and carry NO format knowledge of their own.
# --------------------------------------------------------------------------- #

class BrowserError(RuntimeError):
    pass


def _ow_cmd(hint: str = "") -> list:
    """The openwrath CLI launcher (reuses the add-on's one resolver — invariant 3)."""
    return cli.resolve_openwrath_cmd(hint)


def _run_json(ow_cmd, sub_args, *, timeout: int = 120):
    """Run ``openwrath <sub_args> --json`` and return (parsed_json_or_None, completed_process).

    The caller decides how to react to a non-zero rc; parsing is attempted regardless so a partial
    result is still usable. Reuses cli._decode_env (the shared dotnet-friendly env) — the CLI itself
    spawns dotnet for a decode, so it must inherit DOTNET_ROLL_FORWARD etc."""
    argv = list(ow_cmd) + list(sub_args) + ["--json"]
    try:
        proc = subprocess.run(argv, capture_output=True, text=True, timeout=timeout,
                              env=cli._decode_env())
    except FileNotFoundError as e:
        raise BrowserError(f"could not launch the openwrath CLI ({argv[0]!r}): {e}. "
                           f"Set the CLI path in the OpenWrath panel.") from e
    except subprocess.TimeoutExpired as e:
        raise BrowserError(f"openwrath timed out after {timeout}s: {' '.join(argv)}") from e
    return proc


def find_assets(ow_cmd, query, *, stream=None, asset_type=None, timeout: int = 120) -> list:
    """``openwrath find --json`` → list of {name, type, instance, stream, big}. Thin: no local filtering
    beyond what the CLI already did (the matcher lives in the CLI, not here)."""
    sub = ["find", query]
    if stream:
        sub += ["--stream", stream]
    if asset_type:
        sub += ["--type", asset_type]
    proc = _run_json(ow_cmd, sub, timeout=timeout)
    if proc.returncode != 0:
        raise BrowserError(_tail(proc) or f"`openwrath find` failed (rc={proc.returncode}).")
    try:
        return json.loads(proc.stdout or "[]")
    except json.JSONDecodeError as e:
        raise BrowserError(f"`openwrath find --json` did not emit valid JSON: {e}\n{_tail(proc)}") from e


def list_streams(ow_cmd, *, timeout: int = 120) -> list:
    """``openwrath streams --json`` → list of {family, live_stream, is_overlay_active, bigs}."""
    proc = _run_json(ow_cmd, ["streams"], timeout=timeout)
    if proc.returncode != 0:
        raise BrowserError(_tail(proc) or f"`openwrath streams` failed (rc={proc.returncode}).")
    try:
        return json.loads(proc.stdout or "[]")
    except json.JSONDecodeError as e:
        raise BrowserError(f"`openwrath streams --json` did not emit valid JSON: {e}\n{_tail(proc)}") from e


def parse_model_json(stdout: str) -> dict:
    """Extract the ``blender model --json`` machine record from its output. The CLI prints human progress
    chatter to stdout and the JSON record on its OWN final line, so the add-on reads the record without
    scraping the human text — we take the last line that parses as a JSON object with container_xml."""
    for line in reversed((stdout or "").splitlines()):
        line = line.strip()
        if line.startswith("{") and line.endswith("}"):
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(obj, dict) and "container_xml" in obj:
                return obj
    raise BrowserError("`openwrath blender model --json` produced no {container_xml,…} record.\n"
                       + (stdout or "")[-1500:])


def decode_model(ow_cmd, instance, *, stream=None, timeout: int = 1800):
    """``openwrath blender model <instance> --json`` → ({container_xml, outdir, refs}, completed_process).
    This is the ONE decode invocation the browser uses (the CLI owns the decode; cmd_blender_model →
    _decode_model → the shared build_decode_argv — never a second decode path)."""
    sub = ["blender", "model", instance]
    if stream:
        sub += ["--stream", stream]
    proc = _run_json(ow_cmd, sub, timeout=timeout)
    if proc.returncode != 0:
        raise BrowserError(_tail(proc) or f"`openwrath blender model` failed (rc={proc.returncode}).")
    return parse_model_json(proc.stdout), proc


def _tail(proc, n: int = 1500) -> str:
    return ((proc.stdout or "") + (proc.stderr or "")).strip()[-n:]


def import_decoded(out, *, import_collision=False, report=print):
    """Import a ``decode_model`` result into the scene via the EXISTING import_file path — the ONE place the
    browser turns a decoded model into Blender data. The CLI's own view path (cmd_blender_view) imports the
    very same container the very same way, so the browser forks no import logic: this is exactly
    ``import_file(container_xml)``. Factored out so the self-consistency gate can assert the browser's import
    == a plain import_file on the same decoded output (blender-integration.md §3)."""
    from . import import_file
    return import_file(out["container_xml"], import_collision=import_collision, report=report)


# --------------------------------------------------------------------------- #
# Blender UI layer. Registered by register() below (called from the package).
# --------------------------------------------------------------------------- #

# A dynamic EnumProperty's items callback must return references Python keeps alive, or Blender can crash,
# so the stream list lives in a module global that the "Refresh streams" operator repopulates. It always
# carries at least the base art/model stream (the viewer default) so a first search works with no refresh.
_STREAM_ITEMS = [("static_common", "static_common — base art / models (default)",
                  "The base stream where model containers live (the viewer default)")]


def _stream_enum_items(self, context):
    return _STREAM_ITEMS


# "Importable" via import_file = a W3DContainer model. Default to that so a click reliably imports; "Any"
# lets a user browse other types (an import of a non-model type reports a clear, non-fatal error).
_TYPE_ITEMS = [
    ("W3DContainer", "Models (W3DContainer)", "Importable model containers — the one-click import target"),
    ("", "Any type", "Every asset whose name matches (not all are importable as a model)"),
]


def _register():
    import bpy
    from bpy.props import (BoolProperty, CollectionProperty, EnumProperty,
                           IntProperty, StringProperty)

    class OPENWRATH_PG_asset(bpy.types.PropertyGroup):
        name: StringProperty()           # full "Type:Instance"
        asset_type: StringProperty()
        instance: StringProperty()
        stream: StringProperty()
        big: StringProperty()

    class OPENWRATH_UL_assets(bpy.types.UIList):
        def draw_item(self, context, layout, data, item, icon, active_data, active_prop, index):
            row = layout.row(align=True)
            row.label(text=item.instance or item.name, icon="OBJECT_DATA")
            sub = row.row()
            sub.alignment = "RIGHT"
            sub.label(text=item.asset_type)
            sub.label(text=item.stream, icon="FILE_VOLUME")

    class OPENWRATH_OT_browser_refresh_streams(bpy.types.Operator):
        """Populate the stream dropdown from `openwrath streams --json` (live streams the engine loads)."""
        bl_idname = "openwrath.browser_refresh_streams"
        bl_label = "Refresh Streams"
        bl_options = {"REGISTER"}

        def execute(self, context):
            global _STREAM_ITEMS
            try:
                streams = list_streams(_ow_cmd(context.scene.openwrath_ow_cmd))
            except BrowserError as e:
                self.report({"ERROR"}, str(e))
                return {"CANCELLED"}
            items = []
            seen = set()
            # Keep the base art stream first (models live there), then each family's LIVE stream.
            for base in ("static_common", "static_common_2"):
                if base not in seen:
                    items.append((base, f"{base} — base art / models", "Base stream"))
                    seen.add(base)
            for s in streams:
                ls = s.get("live_stream")
                if ls and ls not in seen:
                    tag = " [overlay active]" if s.get("is_overlay_active") else ""
                    items.append((ls, f"{s['family']} → {ls}{tag} (LIVE)",
                                  "The stream the engine currently loads for this family"))
                    seen.add(ls)
            _STREAM_ITEMS = items or _STREAM_ITEMS
            self.report({"INFO"}, f"Loaded {len(_STREAM_ITEMS)} stream(s).")
            return {"FINISHED"}

    class OPENWRATH_OT_browser_search(bpy.types.Operator):
        """Search assets by name in the selected stream via `openwrath find --json`."""
        bl_idname = "openwrath.browser_search"
        bl_label = "Search Assets"
        bl_options = {"REGISTER"}

        def execute(self, context):
            sc = context.scene
            q = (sc.openwrath_query or "").strip()
            if not q:
                self.report({"WARNING"}, "Type something to search for first.")
                return {"CANCELLED"}
            try:
                hits = find_assets(_ow_cmd(sc.openwrath_ow_cmd), q,
                                   stream=sc.openwrath_stream or None,
                                   asset_type=sc.openwrath_type_filter or None)
            except BrowserError as e:
                self.report({"ERROR"}, str(e))
                return {"CANCELLED"}
            sc.openwrath_results.clear()
            for h in hits:
                it = sc.openwrath_results.add()
                it.name = h.get("name", "")
                it.asset_type = h.get("type") or ""
                it.instance = h.get("instance") or ""
                it.stream = h.get("stream") or ""
                it.big = h.get("big") or ""
            sc.openwrath_results_index = 0
            self.report({"INFO"}, f"{len(hits)} match(es) for '{q}' in "
                                  f"{sc.openwrath_stream or 'the default stream'}.")
            return {"FINISHED"}

    class OPENWRATH_OT_browser_import(bpy.types.Operator):
        """Decode + import the selected asset (model with textures). The decode runs in a background
        thread so the UI never freezes; the import runs on the main thread when it finishes."""
        bl_idname = "openwrath.browser_import"
        bl_label = "Import Selected"
        bl_options = {"REGISTER", "UNDO"}

        _timer = None
        _thread = None
        _out = None            # dict on success
        _err = None            # str on failure
        _instance = ""

        def _bg(self, ow_cmd, instance, stream):
            try:
                self._out, _ = decode_model(ow_cmd, instance, stream=stream)
            except BrowserError as e:
                self._err = str(e)
            except Exception as e:                      # never let a thread die silently
                self._err = f"decode crashed: {e}"

        def execute(self, context):
            sc = context.scene
            if not (0 <= sc.openwrath_results_index < len(sc.openwrath_results)):
                self.report({"WARNING"}, "Select an asset in the list first (run a search).")
                return {"CANCELLED"}
            item = sc.openwrath_results[sc.openwrath_results_index]
            self._instance = item.instance or item.name
            self._out = self._err = None
            ow_cmd = _ow_cmd(sc.openwrath_ow_cmd)
            stream = item.stream or sc.openwrath_stream or None
            self._thread = threading.Thread(target=self._bg, args=(ow_cmd, self._instance, stream),
                                            daemon=True)
            self._thread.start()
            self.report({"INFO"}, f"Decoding '{self._instance}' … (Blender stays responsive)")
            wm = context.window_manager
            self._timer = wm.event_timer_add(0.25, window=context.window)
            wm.modal_handler_add(self)
            return {"RUNNING_MODAL"}

        def modal(self, context, event):
            if event.type != "TIMER":
                return {"PASS_THROUGH"}
            if self._thread is not None and self._thread.is_alive():
                return {"RUNNING_MODAL"}
            # thread finished — tear down the timer, then act on the main thread
            self._finish(context)
            if self._err:
                self.report({"ERROR"}, self._err)
                return {"CANCELLED"}
            try:
                summary = import_decoded(                  # the EXISTING import path — no new import logic
                    self._out, import_collision=context.scene.openwrath_import_collision,
                    report=lambda m: self.report({"WARNING"}, m))
            except Exception as e:
                self.report({"ERROR"}, f"import failed: {e}")
                return {"CANCELLED"}
            self.report({"INFO"}, f"{self._instance}: {summary}")
            return {"FINISHED"}

        def _finish(self, context):
            if self._timer is not None:
                context.window_manager.event_timer_remove(self._timer)
                self._timer = None

        def cancel(self, context):
            self._finish(context)

    class OPENWRATH_PT_browser(bpy.types.Panel):
        bl_label = "Asset Browser"
        bl_idname = "OPENWRATH_PT_browser"
        bl_space_type = "VIEW_3D"
        bl_region_type = "UI"
        bl_category = "OpenWrath"

        def draw(self, context):
            sc = context.scene
            layout = self.layout
            col = layout.column(align=True)
            col.prop(sc, "openwrath_query", text="", icon="VIEWZOOM")
            row = col.row(align=True)
            row.prop(sc, "openwrath_stream", text="")
            row.operator("openwrath.browser_refresh_streams", text="", icon="FILE_REFRESH")
            col.prop(sc, "openwrath_type_filter", text="")
            col.operator("openwrath.browser_search", icon="VIEWZOOM")

            layout.template_list("OPENWRATH_UL_assets", "", sc, "openwrath_results",
                                 sc, "openwrath_results_index", rows=6)
            layout.operator("openwrath.browser_import", icon="IMPORT")
            layout.prop(sc, "openwrath_import_collision")

            box = layout.box()
            box.label(text="CLI (blank = auto-detect)")
            box.prop(sc, "openwrath_ow_cmd", text="")

    classes = (OPENWRATH_PG_asset, OPENWRATH_UL_assets,
               OPENWRATH_OT_browser_refresh_streams, OPENWRATH_OT_browser_search,
               OPENWRATH_OT_browser_import, OPENWRATH_PT_browser)
    for c in classes:
        bpy.utils.register_class(c)

    S = bpy.types.Scene
    S.openwrath_query = StringProperty(
        name="Search", description="Find assets whose instance name contains this text")
    S.openwrath_stream = EnumProperty(
        name="Stream", description="Stream to search + decode from (Refresh to load live streams)",
        items=_stream_enum_items)
    S.openwrath_type_filter = EnumProperty(
        name="Type", description="Restrict results to importable models, or search any type",
        items=_TYPE_ITEMS)
    S.openwrath_results = CollectionProperty(type=OPENWRATH_PG_asset)
    S.openwrath_results_index = IntProperty(name="Selected", default=0)
    S.openwrath_import_collision = BoolProperty(
        name="Import collision boxes", default=False,
        description="Also add the model's collision boxes (hideable collection)")
    S.openwrath_ow_cmd = StringProperty(
        name="openwrath CLI", default="",
        description="Launcher for the openwrath modkit CLI. Blank = auto-detect (<repo>/modkit/openwrath)")

    return classes


_classes = ()


def register():
    global _classes
    _classes = _register()


def unregister():
    import bpy
    global _classes
    for prop in ("openwrath_query", "openwrath_stream", "openwrath_type_filter",
                 "openwrath_results", "openwrath_results_index",
                 "openwrath_import_collision", "openwrath_ow_cmd"):
        if hasattr(bpy.types.Scene, prop):
            delattr(bpy.types.Scene, prop)
    for c in reversed(_classes):
        bpy.utils.unregister_class(c)
    _classes = ()
