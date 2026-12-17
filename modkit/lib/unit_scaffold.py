"""unit_scaffold.py — assemble the three wiring assets for a brand-NEW buildable GameObject.

This is the capstone over findings 0052 / 0054 / 0055: the hand-won recipe for getting a
from-scratch unit into the game, reduced to one starting point. It emits the *proven* Strider /
Prowler shape (inheritFrom a base + a fresh Draw around the new model + the build-menu wiring),
parameterised — it does NOT invent a new structure. The traps each finding cost a day on are closed
by construction here:

  * **0052 (build-menu forward-ref crash).** The three assets a buildable unit needs —
    ``GameObject`` -> its ``LogicCommand`` (``UNIT_BUILD``) -> the ``LogicCommandSet`` it joins —
    are emitted as a dependency chain. The ORDERING that keeps the match from crashing is NOT done
    here; it is left to the build's existing fix-point auto-orderer (``check_forward_refs`` /
    ``_autoorder_forward_refs``) — single source of truth, do not re-derive.
  * **0052 (dropped-entry crash).** A menu override must reproduce EVERY shipped ``<Cmd>`` of the set
    it joins, or the button that was dropped crashes at match start. :func:`extract_cmds` +
    :func:`insert_cmd` reproduce the shipped list from the stream authority and splice the new one in,
    so the error-prone hand-copy is gone.
  * **0054 (invisible unit — the weak model reference).** The Draw's ``<Model Name=...>`` points at the
    new model id. Retyping that reference to the CONCRETE ``W3DContainer`` type is NOT done here either;
    it is the build's ``_resolve_weak_render_refs`` step (``check_forward_refs.weak_refs`` — the one
    authority). This module only states the reference; the build makes it concrete.
  * **missing strings crash.** A from-scratch unit needs its own ``Name:`` / ``Desc:`` / ``Type:``
    string labels, or the menu button crashes. The scaffold declares them (the CLI writes them into
    ``mod.toml``'s ``[strings]``; ``csf.to_str_bytes`` appends them to a LOCAL-ONLY table).
  * **0055 (weapons).** Deliberately NOT emitted — a fresh chassis is weaponless. Weapons go on
    afterwards with ``openwrath hardpoint`` (bones) + ``fx-map`` (effects) + ``loadout-lint`` (triads),
    the tools built for exactly that. The scaffold prints those as the next step.

PURITY: this module is stdlib-only and touches no stream, network, or game install. The CLI wrapper
(``cmd_unit_new``) reads the donor GameObject + the shipped command set via the existing
``_find_toplevel_block`` extractor, hands their TEXT to the pure functions here, writes the files, and
updates ``mod.toml``. Everything here is a string transform, so it is exercised by synthetic fixtures.

HONESTY: a freshly scaffolded unit reproduces the proven Milestone-A *shape*, but it is stated-tier
until the user builds it in-game (OpenWrath verifies, it does not assert). The decidable, already-proven
parts are the menu-join reproduction, the string keys, and the forward-ref / weak-ref handling the build
performs on the emitted chain.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Optional


# --------------------------------------------------------------------------- #
# Indentation-aware block extraction (line-based: preserves the source's exact
# formatting and comments, and — like _find_toplevel_block — never mistakes a
# deeper nested element for a direct child).
# --------------------------------------------------------------------------- #

def _indent_of(line: str) -> str:
    return line[: len(line) - len(line.lstrip())]


def _child_indent(lines: list[str]) -> Optional[str]:
    """The indentation of the first element nested one level under ``lines[0]`` (the first line whose
    indent is strictly deeper than the parent's). None if the block has no children."""
    if not lines:
        return None
    parent = _indent_of(lines[0])
    for ln in lines[1:]:
        if not ln.strip():
            continue
        ind = _indent_of(ln)
        if len(ind) > len(parent) and ln.lstrip().startswith("<"):
            return ind
    return None


def _find_at_indent(lines: list[str], tag: str, indent: str,
                    start: int = 0) -> Optional[tuple[int, int]]:
    """(start, end) inclusive of the first ``<tag ...>`` element at EXACTLY ``indent`` at or after
    ``start`` — handling a multi-line opening tag, a self-closing ``/>``, and an inline ``</tag>`` on
    the open line, exactly as the CLI's _find_toplevel_block does. None if not found."""
    # The tag name may be the only thing on its opening line (attributes wrapped onto the lines
    # below), so the delimiter after the name can be end-of-line — a lookahead, not a consumed char.
    open_re = re.compile(r"^%s<%s(?=[\s/>]|$)" % (re.escape(indent), re.escape(tag)))
    n = len(lines)
    i = start
    while i < n:
        if not open_re.match(lines[i]):
            i += 1
            continue
        j = i
        closed = self_closing = False
        while j < n:
            if ">" in lines[j]:
                self_closing = lines[j].rstrip().endswith("/>")
                closed = True
                break
            j += 1
        if not closed:
            return None
        if self_closing or f"</{tag}>" in lines[j]:
            return (i, j)
        close_re = re.compile(r"^%s</%s>\s*$" % (re.escape(indent), re.escape(tag)))
        k = j + 1
        while k < n and not close_re.match(lines[k]):
            k += 1
        return (i, k if k < n else j)
    return None


def find_child(block_text: str, tag: str) -> Optional[str]:
    """The verbatim text of the first DIRECT child element ``<tag>`` of ``block_text`` (whose first
    line is the parent's opening tag), or None. Direct = at the parent's child indent, so a ``<Body>``
    nested inside ``<Behaviors>`` is not returned for a top-level ``Body`` query, and vice-versa."""
    lines = block_text.splitlines()
    ci = _child_indent(lines)
    if ci is None:
        return None
    span = _find_at_indent(lines, tag, ci)
    if span is None:
        return None
    s, e = span
    return "\n".join(lines[s:e + 1])


def find_children(block_text: str, tag: str) -> list[str]:
    """Every direct child ``<tag>`` of ``block_text``, in order (e.g. all the ``AnimationState`` blocks
    of a Draw)."""
    lines = block_text.splitlines()
    ci = _child_indent(lines)
    if ci is None:
        return []
    out: list[str] = []
    i = 0
    while True:
        span = _find_at_indent(lines, tag, ci, start=i)
        if span is None:
            break
        s, e = span
        out.append("\n".join(lines[s:e + 1]))
        i = e + 1
    return out


def find_draw_module(draws_text: str) -> Optional[tuple[str, str]]:
    """The first draw module directly under a ``<Draws>`` block: (tag, text). A draw module is any
    direct child whose tag ends in ``Draw`` (ScriptedModelDraw, TruckDraw, W3DModelDraw, ...)."""
    lines = draws_text.splitlines()
    ci = _child_indent(lines)
    if ci is None:
        return None
    open_re = re.compile(r"^%s<([A-Za-z_][\w.]*Draw)(?=[\s/>]|$)" % re.escape(ci))
    for idx, ln in enumerate(lines):
        m = open_re.match(ln)
        if m:
            tag = m.group(1)
            span = _find_at_indent(lines, tag, ci, start=idx)
            if span:
                s, e = span
                return (tag, "\n".join(lines[s:e + 1]))
    return None


def get_attr(open_tag_text: str, attr: str) -> Optional[str]:
    """The value of ``attr`` in an element's opening tag (which may span several lines)."""
    m = re.search(r'\b%s\s*=\s*"([^"]*)"' % re.escape(attr), open_tag_text)
    return m.group(1) if m else None


# --------------------------------------------------------------------------- #
# The command-menu join (0052: reproduce every shipped <Cmd> or crash)
# --------------------------------------------------------------------------- #

def extract_cmds(commandset_text: str) -> list[str]:
    """The ordered ``<Cmd>NAME</Cmd>`` entries of a shipped ``LogicCommandSet`` block."""
    return re.findall(r"<Cmd>\s*([^<\s]+)\s*</Cmd>", commandset_text)


def insert_cmd(cmds: list[str], new_cmd: str,
               after: Optional[str] = None) -> list[str]:
    """Return ``cmds`` with ``new_cmd`` spliced in: after the entry named ``after`` (or appended when
    ``after`` is None). Refuses a duplicate, and refuses an ``after`` that is not in the set — a silent
    no-op there would drop the new button and crash at match start, the very trap this guards."""
    if new_cmd in cmds:
        raise ValueError(f"{new_cmd!r} is already in the command set")
    out = list(cmds)
    if after is None:
        out.append(new_cmd)
        return out
    if after not in out:
        raise ValueError(f"--after {after!r} is not a command in this set; "
                         f"pick one of: {', '.join(out)}")
    out.insert(out.index(after) + 1, new_cmd)
    return out


# --------------------------------------------------------------------------- #
# The art-stem swap (mirrors clone_model.build_id_map's rule — do not re-derive
# the structural remap; this is the TEXT counterpart for authored GameObject XML)
# --------------------------------------------------------------------------- #

def swap_model_stem(text: str, old_stem: str, new_stem: str) -> str:
    """Replace the leading model-id stem ``old_stem`` with ``new_stem`` inside the value of a standalone
    ``Name="..."`` attribute only (``<Model Name="NUATKBIKE_SKN">`` -> ``NUPROWLER_SKN``), following the
    same leading-stem rule as ``clone_model.build_id_map`` (the structural authority), applied to
    authored XML text.

    Scoped to the ``Name`` attribute on PURPOSE: a borrowed ``AnimationState`` references SHIPPED
    animations by name (``AnimationName="NBMCV_WLKA"``), and ``model clone`` does NOT clone animations
    (see its docstring) — so those names must survive verbatim for the shipped anim to drive the new
    (bone-name-matching) skeleton, exactly as the proven Strider reused ``NBMCV_*``. The ``(?<!\\w)``
    before ``Name`` makes ``AnimationName`` / ``BoneName`` / ``StateName`` not match."""
    if not old_stem or not new_stem:
        return text
    stem_re = re.compile(r"(?i)(?<![\w.])%s(?=_|$)" % re.escape(old_stem))
    return re.sub(r'(?<!\w)(Name=")([^"]*)(")',
                  lambda m: m.group(1) + stem_re.sub(new_stem, m.group(2)) + m.group(3),
                  text)


def detect_model_stem(draw_text: str) -> Optional[str]:
    """The donor draw's primary model stem: the first non-empty ``<Model Name="X">`` up to its last
    ``_`` (``NUATKBIKE_SKN`` -> ``NUATKBIKE``). None if the draw names no model."""
    for m in re.finditer(r'<Model\b[^>]*\bName\s*=\s*"([^"]+)"', draw_text):
        name = m.group(1)
        if name:
            return name.rsplit("_", 1)[0] if "_" in name else name
    return None


# --------------------------------------------------------------------------- #
# Emit: the GameObject + the LogicCommand/CommandSet source files
# --------------------------------------------------------------------------- #

_ASSET_OPEN = (
    '<?xml version="1.0" encoding="utf-8"?>\n'
    '<AssetDeclaration xmlns="uri:ea.com:eala:asset" '
    'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" '
    'xmlns:xi="http://www.w3.org/2001/XInclude" '
    'xmlns:xai="uri:ea.com:eala:asset:instance">\n'
)


@dataclass
class UnitSpec:
    unit_id: str
    model: str                      # new W3DContainer id (e.g. NUPROWLER_SKN)
    menu: str                       # LogicCommandSet id the unit is built from
    base: str = "BaseVehicle"       # inheritFrom base + its DATA include
    base_include: str = "DATA:BaseObjects/BaseVehicle.xml"
    side: str = "NOD"
    display_name: str = ""          # defaults to unit_id
    description: str = ""
    type_name: str = ""             # defaults to display_name
    build_cost: int = 1500
    build_time: int = 10
    max_health: int = 1000
    editor_sorting: str = "UNIT"
    unit_category: str = "VEHICLE"
    kindof: str = ("PRELOAD SELECTABLE CAN_CAST_REFLECTIONS SCORE VEHICLE "
                   "CAN_BE_FAVORITE_UNIT")
    # borrowed-from-donor chassis blocks (verbatim text, art stem already swapped); any may be None
    locomotor_set: Optional[str] = None
    armor_set: Optional[str] = None
    geometry: Optional[str] = None
    vision_info: Optional[str] = None
    animation_states: list[str] = field(default_factory=list)
    donor: Optional[str] = None     # the --like unit, for the header comment


def string_labels(spec: UnitSpec) -> dict[str, str]:
    """The three string-table labels a buildable unit needs (missing ones crash the menu button)."""
    dn = spec.display_name or spec.unit_id
    return {
        f"Name:{spec.unit_id}": dn,
        f"Desc:{spec.unit_id}": spec.description or dn,
        f"Type:{spec.unit_id}": spec.type_name or dn,
    }


def _reindent(block: str, indent: str) -> str:
    """Re-indent a borrowed block so its top line sits at ``indent`` (preserving relative nesting)."""
    lines = block.splitlines()
    if not lines:
        return ""
    base = _indent_of(lines[0])
    out = []
    for ln in lines:
        if ln.strip() and ln.startswith(base):
            out.append(indent + ln[len(base):])
        else:
            out.append(ln)
    return "\n".join(out)


def gameobject_source(spec: UnitSpec) -> str:
    """The ``src/<unit>.xml`` GameObject — a fresh Draw around the new model (0054), weaponless, with
    chassis blocks borrowed from the donor where given and sensible placeholders where not."""
    dn = spec.display_name or spec.unit_id
    I = "\t"
    donor_note = f" chassis borrowed from {spec.donor}" if spec.donor else ""
    parts: list[str] = [_ASSET_OPEN]
    parts.append(f"{I}<Tags></Tags>\n")
    parts.append(f"{I}<Includes>\n{I}{I}<Include type=\"instance\" "
                 f"source=\"{spec.base_include}\" />\n{I}</Includes>\n")
    parts.append(
        f"{I}<!-- {spec.unit_id}: a brand-NEW buildable unit on its OWN new model id {spec.model}"
        f" (0052/0054).{donor_note}\n"
        f"{I}     Weaponless chassis (Milestone A: builds + renders + selects). Arm it next with\n"
        f"{I}     `openwrath hardpoint add` (bones) + `fx-map` (effects) + `loadout-lint` (triads). -->\n")
    # opening GameObject tag
    parts.append(
        f'{I}<GameObject\n'
        f'{I}{I}id="{spec.unit_id}"\n'
        f'{I}{I}inheritFrom="{spec.base}"\n'
        f'{I}{I}Side="{spec.side}"\n'
        f'{I}{I}EditorSorting="{spec.editor_sorting}"\n'
        f'{I}{I}BuildCost="{spec.build_cost}"\n'
        f'{I}{I}BuildTime="{spec.build_time}"\n'
        f'{I}{I}CommandSet="{spec.menu}"\n'
        f'{I}{I}KindOf="{spec.kindof}"\n'
        f'{I}{I}UnitCategory="{spec.unit_category}"\n'
        f'{I}{I}EditorName="{spec.unit_id}"\n'
        f'{I}{I}Description="Desc:{spec.unit_id}"\n'
        f'{I}{I}TypeDescription="Type:{spec.unit_id}">\n')
    parts.append(
        f'{I}{I}<DisplayName xai:joinAction="Replace">Name:{spec.unit_id}</DisplayName>\n')
    # chassis (borrowed or placeholder)
    if spec.armor_set:
        parts.append(_reindent(spec.armor_set, I + I) + "\n")
    else:
        parts.append(f'{I}{I}<!-- TODO set an ArmorSet: <ArmorSet Armor="..." DamageFX="VehicleDamageFX" /> -->\n')
    if spec.locomotor_set:
        parts.append(_reindent(spec.locomotor_set, I + I) + "\n")
    else:
        parts.append(f'{I}{I}<!-- TODO set a LocomotorSet: <LocomotorSet Locomotor="..." Condition="NORMAL" Speed="40.0" /> -->\n')
    # Draw: fresh model-condition state + borrowed animation states
    parts.append(f'{I}{I}<Draws>\n')
    parts.append(
        f'{I}{I}{I}<ScriptedModelDraw id="ModuleTag_Draw" OkToChangeModelColor="true" '
        f'MinLODRequired="LOW" ExtraPublicBone="">\n'
        f'{I}{I}{I}{I}<ModelConditionState ParseCondStateType="PARSE_DEFAULT" RetainSubObjects="false">\n'
        f'{I}{I}{I}{I}{I}<!-- 0054: this reference becomes CONCRETE (W3DContainer) at build time -->\n'
        f'{I}{I}{I}{I}{I}<Model Name="{spec.model}" ExtraMesh="false" />\n'
        f'{I}{I}{I}{I}</ModelConditionState>\n')
    for anim in spec.animation_states:
        parts.append(_reindent(anim, I + I + I + I) + "\n")
    parts.append(f'{I}{I}{I}</ScriptedModelDraw>\n{I}{I}</Draws>\n')
    # minimal proven Milestone-A behaviors (weaponless)
    parts.append(
        f'{I}{I}<Behaviors>\n'
        f'{I}{I}{I}<Physics id="ModuleTag_Phys" />\n'
        f'{I}{I}{I}<ProductionUpdate id="ModuleTag_Prod" />\n'
        f'{I}{I}{I}<SlowDeath id="ModuleTag_Death" SinkDelay="3s" SinkRate="1.0" DestructionDelay="7s">\n'
        f'{I}{I}{I}{I}<DieMuxData DeathTypes="ALL" DeathTypesForbidden="TOPPLED" />\n'
        f'{I}{I}{I}</SlowDeath>\n'
        f'{I}{I}{I}<FXListBehavior id="ModuleTag_FXList">\n'
        f'{I}{I}{I}{I}<DieMuxData DeathTypes="ALL" />\n'
        f'{I}{I}{I}{I}<Event Index="onDeath" FX="FX_GDIVehicleExplodeNoScorch" />\n'
        f'{I}{I}{I}</FXListBehavior>\n'
        f'{I}{I}</Behaviors>\n')
    parts.append(
        f'{I}{I}<AI>\n'
        f'{I}{I}{I}<AIUpdate id="ModuleTag_AI" AutoAcquireEnemiesWhenIdle="NO" />\n'
        f'{I}{I}</AI>\n')
    parts.append(
        f'{I}{I}<Body>\n'
        f'{I}{I}{I}<ActiveBody id="ModuleTag_Body" MaxHealth="{spec.max_health}" />\n'
        f'{I}{I}</Body>\n')
    if spec.geometry:
        parts.append(_reindent(spec.geometry, I + I) + "\n")
    else:
        parts.append(
            f'{I}{I}<Geometry IsSmall="false">\n'
            f'{I}{I}{I}<Shape Type="BOX" MajorRadius="20.0" MinorRadius="20.0" Height="20.0"></Shape>\n'
            f'{I}{I}</Geometry>\n')
    if spec.vision_info:
        parts.append(_reindent(spec.vision_info, I + I) + "\n")
    else:
        parts.append(f'{I}{I}<VisionInfo VisionRange="200" ShroudClearingRange="300" />\n')
    parts.append(f'{I}{I}<ShadowInfo Type="VOLUME" />\n')
    parts.append(f'{I}</GameObject>\n</AssetDeclaration>\n')
    return "".join(parts)


def build_commands_source(spec: UnitSpec, cmds: list[str]) -> str:
    """The ``src/<unit>Build.xml``: the new ``LogicCommand`` (UNIT_BUILD -> the GameObject) and the
    menu override that reproduces every shipped ``<Cmd>`` of ``spec.menu`` plus the new one (``cmds``
    is the already-spliced list from :func:`insert_cmd`). The build auto-orders this chain (0052)."""
    I = "\t"
    cmd_id = command_id(spec.unit_id)
    out = [_ASSET_OPEN]
    out.append(
        f'{I}<!-- NEW build command for {spec.unit_id} (inserted; UNIT_BUILD -> the GameObject). -->\n'
        f'{I}<LogicCommand Type="UNIT_BUILD" Options="" id="{cmd_id}">\n'
        f'{I}{I}<Object>{spec.unit_id}</Object>\n'
        f'{I}</LogicCommand>\n')
    out.append(
        f'{I}<!-- Override menu {spec.menu} to ADD the button, reproducing EVERY shipped entry\n'
        f'{I}     (a dropped <Cmd> crashes at match start — 0052). The stream orders set -> command\n'
        f'{I}     -> object dependencies-first via the build auto-orderer. -->\n'
        f'{I}<LogicCommandSet id="{spec.menu}">\n')
    for c in cmds:
        out.append(f'{I}{I}<Cmd>{c}</Cmd>\n')
    out.append(f'{I}</LogicCommandSet>\n</AssetDeclaration>\n')
    return "".join(out)


def command_id(unit_id: str) -> str:
    """The build-command id for a unit, matching the shipped ``Command_Construct<Unit>`` convention."""
    return f"Command_Construct{unit_id}"
