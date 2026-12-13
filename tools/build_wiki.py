#!/usr/bin/env python3
"""Builds the static Seyble player wiki (wiki/) from the game's own data files.

    python3 tools/build_wiki.py --game /path/to/seyble-checkout

The game checkout is only read. Re-run after a game update and commit wiki/.
Pixel art (crest, badges, heading font) comes from tools/make_wiki_art.py.
"""
import argparse, datetime, html, json, os, re, shutil, sys
from collections import OrderedDict, defaultdict

sys.path.insert(0, os.path.dirname(__file__))
from gd_parse import Parser, extract_literal, fix_mojibake, Sym
from PIL import Image

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
WIKI = os.path.join(ROOT, 'wiki')
BASE = '/wiki'

CATS = OrderedDict([
    ('guides', ('Guides', 'guides', 'Getting started, controls and how progress works.')),
    ('races', ('Races', 'races', 'The seven looks you can pick for a character. They are cosmetic only.')),
    ('magic', ('Schools and spells', 'magic', 'Every spell, grouped by school.')),
    ('roles', ('Party roles', 'roles', 'Warden, Healer and Damage, used to fill dungeon groups.')),
    ('items', ('Items and gear', 'items', 'Weapons, armor, tools, food, resources, building pieces and books.')),
    ('monsters', ('Monsters and wildlife', 'monsters', 'Creatures, bosses and wild animals.')),
    ('zones', ('Zones and regions', 'zones', 'Regions, monster camps and the Ashen Undercroft.')),
    ('quests', ('Quests', 'quests', 'Main story and side quests.')),
    ('crafting', ('Crafting', 'crafting', 'Every recipe, by crafting station.')),
    ('farming', ('Farming and animals', 'farming', 'Crops, seeds and farm animals.')),
    ('mounts', ('Mounts', 'mounts', 'Horses and griffins.')),
    ('npcs', ('People', 'npcs', 'The people you meet in towns and on the road.')),
    ('towns', ('Towns and landmarks', 'towns', 'Cinderwatch, Aurel Vesta and the towns of the mainland.')),
])

ENTRIES = []   # list of dicts

SITE = 'https://seyble.com'
TWIN_HOST = 'https://wiki.seyble.com'
OG_IMAGE = SITE + '/assets/ob/og-card-bright.jpg'
OG_ALT = 'Seyble wordmark over the Cinderwatch market at dusk, with villagers by the well. Open beta. Play in your browser.'

# The same pages also live on the Miraheze wiki at wiki.seyble.com. These mirror the import that built it
# (collision rule and category names), so every page here can link to its twin. Titles come from the
# snapshot in tools/miraheze_titles.json, so a link is only written when the twin page exists.
TWIN_PRIORITY = ['guides', 'towns', 'zones', 'npcs', 'monsters', 'races', 'roles', 'magic', 'items', 'mounts', 'farming', 'crafting', 'quests']
TWIN_SUFFIX = {'mounts': 'mount', 'farming': 'crop', 'crafting': 'crafting', 'quests': 'quest', 'items': 'item', 'monsters': 'monster',
               'zones': 'zone', 'towns': 'town', 'npcs': 'person', 'magic': 'spell', 'guides': 'guide', 'races': 'race', 'roles': 'role'}
TWIN_MANUAL = {'items/stone-wall': 'Fieldstone wall (stone-wall)'}
TWIN_CATEGORY = {'guides': 'Guides', 'races': 'Races', 'magic': 'Spells', 'roles': 'Party roles', 'items': 'Items', 'monsters': 'Monsters',
                 'zones': 'Zones', 'quests': 'Quests', 'crafting': 'Crafting', 'farming': 'Farming', 'mounts': 'Mounts', 'npcs': 'NPCs', 'towns': 'Towns'}
TWIN_TITLES = set()
try:
    TWIN_TITLES = set(json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'miraheze_titles.json'), encoding='utf-8')))
except OSError:
    pass


def wiki_url(title):
    return TWIN_HOST + '/wiki/' + re.sub(r"[^A-Za-z0-9_\-.~:/()',!*@$;=&+]", lambda m: ''.join('%%%02X' % b for b in m.group(0).encode('utf-8')), title.replace(' ', '_'))


def assign_twins():
    seen = set()
    for e in sorted(ENTRIES, key=lambda e: TWIN_PRIORITY.index(e['cat'])):
        key = e['cat'] + '/' + e['slug']
        t = TWIN_MANUAL.get(key) or e['title']
        e['collides'] = False
        if key not in TWIN_MANUAL and t.lower() in seen:
            t = '%s (%s)' % (t, TWIN_SUFFIX[e['cat']])
            e['collides'] = True
        seen.add(t.lower())
        e['twin'] = wiki_url(t) if t in TWIN_TITLES else ''
        e['twin_title'] = t


def seo_desc(e, label):
    kind = (e['kind'] or label).rstrip()
    lead = '%s in Seyble (%s).' % (e['title'], kind)
    body = e['summary'].strip()
    out = lead + ' ' + body
    if len(out) <= 158:
        return out
    cut = out[:158]
    k = max(cut.rfind('. '), cut.rfind('! '), cut.rfind('? '))
    if k > len(lead) + 20:
        return cut[:k + 1]
    return cut[:cut.rfind(' ')].rstrip(' ,;:') + '.'


def clean(s):
    if not isinstance(s, str):
        return s
    for _ in range(3):
        t = fix_mojibake(s)
        if t == s:
            break
        s = t
    s = s.replace('\u2014', ', ').replace(' \u2013 ', ', ').replace('\u2013', '-').replace(' ,', ',').replace(',,', ',')
    return s


def esc(s):
    return html.escape(clean(str(s)), quote=True)


def slug(s):
    return re.sub(r'[^a-z0-9]+', '-', str(s).lower().replace("'", '').replace('\u2019', '')).strip('-')


def titlecase(i):
    return str(i).replace('_', ' ').title()


def load(game, rel):
    return open(os.path.join(game, rel), encoding='utf-8').read()


def pc(x):
    x = x * 100
    return ('%.1f' % x).rstrip('0').rstrip('.') + '%'


# ---------------------------------------------------------------- data
class Data:
    pass


def load_data(game):
    D = Data()
    S = 'sandbox/'
    cat = load(game, S + 'catalog.gd')
    D.items = extract_literal(cat, 'WHOLE_ITEMS')
    D.recipes = extract_literal(cat, 'CRAFT_RECIPES')
    D.spells = extract_literal(cat, 'SPELLS')
    consts = {'PRIMARY': 12, 'WARDING': 9}
    for m in re.finditer(r'^const\s+(\w+_SPELL)\s*(?::int)?\s*:?=\s*(\d+)', cat, re.M):
        consts['D.' + m.group(1)] = int(m.group(2))
    D.consts = consts
    D.hearth = extract_literal(cat, 'HEARTHSTONE_INSTRUCTIONS')
    for k, v in D.items.items():
        if isinstance(v.get('desc'), Sym) or (isinstance(v.get('desc'), str) and 'HEARTHSTONE_INSTRUCTIONS' in v['desc']):
            v['desc'] = str(v['desc']).replace('+HEARTHSTONE_INSTRUCTIONS', ' ' + D.hearth).replace('HEARTHSTONE_INSTRUCTIONS', D.hearth)
    D.rarity = {1: 'Common', 2: 'Uncommon', 3: 'Rare', 4: 'Epic', 5: 'Legendary', 6: 'Mythic'}
    sch = load(game, S + 'veil_schools.gd')
    D.school_names = extract_literal(sch, 'NAMES')
    D.by_school = extract_literal(sch, 'SPELLS_BY_SCHOOL', consts)
    roles = load(game, S + 'dungeon/roles.gd')
    D.roles = extract_literal(roles, 'ROLES', consts)
    D.role_order = extract_literal(roles, 'ORDER')
    mobs = load(game, S + 'mobs.gd')
    D.mobs = extract_literal(mobs, 'TYPES', {'DEER_HEALTH': 32.0, 'DEER': 'woodland_deer', 'GIRAFFE': 'savanna_giraffe'})
    best = load(game, S + 'bestiary.gd')
    D.notes = extract_literal(best, 'NOTES')
    loot = load(game, S + 'loot_tables.gd')
    lc = {}
    for m in re.finditer(r'^const\s+(\w+)\s*(?::\s*[\w\[\], ]+)?\s*:?=\s*(\[)', loot, re.M):
        p = Parser(loot, lc)
        p.i = m.start(2)
        try:
            lc[m.group(1)] = p.value()
        except Exception:
            pass
    D.loot = extract_literal(loot, 'TABLES', lc)
    crops = load(game, S + 'crop_profiles.gd')
    D.crop_ids = extract_literal(crops, 'IDS')
    D.crop_yield = extract_literal(crops, 'YIELDS')
    D.crop_heal = extract_literal(crops, 'RAW_HEAL')
    D.crop_secs = extract_literal(crops, 'GROW_SECONDS')
    D.crop_raw = extract_literal(crops, 'RAW_EDIBLE')
    D.crop_peren = extract_literal(crops, 'PERENNIALS')
    kb = load(game, S + 'key_bindings.gd')
    kc = {}
    for m in re.finditer(r'KEY_([A-Z0-9_]+)', kb):
        n = m.group(1)
        kc['KEY_' + n] = {'ESCAPE': 'Esc', 'SHIFT': 'Shift', 'CTRL': 'Ctrl', 'SPACE': 'Space', 'ENTER': 'Enter', 'TAB': 'Tab', 'ALT': 'Alt'}.get(n, n)
    padn = {'A': 'A', 'B': 'B', 'X': 'X', 'Y': 'Y', 'START': 'Menu', 'LEFT_STICK': 'Left stick press', 'RIGHT_STICK': 'Right stick press',
            'LEFT_SHOULDER': 'LB', 'RIGHT_SHOULDER': 'RB', 'DPAD_UP': 'D-pad up', 'DPAD_DOWN': 'D-pad down', 'DPAD_LEFT': 'D-pad left', 'DPAD_RIGHT': 'D-pad right'}
    for m in re.finditer(r'JOY_BUTTON_([A-Z_]+)', kb):
        kc['JOY_BUTTON_' + m.group(1)] = padn.get(m.group(1), m.group(1).title())
    D.actions = extract_literal(kb, 'ACTIONS', kc)
    D.camps = json.load(open(os.path.join(game, 'data/camps.json')))
    D.books = json.load(open(os.path.join(game, 'data/books.json')))
    D.q1 = json.load(open(os.path.join(game, 'data/quests/act1.json')))
    D.q2 = json.load(open(os.path.join(game, 'data/quests/act2.json')))
    D.q3 = json.load(open(os.path.join(game, 'data/quests/christmas.json')))
    fq = os.path.join(game, 'data/quests/factions.json')  # FACTIONS
    D.qf = json.load(open(fq)) if os.path.exists(fq) else {'quests': []}
    tn = load(game, S + 'town_npcs.gd')
    D.people = extract_literal(tn, 'TOWN_PEOPLE')
    cap = load(game, S + 'cinderveil_capital.gd')
    D.watch = extract_literal(cap, 'WATCH')
    D.capital_sites = extract_literal(cap, 'SITES')
    rc = load(game, S + 'regional_cities.gd')
    D.roster = extract_literal(rc, 'ROSTER')
    lm = load(game, S + 'country_landmarks.gd')
    D.landmarks = extract_literal(lm, 'RECORDS')
    D.histories = extract_literal(lm, 'HISTORIES')
    D.outer_names = extract_literal(cat, 'OUTER_NAMES')
    D.outer_seats = extract_literal(cat, 'OUTER_SEATS')
    atlas = load(game, S + 'world_atlas.gd')
    D.biomes = extract_literal(atlas, 'BIOMES')
    D.races = json.loads(json.dumps(None))
    D.race_json = {}
    for r in ['goblin', 'orc', 'high_elf', 'wood_elf', 'dark_elf', 'blood_elf']:
        D.race_json[r] = json.load(open(os.path.join(game, 'assets/actors/races/%s/race.json' % r)))
    D.game = game
    return D


