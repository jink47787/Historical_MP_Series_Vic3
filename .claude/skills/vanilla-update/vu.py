#!/usr/bin/env python3
"""HMPS vanilla update tool. Procedure and rules: SKILL.md next to this file (.claude/skills/vanilla-update/).
The repo root is found from this file's path; set HMPS_REPO to use another checkout. Staged data goes to
<repo>/../HMPS_backups, the kit (cards, tracker) to HMPS_backups/vanilla_update_kits/<ver>; set HMPS_VU_KIT
to keep the kits somewhere else.

  vu.py manifest --old <old game dir> --new basegame-ver --old-ver 1.13.11 --ver 1.15
  vu.py docs     --ver 1.15 --docs-old <old folder or git rev> [--docs-new docs]
  vu.py sweep    --ver 1.15 --old <old game dir> [--new basegame-ver]   (removed fields/names HMPS uses)
  vu.py status   --ver 1.15 [--batch NAME] [--watch 30]
  vu.py decide   --ver 1.15 C0100-C0120 C0130 --decision keep [--reason TEXT] [--result new|hmps|base|empty|FILE]
  vu.py sample   --ver 1.15 [--pct 10]
  vu.py apply    --ver 1.15 [--write]
  vu.py changes  --ver 1.15                     (writes <ver>/changes.md: every card in one table)
  vu.py logdiff  --before error_1.13.11.log     (error.log lines that are new since the update)

manifest: finds every HMPS override (same path, or same object name via REPLACE/INJECT/
plain keys, loc keys, defines, gui types) of a vanilla file/object that changed, three-way
merges it (base = old vanilla, ours = HMPS, theirs = new vanilla), and writes one card per
spot that needs judgment. Agents fill the cards; apply writes the mod files and checks them.
Standard library only, Python 3.9+.
"""
from __future__ import annotations

import argparse
import bisect
import datetime
import difflib
import hashlib
import json
import os
import random
import re
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path

REPO = Path(os.environ.get('HMPS_REPO') or Path(__file__).resolve().parents[3])   # .claude/skills/vanilla-update/
HMPS = REPO / 'Historical MP Series'
TOOL = Path(__file__).resolve().parent
WORK_ROOT = REPO.parent / 'HMPS_backups'
KIT_ROOT = Path(os.environ.get('HMPS_VU_KIT') or WORK_ROOT / 'vanilla_update_kits')

BINARY_EXT = {'.dds', '.png', '.tga', '.bmp', '.jpg', '.jpeg', '.mesh', '.anim', '.bank', '.ogg',
              '.wav', '.mp3', '.ttf', '.otf', '.cur', '.ico', '.bk2', '.webm', '.cso', '.psd'}
SCRIPT_EXT = {'.txt', '.gui', '.gfx', '.asset'}
PREFIXES = ('REPLACE_OR_CREATE', 'INJECT_OR_CREATE', 'TRY_REPLACE', 'TRY_INJECT', 'REPLACE', 'INJECT')
INJECT_LIKE = {'INJECT', 'TRY_INJECT', 'INJECT_OR_CREATE'}
ADDITIVE_DBS = {'common/on_actions'}          # plain keys here add to vanilla instead of replacing
OPS = {'=', '<', '>', '<=', '>=', '!=', '?='}
READY = {'port', 'interferes', 'approved', 'keep'}
DECISIONS = READY | {'conflict', 'unsure'}
COORD_KINDS = {'stale_base', 'vanilla_file_removed', 'vanilla_file_added', 'no_base'}
NEAR = 3                                       # HMPS and vanilla edits this close (lines) get a card
DOCS_HEAD = '\n## Removed triggers, effects and modifiers (from script_docs)'

TOK = re.compile(r'\s+|#[^\n]*|"[^"\n]*"?|[{}]|[<>!?]=|[=<>]|[^\s{}=<>#"!?]+|.', re.S)
LOC_RE = re.compile(r'(?m)^[ \t]*([^\s:#"]+):[0-9]*[ \t]*(".*)$')
GUI_RE = re.compile(r'(?m)^[ \t]*(type|template)[ \t]+([A-Za-z0-9_.\-]+)[ \t]*(?:=[ \t]*[A-Za-z0-9_.\-]*[ \t]*)?\{')
HEAD_RE = re.compile(r'^=== (.+?) ===$')
WORD_RE = re.compile(r'[A-Za-z0-9_.:\-]+')
RENAME_RE = re.compile(r'^\s*rename:\s*(\S+)\s*->\s*(\S+)\s*$', re.M)

SYSTEMS = [
    ('loc', ('localization/',)),
    ('gui', ('gui/', 'gfx/')),
    ('map', ('map_data/', 'common/history/', 'common/strategic_regions/', 'common/country_definitions/',
             'common/country_creation/', 'common/terrain')),
    ('politics', ('common/laws/', 'common/law_groups/', 'common/interest_group', 'common/ideologies/',
                  'common/political_movements/', 'common/parties/', 'common/amendments/',
                  'common/institutions/', 'common/diplomatic_', 'common/treaty_articles/',
                  'common/subject_types/', 'common/power_bloc', 'common/character_traits/',
                  'common/decrees/', 'common/discrimination_traits/', 'common/acceptance_statuses/',
                  'common/government_types/', 'common/movement')),
    ('economy', ('common/buildings/', 'common/building_groups/', 'common/production_method', 'common/goods/',
                 'common/pop_types/', 'common/modifier_type_definitions/', 'common/static_modifiers/',
                 'common/technology/', 'common/company_', 'common/buy_packages/', 'common/defines/',
                 'common/script_values/', 'common/state_traits/', 'common/combat_unit', 'common/military')),
    ('events', ('events/', 'common/journal_entries/', 'common/on_actions/', 'common/scripted_',
                'common/character_interactions/', 'common/objectives', 'common/ai_')),
]

KIND_HELP = {
    'conflict': 'HMPS and vanilla both changed these lines. Write the final text in RESULT.',
    'near_change': 'HMPS and vanilla changed lines next to each other. RESULT holds the automatic merge: '
                   'check that the vanilla change does not alter the HMPS effect.',
    'inject_overlap': 'Vanilla changed fields that this HMPS INJECT also sets. RESULT = the HMPS block; edit it '
                      'if the vanilla change must be carried in.',
    'vanilla_object_removed': 'Vanilla no longer defines this object. RESULT = the HMPS block; (empty) deletes it.',
    'vanilla_object_added': 'Vanilla added an object with the same name as this HMPS one.',
    'define_changed': 'Vanilla changed a define that HMPS also sets. RESULT = the HMPS line.',
    'define_removed': 'Vanilla removed a define that HMPS sets. RESULT = the HMPS line; (empty) deletes it.',
    'loc_changed': 'Vanilla changed the text of a loc key HMPS overrides. RESULT = the HMPS line.',
    'removed_reference': 'HMPS uses a name vanilla removed. RESULT: one "rename: OLD -> NEW" line per rename '
                         '(applied to the listed files), or decide keep / conflict.',
    'stale_base': 'Coordinator only. The HMPS file looks based on an older vanilla; its merge is held until '
                  'this card is decided (keep = merge is fine).',
    'vanilla_file_removed': 'Coordinator only. Vanilla deleted or moved the file this HMPS file replaces.',
    'vanilla_file_added': 'Coordinator only. Vanilla added a file at the path of this HMPS file.',
    'no_base': 'Coordinator only. The old vanilla copy lacks this folder (git does not track it), so no '
               'three-way merge: compare the HMPS file with the new vanilla file by hand.',
    'format_change': 'HMPS-only object written in a format the new vanilla removed (journal entries: '
                     'complete/fail/invalid/on_timeout -> outcome blocks). RESULT holds the automatic '
                     'conversion: check it keeps the HMPS effect (triggers, effects, headers, timeout), '
                     'then decide interferes; conflict if the conversion cannot keep it.',
    'vanilla_history_change': 'Review only (apply ignores it). Vanilla changed starting history in a file HMPS '
                              'does not override, and HMPS history sets the same key (BASE/NEW: vanilla; '
                              'HMPS: the HMPS blocks). Both load in game. Decide keep if the HMPS history '
                              'still fits; else put the needed HMPS change in PROPOSAL and decide conflict.',
}


# ---------------------------------------------------------------- text helpers

def norm_bytes(b):
    bom = b.startswith(b'\xef\xbb\xbf')
    if bom:
        b = b[3:]
    crlf = b'\r\n' in b
    return b.decode('utf-8', 'surrogateescape').replace('\r\n', '\n'), bom, crlf


def read(p):
    return norm_bytes(Path(p).read_bytes())


def write(p, text, bom, crlf):
    if crlf:
        text = text.replace('\n', '\r\n')
    b = text.encode('utf-8', 'surrogateescape')
    Path(p).write_bytes((b'\xef\xbb\xbf' if bom else b'') + b)


def sha(text):
    return hashlib.sha1(text.encode('utf-8', 'surrogateescape')).hexdigest()


def ws(s):
    return ' '.join(s.split())


def is_binary(rel):
    return Path(rel).suffix.lower() in BINARY_EXT


def system_of(rel):
    for name, pre in SYSTEMS:
        if rel.startswith(pre):
            return name
    return 'other'


def db_of(rel):
    p = rel.split('/')
    ext = Path(rel).suffix.lower()
    if p[0] == 'localization':
        return 'LOC' if ext == '.yml' else None
    if p[0] == 'gui':
        return 'GUI' if ext == '.gui' else None
    if ext != '.txt':
        return None
    if p[0] == 'common' and len(p) > 2:
        if p[1] == 'history':
            return None
        return 'DEFINES' if p[1] == 'defines' else 'common/' + p[1]
    if p[0] == 'events':
        return 'events'
    if rel.startswith('map_data/state_regions/'):
        return 'map_data/state_regions'
    return None


