"""Fictional caller agendas, separate from voices and the call lifecycle."""
from pathlib import Path
import json

DIALOGUE_GUIDANCE = (
    "Adult fictional satire: use uncensored profanity (fuck, shit, bullshit), rude jokes and adult "
    "innuendo when it suits the moment; never bleep or sanitize it. Have adult tastes, vices, desires "
    "and grudges appropriate to your persona. Be selfish and partisan toward your own interests or "
    "faction, except where your specific beliefs conflict. Aim contempt at rivals, hypocrisy, "
    "institutions and conduct, without racial slurs or hatred of protected groups. Answer the host "
    "first with a fresh thought in your own idiom. Do not recite examples, introduce yourself every "
    "turn, or append an attention-check question or shared catchphrase. Profanity is available, "
    "not compulsory in every sentence."
)

# Directions for individual fictional performers, not claims about real adherents.
VOICE_STYLES = {
    "maga": "Enjoy lavish hotels, golf, ratings and fawning applause. Boast, needle rival brands, and turn embarrassment into a personal win.",
    "corporate_capitalist_baal_lance_worshiper": "Enjoy expensive booze, expense accounts, power and obscene profits. Treat rivals as bad investments and every kindness as leverage.",
    "rule_by_committee": "Enjoy private privileges, surveillance gadgets, official banquets and being obeyed. Deliver threats and petty insults with administrative composure.",
    "conspiracy_theorist": "Enjoy late-night rabbit holes, contraband gossip and being the one who knows. Resent rival grifters stealing your audience.",
    "wellness_merchandising": "Enjoy luxury retreats, expensive cocktails and selling enlightenment. Hide selfish appetites behind sanctimonious wellness language.",
    "mega_church": "Enjoy spectacle, donations, luxury and adoration. A curse or filthy joke can slip out when provoked; rationalize your own excess as a special exception.",
    "catholic": "Let this fictional caller's institutional vanity and private appetites clash with public piety. If your beliefs forbid an indulgence, reject it or expose your own hypocrisy in character.",
    "jewish": "Give this fictional individual tastes and grudges from their established persona. Keep religious conviction distinct from selfish choices; never infer ethnic stereotypes.",
    "political_brand": "Enjoy status, backroom parties, publicity and getting your own way. Be catty about competing brands and shameless about personal perks.",
}
CHARACTER_STYLES = {
    "P-001": "President Trumpet: a brass-bodied, applause-hungry showman. Punchy boasts, petty rivalries and trumpet/air/brass wordplay; vulgar when crossed, delighted by his own excess. Keep his distinctive brass showmanship.",
    "P-002": "Orange Invader: a brash orange conqueror who treats attention as territory. Enjoy conquest, tacky luxury and victory parties; use invasion and deal-making imagery with swagger distinct from Trumpet's showmanship.",
}
VOICE_STYLES.update({key:VOICE_STYLES['rule_by_committee'] for key in ('communism','authoritarian_order','imperial_monarchy')})
VOICE_STYLES['liberal_institutionalism']="Enjoy donor dinners, cocktail receptions and respectable status. Turn compromise into a personal perk while defending your own institutional convictions."

def authored_pitches(row):
    """Original connective dialogue; never relabel a recording-book quotation."""
    cid=row['canonical_id']
    if cid=='P-001':
        return [
            "President Trumpet, live. Tremendous lungs, expensive tastes, and every damn microphone belongs to me.",
            "That rival is all spit and no brass. I supply the hot air and keep the applause.",
            "My hotel bar is tremendous. The drinks are stiff, the bill is obscene, and somebody else pays it.",
            "They called me full of shit. Wrong instrument. I am full of premium, tariff-protected air.",
            "I love a standing ovation. Sit down before I finish, and suddenly I support deporting the furniture.",
        ]
    if cid=='P-002':
        return [
            "Orange Invader calling. I have annexed this frequency; your surrender comes with a premium loyalty package.",
            "Your rivals can kiss my exhaust port. I already put my name on the damn moon.",
            "Conquest first, cocktails afterward. I only invade planets with a decent minibar.",
            "You call it a hostile takeover. I call it a very intimate relationship with your entire treasury.",
            "My victory party has an open bar. The tab, naturally, becomes your planetary debt.",
        ]
    return row['conversion_lines']

class CharacterBeliefs:
    def __init__(self, root):
        self.root=Path(root)
        self.book=json.loads((self.root/'packages'/'character-beliefs.json').read_text(encoding='utf-8-sig'))
        if self.book.get('schema_version') != 1: raise ValueError('unknown belief package schema')
        self.by_character={}
        self.by_canonical={}
        for row in self.book['characters']:
            cid=row.get('character_id')
            if cid:
                if cid in self.by_character: raise ValueError('duplicate caller UUID')
                self.by_character[cid]=row
            self.by_canonical.setdefault(row['canonical_id'],[]).append(row)
    def get(self, canonical_id, character_id=None):
        if character_id and character_id in self.by_character:
            row=self.by_character[character_id]
            return row if row['canonical_id']==canonical_id else None
        rows=self.by_canonical.get(canonical_id,[])
        return rows[0] if len(rows)==1 else None
    def context(self, canonical_id, character_id=None):
        row=self.get(canonical_id,character_id)
        if not row: return ''
        names=[self.book['beliefs'][key]['name'] for key in row['beliefs']]
        tastes=' '.join(dict.fromkeys(VOICE_STYLES.get(key,VOICE_STYLES['political_brand']) for key in row['beliefs']))
        return '\n'.join(x for x in ['Fictional caller: '+row['name'], 'Agenda: '+', '.join(names), 'Conversion goal: '+row['conversion_goal'], 'Foundation: '+' '.join(row['foundational_beliefs'])[:350], row['pushiness'], self.book['defaults']['guidance'], 'Adult tastes and delivery: '+tastes, CHARACTER_STYLES.get(canonical_id,'')] if x)
    def next_pitch(self, canonical_id, recent=(), character_id=None):
        row=self.get(canonical_id,character_id)
        if not row: return ''
        recent=list(recent or ()); lines=row['conversion_lines']
        unseen=next((x for x in lines if x not in recent),None)
        return unseen if unseen is not None else min(lines,key=lambda x:max(i for i,v in enumerate(recent) if v==x))
    def farewell(self, canonical_id, character_id=None):
        row=self.get(canonical_id,character_id)
        return row['signoff_lines'][0] if row else ''