BAD_ITEM_FLAGS = ['streamer_kit', 'invited_kit', 'founder_plus_kit', 'ashbound', 'beta_exclusive', 'founder', 'premium', 'login_board']
BAD_KINDS = ['membership', 'aura', 'nameplate', 'calling_card', 'emblem', 'horse_coat']
BAD_WORDS = re.compile(r'\b(staff|voucher|creator|streamer|admin|developer|dev|aether|emporium|ashbound|founders?|beta|redeem)\b', re.I)
# Exceptions: crystal staffs are weapons, "staff" in these ids means the item.
STAFF_OK = re.compile(r'staff')


def public_items(D):
    out = OrderedDict()
    for k, v in D.items.items():
        if any(v.get(f) for f in BAD_ITEM_FLAGS):
            continue
        if v['kind'] in BAD_KINDS:
            continue
        if v['kind'] == 'title' and not v.get('unlock_hint'):
            continue
        if k in ('title_topsy', 'title_reed_angler', 'title_undercroft_delver'):
            continue
        text = clean(str(v.get('desc', '')) + ' ' + str(v['name']))
        text2 = re.sub(r'\b(crystal|roseglass|iron|steel|\w+) staff\b', 'X', text, flags=re.I)
        if BAD_WORDS.search(text2) or 'dev' in k.split('_') or k.startswith('dev_'):
            continue
        out[k] = v
    return out


# ---------------------------------------------------------------- icons
ICON_DIR = os.path.join(WIKI, 'assets', 'icons')


def export_icon(game, code, sub):
    """code like 'sable:items/foo'. Returns url or None."""
    if not code or not isinstance(code, str) or not code.startswith('sable:'):
        return None
    rel = code[len('sable:'):]
    src = os.path.join(game, 'assets/sable', rel + '.png')
    if not os.path.exists(src):
        return None
    dst_rel = '%s/%s.png' % (sub, rel.replace('/', '_'))
    dst = os.path.join(ICON_DIR, dst_rel)
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    shutil.copyfile(src, dst)
    return '%s/assets/icons/%s' % (BASE, dst_rel), 32, 32


def export_frame(game, rel, sub, name, frame=48):
    src = os.path.join(game, 'assets/sable', rel)
    if not os.path.exists(src):
        return None
    im = Image.open(src).convert('RGBA')
    if im.width > frame:
        im = im.crop((0, 0, frame, min(im.height, frame)))
    bb = im.getbbox()
    if not bb:
        return None
    im = im.crop(bb)
    dst_rel = '%s/%s.png' % (sub, name)
    dst = os.path.join(ICON_DIR, dst_rel)
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    im.save(dst, optimize=True)
    return '%s/assets/icons/%s' % (BASE, dst_rel), im.width, im.height


# ---------------------------------------------------------------- entries
def add(cat, slg, title, summary, kind='', icon=None, facts=None, body='', order=None):
    ENTRIES.append(dict(cat=cat, slug=slg, title=clean(title), summary=clean(summary), kind=kind, icon=icon, facts=facts or [], body=body,
                        url='%s/%s/%s/' % (BASE, cat, slg), order=order if order is not None else 0))


def link(cat, slg, text):
    return '<a href="%s/%s/%s/">%s</a>' % (BASE, cat, slg, esc(text))


def ul(lines):
    return '<ul>' + ''.join('<li>%s</li>' % l for l in lines) + '</ul>'


def build_items(D):
    pub = public_items(D)
    D.pub = pub
    kindlabel = {'use': 'Consumables', 'wearable': 'Wearables', 'resource': 'Resources', 'weapon': 'Weapons', 'armor': 'Armor', 'tool': 'Tools',
                 'plant': 'Seeds', 'build': 'Building pieces', 'book': 'Books', 'collectible': 'Collectibles', 'claim': 'Hearthstones', 'title': 'Titles'}
    # producers and users
    makes = defaultdict(list)
    uses = defaultdict(list)
    stations = {'hand': 'By hand', 'campfire': 'Campfire', 'alchemy': 'Alchemy Counter', 'workbench': 'Workbench', 'anvil': 'Iron Anvil', 'furnace': 'Furnace'}
    D.stations = stations
    recs = list(D.recipes)
    for c in D.crop_ids:
        recs.append({'id': c + '_seed', 'count': 2, 'cost': {c: 1}, 'station': 'hand', 'tab': 'Tools'})
    D.all_recipes = []
    for r in recs:
        out = r.get('output', r['id'])
        if out not in pub:
            continue
        if any(i not in D.items or i not in pub for i in r['cost']):
            continue
        D.all_recipes.append(r)
        makes[out].append(r)
        for i in r['cost']:
            uses[i].append(r)
    drops = defaultdict(list)
    for key, t in D.loot.items():
        if key.startswith('gather_') or key == 'dungeon_cache':
            continue
        label = t.get('label', key)
        for e in t.get('entries', []):
            ids = [e['item']] if 'item' in e else e.get('pool', [])
            for i in ids:
                if i in pub:
                    drops[i].append((key, e))
    D.drops = drops
    D.makes = makes
    n = lambda i: clean(D.items[i]['name']) if i in D.items else titlecase(i)
    D.n = n
    for k, v in pub.items():
        kind = v['kind']
        if v.get('food') and kind == 'use':
            kl = 'Food'
        elif v.get('drink') and kind == 'use':
            kl = 'Drinks'
        else:
            kl = kindlabel.get(kind, titlecase(kind))
        facts = [('Type', kl)]
        if v.get('rarity') in D.rarity:
            facts.append(('Rarity', D.rarity[v['rarity']]))
        if v.get('damage'):
            facts.append(('Damage', '%g' % v['damage']))
        if v.get('reduction'):
            facts.append(('Creature damage reduced by', '%d%%' % round(v['reduction'] * 100)))
        if v.get('heal'):
            facts.append(('Restores up to', '%g health' % v['heal']))
        if v.get('restore_mana'):
            facts.append(('Restores', '%g Arcana' % v['restore_mana']))
        if v.get('restore_stamina'):
            facts.append(('Restores', '%g stamina' % v['restore_stamina']))
        if v.get('equip_slot') in ('helmet', 'leggings', 'boots'):
            facts.append(('Worn on', {'helmet': 'Head', 'leggings': 'Legs', 'boots': 'Feet'}[v['equip_slot']]))
        if v.get('unlock_hint'):
            facts.append(('How to unlock', v['unlock_hint']))
        body = ''
        desc = clean(v.get('desc', ''))
        if k.startswith('tome_') and k in D.books:
            pages = D.books[k].get('pages', [])
            body += '<h2>Text</h2>' + ''.join('<blockquote>%s</blockquote>' % esc(p) for p in pages)
        if k == 'field_guide' and k in D.books:
            body += '<h2>Text</h2>' + ''.join('<blockquote>%s</blockquote>' % esc(p) for p in D.books[k].get('pages', []))
        if makes.get(k):
            body += '<h2>How to make it</h2><ul>'
            for r in makes[k]:
                ing = ', '.join('%d %s' % (q, link('items', i.replace('_', '-'), n(i))) for i, q in r['cost'].items())
                body += '<li>%s: %s%s</li>' % (stations.get(r['station'], r['station']), ing, (' (makes %d)' % r['count']) if r.get('count', 1) > 1 else '')
            body += '</ul>'
        if uses.get(k):
            outs = []
            for r in uses[k]:
                o = r.get('output', r['id'])
                outs.append(link('items', o.replace('_', '-'), n(o)))
            outs = sorted(set(outs))
            body += '<h2>Used in</h2><p>' + ', '.join(outs[:40]) + ('' if len(outs) <= 40 else ' and %d more' % (len(outs) - 40)) + '.</p>'
        if drops.get(k):
            lines = []
            for key, e in drops[k]:
                nm = D.loot[key].get('label', key)
                nm = re.sub(r'\s*\(.*\)$', '', nm)
                tgt = key if key in D.mobs else None
                who = link('monsters', slug(key), D.mobs[key]['name']) if tgt and key in D.mobs and key in MONSTER_SLUGS else esc(nm)
                lines.append('%s, %s chance' % (who, pc(e['chance'] / (len(e['pool']) if 'pool' in e else 1))))
            body += '<h2>Dropped by</h2>' + ul(lines)
        ic = export_icon(D.game, v.get('icon'), 'items')
        add('items', k.replace('_', '-'), v['name'], desc.split('\n')[0] if desc else clean(v.get('unlock_hint', kl)), kind=kl, icon=ic, facts=facts,
            body=('<p>%s</p>' % esc(desc).replace('\n', '<br>') if desc else '') + body)


