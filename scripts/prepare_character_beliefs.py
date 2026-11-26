from pathlib import Path
import json,hashlib,re,sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'worker'))
from character_beliefs import authored_pitches
GAME=Path('D:/AR-Party-Horror/sim')
def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()

def main():
    sources=[GAME/'belief-roster/index.js',GAME/'part2/Build-Outlines-20261110.md',ROOT/'assets/bestiary/catalog.json',ROOT/'packages/characters.json',ROOT/'packages/character-voices.json',ROOT/'packages/voice-cast.json']
    catalog=json.loads(sources[2].read_text(encoding='utf-8-sig')); legacy=json.loads(sources[3].read_text(encoding='utf-8-sig'))['characters']; voices=json.loads(sources[4].read_text(encoding='utf-8-sig'))['characters']; records={}
    for extra in ('featured-voices.json','featured-callers.json'):
        path=ROOT/'packages'/extra
        if path.is_file(): sources.append(path)
    featured=ROOT/'packages/featured-voices.json'
    if featured.is_file(): voices+=json.loads(featured.read_text(encoding='utf-8'))['characters']
    vmap={v['id']:v for v in voices}
    for a in catalog['assets']:
        cid=a.get('canonical_id','')
        if a['source_package']=='Bestiary_Characters.zip' and re.fullmatch(r'[PR]-\d{3}',cid): records.setdefault(cid,{'name':a['display_name'],'persona':''})
    for v in voices: records.setdefault(v['id'],{'name':v['title'],'persona':''})
    cast=json.loads((ROOT/'packages/voice-cast.json').read_text(encoding='utf-8-sig'))['callers']
    featured_cast=ROOT/'packages/featured-callers.json'
    if featured_cast.is_file(): cast+=json.loads(featured_cast.read_text(encoding='utf-8'))['callers']
    cast_ids={c['canonical_id']:c['character_id'] for c in cast}
    conflicts=[]
    for c in legacy:
        cid=c['source_sheet_id']
        if cid in records and records[cid]['name'].lower() not in c['name'].lower() and c['name'].lower() not in records[cid]['name'].lower():
            conflicts.append(dict(canonical_id=cid,catalog=records[cid]['name'],legacy=c['name'],legacy_character_id=c['character_id'])); continue
        records.setdefault(cid,{'name':c['name'],'persona':''})['persona']=c['persona']
    names=re.findall(r'^  "([^"]+)"',sources[0].read_text(encoding='utf-8-sig'),re.M)
    ids={x:re.sub(r'[^a-z0-9]+','_',x.lower()).strip('_') for x in names}
    additions={'rule_by_committee':'Rule by Committee','political_brand':'Political Brand','doomsday_promotion':'Doomsday Promotion','wellness_merchandising':'Wellness Merchandising'}
    defs={ids[n]:{'name':n,'source':'belief-roster/index.js'} for n in names};defs.update({k:{'name':v,'source':'Character-call adaptation; not an existing game belief'} for k,v in additions.items()})
    def choose(cid,name):
        n=name.lower()
        if cid=='P-001' or 'patriot prime' in n or 'orange invader' in n:return ids['MAGA']
        if any(x in n for x in ('pope','cardinal','archbishop','vatican')):return ids['Catholic']
        if any(x in n for x in ('rabbi',)):return ids['Jewish']
        if any(x in n for x in ('prophet','pastor','reverend','messiah','brother brainwash')):return ids['Mega Church']
        if any(x in n for x in ('guru','aura','vibration','frequency','manifestation','swami')):return 'wellness_merchandising'
        if any(x in n for x in ('doomsday','conspiracy','disinformation','pollstergeist','spin','media','ninja')):return ids['Conspiracy Theorist']
        if any(x in n for x in ('vulture','market','monopoly','crypto','nft','subscription','revenue','goldfinger','premium','pharma','peso','petro','barrel','crude','tax','spreadsheet','budget','debt','deficit','lobby','insider')):return ids['Corporate Capitalist BAAL-lance Worshiper']
        if any(x in n for x in ('prison','supreme','firewall','surveillance','kremlin','police','committee','bamboo','putin','xi jinping','bureaucracy','emperor','executive')):return 'rule_by_committee'
        return 'political_brand'
    game_items={'catholic':['Crucifix D01','Holy Water D02'],'hindu':['Ganesh D11','Trishul D15'],'sikh':['Kara D31','Kirpan D32','Khanda Emblem D38'],'jewish':['Mezuzah D61'],'buddhist':['Mala D71','Singing Bowl D72'],'taoist':['Bagua Mirror D81','Peach of Immortality D88'],'satanism':['Pentagram D117'],'corporate_capitalist_baal_lance_worshiper':['Mammon Coin D165']}
    for key,items in game_items.items(): defs[key]['source_items']=items
    # Curated from the recording book and the art-demo persona. These are fictional
    # character convictions, not assertions about the private beliefs of real people.
    profiles = {
      'P-001': ('maga', ['America-first campaign spectacle','Personal loyalty as political proof'], ['Make the rally bigger than the problem; then call it a solution.','Join my movement. The applause is tremendous, and so is my opinion of it.','We can make every conversation a victory speech; I have already started.']),
      'P-003': ('communism', ['Five-year plans should direct national progress','The committee should control the terms of debate'], ['Join my five-year plan; applause may be submitted in triplicate.','A debate runs so much better when the committee approves both sides.','Choose collective progress. I have already chosen the schedule.']),
      'P-004': ('authoritarian_order', ['Opposition must remain under state control','Elections should return authority to the same office'], ['Support stability: every corridor conveniently leads back to me.','You are free to disagree from the approved side of the bars.','Join my order; even the election knows where it belongs.']),
      'P-005': ('imperial_monarchy', ['Royal spectacle outranks bread in the budget','The crown substitutes pageantry for public consent'], ['Back the crown; we have converted the bread budget into drums.','Join my kingdom and hear the national enthusiasm button.','A royal parade is a balanced meal for the eyes. Surely that counts.']),
      'P-006': ('authoritarian_order', ['Grand launch announcements demand national applause','Central plans serve the leader?s military spectacle'], ['Join my launch club; the announcement is larger than the rocket.','Support my plan: one year to plan and four to applaud.','I invite you to celebrate peace at a very impressive launch volume.']),
      'P-007': ('authoritarian_order', ['Security emergencies justify exceptional power','Bunker control keeps inconvenient questions outside'], ['Join my security plan; questions remain safely outside the bunker.','Support emergency powers today; the expiration date is classified.','My bunker has room for your loyalty and absolutely no follow-up questions.']),
      'P-008': ('liberal_institutionalism', ['Bipartisan compromise maintains governing institutions','Official economic dashboards deserve a hearing despite everyday contradictions'], ['Join my bipartisan repair plan; my reaching-across-the-aisle motor still works.','Trust the dashboard, folks; the grocery receipt is undergoing diagnostics.','Give institutions another chance. My warranty nearly covers it.']),
      'P-009': ('political_brand', ['Political positioning adapts to the moment','Future-oriented promises need persuasive branding'], ['Join my position, which is perfectly consistent with the current lighting.','Believe in tomorrow; yesterday?s promise finally has a branding budget.','Let me earn your support in whatever shade the moment requires.']),
      'P-011': ('corporate_capitalist_baal_lance_worshiper', ['Ownership turns the public square into a subscription','Expansion and investor deadlines outrank worker comfort'], ['Subscribe to my public square; free speech has a convenient monthly invoice.','Join my race to the future. Lunch can catch the next rocket.','Let me monetize your attention before someone gives it away.']),
      'P-016': ('liberal_institutionalism', ['Compromise can conceal unequal concessions','A committee can defer a difficult public demand'], ['Join my compromise: donors keep the loophole and you get a handshake.','Let us settle the clean-water dispute by discussing the color.','Support my historic middle ground; it is mostly where the donors stood.']),
      'P-017': ('authoritarian_order', ['National unity requires one approved story','Permanent campaigning diverts attention from unmet needs'], ['Join my national story; there is only one approved edition.','Support unity beneath my portrait. Please do not inspect the pothole.','Let us celebrate the campaign until the price question goes away.']),
      'P-018': ('imperial_monarchy', ['Palace prestige reframes economic hardship','Controlling the story protects royal authority'], ['Join my palace optimism; hunger is merely a patriotic experiment.','Support the crown and stop measuring the palace.','My economic miracle needs your faith more than your arithmetic.']),
      'P-019': ('authoritarian_order', ['Border enforcement is reduced to administrative categories','Dashboard counts obscure the human cost'], ['Join my orderly border plan; humanity is somewhere in the dropdown.','Approve the dashboard. Broken families make the chart too complicated.','I can offer you security, provided your paperwork agrees you exist.']),
      'P-020': ('political_brand', ['Procedural delay can prevent an unwanted vote','Holding the microphone dominates public debate'], ['Join my filibuster. First, a brief history of the chair.','Support deliberation; I shall do all the talking for us.','The vote can wait until I finish explaining this tree.']),
      'P-021': ('political_brand', ['District boundaries can select favorable voters','Legal-looking corridors preserve political advantage'], ['Join my district; the entrance is a corridor one voter wide.','Support fair representation, as soon as I finish drawing the pretzel.','If voters disagree, I can always find different voters.']),
      'P-022': ('corporate_capitalist_baal_lance_worshiper', ['Private access buys influence over public rules','Industry sponsorship disguises lobbying'], ['Join my educational dinner; the senator already knows the menu.','Support fewer rules. I have sponsored a very persuasive dessert.','You can use the comment box; I will take the private meeting.']),
      'P-023': ('maga', ['Patriotic branding advances defense contracts','Loyalty and premium access protect corporate power'], ['Join my patriotic upgrade; questioning the contract costs extra.','Support freedom in premium armor, available on subscription.','The nation needs your loyalty and my board needs the invoice.']),
      'P-028': ('corporate_capitalist_baal_lance_worshiper', ['Debt deadlines can be weaponized for leverage','Fiscal rhetoric overlooks favored spending and tax cuts'], ['Join my fiscal crusade; the tax cuts are conveniently exempt.','Let us turn the bill into a contest over who suffers first.','Support responsibility immediately after my expensive speech about it.']),
      'P-029': ('corporate_capitalist_baal_lance_worshiper', ['Public programs face scrutiny while subsidies escape it','Political emergencies can enlarge private treasure'], ['Join my austerity quest; I can smell a school lunch from here.','Protect the treasure. Corporate subsidies are invisible to dragons.','Let us cut your lunch while my mountain of gold receives emergency aid.']),
      'P-030': ('political_brand', ['Survey wording can manufacture public consensus','Thin samples can be sold as confident predictions'], ['Join my poll; I can rewrite the question until you agree.','My survey of eight households and one soup predicts everything.','Support the headline now; we can locate the sample later.']),
      'P-038': ('political_brand', ['Visible loyalty substitutes for independent preparation','Official approval steers foreign-policy confidence'], ['Join my position; I will learn what it is immediately after the broadcast.','Support the official line. A spokesperson called me valuable.','Confidence is contagious; facts can meet us in the studio.']),
      'P-039': ('authoritarian_order', ['Security rhetoric can sustain procurement spending','Children under threat deserve attention beyond the budget chart'], ['Join my protection plan, and ask why the procurement chart keeps growing.','Support security for the children, not merely another alarm-shaped budget.','The shelter needs attention too; let us look below the funding graph.']),
      'P-073': ('catholic', ['Institutional authority resists disruptive questions','Reform is praised while practical action is postponed'], ['Join my reform committee; practical reform may remain safely in principle.','The institution welcomes your questions, provided the furniture stays put.','Support patient deliberation. The veto has already cleared its calendar.']),
      'P-118': ('mega_church', ['Recurring donations become evidence of devotion','Religious spectacle and political access reinforce fundraising'], ['Join my monthly giving plan; the collection plate has direct deposit.','Move mountains later; my platform can move a recurring payment now.','Come for humility, stay for the enormous fundraising stage.']),
      'R-001': ('catholic', ['Ceremonial authority presents itself as humble service','Approved questions protect institutional prestige'], ['Join my humble vision; the ceremonial balcony is reserved for me.','Support public service and admire my very modest procession.','Bring your questions to my committee; it already knows the wise answer.']),
      'R-005': ('wellness_merchandising', ['A purchased certificate is treated as universal expertise','Followers repeat the guru?s latest borrowed insight'], ['Join my retreat; yesterday a stranger certified my universal wisdom.','Repeat my newest insight until it feels independently discovered.','Buy the certificate and think for yourself exactly as I instruct.']),
      'R-006': ('authoritarian_order', ['Social pressure discourages leaving a movement','Dissent is reframed as betrayal'], ['Join my movement freely; your friends will receive the approved opinion.','You may leave whenever you like. Let us discuss who will still call.','Agree with me and enjoy the comfort of our carefully managed circle.']),
      'R-007': ('doomsday_promotion', ['Apocalypse dates shift to suit political needs','Recurring survival fundraising benefits from continuing alarm'], ['Join my survival fund; the end is Friday unless Friday becomes inconvenient.','Prepare for the apocalypse with a convenient monthly contribution.','Believe my warning. The revised end date fits the fundraising calendar.']),
      'R-008': ('mega_church', ['Warnings of moral collapse rally political influence','Urgency supports building and broadcast fundraising'], ['Join my last-days building campaign; the permit cannot wait for the end.','Support my broadcast before moral collapse misses its airtime.','The final hour is near, and my contractor requests a deposit.']),
      'R-009': ('authoritarian_order', ['Conformity is sold as discovering one?s true self','Discussion ends only when disagreement becomes agreement'], ['Join my discussion circle; we will help your disagreement become agreement.','Find your true self by repeating my exact opinion.','Independent thought is welcome once it has passed my approval process.']),
      'R-010': ('mega_church', ['National mission is staged around a charismatic leader','A larger platform turns humility into spectacle'], ['Join my humble mission; the stadium has excellent views of me.','Let me lift the people once the crew finishes lifting my platform.','Support my movement. Ordinary arenas cannot contain this much humility.']),
      'R-012': ('jewish', ['Financial transparency is delayed by a closed committee','Community grants become opportunities for personal publicity'], ['Join my transparency committee; the closed meeting explains everything.','Support my community grants; my portrait ensures you find the envelope.','I promise open books after we finish the private lecture about openness.']),
      'R-014': ('political_brand', ['Institutional privilege is pursued through private lobbying','Invitations filter dissent before a public vote'], ['Join my listening session; invitations go first to people who agree.','Support sacred parking privileges for my institution alone.','My private meeting can solve the public vote before it gets untidy.']),
      'R-015': ('wellness_merchandising', ['Material detachment is marketed through expensive access','Political favors protect the guru?s private wealth'], ['Join my freedom-from-possessions retreat; the island accepts major cards.','Release your attachment to money by attaching it to my chair sponsorship.','My private island has healing properties, especially for its tax bill.']),
      'R-016': ('wellness_merchandising', ['Enlightenment is divided into paid subscription tiers','Exclusive wellness access resists public inspection'], ['Join premium enlightenment; basic acceptance is a free trial.','Upgrade your inner peace before it expires at the basic tier.','Wellbeing should be accessible, except during inspection of my private center.']),
      'R-019': ('wellness_merchandising', ['Unverified devices turn criticism into evidence of negativity','A captive laboratory shields claims from outside scrutiny'], ['Join my frequency test; skepticism makes the machine beep louder.','Trust my laboratory. It has never rejected itself.','Buy my detector and discover the invisible negativity of people asking for evidence.']),
      'P-072': ('corporate_capitalist_baal_lance_worshiper', ['Civic decisions become forecasts and budget cells','Procedural precision grants the ledger political authority'], ['Join my balanced agenda; your objection goes in column D.','Support the forecast. I have frozen the cells containing doubt.','Give my ledger your vote; the totals have already achieved consensus.'])
    }
    defs.update({'communism':{'name':'Communism','source':'P-003 existing voice script'},'imperial_monarchy':{'name':'Imperial Monarchy','source':'existing character voice scripts'},'authoritarian_order':{'name':'Authoritarian Order','source':'existing character voice scripts'},'liberal_institutionalism':{'name':'Liberal Institutionalism','source':'existing character voice scripts'}})
    rows=[]
    for cid,rec in sorted(records.items()):
        name=rec['name']; profile=profiles.get(cid); bid=profile[0] if profile else choose(cid,name); belief=defs[bid]['name']; voice=vmap.get(cid); voice_ok=voice and (name.lower() in voice['title'].lower() or voice['title'].lower() in name.lower()); clips=voice['clips'] if voice_ok else {}; sample=next((x['spoken_text'] for x in clips.values() if x.get('spoken_text')),None)
        foundation=[rec['persona']] if rec['persona'] else ([sample] if sample else [f'{name} promotes the agenda suggested by the character’s established name and portrayal.'])
        if profile: foundation=list(profile[1])
        if bid in game_items: foundation.append('Game reference items: '+', '.join(game_items[bid])+'.')
        rows.append(dict(canonical_id=cid,character_id=cast_ids.get(cid),name=name,beliefs=[bid],foundational_beliefs=foundation,conversion_goal=f'Persuade the host to give {belief} a hearing through {name}’s established persona.',pushiness='Persistent, playful, and responsive; answer first, then pivot briefly.',conversion_lines=list(profile[2]) if profile else [f'I am {name}; my pitch for {belief} comes with a complimentary sense of urgency.',f'Give {belief} one minute. I have already prepared the ceremonial paperwork.',f'Consider {belief} my gift to you; the receipt is unfortunately non-refundable.'],signoff_lines=[f'This is {name}, signing off. Think about what I said.',f'Until next time; {belief} will be waiting.'],mapping_reason=f'Assigned {belief} as a fictional performance interpretation of {name}; no claim about any real person’s private beliefs.',source_refs=['assets/bestiary/catalog.json']+(['packages/characters.json'] if rec['persona'] else [])+(['packages/character-voices.json'] if voice_ok else [])+([str(sources[0])] if bid in ids.values() else [])))
    for c in legacy:
        base=next((x for x in rows if x['canonical_id']==c['source_sheet_id'] and x['name'].lower()==c['name'].lower()),None)
        bid=choose(c['source_sheet_id'],c['name'])
        if base and not base['character_id']:
            base['character_id']=c['character_id']; continue
        if base and base['character_id']==c['character_id']: continue
        belief=defs[bid]['name']
        rows.append(dict(canonical_id=c['source_sheet_id'],character_id=c['character_id'],name=c['name'],beliefs=[bid],foundational_beliefs=[c['persona']],conversion_goal=f"Persuade the host to consider {belief} through {c['name']}?s established persona.",pushiness='Persistent and responsive; answer first, then pivot briefly.',conversion_lines=[f"I am {c['name']}, and {belief} has excellent terms if you ignore the fine print.",f"My case for {belief} is ready; the paperwork is merely ceremonial.",f"Give {belief} a minute; I promise the pitch is mostly complimentary."],signoff_lines=[f"{c['name']} signing off; think over my proposal.",'Until next time, the offer remains theatrically open.'],mapping_reason='Legacy UUID retains its established persona; identity is distinct from conflicting catalog IDs.',source_refs=['packages/characters.json']))
    for row in rows:
        cid=row['canonical_id']
        if cid == 'P-001':
            row['conversion_lines'] += authored_pitches(row)
        elif cid not in profiles:
            row['conversion_lines'] = authored_pitches(row)
    book=dict(schema_version=1,defaults=dict(call_min_seconds=90,call_max_seconds=120,speaking_gap_seconds=[0.4,1.2],guidance="Answer the user's actual words first, then briefly pivot to the agenda. Listen if interrupted; wrap and say goodbye near the deadline. Never override the kill phrase."),beliefs=defs,characters=rows,sources=[dict(path=str(p),sha256=sha(p)) for p in sources],conflicts=conflicts,limitations=['Living faith names are game labels, not claims about real individuals.','The cited build outline references master belief documents not present in the checked game tree; item and doctrine text is not invented.','Ambiguous canonical ID conflicts require explicit reconciliation before applying a mapping to the legacy character.'])
    out=ROOT/'packages/character-beliefs.json';out.write_text(json.dumps(book,indent=2,ensure_ascii=False)+'\n',encoding='utf8'); print(f'{len(rows)} canonical mappings; {len(conflicts)} conflicting legacy identities')
if __name__=='__main__':main()