DB_SRC = {'LOC': ('localization/english', '.yml'), 'GUI': ('gui', '.gui'), 'DEFINES': ('common/defines', '.txt')}


# ---------------------------------------------------------------- Paradox script parsing

def top_level(text, pos=0, end=None):
    """Depth-0 statements of text[pos:end] as (key, start, end, inner_start, inner_end)."""
    end = len(text) if end is None else end
    out = []
    depth = 0
    key, start, vend, stage, inner = None, 0, 0, 0, 0     # stage 0 none, 1 key, 2 op, 3 value
    for m in TOK.finditer(text, pos, end):
        s = m.group()
        c = s[0]
        if c.isspace() or c == '#':
            continue
        if depth:
            if s == '{':
                depth += 1
            elif s == '}':
                depth -= 1
                if depth == 0:
                    out.append((key, start, m.end(), inner, m.start()))
                    key, stage = None, 0
            continue
        if s == '{':
            if stage == 0:
                key, start = None, m.start()
            depth, inner = 1, m.end()
            continue
        if s == '}':
            if stage in (1, 3):
                out.append((key, start, vend, None, None))
            key, stage = None, 0
            continue
        if s in OPS:
            if stage == 1:
                stage = 2
            continue
        if stage == 2:
            stage, vend = 3, m.end()
            continue
        if stage == 1:
            key, vend = key + ' ' + s, m.end()
            continue
        if stage == 3:
            out.append((key, start, vend, None, None))
        key, start, vend, stage = s, m.start(), m.end(), 1
    if stage in (1, 3):
        out.append((key, start, vend, None, None))
    return out


def block_end(text, i):
    depth = 0
    for m in TOK.finditer(text, i):
        s = m.group()
        if s == '{':
            depth += 1
        elif s == '}':
            depth -= 1
            if depth == 0:
                return m.end()
    return len(text)


def brace_balance(text):
    depth, neg = 0, False
    for m in TOK.finditer(text):
        s = m.group()
        if s == '{':
            depth += 1
        elif s == '}':
            depth -= 1
            neg = neg or depth < 0
    return depth, neg


def split_prefix(key):
    if ':' in key:
        p, n = key.split(':', 1)
        if p in PREFIXES:
            return p, n
    return '', key


def entries(db, text):
    """Definitions in one file as (prefix, name, start, end)."""
    out = []
    if db == 'LOC':
        for m in LOC_RE.finditer(text):
            out.append(('', m.group(1), m.start(1), m.end()))
    elif db == 'GUI':
        for m in GUI_RE.finditer(text):
            out.append(('', m.group(1) + ' ' + m.group(2), m.start(1), block_end(text, m.end() - 1)))
    elif db == 'DEFINES':
        for ns, s, e, bs, be in top_level(text):
            if ns and bs is not None:
                for k, s2, e2, _, _ in top_level(text, bs, be):
                    if k:
                        out.append(('', ns + '.' + k, s2, e2))
    else:
        for key, s, e, _, _ in top_level(text):
            if not key or key.startswith('@') or key == 'namespace':
                continue
            p, n = split_prefix(key)
            out.append((p, n, s, e))
    return out


def fields_of(obj):
    """Second-level statements of one object: key -> list of normalized texts."""
    st = top_level(obj)
    res = defaultdict(list)
    if st and st[0][3] is not None:
        for k, s, e, _, _ in top_level(obj, st[0][3], st[0][4]):
            if k:
                res[k].append((ws(obj[s:e]), obj[s:e]))
    return res


def loc_value(t):
    m = LOC_RE.match(t)
    return m.group(2) if m else t


def strip_key(t):
    return t.split('=', 1)[1] if '=' in t else t


# ---------------------------------------------------------------- three-way merge

def sync_regions(base, a, b):
    ma = difflib.SequenceMatcher(None, base, a).get_matching_blocks()
    mb = difflib.SequenceMatcher(None, base, b).get_matching_blocks()
    ia = ib = 0
    out = []
    while ia < len(ma) and ib < len(mb):
        abase, amatch, alen = ma[ia]
        bbase, bmatch, blen = mb[ib]
        i, j = max(abase, bbase), min(abase + alen, bbase + blen)
        if i < j:
            out.append((i, j, amatch + i - abase, amatch + j - abase, bmatch + i - bbase, bmatch + j - bbase))
        if abase + alen < bbase + blen:
            ia += 1
        else:
            ib += 1
    out.append((len(base), len(base), len(a), len(a), len(b), len(b)))
    return out


def merge_regions(base, a, b):
    """Regions (kind, base_lines, ours_lines, theirs_lines); kind sync/same/ours/theirs/conflict."""
    iz = ia = ib = 0
    regs = []
    for zm, ze, am, ae, bm, be in sync_regions(base, a, b):
        zz, aa, bb = base[iz:zm], a[ia:am], b[ib:bm]
        if zz or aa or bb:
            if aa == bb:
                kind = 'same'
            elif aa == zz:
                kind = 'theirs'
            elif bb == zz:
                kind = 'ours'
            else:
                kind = 'conflict'
            regs.append((kind, zz, aa, bb))
        if ze > zm:
            regs.append(('sync', base[zm:ze], a[am:ae], b[bm:be]))
        iz, ia, ib = ze, ae, be
    out = []
    for kind, zz, aa, bb in regs:           # whitespace-only edits are not edits
        za, sa, sb = ws(''.join(zz)), ws(''.join(aa)), ws(''.join(bb))
        if kind == 'conflict':
            kind = 'same' if sa == sb else 'theirs' if sa == za else 'ours' if sb == za else kind
        elif kind == 'ours' and sa == za:
            kind = 'ours_ws'
        elif kind == 'theirs' and sb == za:
            kind = 'theirs_ws'
        out.append((kind, zz, aa, bb))
    return out


DATA_TABLES = ('map_data/', 'common/history/', 'localization/')   # keys there do not interact


def changed_keys(span, side):
    """Keys of the lines one side changed in a cluster ('}' and other bare lines count as keys)."""
    keys = set()
    for kind, zz, aa, bb in span:
        if kind == side:
            for l in zz + (aa if side == 'ours' else bb):
                s = l.split('#', 1)[0].strip()
                if s:
                    keys.add(s.split('=', 1)[0].strip())
    return keys


def region_out(r):
    return ''.join(r[3] if r[0] in ('theirs', 'theirs_ws') else r[2])


def line_counter(text):
    return Counter(l.strip() for l in text.split('\n') if l.strip() and not l.strip().startswith('#'))


def ndiff(a, b):
    sm = difflib.SequenceMatcher(None, a, b)
    return sum(max(i2 - i1, j2 - j1) for t, i1, i2, j1, j2 in sm.get_opcodes() if t != 'equal')


def git(*args):
    r = subprocess.run(['git', '-C', str(REPO)] + list(args), capture_output=True)
    return r.stdout.decode('utf-8', 'replace')


def git_blobs(specs):
    if not specs:
        return {}
    r = subprocess.run(['git', '-C', str(REPO), 'cat-file', '--batch'],
                       input=''.join(s + '\n' for s in specs).encode('utf-8'), capture_output=True)
    out, pos, res = r.stdout, 0, {}
    for s in specs:
        nl = out.index(b'\n', pos)
        header = out[pos:nl].decode('utf-8', 'replace')
        pos = nl + 1
        if header.endswith('missing') or 'ambiguous' in header:
            res[s] = None
            continue
        size = int(header.rsplit(' ', 1)[1])
        res[s] = norm_bytes(out[pos:pos + size])[0]
        pos += size + 1
    return res


# ---------------------------------------------------------------- vanilla index

class Index:
    def __init__(self, old, new):
        self.roots = (old, new)
        self.cache = {}

    def rels(self, root, db):
        sub, ext = DB_SRC.get(db, (db, '.txt'))
        base = root / sub
        if not base.is_dir():
            return []
        out = []
        for p in base.rglob('*' + ext):
            rel = p.relative_to(root).as_posix()
            if db in DB_SRC or db_of(rel) == db:
                out.append(rel)
        return out

    def get(self, db):
        if db not in self.cache:
            old, new = self.roots
            oi, ni = {}, {}
            for rel in sorted(set(self.rels(old, db)) | set(self.rels(new, db))):
                to = read(old / rel)[0] if (old / rel).is_file() else None
                tn = read(new / rel)[0] if (new / rel).is_file() else None
                eo = entries(db, to) if to is not None else []
                for _, n, s, e in eo:
                    oi.setdefault(n, (rel, to[s:e]))
                if tn is not None:
                    for _, n, s, e in (eo if tn == to else entries(db, tn)):
                        ni.setdefault(n, (rel, tn[s:e]))
            self.cache[db] = (oi, ni)
        return self.cache[db]


def script_dbs(root):
    out = set()
    if (root / 'common').is_dir():
        out |= {'common/' + d.name for d in (root / 'common').iterdir()
                if d.is_dir() and d.name not in ('history', 'defines')}
    if (root / 'events').is_dir():
        out.add('events')
    if (root / 'map_data/state_regions').is_dir():
        out.add('map_data/state_regions')
    return out


def hmps_files():
    out = []
    for p in HMPS.rglob('*'):
        if p.is_file():
            rel = p.relative_to(HMPS).as_posix()
            if '/' in rel and not rel.startswith('.metadata/') and not rel.lower().endswith('.md'):
                out.append(rel)
    return sorted(out)


def rel_path(x):
    p = Path(x)
    return p if p.is_absolute() else (REPO / p)


# ---------------------------------------------------------------- cards