MONSTER_SLUGS = set()


def build_monsters(D):
    farm = ['dog', 'cat', 'cow', 'chicken', 'pig', 'sheep']
    D.farm = farm
    bosses_undercroft = {
        'ashjaw': 'A bone-gnawing beast in the first chamber of the Ashen Undercroft.',
        'mother_hollow': 'A spinner queen whose nest walls hold cocooned wardens.',
        'ser_calder': 'Ser Calder Ashmantle, the first Ember Warden of Cinderwatch. His oath still burns.',
        'ysolde': 'Ysolde the Unkindled, who waits at the cold altar at the bottom of the Undercroft.',
    }
    for k, m in D.mobs.items():
        if k == 'road_adventurer' or k in farm:
            continue
        MONSTER_SLUGS.add(k)
    for k, m in D.mobs.items():
        if k not in MONSTER_SLUGS:
            continue
        note = D.notes.get(k)
        facts = []
        if note:
            facts += [('Kind', note[0]), ('Found', note[1]), ('Behavior', note[2])]
            summary = note[3]
            kind = note[0] if note[0] in ('Boss', 'Wildlife', 'Creature') else 'Creature'
        else:
            boss = m.get('boss')
            kind = 'Boss' if boss else 'Creature'
            facts.append(('Kind', kind))
            if k in bosses_undercroft:
                facts.append(('Found', 'The Ashen Undercroft'))
                summary = bosses_undercroft[k]
            elif k == 'hollow_hatchling':
                facts.append(('Found', 'Hatches from egg sacs in the Ashen Undercroft'))
                summary = 'A small, quick spinner hatchling.'
            elif k == 'gloam_wick':
                facts.append(('Found', 'The Ashen Undercroft'))
                summary = 'A still, lantern-like wisp that feeds a boss encounter.'
            else:
                summary = m['name']
        facts.append(('Health', '%g' % m['health']))
        if m.get('damage'):
            facts.append(('Damage per hit', '%g' % m['damage']))
        body = '<p>%s</p>' % esc(summary)
        if k in D.loot:
            t = D.loot[k]
            lines = []
            if t.get('gold'):
                g = t['gold']
                lines.append('Gold, %d to %d, %s chance' % (g[1], g[2], pc(g[0])))
            for e in t['entries']:
                ids = [e['item']] if 'item' in e else e.get('pool', [])
                shown = [i for i in ids if i in D.pub]
                if not shown:
                    if 'item' in e and e['item'] in ('seed', 'herb', 'fibre', 'coal', 'stone', 'crystal', 'wood') and e['item'] in D.items and e['item'] in D.pub:
                        shown = [e['item']]
                    else:
                        continue
                if len(shown) == 1:
                    txt = link('items', shown[0].replace('_', '-'), D.n(shown[0]))
                else:
                    txt = 'One of: ' + ', '.join(link('items', i.replace('_', '-'), D.n(i)) for i in shown[:8]) + (' and others' if len(shown) > 8 else '')
                qty = '' if e.get('max', 1) == 1 else ' (%d to %d)' % (e['min'], e['max'])
                lines.append('%s%s, %s chance' % (txt, qty, pc(e['chance'])))
            if lines:
                body += '<h2>Drops</h2>' + ul(lines)
        ic = export_frame(D.game, 'mobs/%s.png' % k, 'mobs', k)
        add('monsters', slug(k), m['name'], summary, kind=kind, icon=ic, facts=facts, body=body)