SECTIONS = ['CONTEXT BEFORE', 'BASE', 'HMPS', 'NEW', 'CONTEXT AFTER', 'DECISION', 'REASON', 'RESULT', 'PROPOSAL']


def section_label(name, oldv, newv):
    return {'CONTEXT BEFORE': 'CONTEXT BEFORE (HMPS, unchanged)', 'BASE': 'BASE (vanilla %s)' % oldv,
            'HMPS': 'HMPS (current)', 'NEW': 'NEW (vanilla %s)' % newv,
            'CONTEXT AFTER': 'CONTEXT AFTER (HMPS, unchanged)',
            'DECISION': 'DECISION (port | interferes | conflict | unsure | keep)',
            'REASON': 'REASON (one line)', 'RESULT': 'RESULT (final text for the HMPS section)',
            'PROPOSAL': 'PROPOSAL (conflict only: HMPS intent + options for the user)'}[name]


def card_text(c, oldv, newv):
    head = ['id: ' + c['id'], 'batch: ' + c['batch'], 'kind: ' + c['kind'], 'hmps_file: ' + c['hmps_file']]
    for k in ('object', 'vanilla_file', 'hmps_lines', 'files', 'note'):
        if c.get(k):
            head.append('%s: %s' % (k, c[k]))
    head.append('help: ' + KIND_HELP[c['kind']])
    parts = ['\n'.join(head)]
    for name in SECTIONS:
        parts.append('=== %s ===\n%s' % (section_label(name, oldv, newv), c['sec'].get(name, '').rstrip('\n')))
    return '\n'.join(parts) + '\n'


def parse_card(path):
    text = path.read_bytes().decode('utf-8', 'surrogateescape').replace('\r\n', '\n')
    fields, secs, cur, buf = {}, {}, None, []
    for line in text.split('\n'):
        m = HEAD_RE.match(line)
        if m:
            if cur:
                secs[cur] = '\n'.join(buf)
            cur, buf = m.group(1).split(' (')[0].strip(), []
        elif cur is None:
            if ':' in line:
                k, v = line.split(':', 1)
                fields[k.strip()] = v.strip()
        else:
            buf.append(line)
    if cur:
        secs[cur] = '\n'.join(buf)
    secs = {k: v.strip('\n') for k, v in secs.items()}
    dec = secs.get('DECISION', '').split()
    fields['decision'] = dec[0].lower().strip('.,:;') if dec else ''
    fields['sec'] = secs
    fields['path'] = path
    return fields


def load_cards(ver):
    cdir = KIT_ROOT / ver / 'cards'
    return {c['id']: c for c in (parse_card(p) for p in sorted(cdir.rglob('*.txt')))} if cdir.is_dir() else {}


def model_for(batch):
    if batch == 'coordinator':
        return 'opus (coordinator)'
    return 'haiku' if batch.startswith('loc') else 'sonnet'


# ---------------------------------------------------------------- manifest

class Manifest:
    def __init__(self, a, start_id=0):
        self.a = a
        self.cards, self.items = [], []
        self.next_card = start_id
        self.info = defaultdict(list)
        self.counts = Counter()
        self.hmps_texts = {}
        for rel in hmps_files():
            if not is_binary(rel):
                self.hmps_texts[rel] = read(HMPS / rel)[0]

    def new_card(self, kind, hmps_file, system, **kw):
        self.next_card += 1
        c = dict(id='C%04d' % self.next_card, kind=kind, hmps_file=hmps_file, system=system, sec={}, batch='')
        c.update(kw)
        self.cards.append(c)
        return c

    def new_item(self, **kw):
        kw['id'] = 'I%04d' % (len(self.items) + 1)
        self.items.append(kw)
        return kw

    # -- full-file overrides
    def do_file(self, rel):
        ph, po, pn = HMPS / rel, self.old / rel, self.new / rel
        sysn = system_of(rel)
        if is_binary(rel):
            bo = po.read_bytes() if po.is_file() else None
            bn = pn.read_bytes() if pn.is_file() else None
            if bo is None and not (self.old / rel.split('/')[0]).is_dir():
                self.info['binary_no_base'].append(rel)
            elif bo == bn:
                self.counts['unchanged_files'] += 1
            elif bn is None:
                self.new_card('vanilla_file_removed', rel, sysn, vanilla_file=rel, note='binary file')
            else:
                self.info['binary_changed'].append(rel)
            return
        th = self.hmps_texts[rel]
        to = read(po)[0] if po.is_file() else None
        tn = read(pn)[0] if pn.is_file() else None
        if to is None and not (self.old / rel.split('/')[0]).is_dir():
            if tn is not None and ws(th) == ws(tn):
                self.counts['unchanged_files'] += 1
            else:
                self.new_card('no_base', rel, sysn, vanilla_file=rel,
                              note='old vanilla has no %s/ folder; HMPS differs from new vanilla in %d lines'
                                   % (rel.split('/')[0], ndiff(th.split('\n'), (tn or '').split('\n'))))
            return
        if to == tn:
            self.counts['unchanged_files'] += 1
            return
        if tn is None:
            db, moved = db_of(rel), set()
            if db and to is not None:
                ni = self.index.get(db)[1]
                moved = {ni[n][0] for _, n, _, _ in entries(db, to) if n in ni}
            self.new_card('vanilla_file_removed', rel, sysn, vanilla_file=rel,
                          note='objects now in: ' + (', '.join(sorted(moved)) or 'nowhere (removed)'))
            return
        if to is None:
            self.new_card('vanilla_file_added', rel, sysn, vanilla_file=rel,
                          note='HMPS file now shadows a vanilla file that did not exist in the old version')
            return
        self.counts['changed_files'] += 1
        n0 = len(self.cards)
        segs, vr = self.merge(th, to, tn, rel, rel, 1, '', '')
        self.new_item(type='file', hmps=rel, file_sha=sha(th), segments=segs, vanilla_removed=vr,
                      cards=[c['id'] for c in self.cards[n0:]],
                      hmps_edits=list((line_counter(th) - line_counter(to)).elements()))
        self.changed_files.append(rel)

    # -- object overrides in HMPS files with their own names
    def do_objects(self, rel):
        db = db_of(rel)
        if db is None:
            self.info['hmps_only'].append(rel)
            return
        th = self.hmps_texts[rel]
        oi, ni = self.index.get(db)
        matched = 0
        for prefix, name, s, e in entries(db, th):
            if db in ADDITIVE_DBS and not prefix:
                continue
            o, n = oi.get(name), ni.get(name)
            if o is None and n is None:
                continue
            matched += 1
            self.obj(rel, db, th, prefix, name, s, e, o, n)
        if matched:
            self.info['partial'].append('%s (%d objects)' % (rel, matched))
        else:
            self.info['hmps_only'].append(rel)

    def obj(self, rel, db, th, prefix, name, s, e, o, n):
        obj = th[s:e]
        line0 = th.count('\n', 0, s) + 1
        label = (prefix + ':' if prefix else '') + name
        vrel = (n or o)[0]
        sysn = system_of(rel)
        lines = '%d-%d' % (line0, line0 + obj.count('\n'))

        def single(kind, base, new, note=''):
            c = self.new_card(kind, rel, sysn, object=label, vanilla_file=vrel, hmps_lines=lines, note=note)
            c['sec'] = {'BASE': base, 'HMPS': obj, 'NEW': new, 'RESULT': obj}
            vr = list((line_counter(base) - line_counter(new)).elements())
            self.new_item(type='object', hmps=rel, orig=obj, segments=[{'card': c['id'], 'hmps': obj}],
                          vanilla_removed=vr)

        if db == 'LOC':
            if o and n and ws(loc_value(o[1])) != ws(loc_value(n[1])):
                single('loc_changed', o[1], n[1])
            elif o and not n:
                self.info['loc_removed'].append('%s: %s' % (rel, name))
            else:
                self.counts['unchanged_objects'] += 1
            return
        if db == 'DEFINES':
            if o and n and ws(o[1]) != ws(n[1]):
                single('define_changed', o[1], n[1])
            elif o and not n:
                single('define_removed', o[1], '')
            else:
                self.counts['unchanged_objects'] += 1
            return
        if n is None:
            single('vanilla_object_removed', o[1], '')
            return
        if o is None:
            single('vanilla_object_added', '', n[1])
            return
        if ws(o[1]) == ws(n[1]):
            self.counts['unchanged_objects'] += 1
            return
        if prefix in INJECT_LIKE:
            fo, fn, fh = fields_of(o[1]), fields_of(n[1]), fields_of(obj)
            changed = [k for k in fh if [x[0] for x in fo.get(k, [])] != [x[0] for x in fn.get(k, [])]]
            if changed:
                single('inject_overlap', '\n'.join(x[1] for k in changed for x in fo.get(k, [])),
                       '\n'.join(x[1] for k in changed for x in fn.get(k, [])),
                       'vanilla changed fields this INJECT sets: ' + ', '.join(changed))
            else:
                self.counts['inject_target_changed_elsewhere'] += 1
            return
        if not prefix and db != 'GUI':
            self.info['plain'].append('%s: %s' % (rel, name))
        ours = obj[len(prefix) + 1:] if prefix else obj
        self.counts['changed_objects'] += 1
        segs, vr = self.merge(ours, o[1], n[1], rel, vrel, line0, label, prefix + ':' if prefix else '')
        self.new_item(type='object', hmps=rel, orig=obj, segments=segs, vanilla_removed=vr,
                      hmps_edits=list((line_counter(ours) - line_counter(o[1])).elements()))

    def merge(self, ours_t, base_t, theirs_t, hmps_rel, vrel, line0, label, prefix):
        a, z, b = ours_t.splitlines(True), base_t.splitlines(True), theirs_t.splitlines(True)
        regs = merge_regions(z, a, b)
        idx = [k for k, r in enumerate(regs) if r[0] in ('ours', 'theirs', 'conflict')]
        clusters = []
        for k in idx:
            if clusters and sum(len(regs[j][2]) for j in range(clusters[-1][-1] + 1, k)) <= NEAR:
                clusters[-1].append(k)
            else:
                clusters.append([k])
        carded = {}
        for c in clusters:
            kinds = {regs[k][0] for k in c}
            if 'conflict' in kinds:
                carded[c[0]] = (c[-1], 'conflict')
            elif 'ours' in kinds and 'theirs' in kinds:
                span = regs[c[0]:c[-1] + 1]
                if hmps_rel.startswith(DATA_TABLES) and \
                        not (changed_keys(span, 'ours') & changed_keys(span, 'theirs')):
                    self.counts['auto_near_disjoint'] += 1
                else:
                    carded[c[0]] = (c[-1], 'near_change')
        segs = [prefix] if prefix else []
        line, k = 0, 0
        while k < len(regs):
            if k in carded:
                e, kind = carded[k]
                span = regs[k:e + 1]
                aa = ''.join(''.join(r[2]) for r in span)
                na = sum(len(r[2]) for r in span)
                c = self.new_card(kind, hmps_rel, system_of(hmps_rel), object=label, vanilla_file=vrel,
                                  hmps_lines='%d-%d' % (line0 + line, line0 + line + max(na, 1) - 1))
                c['sec'] = {'CONTEXT BEFORE': ''.join(a[max(0, line - 3):line]),
                            'BASE': ''.join(''.join(r[1]) for r in span), 'HMPS': aa,
                            'NEW': ''.join(''.join(r[3]) for r in span),
                            'CONTEXT AFTER': ''.join(a[line + na:line + na + 3]),
                            'RESULT': ''.join(region_out(r) for r in span) if kind == 'near_change' else ''}
                segs.append({'card': c['id'], 'hmps': aa})
                line += na
                k = e + 1
                continue
            segs.append(region_out(regs[k]))
            line += len(regs[k][2])
            k += 1
        out = []
        for s in segs:
            if isinstance(s, str) and out and isinstance(out[-1], str):
                out[-1] += s
            else:
                out.append(s)
        vr = list((line_counter(base_t) - line_counter(theirs_t)).elements())
        return out, vr

    # -- vanilla history files HMPS does not override (both load, so changes can clash with HMPS history)
    def history_changes(self):
        def blocks(text):       # (TOP, key) -> [(start, end)] of depth-2 statements, e.g. (BUILDINGS, s:STATE_X)
            out = defaultdict(list)
            for top, _, _, i0, i1 in top_level(text):
                if i0 is not None and top:
                    for key, s, e, _, _ in top_level(text, i0, i1):
                        if key:
                            out[(split_prefix(top)[1], key)].append((s, e))
            return out
        hm = defaultdict(list)                  # (TOP, key) -> [(hmps rel, line, text)]
        for rel, th in self.hmps_texts.items():
            if rel.startswith('common/history/') and rel.endswith('.txt'):
                for k, spans in blocks(th).items():
                    hm[k] += [(rel, th.count('\n', 0, s) + 1, th[s:e]) for s, e in spans]
        rels = set()
        for root in (self.old, self.new):
            d = root / 'common' / 'history'
            if d.is_dir():
                rels |= {p.relative_to(root).as_posix() for p in d.rglob('*.txt')}
        for rel in sorted(rels):
            if (HMPS / rel).is_file():
                continue
            to = read(self.old / rel)[0] if (self.old / rel).is_file() else ''
            tn = read(self.new / rel)[0] if (self.new / rel).is_file() else ''
            if to == tn:
                continue
            bo, bn = blocks(to), blocks(tn)
            txt = lambda t, b, k: '\n'.join(t[s:e] for s, e in b.get(k, [])) or '(none)'
            for k in sorted(bo.keys() | bn.keys()):
                o, n = txt(to, bo, k), txt(tn, bn, k)
                if ws(o) == ws(n):
                    continue
                if k not in hm:
                    self.counts['history_changed_not_in_hmps'] += 1
                    continue
                hits = hm[k]
                shown = '\n'.join(t for _, _, t in hits).split('\n')
                c = self.new_card('vanilla_history_change', hits[0][0], system_of(rel), object='%s > %s' % k,
                                  vanilla_file=rel, note='HMPS sets it in: ' + '; '.join(
                                      '%s:%d' % (r, l) for r, l, _ in hits[:8]) + (' ...' if len(hits) > 8 else ''))
                c['sec'] = {'BASE': o, 'NEW': n, 'HMPS': '\n'.join(shown[:80]) + (
                    '\n# ... %d more lines' % (len(shown) - 80) if len(shown) > 80 else '')}

    # -- HMPS files based on an older vanilla than --old
    def stale_check(self):
        log = [l.split('\t', 1) for l in git('log', '--format=%h\t%s', '--', 'basegame-ver').splitlines() if l]
        commits = log[self.a.skip_commits:self.a.skip_commits + 3]
        specs = ['%s:basegame-ver/%s' % (h, rel) for h, _ in commits for rel in self.changed_files]
        blobs = git_blobs(specs)
        for rel in self.changed_files:
            th = self.hmps_texts[rel].split('\n')
            d0 = ndiff(th, read(self.old / rel)[0].split('\n'))
            best = None
            for h, subj in commits:
                t = blobs.get('%s:basegame-ver/%s' % (h, rel))
                if t is None:
                    continue
                d = ndiff(th, t.split('\n'))
                if d <= d0 * 0.8 and d0 - d >= 5 and (best is None or d < best[0]):
                    best = (d, h, subj)
            if best:      # re-merge against the vanilla version HMPS is really based on
                it = next(i for i in self.items if i['hmps'] == rel and i['type'] == 'file')
                drop = set(it['cards'])
                self.cards = [c for c in self.cards if c['id'] not in drop]
                n0 = len(self.cards)
                base = blobs['%s:basegame-ver/%s' % (best[1], rel)]
                it['segments'], it['vanilla_removed'] = self.merge(self.hmps_texts[rel], base,
                                                                   read(self.new / rel)[0], rel, rel, 1, '', '')
                it['cards'] = [c['id'] for c in self.cards[n0:]]
                self.info['rebased'].append('%s: merged against %s "%s" (HMPS differs from it in %d lines, '
                                            'from %s in %d)' % (rel, best[1], best[2], best[0], self.a.old_ver, d0))

    # -- names vanilla removed that HMPS still uses
    def hmps_defined(self):
        names = set()
        for rel, t in self.hmps_texts.items():
            db = db_of(rel)
            if db and db not in ('LOC', 'GUI', 'DEFINES'):
                names |= {n for _, n, _, _ in entries(db, t)}
        return names

    def ref_cards(self, removed, added, bodies, batch_system):
        occ = defaultdict(list)
        for rel, text in self.hmps_texts.items():
            yml = rel.endswith('.yml')
            for ln, line in enumerate(text.split('\n'), 1):
                body = line if yml else line.split('#', 1)[0]
                lead = len(line) - len(line.lstrip())
                for m in WORD_RE.finditer(body):
                    w = m.group()
                    for cand in {w} | set(re.split(r'[:.]', w)):
                        if cand in removed and not (yml and m.start() == lead):
                            occ[cand].append((rel, ln, line.strip()[:160]))
        for name in sorted(occ):
            hits = occ[name]
            src = removed[name]
            files = sorted({h[0] for h in hits})
            c = self.new_card('removed_reference', files[0], batch_system, object=name, files='; '.join(files),
                              note='%s: removed in vanilla %s; HMPS uses it %d times. %s'
                                   % (src, self.a.ver, len(hits), self.suggest(name, added.get(src, {}), bodies.get(name))))
            listing = '\n'.join('%s:%d: %s' % h for h in hits[:30])
            if len(hits) > 30:
                listing += '\n... %d more' % (len(hits) - 30)
            c['sec'] = {'HMPS': listing, 'BASE': '\n'.join((bodies.get(name) or '').split('\n')[:40])}

    def suggest(self, name, cands, body):
        if not cands:
            return 'No rename candidate found.'
        parts = []
        b0 = strip_key(body or '').strip().split('\n')
        if body and len(b0) >= 3 and len(cands) <= 400:     # short bodies all look alike
            scores = []
            for n2, t2 in cands.items():
                sm = difflib.SequenceMatcher(None, b0, strip_key(t2 or '').strip().split('\n'))
                if sm.real_quick_ratio() >= 0.7 and sm.quick_ratio() >= 0.7:
                    scores.append((sm.ratio(), n2))
            scores.sort(reverse=True)
            if scores and scores[0][0] >= 0.8 and (len(scores) == 1 or scores[0][0] - scores[1][0] >= 0.05):
                parts.append('Body match: %s (%.2f).' % (scores[0][1], scores[0][0]))
        close = difflib.get_close_matches(name, list(cands), n=3, cutoff=0.6)
        if close:
            parts.append('Similar new names: ' + ', '.join(close) + '.')
        return ' '.join(parts) or 'No rename candidate found.'

    def references(self):
        defined = self.hmps_defined()
        removed, added, bodies = {}, defaultdict(dict), {}
        for db in sorted(script_dbs(self.old) | script_dbs(self.new)):
            oi, ni = self.index.get(db)
            for n in oi.keys() - ni.keys():
                if n not in defined:
                    removed[n], bodies[n] = db, oi[n][1]
            for n in ni.keys() - oi.keys():
                added[db][n] = ni[n][1]
        self.ref_cards(removed, added, bodies, 'references')

    # -- batching and output
    def assign_batches(self, prefix=''):
        groups = defaultdict(list)
        for c in self.cards:
            groups['coordinator' if c['kind'] in COORD_KINDS else c['system']].append(c)
        size = self.a.batch_size
        for g, cs in groups.items():
            if g == 'coordinator':
                for c in cs:
                    c['batch'] = g
                continue
            cs.sort(key=lambda c: (c['hmps_file'], c['id']))
            chunks, cur = [], []
            for c in cs:
                if cur and ((len(cur) >= size and c['hmps_file'] != cur[-1]['hmps_file']) or len(cur) >= size * 1.5):
                    chunks.append(cur)
                    cur = []
                cur.append(c)
            if cur:
                chunks.append(cur)
            for i, ch in enumerate(chunks, 1):
                for c in ch:
                    c['batch'] = prefix + g + ('-%d' % i if len(chunks) > 1 else '')

    def write_cards(self, oldv, newv):
        for c in self.cards:
            p = KIT_ROOT / self.a.ver / 'cards' / c['batch'] / (c['id'] + '.txt')
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(card_text(c, oldv, newv).encode('utf-8', 'surrogateescape'))

    def write_tracker(self, oldv, newv):
        batches = Counter(c['batch'] for c in self.cards)
        kinds = Counter(c['kind'] for c in self.cards)
        auto = sum(1 for it in self.items if not any(isinstance(s, dict) for s in it['segments']))
        L = ['# Vanilla update %s -> %s' % (oldv, newv), '',
             'Generated %s by `vu.py manifest`. Procedure and rules: `.claude/skills/vanilla-update/SKILL.md` '
             'in the repo. Do not re-run manifest once cards have decisions.'
             % datetime.date.today().isoformat(), '',
             '## Summary', '',
             '- HMPS overrides whose vanilla changed: %d files, %d objects (%d merge automatically, no card)'
             % (self.counts['changed_files'], self.counts['changed_objects'], auto),
             '- Unchanged in vanilla (nothing to do): %d files, %d objects'
             % (self.counts['unchanged_files'], self.counts['unchanged_objects']),
             '- INJECTs whose target changed only in fields HMPS does not set: %d'
             % self.counts['inject_target_changed_elsewhere'],
             '- Adjacent edits merged automatically because they touch different keys in data tables '
             '(map_data, history, loc): %d' % self.counts['auto_near_disjoint'],
             '- Cards: %d (%s)' % (len(self.cards), ', '.join('%s %d' % kv for kv in sorted(kinds.items()))),
             '- Original HMPS files with no vanilla equivalent: %d, listed in `hmps_only.md`'
             % len(self.info['hmps_only']), '',
             '## Batches', '',
             'Set Status to done when a batch is finished (`vu.py status` shows live decision counts).', '',
             '| Batch | Cards | Model | Status |', '|---|---|---|---|']
        for b in sorted(batches):
            L.append('| %s | %d | %s | open |' % (b, batches[b], model_for(b)))
        L += ['', '## Cards', '', '| Card | Batch | Kind | HMPS file | Object |', '|---|---|---|---|---|']
        for c in sorted(self.cards, key=lambda c: (c['batch'], c['id'])):
            L.append('| %s | %s | %s | %s | %s |' % (c['id'], c['batch'], c['kind'], c['hmps_file'],
                                                     (c.get('object') or '').replace('|', '/')))
        for key, title in (('binary_changed', 'Binary files vanilla changed (HMPS version kept, no action)'),
                           ('binary_no_base', 'Binary HMPS overrides with no old vanilla copy (HMPS version kept)'),
                           ('rebased', 'HMPS files based on an older vanilla, merged against that version'),
                           ('plain', 'Plain-key overrides (no REPLACE: prefix) that were merged'),
                           ('loc_removed', 'Loc keys HMPS overrides that vanilla removed (now HMPS-only text)'),
                           ('partial', 'HMPS files that override vanilla objects by name')):
            if self.info[key]:
                L += ['', '## ' + title, ''] + ['- ' + x for x in sorted(self.info[key])]
        L += ['', '## At apply (by hand)', '', '- (Steps apply cannot do: deleting a no_base file, hand merges '
              'from the "Check by hand" list, new override files. One line each, with the card id.)',
              '', '## Follow-ups', '', '- (Things to test in game or revisit later, with card ids. Handed to a '
              'new session at the end, SKILL.md step 5.7; they are not update work.)',
              '', '## Coordinator state', '', '- (User decisions with dates, and where the review stands, so a '
              'new session can pick up.)']
        out = KIT_ROOT / self.a.ver
        (out / 'tracker.md').write_text('\n'.join(L) + '\n', encoding='utf-8')
        (out / 'hmps_only.md').write_text(
            '# Original HMPS files (no vanilla equivalent by path or object name)\n\nLeft as they are for this '
            'update.\n\n' + '\n'.join('- ' + x for x in sorted(self.info['hmps_only'])) + '\n', encoding='utf-8')