def build_farming(D):
    n = D.n
    for i, c in enumerate(D.crop_ids):
        it = D.items.get(c)
        if not it:
            continue
        secs = D.crop_secs[i]
        t = '%dm %02ds' % (secs // 60, secs % 60) if secs % 60 else '%dm' % (secs // 60)
        facts = [('Grows in', t), ('Harvest yield', str(D.crop_yield[c])), ('Seed', n(c + '_seed'))]
        if c in D.crop_peren:
            facts.append(('Regrows', 'Yes, pick again after about %s' % (('%dm' % (secs // 120)) if secs % 120 == 0 else '%ds' % (secs // 2))))
        if c in D.crop_heal:
            facts.append(('Eaten raw', 'Restores up to %d health' % D.crop_heal[c]))
        body = '<p>%s</p>' % esc(D.items.get(c + '_seed', {}).get('desc', ''))
        body += '<p>Related items: %s, %s.</p>' % (link('items', c.replace('_', '-'), n(c)) if c in D.pub else esc(n(c)), link('items', (c + '_seed').replace('_', '-'), n(c + '_seed')) if c + '_seed' in D.pub else esc(n(c + '_seed')))
        ic = export_icon(D.game, it.get('icon'), 'items')
        add('farming', slug(c), n(c), 'Plant %s on tilled soil. Grows in about %s.' % (n(c + '_seed').lower(), t), kind='Crops', icon=ic, facts=facts, body=body)
    for k in D.farm:
        m = D.mobs[k]
        note = D.notes.get(k, ['Farm animal', '', '', ''])
        facts = [('Kind', note[0]), ('Found', note[1]), ('Behavior', note[2]), ('Health', '%g' % m['health'])]
        body = '<p>%s</p>' % esc(note[3])
        if k in D.loot:
            ls = []
            for e in D.loot[k]['entries']:
                if e.get('item') in D.pub:
                    ls.append('%s, %s chance' % (link('items', e['item'].replace('_', '-'), n(e['item'])), pc(e['chance'])))
            if ls:
                body += '<h2>Drops</h2>' + ul(ls)
        ic = export_frame(D.game, 'mobs/%s.png' % k, 'mobs', k)
        add('farming', slug(k), m['name'], note[3], kind='Animals', icon=ic, facts=facts, body=body)


def spell_slug(name):
    return slug(name)


def build_magic(D):
    school_of = defaultdict(list)
    for sid, lst in D.by_school.items():
        nm = 'Primary' if sid == 12 else D.school_names[sid]
        for sp in lst:
            school_of[sp].append(nm)
    tome_ids = {k for k, v in D.items.items() if v['kind'] == 'book' and k.startswith('tome_')}
    for idx, sp in enumerate(D.spells):
        base = os.path.basename(sp['icon'])
        tome = None
        for cand in ('tome_' + base, 'tome_' + slug(sp['name']).replace('-', '_')):
            if cand in tome_ids and cand in D.pub:
                tome = cand
        facts = [('School', ', '.join(school_of.get(idx, ['Primary']))), ('Arcana cost', '%g' % sp['cost'])]
        body = '<p>%s</p>' % esc(sp['desc'])
        if tome:
            body += '<h2>Where to learn it</h2><p>Learned from %s.</p>' % link('items', tome.replace('_', '-'), D.n(tome))
        ic = export_icon(D.game, sp['icon'], 'spells')
        add('magic', spell_slug(sp['name']), sp['name'], sp['desc'], kind='Spells', icon=ic, facts=facts, body=body)
    names = {idx: s['name'] for idx, s in enumerate(D.spells)}
    for sid, lst in sorted(D.by_school.items(), key=lambda kv: (kv[0] != 12, kv[0])):
        nm = 'Primary' if sid == 12 else D.school_names[sid]
        body = '<p>Spells in this school. A school page appears in your quick spell wheel once you learn one of its spells.</p><ul>'
        for sp in lst:
            body += '<li>%s: %s</li>' % (link('magic', spell_slug(names[sp]), names[sp]), esc(D.spells[sp]['desc']))
        body += '</ul>'
        icn = export_icon(D.game, D.spells[lst[0]]['icon'], 'spells')
        add('magic', slug(nm) + '-school', nm + ' (school)', '%d spell%s: %s.' % (len(lst), '' if len(lst) == 1 else 's', ', '.join(names[s] for s in lst)), kind='Schools', icon=icn,
            facts=[('Spells', str(len(lst)))], body=body)


def build_roles(D):
    names = {idx: s['name'] for idx, s in enumerate(D.spells)}
    for rid in D.role_order:
        r = D.roles[rid]
        body = '<p>%s</p><p>A role never changes a stat. It helps the queue build a balanced group of four for the %s. The queue aims for one Warden, one Healer and two Damage. You can tick more than one role.</p>' % (esc(r['blurb']), link('zones', 'ashen-undercroft', 'Ashen Undercroft'))
        sp = [s for s in r.get('spells', []) if isinstance(s, int)]
        if sp:
            body += '<h2>Spells that suit this role</h2>' + ul(link('magic', spell_slug(names[s]), names[s]) for s in sp)
        add('roles', rid, r['name'], r['blurb'], kind='Roles', body=body)


def build_races(D):
    opts = ['Human', 'Goblin', 'Orc', 'High elf', 'Wood elf', 'Dark elf', 'Blood elf']
    ids = ['human', 'goblin', 'orc', 'high_elf', 'wood_elf', 'dark_elf', 'blood_elf']
    desc = {
        'human': 'The default look. Five skin tones and the standard build.',
        'goblin': 'Green skin, yellow eyes and a heavy brow. Shorter and hunched.',
        'orc': 'Gray-green skin, red eyes and a heavy brow. Broad and slightly hunched.',
        'high_elf': 'Pale skin, gold eyes and long ears. Slim build.',
        'wood_elf': 'Brown skin, green eyes and a dark marking by the eyes. Slim build.',
        'dark_elf': 'Blue-gray skin, red eyes and long ears. Slim build.',
        'blood_elf': 'Warm skin, bright green eyes and long ears. Slim build.',
    }
    for o, i in zip(opts, ids):
        body = '<p>%s</p><p>Race is a cosmetic choice. It makes no difference to stats, spells or gear, and all gear fits every race. You choose it when you create your character and can change it later in the character studio.</p>' % esc(desc[i])
        if i != 'human':
            sk = D.race_json[i]['skin']
            body += '<h2>Skin tones</h2><p>' + ''.join('<span class="swatch" style="background:#%s" title="#%s"></span>' % (c, c) for c in sk) + '</p>'
        add('races', i.replace('_', '-'), o, desc[i], kind='Races', facts=[('Stat differences', 'None, cosmetic only')], body=body)


def build_quests(D):
    titles = {}
    all_q = []
    for src, act in ((D.q1, 'Act 1'), (D.q2, 'Act 2'), (D.q3, 'Seasonal'), (D.qf, 'Factions')):
        for q in src['quests']:
            if q.get('hidden') or q.get('enabled') is False:
                continue
            all_q.append((q, act, src.get('title', '')))
            titles[q['id']] = q['title']
    npc = {p['id']: p['name'] for p in D.people}
    for q, act, atitle in all_q:
        kind = 'Side quests' if q.get('kind') == 'side' else 'Main story'
        facts = [('Chapter', (act + (': ' + atitle if atitle else '')) if act != 'Seasonal' else 'Seasonal')]
        if act == 'Factions':
            fac = FACTION_OF_QUEST.get(q['id'])
            facts = [('Faction', fac)] if fac else []
        st = q.get('start', {})
        if st.get('type') == 'talk' and st.get('npc') in npc:
            facts.append(('Starts with', npc[st['npc']]))
        elif st.get('type') == 'auto':
            facts.append(('Starts', 'Automatically'))
        if q.get('requires'):
            facts.append(('Requires', ', '.join(titles.get(r, titlecase(r)) for r in q['requires'])))
        if q.get('solo_only'):
            facts.append(('Play', 'Solo only'))
        body = '<h2>Objectives</h2><ol>'
        for o in q['objectives']:
            body += '<li>%s%s</li>' % (esc(o['text']), (' (%d)' % o['count']) if o.get('count', 1) > 1 else '')
        body += '</ol>'
        rw = q.get('rewards', {})
        rl = []
        if rw.get('gold'):
            rl.append('%d Gold' % rw['gold'])
        if rw.get('xp'):
            rl.append('%d XP' % rw['xp'])
        for i, c in (rw.get('items') or {}).items():
            rl.append('%d %s' % (c, link('items', i.replace('_', '-'), D.n(i)) if i in D.pub else esc(D.n(i))))
        if rw.get('starlight'):
            rl.append('%d Starlight' % rw['starlight'])
        if rw.get('title_name'):
            rl.append('Title: %s' % esc(rw['title_name']))
        if rl:
            body += '<h2>Rewards</h2>' + ul(rl)
        first = q['objectives'][0]['text'] if q['objectives'] else ''
        add('quests', slug(q['title']), q['title'], 'Objectives: ' + '; '.join(o['text'] for o in q['objectives'][:3]) + '.', kind=kind, facts=facts, body=body, order=q.get('order', 0))


def build_crafting(D):
    by = defaultdict(list)
    for r in D.all_recipes:
        by[r['station']].append(r)
    desc = {'hand': 'Recipes you can make from the crafting menu with no station.', 'campfire': 'Cooking recipes made at a campfire.', 'alchemy': 'Potions and tonics brewed at an Alchemy Counter.',
            'workbench': 'Tools, furniture and building pieces made at a Workbench.', 'anvil': 'Weapons and tools forged and repaired at an Iron Anvil.', 'furnace': 'Ingots smelted at a Furnace.'}
    for st, label in D.stations.items():
        recs = by.get(st, [])
        if not recs:
            continue
        body = '<p>%s</p>' % esc(desc[st])
        tabs = OrderedDict()
        for r in recs:
            tabs.setdefault(r.get('tab', 'Other'), []).append(r)
        for tab, rs in tabs.items():
            body += '<h2>%s</h2><table class="plain"><thead><tr><th>Makes</th><th>Needs</th></tr></thead><tbody>' % esc(tab)
            for r in sorted(rs, key=lambda r: D.n(r.get('output', r['id']))):
                o = r.get('output', r['id'])
                ing = ', '.join('%d %s' % (q, link('items', i.replace('_', '-'), D.n(i))) for i, q in r['cost'].items())
                body += '<tr><td>%s%s</td><td>%s</td></tr>' % (link('items', o.replace('_', '-'), D.n(o)), (' x%d' % r['count']) if r.get('count', 1) > 1 else '', ing)
            body += '</tbody></table>'
        add('crafting', slug(label), label, '%d recipes. %s' % (len(recs), desc[st]), kind='Stations', facts=[('Recipes', str(len(recs)))], body=body)


REGIONS = [
    ('The Gloamwood', 'forest', (0, 0)), ('The Ember March', 'ash', (1, 0)), ('Frostmere', 'snow', (-1, 0)), ('Northreach', 'pine', (0, -1)),
    ('Mirefen', 'marsh', (0, 1)), ('The Glass Heath', 'heath', (1, -1)), ('Greyfold', 'rocky', (-1, -1)), ('The Wyrd Coast', 'coast', (-1, 1)), ('Cinderveil', 'ash', (1, 1)),
]
BIOME_MOBS = {  # which creatures spawn on surface ground of each biome (mobs.gd choose)
    'forest': ['mossback_boar', 'duskhowl', 'hollow_spinner', 'briar_knave'], 'pine': ['mossback_boar', 'duskhowl', 'hollow_spinner', 'briar_knave'],
    'marsh': ['bog_stalker', 'mireblob', 'gravecap'], 'coast': ['bog_stalker', 'mireblob', 'gravecap'], 'ash': ['graveborn', 'barrow_bones', 'gravecap', 'briar_knave'],
    'snow': ['duskhowl', 'mossback_boar', 'gravecap'], 'heath': ['duskhowl', 'mossback_boar', 'gravecap'],
}
DEFAULT_MOBS = ['mossback_boar', 'gravecap', 'briar_knave', 'graveborn']


def region_name(D, coord):
    x, y = coord
    for n, b, c in REGIONS:
        if c == (x, y):
            return n, b
    if abs(x) <= 4 and abs(y) <= 4:
        names = {}
        nxt = [1] * 6
        for yy in range(-4, 5):
            for xx in range(-4, 5):
                if abs(xx) <= 1 and abs(yy) <= 1:
                    continue
                fam = (xx * 5 + yy * 7) % 6
                seat = D.outer_seats[fam]
                sc = tuple(seat['__vec'])
                if (xx, yy) == sc:
                    names[(xx, yy)] = D.outer_names[fam][0]
                else:
                    names[(xx, yy)] = D.outer_names[fam][nxt[fam]]
                    nxt[fam] += 1
        fam = (x * 5 + y * 7) % 6
        return names.get((x, y), 'Unnamed lands'), ['dunes', 'mesa', 'lakecountry', 'thornscrub', 'mushroomwood', 'glacier'][fam]
    return 'Far lands', 'forest'


def build_zones(D):
    mn = lambda k: D.mobs[k]['name']
    bn = lambda b: D.biomes[b][0]
    town_by_region = defaultdict(list)
    for r in D.roster:
        reg, _ = region_name(D, tuple(r[2]['__vec']))
        town_by_region[reg].append(r[1])
    for name, b, c in REGIONS:
        mobs = BIOME_MOBS.get(b, DEFAULT_MOBS)
        body = '<p>%s is a %s region of the mainland.</p>' % (esc(name), esc(bn(b).lower()))
        body += '<h2>Creatures on the surface</h2>' + ul(link('monsters', slug(k), mn(k)) for k in mobs)
        body += '<p>Caves under any region hold %s.</p>' % ', '.join(link('monsters', slug(k), mn(k)) for k in ['cave_wisp', 'barrow_bones', 'hollow_spinner', 'mireblob', 'gravecap'])
        if town_by_region.get(name):
            body += '<h2>Towns here</h2>' + ul(link('towns', slug(t), t) for t in town_by_region[name])
        add('zones', slug(name), name, '%s region. Home to %s.' % (bn(b), ', '.join(mn(k) for k in mobs[:3]).lower()), kind='Regions', facts=[('Terrain', bn(b))], body=body)
    for cp in D.camps:
        sp = ', '.join('%d %s' % (s['n'], mn(s['kind'])) for s in cp['spawns'])
        body = '<p>A monster camp. Creatures here return after %d seconds.</p><ul>%s</ul>' % (cp['respawn'], ''.join(
            '<li>%d %s</li>' % (s['n'], link('monsters', slug(s['kind']), mn(s['kind']))) for s in cp['spawns']))
        if cp.get('night') == 'sleep':
            body += '<p>The creatures here sleep at night.</p>'
        add('zones', slug(cp['name']), cp['name'], 'Camp of ' + sp + '.', kind='Camps', facts=[('Creatures', sp), ('Respawn', '%d seconds' % cp['respawn'])], body=body)
    # outer lands
    fams = ['dunes', 'mesa', 'lakecountry', 'thornscrub', 'mushroomwood', 'glacier']
    rows = defaultdict(list)
    for y in range(-4, 5):
        for x in range(-4, 5):
            if abs(x) <= 1 and abs(y) <= 1:
                continue
            nm, b = region_name(D, (x, y))
            rows[b].append(nm)
    body = '<p>Past the nine central regions the land continues in every direction. Each outer country belongs to one of six kinds of terrain.</p>'
    for b in fams:
        body += '<h2>%s</h2><p>%s.</p>' % (esc(bn(b)), esc(', '.join(sorted(rows[b]))))
    add('zones', 'outer-lands', 'The Outer Lands', 'The named countries beyond the central regions, by terrain.', kind='Regions', body=body)
    body = ('<p>The Ashen Undercroft is an instanced dungeon below the Gloam Barrow. A group of up to four queues from the Undercroft stair or the Dungeon button. The queue tries to build a group of one Warden, one Healer and two Damage. After a ready check you enter together. A run lasts up to 45 minutes.</p>'
            '<p>Boss health scales with group size. Clearing it earns titles and drops from the dungeon cache.</p><h2>Bosses</h2>' +
            ul(link('monsters', slug(k), mn(k)) for k in ['ashjaw', 'mother_hollow', 'ser_calder', 'ysolde']) + '<h2>Roles</h2>' +
            ul(link('roles', r, D.roles[r]['name']) for r in D.role_order))
    add('zones', 'ashen-undercroft', 'The Ashen Undercroft', 'Four-player dungeon with four bosses, beside the Gloam Barrow.', kind='Dungeons', facts=[('Group size', 'Up to 4'), ('Time limit', '45 minutes')], body=body)


def build_people_towns(D):
    seen = set()
    for p in D.people:
        if p['id'] in seen:
            continue
        seen.add(p['id'])
        body = '<p>%s</p>' % esc(re.sub(r'^[^:]+: ', '', p.get('line', '')))
        if p.get('topics'):
            body += '<h2>Conversation</h2><dl>' + ''.join('<dt>%s</dt><dd>%s</dd>' % (esc(t['label']), esc(t['reply'])) for t in p['topics']) + '</dl>'
        ic = export_frame(D.game, 'npcs/%s.png' % p['id'], 'npcs', p['id'])
        add('npcs', p['id'].replace('_', '-'), p['name'], '%s. %s' % (p['role'], re.sub(r'^[^:]+: ', '', p.get('line', ''))), kind='Cinderwatch and the road', icon=ic, facts=[('Role', p['role'])], body=body)
    for w in D.watch:
        body = '<p>%s</p>' % esc(re.sub(r'^[^:]+: ', '', w['line']))
        ic = export_frame(D.game, 'npcs/%s.png' % w['id'], 'npcs', w['id'])
        add('npcs', w['id'].replace('_', '-'), w['name'], '%s of Aurel Vesta. %s' % (w['role'], re.sub(r'^[^:]+: ', '', w['line'])), kind='Aurel Vesta', icon=ic, facts=[('Role', w['role']), ('Place', 'Aurel Vesta')], body=body)
    folks = ul(link('npcs', p['id'].replace('_', '-'), p['name']) + ', ' + esc(p['role']) for p in D.people if p['id'] in seen)
    add('towns', 'cinderwatch', 'Cinderwatch', 'The walled town near the starting woods, with a market square, an inn, a smithy and stables.', kind='Starting town', facts=[('Gates', 'West, east and north (arena road)')],
        body='<p>Cinderwatch is the first town most players reach. Its high street runs from the west gate to the east gate through the market square. You will find the Ember Inn, a smithy, the stables, a bakery and an archive here. The north gate leads to the arena road.</p><h2>People</h2>' + folks)
    ws = ul('%s' % esc(k) for k in D.capital_sites)
    add('towns', 'aurel-vesta', 'Aurel Vesta', 'A marble capital of forums, baths and a temple.', kind='Capital',
        body='<p>Aurel Vesta is a large capital with a forum at its center. Notable places:</p>' + ws + '<h2>People</h2>' + ul(link('npcs', w['id'].replace('_', '-'), w['name']) + ', ' + esc(w['role']) for w in D.watch))
    tier = ['Hamlet', 'Town', 'City', 'Regional capital']
    form = ['walled', 'market', 'canal', 'garden', 'ridge']
    for r in D.roster:
        reg, b = region_name(D, tuple(r[2]['__vec']))
        t = tier[['Tier.HAMLET', 'Tier.TOWN', 'Tier.CITY', 'Tier.REGIONAL'].index(str(r[4]))]
        f = form[['Form.WALLED', 'Form.MARKET', 'Form.CANAL', 'Form.GARDEN', 'Form.RIDGE'].index(str(r[5]))]
        add('towns', slug(r[1]), r[1], '%s in %s, laid out as a %s town.' % (t, reg, f), kind=t + 's',
            facts=[('Size', t), ('Layout', f.title()), ('Region', reg)], body='<p>%s is a %s in %s. Its streets follow a %s plan.</p><p>Region: %s.</p>' % (esc(r[1]), t.lower(), esc(reg), f, link('zones', slug(reg), reg) if reg in [x[0] for x in REGIONS] else esc(reg)))
    kinds = {'ruin': 'Ruin', 'farm': 'Farm', 'brewery': 'Brewery'}
    for r in D.landmarks:
        reg, b = region_name(D, tuple(r[2]['__vec'])) if isinstance(r[2], dict) else ('', '')
        h = D.histories.get(r[0])
        body = '<p>%s, a %s.</p>' % (esc(r[1]), kinds[r[4]].lower())
        if h:
            body += '<h2>History</h2><p>%s</p>' % esc(h)
        add('towns', slug(r[1]), r[1], '%s in %s.' % (kinds[r[4]], reg), kind='Landmarks', facts=[('Kind', kinds[r[4]]), ('Region', reg)], body=body)


def build_mounts(D):
    n = D.n
    horse = ('<p>Horses carry you faster than sprinting. Rowan Flint, the stable keeper in Cinderwatch, sells them, and you can also earn one by running a stable errand (the quest %s).</p>'
             '<p>Once you own a horse, press R outdoors to call it and mount. Press R again to dismount. A %s is another way to call one.</p><h2>Related</h2>' % (link('quests', 'a-horse-of-your-own', 'A Horse of Your Own'), link('items', 'horse-whistle', n('horse_whistle'))))
    add('mounts', 'horse', 'Horse', 'Call it with R outdoors. Buy one from Rowan Flint or earn one with a stable errand.', kind='Mounts',
        facts=[('Call and mount', 'R'), ('Sold by', 'Rowan Flint')], body=horse + ul([link('npcs', 'rowan-flint', 'Rowan Flint')] + [link('items', i.replace('_', '-'), n(i)) for i in ('horse_whistle', 'bridle_and_reins') if i in D.pub]))
    add('mounts', 'griffin', 'Griffin', 'Win a wild griffin\'s trust with three raw meat offerings, then ride it in the air with U.', kind='Mounts',
        facts=[('Ride or land', 'U'), ('Tame with', 'Three raw meat offerings')],
        body='<p>%s</p><p>Once tamed, press U to ride and press U again to land. On a touch screen use the Ride button.</p><p>See also %s.</p>' % (esc(D.notes['griffin'][3]), link('monsters', 'griffin', 'Griffin (wildlife)')))


def build_guides(D):
    acts = D.actions
    groups = OrderedDict()
    for a in acts:
        groups.setdefault(a[2], []).append(a)
    body = ('<p>Keyboard and mouse controls are the same in the browser, the Windows launcher and the Mac launcher. On a Mac, Ctrl is the Control key and Alt is the Option key. Every key and button below can be changed in Settings, on the Controls tab. Esc always opens the menu.</p>'
            '<h2>Mouse</h2><ul><li>Left click uses the held item or places a piece. Hold it on a tree or rock to gather.</li><li>Right click casts your chosen spell. Q opens the quick spell wheel.</li></ul>'
            '<h2>Keyboard and Xbox controller</h2>')
    for g, lst in groups.items():
        body += '<h3>%s</h3><table class="plain"><thead><tr><th>Action</th><th>Keyboard</th><th>Xbox</th></tr></thead><tbody>' % esc(g)
        for a in lst:
            kk = a[3] if isinstance(a[3], str) else 'none'
            pp = a[4] if isinstance(a[4], str) else 'none'
            body += '<tr><td>%s</td><td>%s</td><td>%s</td></tr>' % (esc(a[1]), '<kbd>%s</kbd>' % esc(kk) if kk != 'none' else '', esc(pp) if pp != 'none' else '')
        body += '</tbody></table>'
    body += ('<h2>Phone and tablet</h2><p>Turn the device sideways to get touch controls. Drag on the left side to move. Pushing the stick to its edge makes you sprint. A long swipe drags the stick with your finger, so you never have to go back to the corner. Tap the world to walk there.</p>'
             '<p>The Use button on the right does what left click does. The Cast button fires your selected spell, and you can drag from it to aim. Extra buttons appear when they matter, such as Ride, Room, Climb and Land. The top buttons open Shop and Social.</p>')
    add('guides', 'controls', 'Controls', 'Keyboard, mouse, phone and Xbox controller layouts for the browser, Windows and Mac.', kind='Guides', body=body)
    gs = ('<p>Seyble is an online pixel-art dark-fantasy game in open beta, currently free to play. Anything sold is cosmetic only.</p>'
          '<h2>Where to play</h2><p>Open <a href="/play/">seyble.com/play</a> in an up-to-date browser, on a computer, phone or tablet. There is nothing to install. You can also download the Seyble Launcher for Windows or Mac from the <a href="/#downloads">downloads section</a>. Sign in with your email to <a href="/guides/play-with-friends/">play online with friends</a>, or start a solo world.</p>'
          '<h2>Your character</h2><p>You pick a body type, head shape, skin tone, hair style, hair color, eye color and a race. All of it is cosmetic. See %s.</p>' % link('races', 'human', 'Races') +
          '<h2>Getting out of the mine</h2><p>If you start in <a href="/wiki/quests/waking-dark/">Waking Dark</a>, follow Lumen to the mine landing. Look for the stair to daylight. Once you reach the surface, you can start gathering supplies.</p><h2>Your first tools</h2><ol><li>Hold left click on a nearby tree until you have 3 wood, then on a surface rock for a loose stone.</li><li>Press C and craft a wooden axe. Use it to gather wood faster, then gather what you need for a pickaxe.</li><li>Press Q and right click to cast Magelight when it is dark. It lights your way for two minutes.</li><li>Follow the warm light to the campfire and talk to the people you find. Press J to open your quest journal and T to show or hide your objective.</li></ol>'
          '<h2>Staying alive</h2><p>In Adventure worlds you have food and water meters. A full food meter lasts about four hours and water about three. Empty meters never hurt you or stop you acting, but food and drink help. See %s and %s.</p>' % (link('crafting', 'campfire', 'Campfire recipes'), link('farming', 'carrot', 'Farming')) +
          '<h2>Getting around</h2><p>Press E at a waystone to record it. Press M for the map. A %s can be called with R outdoors.</p>' % link('mounts', 'horse', 'horse') +
          '<h2>A home of your own</h2><p>Talk to Moira Vale, the property clerk in Cinderwatch, about a hearthstone. See <a href="/guides/farming-and-housing/">how to claim land and grow wheat</a>. You can claim one plot per player in every Survival world. Only you can build on it or open its storage. See %s.</p>' % link('npcs', 'moira-vale', 'Moira Vale') +
          '<h2>Where to go next</h2><p>Start the %s, learn your first %s, and read about %s.</p>' % (link('quests', 'waking-dark', 'story quests'), link('magic', 'cinderbolt', 'spells'), link('guides', 'progression', 'progression')))
    add('guides', 'getting-started', 'Getting started', 'Where to play, your first minutes and the basics of staying alive.', kind='Guides', body=gs)
    pr = ('<p>The level cap is 30. Each time you level up, you earn Starlight to spend on passive perks in the Skill Sky.</p><h2>How to choose a class</h2><p>Open Skills or press <kbd>K</kbd> and select <strong>Choose class</strong>. Try Swordwielder, Spellcaster, Spellsword or Warden. Each recommends three spells and two constellations. Select a constellation to find its first star.</p><p>Switch classes whenever you like. You keep your lit stars, learned spells and spell wheel. Your <a href="/wiki/guides/factions/">faction</a> is a separate, permanent choice.</p><h2>How to learn spells</h2><p>Look for tomes and arcana pools, and check quest rewards. The <a href="/wiki/magic/">spell list</a> shows which school each spell belongs to and how much Arcana it costs.</p>'
          '<h2>Vitals</h2><p>Health, Arcana and stamina each start at 100. Training raises each by 5 per point, up to the cap.</p>'
          '<h2>Ascendance</h2><p>After level 30 you keep earning toward Ascendance. Every 6,000 XP past the cap is one rank. Each rank gives one point to spend on three small upgrades: Vigor (+2 maximum health), Focus (+2 Arcana) and Second Wind (+2 stamina). Each upgrade can be bought five times, so long play never turns into a large power gap.</p>'
          '<h2>The soul choice</h2><p>Finishing Find Your Soul lets you pick a permanent path. Soul Reclaimed makes spells cost 25%% less Arcana. Soul Kindled makes you 20%% faster on foot.</p>'
          '<h2>Titles</h2><p>Titles unlock from play, such as harvesting plants, clearing the %s or finishing certain quests. See the Titles group on the %s.</p>' % (link('zones', 'ashen-undercroft', 'Ashen Undercroft'), link('items', 'title-first-furrow', 'items list')))
    add('guides', 'progression', 'Progression', 'Levels, Starlight, Ascendance and the soul choice.', kind='Guides', body=pr)


# ---------------------------------------------------------------- rendering
FACTION_OF_QUEST = {'fq_vestari_crown_work': 'Vestari', 'fq_cinderborn_pyre_duty': 'Cinderborn', 'fq_barrowkin_what_the_dead_leave': 'Barrowkin'}
FACTIONS = [
    ('vestari', 'Vestari', 'the Senate Basilica in Aurel Vesta', 'Steward Halric Vey',
     'The stewards and clerks who work for the Senate of Aurel Vesta. They keep the capital running and they hang grave-robbers.',
     "Ah. You're the one from the mine. Do come in, and mind the step. No soul, and still on your feet. The Senate wants a look at you, and we pay on the first of the month."),
    ('cinderborn', 'Cinderborn', 'the Cinderwatch garrison', 'Captain Brenna Holt',
     'The garrison that holds the Cinderwatch walls. They have been cut off for years and are short on people. They burn their dead so nothing can raise them.',
     "You're late. Everyone's late. Take a spear off the rack, the bent one's fine. We hold the Cinderwatch walls and we're short on hands. Stay out of the fog after dark."),
    ('barrowkin', 'Barrowkin', 'a camp at the Gloam Barrow', 'Wenna Coldhand',
     'Necromancers, grave-robbers and exiles who live off what the dead leave behind. Aurel Vesta hangs them when it catches them.',
     "Not there, that grave isn't finished. Come round the other side and mind the shovel. The ground tried to keep you, I can tell. There's bread by the fire. Not much of it."),
]

def build_factions(D):
    if not D.qf.get('quests'):
        return
    quest_of = {v: k for k, v in FACTION_OF_QUEST.items()}
    titles = {q['id']: q['title'] for q in D.qf['quests']}
    body = ('<p>Something pulled your soul out and left you close to dead. Lumen brings you back, and once you are on your feet the Vestari, the Cinderborn and the Barrowkin each want you. '
            'You pick one, and you can\'t change it later. Characters made before factions existed get the same choice the next time they log in.</p>'
            '<p>Your faction decides your intro quest and some of the story you see, and its crest shows next to your name in chat. It doesn\'t give stat bonuses or private areas, and players in different factions can\'t fight each other because of it.</p>')
    for fid, name, seat, leader, desc, line in FACTIONS:
        icon = export_icon(D.game, 'sable:factions/crest_' + fid, 'factions')
        crest = '<img src="%s" alt="%s crest" width="160" loading="lazy">' % (icon[0], name) if icon else ''
        body += '<h2>%s</h2>%s<p>%s Based at %s.</p><p>%s: "%s"</p>' % (esc(name), crest, esc(desc), esc(seat), esc(leader), esc(line))
        qid = quest_of.get(name)
        if qid in titles:
            body += '<p>Intro quest: %s.</p>' % link('quests', slug(titles[qid]), titles[qid])
    add('guides', 'factions', 'Factions', 'Vestari, Cinderborn and Barrowkin: the three factions you choose from after waking.', kind='Guides', body=body)

def head(title, desc, canon, extra='', kind='website', ld=None):
    url = SITE + canon
    t, d = esc(title), esc(desc)
    ldtag = ''
    if ld:
        ldtag = '<script type="application/ld+json">%s</script>' % json.dumps(ld, separators=(',', ':'), ensure_ascii=False).replace('</', '<\\/')
    return ('<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'
            '<title>%s</title><meta name="description" content="%s"><meta name="robots" content="index,follow,max-image-preview:large"><meta name="theme-color" content="#0c0d0e"><link rel="canonical" href="%s">'
            '<meta property="og:type" content="%s"><meta property="og:site_name" content="Seyble Wiki"><meta property="og:locale" content="en_US"><meta property="og:url" content="%s">'
            '<meta property="og:title" content="%s"><meta property="og:description" content="%s"><meta property="og:image" content="%s">'
            '<meta property="og:image:width" content="1200"><meta property="og:image:height" content="630"><meta property="og:image:alt" content="%s">'
            '<meta name="twitter:card" content="summary_large_image"><meta name="twitter:site" content="@playseyble"><meta name="twitter:title" content="%s"><meta name="twitter:description" content="%s">'
            '<meta name="twitter:image" content="%s"><meta name="twitter:image:alt" content="%s">'
            '<link rel="icon" href="%s/assets/favicon-32.png" sizes="32x32" type="image/png"><link rel="apple-touch-icon" href="%s/assets/apple-touch-icon.png">'
            '<link rel="preload" href="/assets/fonts/Alegreya-Variable.woff2" as="font" type="font/woff2" crossorigin>'
            '<link rel="preload" href="%s/assets/fonts/SeyblePixelSerif.woff2" as="font" type="font/woff2" crossorigin>'
            '<link rel="stylesheet" href="/css/site.css?v=8"><link rel="stylesheet" href="%s/assets/wiki.css?v=3">%s%s</head>' %
            (t, d, url, kind, url, t, d, OG_IMAGE, esc(OG_ALT), t, d, OG_IMAGE, esc(OG_ALT), BASE, BASE, BASE, BASE, ldtag, extra))


def header():
    return ('<a class="skip" href="#main">Skip to content</a><header class="wiki-header"><div class="wh-wrap">'
            '<div class="wh-brand"><a class="wh-home" href="/" aria-label="Seyble home"><img class="wh-word" src="/assets/ob/wordmark-640.webp" width="640" height="206" alt="Seyble"></a>'
            '<a class="wh-wiki-link" href="%s/" aria-label="Wiki home"><img class="wh-crest" src="%s/assets/crest-128.png" width="128" height="160" alt=""><span class="wh-wiki">Wiki</span></a></div>'
            '<form class="wh-search" role="search" onsubmit="return false"><label class="sr" for="wq">Search the wiki</label><input id="wq" type="search" placeholder="Search the wiki" autocomplete="off"><ul id="wres" class="wres" hidden></ul></form>'
            '<nav class="wh-nav" aria-label="Site"><a class="wh-back" href="/">Back to seyble.com</a><a class="wh-play" href="/play/">Play</a></nav></div></header>' % (BASE, BASE))


def sidebar(counts, cur):
    s = '<details class="side" id="side"><summary>Browse the wiki</summary><nav aria-label="Wiki categories"><ul>'
    for c, (label, badge, d) in CATS.items():
        s += '<li%s><a href="%s/%s/"><img src="%s/assets/badges/%s.png" width="32" height="40" alt="">%s<span>%d</span></a></li>' % (
            ' class="cur"' if c == cur else '', BASE, c, BASE, badge, esc(label), counts.get(c, 0))
    return s + '</ul></nav></details>'


def footer():
    return ('<footer class="site-footer"><div class="footer-wrap"><p>\u00a9 2026 Barrier Holdings LLC. All rights reserved.<br>Seyble is owned by Barrier Holdings LLC and developed by Seyble Studios. This wiki is built from the game\'s own data.</p>'
            '<nav aria-label="Footer"><a href="/">Seyble home</a><a href="/play/">Play</a><a href="%s/">Wiki</a><a href="/patch-notes/">Patch notes</a><a href="/press/">Press kit</a><a href="https://wiki.seyble.com/" rel="noopener">Community wiki</a><a href="https://x.com/playseyble" rel="noopener">X</a><a href="/terms/">Terms</a><a href="/privacy/">Privacy</a><a href="mailto:support@seyble.com">support@seyble.com</a>'
            '<a href="https://discord.gg/6zd7WXVFGQ" target="_blank" rel="noopener">Join our Discord</a></nav></div></footer><script src="%s/assets/wiki.js?v=1" defer></script>' % (BASE, BASE))


def icon_img(e, scale, cls='ico'):
    if not e['icon']:
        return ''
    u, w, h = e['icon']
    return '<img class="%s" src="%s" width="%d" height="%d" alt="" loading="lazy">' % (cls, u, w * scale, h * scale)


def page(title, desc, canon, cur, counts, inner, extra='', kind='website', ld=None):
    return head(title, desc, canon, extra, kind, ld) + '<body class="wiki">' + header() + '<div class="wiki-layout">' + sidebar(counts, cur) + '<main id="main" class="wiki-main">' + inner + '</main></div>' + footer() + '</body></html>'


def write(path, content):
    full = os.path.join(WIKI, path)
    os.makedirs(os.path.dirname(full), exist_ok=True)
    open(full, 'w', encoding='utf-8').write(content)


def render(D):
    counts = defaultdict(int)
    for e in ENTRIES:
        counts[e['cat']] += 1
    index = []
    assign_twins()
    groups_all = defaultdict(list)
    for e in sorted(ENTRIES, key=lambda e: (e['order'], e['title'].lower())):
        groups_all[(e['cat'], e['kind'])].append(e)
    org = {'@type': 'Organization', '@id': SITE + '/#studio', 'name': 'Seyble Studios', 'url': SITE + '/'}
    game = {'@type': 'VideoGame', '@id': SITE + '/#game', 'name': 'Seyble', 'url': SITE + '/'}
    wsite = {'@type': 'WebSite', '@id': SITE + '/wiki/#website', 'name': 'Seyble Wiki', 'url': SITE + '/wiki/', 'inLanguage': 'en', 'publisher': {'@id': SITE + '/#studio'}}
    def crumbs_ld(items):
        return {'@type': 'BreadcrumbList', 'itemListElement': [{'@type': 'ListItem', 'position': i + 1, 'name': n, 'item': SITE + u} for i, (n, u) in enumerate(items)]}
    for e in ENTRIES:
        label, badge, cdesc = CATS[e['cat']]
        crumbs = '<p class="crumbs"><a href="%s/">Wiki</a> / <a href="%s/%s/">%s</a></p>' % (BASE, BASE, e['cat'], esc(label))
        facts = ''
        if e['facts']:
            facts = '<dl class="facts">' + ''.join('<div><dt>%s</dt><dd>%s</dd></div>' % (esc(k), esc(v)) for k, v in e['facts']) + '</dl>'
        inner = (crumbs + '<article class="entry"><header class="entry-head">%s<div><span class="chip"><img src="%s/assets/badges/%s-16x20.png" width="16" height="20" alt="">%s</span><h1>%s</h1></div></header>%s<div class="prose">%s</div></article>' %
                 (icon_img(e, 3, 'ico big') if e['icon'] else '<img class="ico big" src="%s/assets/badges/%s.png" width="64" height="80" alt="">' % (BASE, badge), BASE, badge, esc(e['kind'] or label), esc(e['title']), facts, e['body']))
        grp = groups_all[(e['cat'], e['kind'])]
        pos = grp.index(e)
        near = [grp[(pos + k) % len(grp)] for k in (-3, -2, -1, 1, 2, 3)] if len(grp) > 7 else [x for x in grp if x is not e][:6]
        seen_u = set()
        near = [x for x in near if not (x['url'] in seen_u or seen_u.add(x['url']))]
        more = ''
        if near:
            more = '<nav class="more" aria-label="More in %s"><h2>More in %s</h2><ul>%s</ul></nav>' % (esc(e['kind'] or label), esc(e['kind'] or label), ''.join('<li><a href="%s">%s</a></li>' % (x['url'], esc(x['title'])) for x in near))
        twin = ''
        if e['twin']:
            twin = '<p>This page is also on the community wiki: <a href="%s" rel="noopener">%s on wiki.seyble.com</a>.</p>' % (e['twin'], esc(e['twin_title']))
        play = '<p>Seyble is in open beta and currently free to play. <a href="/play/">Play in your browser</a> or see <a href="/">seyble.com</a> for the Windows and Mac launcher.</p>'
        inner += '<aside class="twin">%s%s</aside>%s' % (play, twin, more)
        ptitle = (e['title'] + (' (%s)' % TWIN_SUFFIX[e['cat']] if e['collides'] else '')) + ' | Seyble Wiki'
        pdesc = seo_desc(e, label)
        ld = {'@context': 'https://schema.org', '@graph': [
            crumbs_ld([('Seyble', '/'), ('Wiki', BASE + '/'), (label, '%s/%s/' % (BASE, e['cat'])), (e['title'], e['url'])]),
            dict({'@type': 'WebPage', '@id': SITE + e['url'] + '#page', 'url': SITE + e['url'], 'name': ptitle, 'headline': e['title'], 'description': pdesc,
                  'inLanguage': 'en', 'isPartOf': {'@id': SITE + '/wiki/#website'}, 'about': {'@id': SITE + '/#game'},
                  'primaryImageOfPage': {'@type': 'ImageObject', 'url': OG_IMAGE, 'width': 1200, 'height': 630}, 'publisher': {'@id': SITE + '/#studio'}},
                 **({'sameAs': [e['twin']]} if e['twin'] else {})),
            wsite, org, game]}
        write('%s/%s/index.html' % (e['cat'], e['slug']), page(ptitle, pdesc, e['url'], e['cat'], counts, inner, kind='article', ld=ld))
        index.append({'t': e['title'], 'u': e['url'], 'c': label, 'k': e['kind'], 's': e['summary'][:110], 'i': e['icon'][0] if e['icon'] else ''})
    for c, (label, badge, cdesc) in CATS.items():
        ents = [e for e in ENTRIES if e['cat'] == c]
        groups = OrderedDict()
        for e in sorted(ents, key=lambda e: (e['order'], e['title'].lower())):
            groups.setdefault(e['kind'] or label, []).append(e)
        inner = '<p class="crumbs"><a href="%s/">Wiki</a> / %s</p><header class="entry-head"><img class="ico big" src="%s/assets/badges/%s.png" width="64" height="80" alt=""><div><h1>%s</h1><p class="lede">%s</p></div></header>' % (BASE, esc(label), BASE, badge, esc(label), esc(cdesc))
        inner += '<p class="filter"><label class="sr" for="cf">Filter this list</label><input id="cf" type="search" placeholder="Filter this list" data-filter></p><nav class="jump" aria-label="Groups">' + ' '.join('<a href="#g-%s">%s <small>%d</small></a>' % (slug(g), esc(g), len(l)) for g, l in groups.items()) + '</nav>'
        for g, lst in groups.items():
            inner += '<section class="group" id="g-%s"><h2>%s</h2><ul class="entries">' % (slug(g), esc(g))
            for e in lst:
                inner += '<li data-name="%s"><a href="%s">%s<span class="en"><strong>%s</strong><small>%s</small></span></a></li>' % (esc((e['title'] + ' ' + e['summary']).lower()), e['url'], icon_img(e, 1, 'ico sm'), esc(e['title']), esc(e['summary'][:110]))
            inner += '</ul></section>'
        curl_ = '%s/%s/' % (BASE, c)
        cd = '%s: %d pages. %s Part of the Seyble player wiki, for the pixel-art dark-fantasy MMORPG.' % (label, len(ents), cdesc)
        cat_twin = ''
        if ('Category:' + TWIN_CATEGORY[c]) and True:
            cat_twin = TWIN_HOST + '/wiki/Category:' + TWIN_CATEGORY[c].replace(' ', '_')
        inner += '<aside class="twin"><p>The same pages are also on the community wiki: <a href="%s" rel="noopener">%s on wiki.seyble.com</a>.</p></aside>' % (cat_twin, esc(label))
        ldc = {'@context': 'https://schema.org', '@graph': [
            crumbs_ld([('Seyble', '/'), ('Wiki', BASE + '/'), (label, curl_)]),
            {'@type': 'CollectionPage', '@id': SITE + curl_ + '#page', 'url': SITE + curl_, 'name': label + ' | Seyble Wiki', 'description': cd, 'inLanguage': 'en',
             'isPartOf': {'@id': SITE + '/wiki/#website'}, 'about': {'@id': SITE + '/#game'}},
            wsite, org, game]}
        write('%s/index.html' % c, page(label + ' | Seyble Wiki', cd, curl_, c, counts, inner, ld=ldc))
    cards = ''.join('<li><a href="%s/%s/"><img src="%s/assets/badges/%s.png" width="32" height="40" alt=""><span><strong>%s</strong><small>%d pages. %s</small></span></a></li>' % (BASE, c, BASE, b, esc(l), counts[c], esc(d)) for c, (l, b, d) in CATS.items())
    home = ('<section class="wiki-hero"><img class="hero-crest" src="%s/assets/crest-256.png" width="256" height="320" alt=""><div><img class="hero-word" src="/assets/ob/wordmark-640.webp" width="640" height="206" alt="Seyble"><h1>Player Wiki</h1>'
            '<p class="lede">Items, spells, creatures, quests, recipes and places in Seyble, built from the game\'s own data. Seyble is in open beta and currently free to play.</p>'
            '<form class="hero-search" role="search" onsubmit="return false"><label class="sr" for="hq">Search the wiki</label><input id="hq" type="search" placeholder="Search items, spells, monsters, quests" autocomplete="off"><ul id="hres" class="wres" hidden></ul></form>'
            '<p class="quick"><a href="%s/guides/getting-started/">Getting started</a> <a href="%s/guides/controls/">Controls</a></p></div></section>'
            '<h2>Browse</h2><ul class="cards">%s</ul>' % (BASE, BASE, BASE, cards))
    home += '<aside class="twin"><p>The community wiki, where players can edit and add pages, is at <a href="https://wiki.seyble.com/" rel="noopener">wiki.seyble.com</a>. Seyble is in open beta and currently free to play: <a href="/play/">play in your browser</a>.</p></aside>'
    hd = 'The Seyble player wiki: %d pages on items, spells, monsters, quests, recipes, towns and controls for the pixel-art dark-fantasy MMORPG.' % sum(counts.values())
    ldh = {'@context': 'https://schema.org', '@graph': [
        crumbs_ld([('Seyble', '/'), ('Wiki', BASE + '/')]),
        {'@type': 'CollectionPage', '@id': SITE + '/wiki/#page', 'url': SITE + '/wiki/', 'name': 'Seyble Wiki: items, spells, monsters, quests and more', 'description': hd, 'inLanguage': 'en',
         'isPartOf': {'@id': SITE + '/wiki/#website'}, 'about': {'@id': SITE + '/#game'}, 'sameAs': [TWIN_HOST + '/wiki/Main_Page']},
        wsite, org, game]}
    write('index.html', page('Seyble Wiki: items, spells, monsters, quests and more', hd, BASE + '/', '', counts, home, ld=ldh))
    # sitemap for the wiki (the root sitemap.xml is an index that points at it)
    today = datetime.date.today().isoformat()
    urls = [BASE + '/'] + ['%s/%s/' % (BASE, c) for c in CATS] + [e['url'] for e in ENTRIES]
    sm = '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' + ''.join(
        '  <url>\n    <loc>%s%s</loc>\n    <lastmod>%s</lastmod>\n  </url>\n' % (SITE, u, today) for u in urls) + '</urlset>\n'
    open(os.path.join(ROOT, 'sitemap-wiki.xml'), 'w', encoding='utf-8').write(sm)
    print('twins linked', sum(1 for e in ENTRIES if e['twin']), 'of', len(ENTRIES), '; collisions', sum(1 for e in ENTRIES if e['collides']))
    write('search-index.json', json.dumps(index, separators=(',', ':'), ensure_ascii=False))
    return counts


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--game', required=True)
    a = ap.parse_args()
    for sub in ('icons',):
        shutil.rmtree(os.path.join(WIKI, 'assets', sub), ignore_errors=True)
    for c in CATS:
        shutil.rmtree(os.path.join(WIKI, c), ignore_errors=True)
    D = load_data(a.game)
    for k in D.mobs:
        if k != 'road_adventurer' and k not in ('dog','cat','cow','chicken','pig','sheep'):
            MONSTER_SLUGS.add(k)
    build_items(D)
    build_monsters(D)
    build_races(D)
    build_magic(D)
    build_roles(D)
    build_farming(D)
    build_quests(D)
    build_crafting(D)
    build_zones(D)
    build_people_towns(D)
    build_mounts(D)
    build_guides(D)
    build_factions(D)
    counts = render(D)
    print('pages', sum(counts.values()))
    for c in CATS:
        print(c, counts[c])


if __name__ == '__main__':
    main()