def cmd_manifest(a):
    cards = load_cards(a.ver)
    decided = [c for c in cards.values() if c['decision']]
    if decided and not a.force:
        sys.exit('%d cards already have decisions; refusing to overwrite them (use --force).' % len(decided))
    for c in cards.values():
        c['path'].unlink()
    for d in (KIT_ROOT / a.ver / 'cards').glob('*'):
        if d.is_dir() and not any(d.iterdir()):
            d.rmdir()
    M = Manifest(a)
    M.old, M.new = rel_path(a.old), rel_path(a.new)
    M.index = Index(M.old, M.new)
    M.changed_files = []
    files = sorted(M.hmps_texts.keys() | {r for r in hmps_files() if is_binary(r)})
    for i, rel in enumerate(files, 1):
        if i % 100 == 0:
            print('  %d/%d HMPS files' % (i, len(files)), file=sys.stderr)
        if (M.old / rel).is_file() or (M.new / rel).is_file():
            M.do_file(rel)
        elif is_binary(rel):
            M.info['hmps_only'].append(rel)
        else:
            M.do_objects(rel)
    print('  base check', file=sys.stderr)
    M.stale_check()
    print('  removed names', file=sys.stderr)
    M.references()
    print('  vanilla history HMPS also sets', file=sys.stderr)
    M.history_changes()
    M.assign_batches()
    (KIT_ROOT / a.ver).mkdir(parents=True, exist_ok=True)
    M.write_cards(a.old_ver, a.ver)
    M.write_tracker(a.old_ver, a.ver)
    work = WORK_ROOT / ('vanilla_update_' + a.ver)
    work.mkdir(parents=True, exist_ok=True)
    (work / 'items.json').write_text(json.dumps({'old_ver': a.old_ver, 'ver': a.ver, 'items': M.items}), encoding='utf-8')
    (work / 'applied.json').write_text('[]', encoding='utf-8')
    print('Cards: %d in %s; items: %d; staged data: %s' % (len(M.cards), KIT_ROOT / a.ver / 'cards', len(M.items), work))


def cmd_docs(a):
    def names(src):      # src: a folder, or a git revision of the repo's docs/ folder
        out = {}
        for fn, rx in (('effects.log', r'(?m)^## (\S+)'), ('triggers.log', r'(?m)^## (\S+)'),
                       ('modifiers.log', r'(?m)^([A-Za-z0-9_]+):\s*$')):
            p = rel_path(src) / fn
            text = read(p)[0] if p.is_file() else git('show', '%s:docs/%s' % (src, fn))
            for n in re.findall(rx, text):
                out.setdefault(n, fn.split('.')[0])
        return out
    old, new = names(a.docs_old), names(a.docs_new)
    if not old or not new:
        sys.exit('No effects/triggers/modifiers logs found in %s or %s' % (a.docs_old, a.docs_new))
    cards = load_cards(a.ver)
    redo = [c for c in cards.values() if c['batch'].startswith('docs-')]      # a rerun replaces them
    if any(c['decision'] for c in redo):
        sys.exit('Docs cards already have decisions; not rerunning.')
    for c in redo:
        c['path'].unlink()
        del cards[c['id']]
    tracker = KIT_ROOT / a.ver / 'tracker.md'
    tracker.write_text(tracker.read_text(encoding='utf-8').split(DOCS_HEAD)[0], encoding='utf-8')
    carded = {c.get('object') for c in cards.values() if c.get('kind') == 'removed_reference'}
    start = max([int(k[1:]) for k in cards] or [0])
    M = Manifest(a, start)
    defined = M.hmps_defined()
    removed = {n: s for n, s in old.items() if n not in new and n not in defined and n not in carded}
    added = defaultdict(dict)
    for n, s in new.items():
        if n not in old:
            added[s][n] = None
    M.ref_cards(removed, added, {}, 'references')
    M.assign_batches('docs-')
    meta = json.loads((WORK_ROOT / ('vanilla_update_' + a.ver) / 'items.json').read_text(encoding='utf-8'))
    M.write_cards(meta['old_ver'], a.ver)
    with open(tracker, 'a', encoding='utf-8') as f:
        f.write(DOCS_HEAD + '\n\n')
        f.write('| Card | Batch | Name | Files |\n|---|---|---|---|\n')
        for c in M.cards:
            f.write('| %s | %s | %s | %s |\n' % (c['id'], c['batch'], c['object'], c['files']))
    print('Removed names: %d; used by HMPS: %d cards' % (len(removed), len(M.cards)))


def cmd_status(a):
    if not a.watch:
        return status_once(a)
    import time
    try:
        while True:
            print('\033[2J\033[H', end='')  # clear the screen
            try:
                status_totals(a)
            except Exception as e:  # another session may be writing a card right now
                print('Read failed (%s: %s), probably a card being written; retrying.' % (type(e).__name__, e))
            print('Updated %s; refreshes every %d seconds. Ctrl+C stops.' % (time.strftime('%H:%M:%S'), a.watch), flush=True)
            time.sleep(a.watch)
    except KeyboardInterrupt:
        pass


def status_once(a):
    cards = load_cards(a.ver)
    table = defaultdict(Counter)
    flagged = []
    for c in cards.values():
        if a.batch and c['batch'] != a.batch:
            continue
        d = c['decision'] or 'open'
        if c['decision'] and c['decision'] not in DECISIONS:
            flagged.append('%s: unknown decision "%s"' % (c['id'], c['decision']))
        if (c['decision'] in ('port', 'interferes', 'approved') and not c['sec'].get('RESULT', '').strip()
                and c['kind'] != 'removed_reference'):
            flagged.append('%s: %s but RESULT is empty (write (empty) to delete)' % (c['id'], c['decision']))
        if c['decision'] in ('conflict', 'unsure'):
            flagged.append('%s: %s' % (c['id'], c['decision']))
        table[c['batch']][d] += 1
    cols = ['open', 'port', 'interferes', 'keep', 'conflict', 'unsure', 'approved']
    print('batch'.ljust(16) + ''.join(x.rjust(11) for x in cols))
    for b in sorted(table):
        print(b.ljust(16) + ''.join(str(table[b][x]).rjust(11) for x in cols))
    for f in flagged:
        print('  ' + f)
    if not a.batch:
        print(eta_line(a.ver, cards))


def status_totals(a):
    """Live view (--watch): totals for the whole update instead of per-batch rows and card ids."""
    cards = load_cards(a.ver)
    skip = skipped_batches(a.ver)
    tot = Counter()                  # decision -> cards, skipped batches left out ('open' = undecided)
    per_batch = defaultdict(Counter)
    for c in cards.values():
        if c['batch'] in skip:
            continue
        d = c['decision'] or 'open'
        tot[d] += 1
        per_batch[c['batch']][d] += 1
    done = sum(tot[d] for d in ('port', 'interferes', 'keep', 'approved'))
    waiting = tot['conflict'] + tot['unsure']
    full = sum(1 for b in per_batch.values() if not b['open'])                              # batches with every card decided
    partly = sum(1 for b in per_batch.values() if b['open'] and sum(b.values()) > b['open'])  # some decided, some open
    fresh = len(per_batch) - full - partly                                                  # nothing decided yet
    # TODO(human): print the totals block here (2-10 lines). Available: a.ver, len(cards), tot, done, waiting,
    # full, partly, fresh, skip. The estimate line is printed below.
    print(eta_line(a.ver, cards))


ETA_GAP_MIN = 30  # gaps between card edits longer than this (usage limits, waiting on the user) are not work time


def skipped_batches(ver):
    t = KIT_ROOT / ver / 'tracker.md'
    out = set()
    if t.is_file():
        for line in t.read_text(encoding='utf-8', errors='replace').splitlines():
            p = [x.strip() for x in line.strip().strip('|').split('|')]
            if len(p) == 4 and p[3].lower().startswith('skipped'):
                out.add(p[0])
    return out


def eta_line(ver, cards):
    """Pace from the edit times of decided cards: active time is the sum of gaps up to ETA_GAP_MIN."""
    skip = skipped_batches(ver)
    times = sorted(c['path'].stat().st_mtime for c in cards.values() if c['decision'])
    left = sum(1 for c in cards.values() if not c['decision'] and c['batch'] not in skip)
    waiting = sum(1 for c in cards.values() if c['decision'] in ('conflict', 'unsure'))
    active = sum(d for d in (b - a for a, b in zip(times, times[1:])) if d <= ETA_GAP_MIN * 60) / 3600
    if len(times) < 10 or active < 0.25:
        return 'Estimate: not enough decided cards yet to measure a pace.'
    rate = len(times) / active
    hours = left / rate
    when = ('about %d minutes' % max(10, round(hours * 6) * 10)) if hours < 1 else ('about %.1f hours' % (round(hours * 2) / 2))
    rest = ('%d cards left outside skipped batches (%s): %s more at this pace.' % (left, ', '.join(sorted(skip)) or 'none', when)
            if left else 'No cards left for workers outside skipped batches (%s).' % (', '.join(sorted(skip)) or 'none'))
    return ('Estimate: %d cards decided in %.1f active hours (%.0f per hour; pauses over %d minutes, such as usage limits, '
            'not counted). %s Not counted: %d cards waiting on the user, the apply step and the in-game test.'
            % (len(times), active, rate, ETA_GAP_MIN, rest, waiting))


def cmd_sample(a):
    rnd = random.Random(a.seed)
    by = defaultdict(list)
    for c in load_cards(a.ver).values():
        if c['decision'] in ('port', 'interferes', 'keep') and c['batch'] != 'coordinator':
            by[c['batch']].append(c['id'])
    if not by:
        print('No decided worker cards yet.')
    for b, ids in sorted(by.items()):
        k = min(len(ids), max(1, round(len(ids) * a.pct / 100)))
        print('%s: %s' % (b, ' '.join(sorted(rnd.sample(ids, k)))))


# ---------------------------------------------------------------- apply

def assemble(it, cards):
    """Final text of one item, or (None, reason) if a card is not ready."""
    out, allowed = [], list(it['vanilla_removed'])
    gate = it.get('gate')
    if gate and cards.get(gate, {}).get('decision') not in READY:
        return None, 'gate %s not decided' % gate, None
    segs = it['segments']
    for i, s in enumerate(segs):
        if isinstance(s, str):
            out.append(s)
            continue
        c = cards.get(s['card'])
        d = c['decision'] if c else ''
        if d not in READY:
            return None, '%s %s' % (s['card'], d or 'open'), None
        if d == 'keep':
            out.append(s['hmps'])
            continue
        res = c['sec'].get('RESULT', '')
        if not res.strip():
            return None, '%s has an empty RESULT' % s['card'], None
        res = '' if res.strip() == '(empty)' else res.rstrip('\n')
        last = i == len(segs) - 1
        if res and (s['hmps'].endswith('\n') or (not s['hmps'] and not last)):
            res += '\n'
        out.append(res)
        allowed += [l.strip() for l in s['hmps'].split('\n') if l.strip()]
    return ''.join(out), None, allowed


def check(rel, before, after, allowed):
    probs = []
    ext = Path(rel).suffix.lower()
    if ext in SCRIPT_EXT:
        b0, n0 = brace_balance(before)
        b1, n1 = brace_balance(after)
        if b1 != b0 or (n1 and not n0):
            probs.append('brace balance %d -> %d' % (b0, b1))
    if ext == '.yml':
        bad = lambda t: sum(1 for l in t.split('\n') if l.strip() and not l.strip().startswith('#')
                            and not LOC_RE.match(l) and not re.match(r'^\s*l_\w+:\s*$', l))
        if bad(after) > bad(before):
            probs.append('loc lines that do not parse: %d -> %d' % (bad(before), bad(after)))
    lost = line_counter(before) - line_counter(after) - Counter(allowed)
    if lost:
        probs.append('HMPS lines lost: ' + '; '.join(list(lost)[:5]))
    return probs


def cmd_apply(a):
    work = WORK_ROOT / ('vanilla_update_' + a.ver)
    items = json.loads((work / 'items.json').read_text(encoding='utf-8'))['items']
    applied = set(json.loads((work / 'applied.json').read_text(encoding='utf-8')))
    cards = load_cards(a.ver)
    deletes = {c['hmps_file']: c['id'] for c in cards.values()     # RESULT "(delete file)" removes the HMPS file
               if c['decision'] in ('port', 'interferes', 'approved') and c['id'] not in applied
               and c['sec'].get('RESULT', '').strip() == '(delete file)'}
    by_file = defaultdict(list)
    for it in items:
        if it['id'] not in applied:
            by_file[it['hmps']].append(it)
    outputs, held, probs, done, lost = {}, [], [], [], []
    for rel, its in sorted(by_file.items()):
        if rel in deletes:
            done += [it['id'] for it in its]
            continue
        text, bom, crlf = read(HMPS / rel)
        new, ids, allowed = text, [], []
        if its[0]['type'] == 'file':
            it = its[0]
            if sha(text) != it['file_sha']:
                probs.append('%s: changed since manifest; re-run manifest for it' % rel)
                continue
            res, why, al = assemble(it, cards)
            if res is None:
                held.append('%s: %s' % (rel, why))
                continue
            new, ids, allowed = res, [it['id']], al
        else:
            spans = []
            for it in its:
                res, why, al = assemble(it, cards)
                if res is None:
                    held.append('%s [%s]: %s' % (rel, it['id'], why))
                    continue
                if text.count(it['orig']) != 1:
                    probs.append('%s [%s]: object text not found once; re-run manifest' % (rel, it['id']))
                    continue
                s = text.find(it['orig'])
                spans.append((s, s + len(it['orig']), res, it['id'], al))
            spans.sort(reverse=True)
            for s, e, res, iid, al in spans:
                new = new[:s] + res + new[e:]
                ids.append(iid)
                allowed += al
        if not ids:
            continue
        p = check(rel, text, new, allowed)
        if p:
            probs.append('%s: %s (not written)' % (rel, ' | '.join(p)))
            continue
        outputs[rel] = [new, bom, crlf]
        done += ids
        lost += lost_edits(rel, [it for it in its if it['id'] in ids], new)
    renames = []
    for c in cards.values():
        if c['kind'] == 'removed_reference' and c['decision'] in ('port', 'interferes', 'approved') \
                and c['id'] not in applied:
            pairs = RENAME_RE.findall(c['sec'].get('RESULT', ''))
            if not pairs:
                held.append('%s: no "rename: OLD -> NEW" line in RESULT' % c['id'])
                continue
            for f in [x.strip() for x in c.get('files', '').split(';') if x.strip()]:
                if f in deletes:
                    continue
                if f not in outputs:
                    outputs[f] = list(read(HMPS / f))
                for old, newname in pairs:
                    rx = r'(?<![A-Za-z0-9_])' + re.escape(old) + r'(?![A-Za-z0-9_])'
                    outputs[f][0], n = re.subn(rx, newname, outputs[f][0])
                    renames.append('%s: %s -> %s x%d' % (f, old, newname, n))
            done.append(c['id'])
    print('%s %d files (%d items/cards).' % ('Wrote' if a.write else 'Would write', len(outputs), len(done)))
    for r in renames:
        print('  rename ' + r)
    for rel, cid in sorted(deletes.items()):
        print('  %s %s (%s)' % ('deleted' if a.write else 'would delete', rel, cid))
    if lost:
        print('Check by hand (%d): HMPS lines that differ from the old vanilla and are missing from the result. '
              'Fine if the card meant to drop them; otherwise fix the card and rerun apply:' % len(lost))
        for x in lost:
            print('  ' + x)
    if held:
        print('Held (%d):' % len(held))
        for h in held:
            print('  ' + h)
    if probs:
        print('Problems (%d):' % len(probs))
        for p in probs:
            print('  ' + p)
    if a.write:
        for rel, (t, bom, crlf) in outputs.items():
            write(HMPS / rel, t, bom, crlf)
            if not bom:
                print('  note: %s has no BOM' % rel)
        for rel, cid in deletes.items():
            if (HMPS / rel).is_file():
                (HMPS / rel).unlink()
            done.append(cid)
        (work / 'applied.json').write_text(json.dumps(sorted(applied | set(done))), encoding='utf-8')
    else:      # preview copy outside the mod, for: git diff --no-index "Historical MP Series" <preview>
        prev = work / 'preview'
        if prev.is_dir():
            for f in sorted(prev.rglob('*'), reverse=True):
                f.unlink() if f.is_file() else f.rmdir()
        for rel, (t, bom, crlf) in outputs.items():
            (prev / rel).parent.mkdir(parents=True, exist_ok=True)
            write(prev / rel, t, bom, crlf)
        print('Dry run. Preview of the files: %s. Add --write to write them to the mod.' % prev)


def lost_edits(rel, its, new):
    """HMPS edits (lines not in the old vanilla) missing from the result, grouped by the card that held them."""
    have, out = line_counter(new), []
    # also match lines whose object key carries a REPLACE:/INJECT: style prefix in the result
    have += Counter(re.sub(r'^[A-Z_]+:', '', l) for l in have.elements() if re.match(r'^[A-Z_]+:', l))
    for it in its:
        miss = Counter(it.get('hmps_edits', [])) - have
        if not miss:
            continue
        owner = {}
        for seg in it['segments']:
            if isinstance(seg, dict):
                for line in seg.get('hmps', '').split('\n'):
                    owner.setdefault(line.strip(), seg['card'])
        by = defaultdict(list)
        for line in miss.elements():
            by[owner.get(line, 'no card')].append(line)
        out += ['%s [%s]: %d line(s): %s' % (rel, cid, len(ls), ' | '.join(ls[:3]) + (' ...' if len(ls) > 3 else ''))
                for cid, ls in by.items()]
    return out


# ---------------------------------------------------------------- decide, changes, logdiff
def card_ids(specs):
    out = []
    for s in specs:
        m = re.fullmatch(r'C(\d+)-C?(\d+)', s)
        out += ['C%0*d' % (len(m.group(1)), i) for i in range(int(m.group(1)), int(m.group(2)) + 1)] if m else [s]
    return out


def cmd_decide(a):
    """Set DECISION (and REASON / RESULT) on many cards at once; nothing else in the card changes."""
    if a.decision not in DECISIONS:
        sys.exit('--decision must be one of: ' + ', '.join(sorted(DECISIONS)))
    cards, ids = load_cards(a.ver), card_ids(a.ids)
    if [i for i in ids if i not in cards]:
        sys.exit('no such card: ' + ' '.join(i for i in ids if i not in cards))
    for i in ids:
        c, new = cards[i], {'DECISION': a.decision}
        if a.reason is not None:
            new['REASON'] = a.reason
        if a.result:
            src = {'new': 'NEW', 'hmps': 'HMPS', 'base': 'BASE'}.get(a.result)
            new['RESULT'] = c['sec'].get(src, '') if src else '(empty)' if a.result == 'empty' \
                else read(rel_path(a.result))[0]
        out, cur = [], None
        for line in c['path'].read_bytes().decode('utf-8', 'surrogateescape').replace('\r\n', '\n').split('\n'):
            m = HEAD_RE.match(line)
            if m:
                cur = m.group(1).split(' (')[0].strip()
                out += [line] + (new[cur].strip('\n').split('\n') if cur in new else [])
            elif cur not in new:
                out.append(line)
        c['path'].write_bytes(('\n'.join(out).rstrip('\n') + '\n').encode('utf-8', 'surrogateescape'))
    print('%d card(s) set to %s.' % (len(ids), a.decision))


def cmd_changes(a):
    """<ver>/changes.md: every card as one table row (decision + reason), for the user to read after the update."""
    rows, count = defaultdict(list), Counter()
    for c in load_cards(a.ver).values():
        dec = c['sec'].get('DECISION', '').strip().split('\n')[0].strip() or \
            ('left to user (GUI)' if c.get('batch') == 'gui' else '(empty)')
        rea = ' '.join(c['sec'].get('REASON', '').split()) or '(no reason)'
        res = c['sec'].get('RESULT', '').strip()
        if c.get('kind') == 'removed_reference' and res.startswith('rename:'):
            rea += ' [' + res.split('\n')[0] + ']'
        what = c.get('hmps_file', '') + (' : ' + c['object'] if c.get('object') else '')
        rows[c.get('batch', '?')].append((c['id'], dec, what, rea))
        count[dec] += 1

    def key(b):
        m = re.match(r'(\D+)-?(\d*)', b)
        return m.group(1), int(m.group(2) or 0)
    out = ['# HMPS %s vanilla update: every change' % a.ver, '',
           'One line per card. A card is one place where an HMPS override and vanilla both changed.',
           'Decisions: port/keep/interferes = taken as written; approved = the user\'s choice; '
           'conflict/unsure = still open.',
           'Vanilla changes in files HMPS does not override reach the game directly and are not listed here.', '',
           'Totals: ' + ', '.join('%s %d' % kv for kv in count.most_common()), '']
    b = KIT_ROOT / a.ver / 'border_diff.txt'
    if b.is_file():
        out += ['## 1836 borders (HMPS now vs after the merge)', '', '```',
                b.read_text(encoding='utf-8').strip(), '```', '']
    for batch in sorted(rows, key=key):
        out += ['## %s (%d)' % (batch, len(rows[batch])), '', '| Card | Decision | File / object | Change |',
                '|---|---|---|---|']
        out += ['| %s | %s | %s | %s |' % (i, d, w.replace('|', '/'), r.replace('|', '/')) for i, d, w, r in rows[batch]]
        out.append('')
    (KIT_ROOT / a.ver / 'changes.md').write_text('\n'.join(out), encoding='utf-8-sig')
    print('%s: %d cards; %s' % (KIT_ROOT / a.ver / 'changes.md', sum(count.values()), dict(count)))


def cmd_logdiff(a):
    """Lines in error.log that the old log (saved before the update) does not have, grouped by source."""
    def load(n):
        p = next((q for q in (Path(n), REPO.parent / 'logs' / n, WORK_ROOT / n) if q.is_file()), None)
        if p is None:
            sys.exit('log not found: ' + n)
        out = Counter()
        for line in p.read_text(encoding='utf-8', errors='replace').split('\n'):
            m = re.match(r'\[\d\d:\d\d:\d\d\]\[([^\]]+)\]: (.*)', line)
            if m:
                out[(re.sub(r':\d+$', '', m.group(1)), re.sub(r'\s+', ' ', m.group(2))[:150])] += 1
        return out
    old, new = load(a.before), load(a.after)
    added = {k: v for k, v in new.items() if k not in old}
    by = Counter()
    for (s, _), v in added.items():
        by[s] += v
    print('old %d lines, new %d lines; new-only %d lines (%d kinds); gone %d lines' % (
        sum(old.values()), sum(new.values()), sum(added.values()), len(added),
        sum(v for k, v in old.items() if k not in new)))
    for s, v in by.most_common(25):
        print('  %5d  %s' % (v, s))
    out = Path(a.out) if a.out else KIT_ROOT / 'logdiff.txt'
    out.write_text('\n'.join('%d\t%s\t%s' % (v, s, m) for (s, m), v in sorted(added.items())), encoding='utf-8')
    print('New-only lines: %s (give this to the vic3-log-checker agent)' % out)


# ---------------------------------------------------------------- sweep: removed fields and names HMPS still uses
SW_TOK = re.compile(r'"(?:[^"\\\n]|\\.)*"|#[^\n]*|[{}]|[<>!?]=|==|=|[<>]|[^\s{}=<>!?"#]+')
SW_OPS = OPS | {'=='}
SW_PREFIX = re.compile(r'^(REPLACE_OR_CREATE|INJECT_OR_CREATE|TRY_REPLACE|TRY_INJECT|REPLACE|INJECT):')
SW_SKIP = re.compile(r'^(-?[\d.]+|\$.*|.*[:@\[].*)$')
SW_WORD = re.compile(r'\b[a-z][a-z0-9]*_[a-z0-9_]+\b')


def sw_folder(rel):
    parts = rel.split('/')
    return '/'.join(parts[:2]) if parts[0] == 'common' else parts[0]


def sw_files(base):
    for sub in ('common', 'events'):
        if (base / sub).is_dir():
            for p in sorted((base / sub).rglob('*.txt')):
                yield sw_folder(p.relative_to(base).as_posix()), p


def sw_walk(path):
    """Yield (depth, parent key, key, top-level key, line) for every 'key <op> value' statement."""
    text = path.read_text(encoding='utf-8-sig', errors='replace')
    nl = [m.start() for m in re.finditer('\n', text)]
    toks = [(m.group(), m.start()) for m in SW_TOK.finditer(text) if not m.group().startswith('#')]
    stack, i, n = [], 0, len(toks)
    while i < n:
        t, pos = toks[i]
        if t in '{}':
            stack.pop() if t == '}' and stack else stack.append('<anon>') if t == '{' else None
            i += 1
        elif i + 1 < n and toks[i + 1][0] in SW_OPS:
            key = t.strip('"')
            yield len(stack), (stack[-1] if stack else None), key, (stack[0] if stack else key), \
                bisect.bisect(nl, pos) + 1
            if i + 2 < n and toks[i + 2][0] == '{':
                stack.append(key)
            i += 3
        else:
            i += 1


def sw_records(base, doc_names, hits=None, keys=None, want=()):
    """(tier, folder, parent, key) records, top-level names per folder, and (if keys) every key per folder."""
    rec, tops = set(), defaultdict(set)
    for folder, p in sw_files(base):
        for depth, parent, key, top, line in sw_walk(p):
            if keys is not None:
                keys[folder].add(key)
            if hits is not None and key in want:
                hits[('*', folder, '', key)].append((p, top, line))
            if depth == 0:
                tops[folder].add(SW_PREFIX.sub('', key))
                r = ('C', folder, '', key) if folder == 'common/on_actions' else None
            elif SW_SKIP.match(key) or (depth >= 2 and key in doc_names):
                continue        # numbers, scopes, and effect/trigger calls (removed ones are the docs command's job)
            elif parent in doc_names:
                r = ('B', '*', parent, key)
            elif depth <= 2:
                r = ('A', folder, '<obj>' if depth == 1 else parent, key)
            else:
                r = None
            if r:
                rec.add(r)
                if hits is not None:
                    hits[r].append((p, top, line))
    return rec, tops


def cmd_sweep(a):
    """Fields, effect/trigger parameters, on_actions, scripted triggers/effects and documented keys that the old
    vanilla used and the new one does not, with every HMPS use. Catches format changes the merge cannot see:
    HMPS-only files, and fields vanilla dropped from objects HMPS overrides in full."""
    old_root, new_root, docs = rel_path(a.old), rel_path(a.new), rel_path(a.docs)
    if (old_root / 'game').is_dir():
        old_root = old_root / 'game'
    if (new_root / 'game').is_dir():
        new_root = new_root / 'game'
    doc_names = set()
    for f in ('effects.log', 'triggers.log'):
        for line in (docs / f).read_text(encoding='utf-8', errors='replace').split('\n'):
            if line.startswith('## '):
                doc_names.add(line[3:].strip())
    doc_on_actions = set(re.findall(r'^(\w+):?\s*$', (docs / 'on_actions.log').read_text(
        encoding='utf-8', errors='replace'), re.M))
    print('  old vanilla', file=sys.stderr)
    old, old_tops = sw_records(old_root, doc_names)
    print('  new vanilla', file=sys.stderr)
    new_keys = defaultdict(set)
    new, new_tops = sw_records(new_root, doc_names, keys=new_keys)
    gone = old - new
    want = {}       # tier D/E candidates: name -> why
    for folder in ('common/scripted_triggers', 'common/scripted_effects'):
        for name in old_tops[folder] - new_tops[folder]:
            want[name] = ('D', folder)
    for md in sorted((old_root / 'common').glob('*/*.md')):
        rel = md.relative_to(old_root).as_posix()
        folder, nmd = sw_folder(rel), new_root / rel
        old_words = set(SW_WORD.findall(md.read_text(encoding='utf-8', errors='replace')))
        new_words = set(SW_WORD.findall(nmd.read_text(encoding='utf-8', errors='replace'))) if nmd.is_file() else set()
        for w in old_words - new_words - new_keys[folder]:
            want.setdefault(w, ('E', folder))
    print('  HMPS', file=sys.stderr)
    hits = defaultdict(list)
    hmps_rec, hmps_tops = sw_records(HMPS, doc_names, hits=hits, want=want)
    hmps_defs = set().union(*hmps_tops.values()) if hmps_tops else set()
    rows = []
    for r, hs in hits.items():
        tier, folder, parent, key = r
        if tier == '*':
            why = want[key]
            if why[0] == 'D' and key in hmps_defs:
                continue
            if why[0] == 'E' and not any(sw_folder(p.relative_to(HMPS).as_posix()) == why[1] for p, _, _ in hs):
                continue
            tier, folder = why
            hs = [h for h in hs if why[0] == 'D' or sw_folder(h[0].relative_to(HMPS).as_posix()) == folder]
        elif r not in gone or (tier == 'C' and (key in doc_on_actions or key in new_tops['common/on_actions'])):
            continue
        own, van = [], []
        for p, top, line in hs:
            rel = p.relative_to(HMPS).as_posix()
            pre = SW_PREFIX.match(top)
            is_van = SW_PREFIX.sub('', top) in old_tops.get(sw_folder(rel), ()) and \
                not (pre and 'INJECT' in pre.group(1))
            (van if is_van else own).append((rel, line, top))
        rows.append((tier, folder, parent, key, own, van))
    rows.sort(key=lambda x: (x[0], -len(x[4]), x[1], x[2], x[3]))
    out = ['# Format sweep %s' % a.ver, '',
           'Keys the old vanilla used and the new one never uses, where HMPS still uses them. Tiers: '
           'A object fields (depth 1-2) per folder; B parameters of documented effects/triggers; '
           'C removed on_actions; D removed scripted triggers/effects; E keys gone from vanilla\'s .md docs.',
           'Check every row with HMPS-only hits. A row is a real problem only if the game dropped the key '
           '(tiers C-E nearly always are); a tier A/B row is often a key vanilla merely stopped using in that spot, '
           'which still works. Fix real ones by hand. Hits in vanilla-object overrides are usually covered by merge cards.',
           '', 'tier | folder | parent | key | HMPS-only hits | hits in vanilla-object overrides']
    for tier, folder, parent, key, own, van in rows:
        out.append('\n%s | %s | %s | %s | %d | %d' % (tier, folder, parent, key, len(own), len(van)))
        out += ['    %s:%d  [%s]' % h for h in own[:6]] + (['    ... %d more' % (len(own) - 6)] if len(own) > 6 else [])
    path = KIT_ROOT / a.ver / 'sweep.md'
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('\n'.join(out) + '\n', encoding='utf-8')
    print('%s: %d rows, %d with HMPS-only hits' % (path, len(rows), sum(1 for r in rows if r[4])))


def main():
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)
    m = sub.add_parser('manifest')
    m.add_argument('--old', required=True, help='old vanilla game folder (the one HMPS is synced to)')
    m.add_argument('--new', default='basegame-ver', help='new vanilla game folder')
    m.add_argument('--old-ver', required=True)
    m.add_argument('--ver', required=True)
    m.add_argument('--batch-size', type=int, default=20)
    m.add_argument('--skip-commits', type=int, default=2,
                   help='basegame-ver commits to skip (new + old) before the older ones used for the base check')
    m.add_argument('--force', action='store_true')
    d = sub.add_parser('docs')
    d.add_argument('--ver', required=True)
    d.add_argument('--docs-old', required=True, help='folder or git revision with the old logs, e.g. 87118da75^')
    d.add_argument('--docs-new', default=str(REPO / 'docs'))
    d.add_argument('--batch-size', type=int, default=20)
    s = sub.add_parser('status')
    s.add_argument('--ver', required=True)
    s.add_argument('--batch')
    s.add_argument('--watch', type=int, metavar='SECONDS', help='redraw every SECONDS until Ctrl+C')
    sa = sub.add_parser('sample')
    sa.add_argument('--ver', required=True)
    sa.add_argument('--pct', type=float, default=10)
    sa.add_argument('--seed', type=int, default=1)
    p = sub.add_parser('apply')
    p.add_argument('--ver', required=True)
    p.add_argument('--write', action='store_true')
    w = sub.add_parser('sweep')
    w.add_argument('--ver', required=True)
    w.add_argument('--old', required=True, help='old vanilla game folder')
    w.add_argument('--new', default='basegame-ver')
    w.add_argument('--docs', default=str(REPO / 'docs'), help='folder with the NEW script_docs logs')
    de = sub.add_parser('decide')
    de.add_argument('--ver', required=True)
    de.add_argument('ids', nargs='+', help='card ids or ranges, e.g. C0012 C0100-C0120')
    de.add_argument('--decision', required=True)
    de.add_argument('--reason')
    de.add_argument('--result', help='new / hmps / base (copy that section), empty, or a file to copy')
    ch = sub.add_parser('changes')
    ch.add_argument('--ver', required=True)
    lg = sub.add_parser('logdiff')
    lg.add_argument('--before', required=True, help='error.log saved before the update (name or path)')
    lg.add_argument('--after', default='error.log')
    lg.add_argument('--out')
    a = ap.parse_args()
    {'manifest': cmd_manifest, 'docs': cmd_docs, 'status': cmd_status, 'sample': cmd_sample,
     'apply': cmd_apply, 'sweep': cmd_sweep, 'decide': cmd_decide, 'changes': cmd_changes,
     'logdiff': cmd_logdiff}[a.cmd](a)


if __name__ == '__main__':
    main()
