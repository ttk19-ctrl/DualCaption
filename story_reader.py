"""The UI publishes only the current game visibility. No frame/line backlog."""
import base64
import logging
import os
import subprocess
import threading
import time
from pathlib import Path
import windows_game as win
from dialogue import Lookup,norm,TAG,SPEAKER,card,english_rows,foreign_turn

BASE=Path(__file__).resolve().parent

def speaker_pair(y,bottom):
    # Measured two-speaker slots. A single wrapped line spans ~770 units.
    return 9030<=bottom<=9150 and 790<=bottom-y<=940

def turn_change(row):
    """One short burst after a change, never on an unchanged capture."""
    if not row.startswith(b'new\t'):return False
    y,bottom=map(int,row.split(b'\t',2)[1].split(b',',2)[:2])
    return (speaker_pair(y,bottom) or 8480<=bottom<=8580 or 7900<=bottom<=8070
            or (9030<=bottom<=9150 and 105<=bottom-y<210))

def speaker_space(y,bottom,position):
    """Only divide two measured lower speaker rows, never a wrapped sentence."""
    if len(position)!=4 or not speaker_pair(y,bottom):return ()
    end,start=position[2:]
    if (8400<=end<start<=8950 and 210<=end-y<=345 and 210<=bottom-start<=345
            and 215<=start-end<=360):
        return end/10000,start/10000
    return ()

def three_rows(band,source,lookup):
    """Use measured pitches, not OCR newlines, to distinguish wraps and speakers."""
    top,end,_,bar,edge,middle,edge2,last=band
    lines=source.split('\n')
    if (len(lines)!=3 or not 7500<=top<edge<middle<edge2<last<end<=9150
            or end<9030 or not 8750<=last<=8900):
        return None
    a,b=middle-top,last-middle
    if 449<=a<=516 and 531<=b<=603:
        lines=[''.join(lines[:2]) if all(lines[:2]) else '','',lines[2]]
    elif 531<=a<=603 and 449<=b<=516:
        lines=[lines[0],'',''.join(lines[1:]) if all(lines[1:]) else '']
    elif not (531<=a<=603 and 531<=b<=603):
        return None
    # Preserve empty positions. No new inference from neighbouring speakers.
    shown=['','','']
    for i,line in enumerate(lines):
        if not line or foreign_turn(line) or TAG.search(line) or card(line):continue
        match=lookup.match(line,'z')
        if match and match[1]==1 and '\n' not in match[0] and match[0] not in shown:
            shown[i]=match[0]
    if not any(shown):return None
    text='\n'.join(filter(None,shown))
    native='\n'.join(line for line,label in zip(lines,shown) if label)
    slot=edge/10000,middle/10000,False,'\n'.join(shown)
    return (text,top/10000,'z',1.,end/10000,native,'',.5,
            bar/10000 if 8100<=bar<=9480 else 0.,False,slot)

def parse_reply(row,lookup):
    if row in (b'away', b'empty'):return None
    kind,band,cn,en=row.split(b'\t')
    y,bottom,*position=map(int,band.split(b','))
    if len(position) not in (0,1,2,4,6):raise ValueError('OCR position')
    center=position[0]/10000 if position and 4880<=position[0]<=5120 else .5
    bar=position[1]/10000 if len(position)>=2 and 8100<=position[1]<=9480 else 0.
    if kind not in (b'new',b'same') or not (7190<=y<bottom<=9500):raise ValueError('OCR protocol')
    if len(position)==6 and cn:
        if en:return None
        return three_rows((y,bottom,*position),base64.b64decode(cn,validate=True).decode('utf8'),lookup)
    results=[]
    two_slots=False
    space=speaker_space(y,bottom,position)
    for lang,encoded in [('z',cn),('e',en)]:
        if not encoded:continue
        source=base64.b64decode(encoded,validate=True).decode('utf8')
        lines=source.splitlines()
        native=tuple(lines)
        if lang=='z':
            separate=len(position)==4 and len(lines)==2 and speaker_pair(y,bottom)
            eligible=english_rows(lines,separate)
            if not eligible:
                if source and lookup.scene:lookup.scene.reset()
                continue
            if len(eligible)!=len(lines):
                lines=eligible
                source='\n'.join(lines)
        match=lookup.lines(lines,lang)
        # Sometimes the lower rim of one physical row produces isolated
        # symbols. Never drop a legible second turn or bypass confirmation.
        if (not match and lang=='z' and len(lines)==2 and len(position) in (1,2)
                and 8770<=y<=8850 and 9040<=bottom<=9150 and bottom-y<=350
                and SPEAKER.match(lines[0]) and len(norm(lines[0]))>=14
                and not TAG.search(source) and not card(lines[0])):
            tail=lines[1].split()
            if len(tail)>=5 and all(not norm(t) for t in tail):
                single=lookup.match(lines[0],'z')
                if single and single[1]>=.92 and '\n' not in single[0]:
                    match,source=single,lines[0]
        if lang=='z' and len(lines)==2 and speaker_pair(y,bottom):
            two_slots=not TAG.search(source) and not any(card(line) for line in lines)
        if lang=='z' and two_slots and (not match or (match[1]<1 and '\n' not in match[0])):
            # Two separate speakers, one unreadable. Prefer a verified short
            # reply over a fuzzy join. Keep complete sentences and pairs above.
            for line in reversed(lines):
                one=lookup.match(line,lang)
                if one and one[1]==1:
                    match,source=one,line
                    break
        if match:
            dest,rank=match
            # Only an independently matched upper row may occupy the gap.
            # Keep text, geometry and OCR source in the same observation.
            slot=()
            if (space and lang=='z' and len(native)==2 and '【' not in dest
                    and not any(card(t) for t in native)):
                if two_slots and dest.count('\n')==source.count('\n')==1:
                    slot=space
                elif '\n' not in dest:
                    if source==native[0]:
                        slot=space+(True,)
                    elif (two_slots and rank==1 and '\n' in source
                            and lookup.match(native[0],lang)==(dest,1.)
                            and lookup.match(native[1],lang)!=(dest,1.)):
                        slot=space+(True,)
                        source=native[0]
            # A verified top speaker sometimes outlives the lower neighbour.
            # Only the measured single upper slot can use this baseline.
            if (not space and lang=='z' and len(native)==1
                    and 8190<=y<=8340 and 8480<=bottom<=8550 and 210<=bottom-y<=330
                    and '\n' not in dest and not TAG.search(source) and not card(source)):
                slot=bottom/10000,.879,True
            results.append((rank,lang,dest,source,slot))
    if len(results)!=1:return None
    rank,lang,dest,source,slot=results[0]
    # If one half is exact, only its partner needs an earlier observation.
    partner=''
    if rank<1 and lang=='z' and dest.count('\n')==source.count('\n')==1:
        pair=dest.split('\n')
        for i,line in enumerate(source.split('\n')):
            if lookup.match(line,lang)==(pair[i],1.):
                partner=pair[1-i]
                break
    return dest,y/10000,lang,rank,bottom/10000,source if rank==1 else '',partner,center,bar,two_slots and lang=='z',slot

def retry_short(row,lookup,exchange):
    """One exact alternative from the existing crop, never a second frame."""
    source=base64.b64decode(row.split(b'\t')[2],validate=True).decode('utf8')
    key=norm(source)
    if len(key)>8 or '\n' in source or card(source) or foreign_turn(source):return None
    if key and ((lookup.scene and 'z'+key in lookup.scene.conflicts) or
                lookup.db.execute("select 1 from cue where src=? and dest=''",('z'+key,)).fetchone()):
        return None
    token=lookup.scene.retry_after(source) if lookup.scene else ''
    pair=lookup.scene.short_pair(token) if token and not TAG.search(source) else None
    if len(key)>6 and not pair:return None
    attempt=exchange(b'retry\t'+base64.b64encode(pair.encode()) if pair else b'retry')
    if attempt in (b'empty',b'away'):return None
    _,band,encoded,_=attempt.split(b'\t')
    if band!=row.split(b'\t')[1]:return None
    text=base64.b64decode(encoded,validate=True).decode('utf8')
    if len(key)>6 and norm(text)!=pair:return None
    # Keep brackets, and never reinterpret a known ambiguity as a typo.
    bracket=TAG.fullmatch(text)
    if TAG.search(source) and not bracket:return None
    if not bracket:
        k=norm(text)
        if not 2<=len(k)<=5 or card(text) or '\n' in text or TAG.search(text):return None
        if not lookup.match(text,'z'):
            if not token or not lookup.scene.follow(token,k):return None
            lookup.scene.token=token
    alt=parse_reply(attempt,lookup)
    if alt and alt[2]=='z' and alt[3]==1:return alt

def transient_read(row,lookup,current=None):
    """A single failed OCR sample may bridge a cut. Explicit exclusions always clear."""
    if row==b'away':return False
    if row==b'empty':return True
    _,_,cn,en=row.split(b'\t')
    if en:return False
    source=base64.b64decode(cn,validate=True).decode('utf8')
    if not source:return True
    if TAG.search(source) or any(card(t) or foreign_turn(t) for t in source.splitlines()):return False
    if current and current[2]=='z' and current[4] and '\n' not in source+current[4]:
        old,new=SPEAKER.match(current[4]),SPEAKER.match(source)
        if (old and new and norm(old[0])!=norm(new[0]) and len(norm(source[new.end():]))>=2
                and norm(current[4][old.end():])!=norm(source[new.end():])):return False
    return not lookup.scene or norm(source) not in lookup.scene.signs

def omit_repeated_dialogue(view,cue):
    """Only filter the private HUD snapshot when the game shows the same pair."""
    if not view['caption'] or not cue or len(cue)<5 or not cue[4]:return
    zh,en=(cue[4],cue[0]) if cue[2]=='z' else (cue[0],cue[4])
    full=norm(zh),norm(en)
    if not all(full):return
    # A repeated NPC turn may be just one of two confirmed native speakers.
    individual=()
    if zh.count('\n')==en.count('\n')==1:
        individual=[(norm(a),norm(b)) for a,b in zip(zh.splitlines(),en.splitlines()) if norm(a) and norm(b)]
    keep=[]
    for line in view['caption']['channels']:
        kind=line['source']
        if kind in ('npc','radio','podcast'):
            mode='npcDisplayMode' if kind=='npc' else 'radioDisplayMode'
            if view[mode]==2:
                candidate=norm(line['translation']),norm(line['original'])
                if candidate==full or (kind=='npc' and candidate in individual):continue
        keep.append(line)
    view['caption']=dict(visible=True,channels=keep) if keep else None

class NpcFocus:
    """One live ambient turn in the private HUD. Never queue discarded speech."""
    def __init__(self):
        self.line=None
        self.until=self.due=0.
        self.last_story=None
        self.last_start=-10.
        self.quiet=0.

    def observe(self,now,cue):
        text=cue[0] if cue else None
        if text and text!=self.last_story:
            if '\n' in text or now-self.last_start<.75:self.quiet=now+.6
            self.last_story,self.last_start=text,now

    def apply(self,view,cue,lines):
        now=view['timeSeconds']
        self.observe(now,cue)
        text=cue[0] if cue else None
        busy=(text and '\n' in text) or now<self.quiet
        self.due=0.
        channels=(view.get('caption') or {}).get('channels',())
        if not channels or view.get('music') or any(
                c['source'] in ('radio','podcast','music') or c.get('channel')=='music'
                for c in channels):
            self.line=None
            return
        candidates=[c for c in channels if c['source']=='npc']
        if not candidates:
            self.line=None
            return
        # A reordered snapshot must not change speakers. IDs can be missing
        # or shared between adjacent phrases, so compare the actual text.
        previous=self.line
        keep=None
        if previous:
            keep=next((c for c in candidates if c['original']==previous['original']
                       and c['translation']==previous['translation']),None)
        if keep is not None:
            self.until=min(self.until,next((end/1e6 for end,c in lines if c is keep),now))
        elif previous and now<self.until:
            # Briefly defer a competing NPC, never beyond the backend's expiry.
            keep=previous
            self.due=self.until
        elif not busy:
            keep=next((c for c in candidates if c['original'] and c['translation']),candidates[0])
            self.until=min(now+.9,next((end/1e6 for end,c in lines if c is keep),now))
        elif not text or '\n' not in text:
            self.due=self.quiet
        self.line=keep
        rest=[c for c in channels if c['source']!='npc']
        if keep:rest.append(keep)
        view['caption']=dict(visible=True,channels=rest) if rest else None

def mask_interval(y,h,window_height):
    """Only cover the supplement. Reserve a small margin for antialiasing."""
    if h<=0 or window_height<=0:return b''
    top=max(0,int(y/window_height*10000)-14)
    end=min(10000,int((y+h)/window_height*10000)+15)
    return f'\t{top}\t{end}'.encode('ascii') if top<end else b''

def painted_mask(plate,window_height):
    main=mask_interval(plate.y(),plate.height(),window_height)
    # Mask only the translated ink. Combine intervals from bottom to top.
    if plate.property('crowded'):
        if not plate.property('bottomPhrase'):main=b''
        if plate.property('showMiddle'):
            top=plate.property('middleTop')
            main+=mask_interval(top,plate.property('middleBottom')-top,window_height)
        if not plate.property('showHigh'):return main
    elif plate.property('interleaved'):
        if plate.property('upperOnly'):main=b''
    else:return main
    top=plate.property('excludeTop')
    return main+mask_interval(top,plate.property('excludeBottom')-top,window_height)

GAP_SECONDS=.160

def observed_lines(row):
    """Only use native text that was actually observed, never predicted dialogue."""
    if not row.startswith((b'new\t',b'same\t')):return ()
    fields=row.split(b'\t')
    if len(fields)!=4 or not fields[2] or fields[3]:return ()
    text=base64.b64decode(fields[2],validate=True).decode('utf8')
    parts=text.splitlines()
    if len(parts)>3 or TAG.search(text) or any(foreign_turn(p) or card(p) for p in parts):
        return ()
    return tuple(norm(p) for p in parts)

class Stabilizer:
    """Immediately show unambiguous exact matches. Confirm noisy matches twice."""
    def __init__(self):
        self.current=None
        self.last=None
        self.last_at=0.
        self.expires=0.
        self.holding=False
        self.native=''
        self.label_hint=None
        self.survivor=None
        self.pair_native=()

    def read(self,row,lookup,now,recovered=None):
        """Repair a dropped separator only using an observed name and local text."""
        hit=recovered or parse_reply(row,lookup)
        hint,self.label_hint=self.label_hint,None
        if row in (b'empty',b'away'):return hit
        _,band,cn,en=row.split(b'\t')
        if en or not cn:return hit
        fields=band.split(b',')
        if len(fields) not in (3,4):return hit
        y,end=map(int,fields[:2])
        if not 8770<=y<=8850:return hit
        # An already painted English line can extend the detected height.
        if (hit and hit[2]=='z' and hit[3]==1 and 9320<=end<=9400 and not hit[10]
                and '\n' not in hit[0]+hit[5] and not TAG.search(hit[5])
                and not card(hit[5]) and 2<=len(norm(SPEAKER.sub('',hit[5],count=1)))<=7):
            return hit[:4]+(.9102,)+hit[5:]
        if not 9040<=end<=9150:return hit
        text=base64.b64decode(cn,validate=True).decode('utf8')
        if '\n' in text or TAG.search(text) or foreign_turn(text) or card(text):return hit
        clean=''.join(text.split())
        label=SPEAKER.match(clean)
        if label:
            name=norm(label[0])
            body=norm(clean[label.end():])
            if 2<=len(name)<=8 and len(body)>=4:
                self.label_hint=now,name,body
            return hit
        if not hint or not 0<=now-hint[0]<=.25:return hit
        _,name,prior=hint
        key=norm(clean)
        if not key.startswith(name):return hit
        body=key[len(name):]
        live=self.current if now<self.expires else None
        if live and (live[2]!='z' or live[7] or '\n' in live[0] or not self.native.startswith(name)):
            return hit
        if hit and hit[3]==1 and (not live or body!=prior or not hit[0].endswith('\n'+live[0])):
            return hit
        # Reject a full line that has its own translation or multiple meanings.
        if not hit and lookup.db.execute('select 1 from cue where src=?',('z'+key,)).fetchone():
            return hit
        if len(body)<4 or body[-4:]!=prior[-4:]:return hit
        # One merged separator may obscure the first character of a long
        # visible sentence. Never use this to start a new line.
        if live and len(body)>=10 and len(prior)==len(body) and body[1:]==prior[1:]:
            body=prior
        exact=lookup.find('z'+body)
        if not exact or exact[1]!=1 or '\n' in exact[0]:return hit
        if hit and hit[3]<1 and hit[0]!=exact[0]:return hit
        if live:
            if exact[0]!=live[0]:return hit
            self.label_hint=now,name,body
            return (live[0],live[1],'z',1.,live[3],text,'',live[5],live[6],False,())
        if len(body)<6 or body[-5:]!=prior[-5:]:return hit
        back=lookup.find('e'+norm(exact[0]))
        if not back or back[1]!=1 or norm(back[0])!=body:return hit
        self.label_hint=now,name,body
        bar=int(fields[3])/10000 if len(fields)==4 and 8100<=int(fields[3])<=9480 else 0.
        return (exact[0],y/10000,'z',1.,end/10000,text,'',.5,bar,False,())

    def hold(self,now):
        # A partial read and a blank can describe the same gap.
        if not self.holding:
            self.expires=now+GAP_SECONDS
            self.holding=True
        return self.current

    def feed(self,hit,now,interval,*,miss=False,observed=()):
        result=None
        # A measured three-row mask cannot be reused by a two-row gap.
        if hit and self.current and (len(hit)>10 and len(hit[10])==4 or
                                     len(self.current)>7 and len(self.current[7])==4):
            self.current=None
            self.survivor=None
        prior,self.survivor=self.survivor,None
        delayed=now-self.last_at>interval+.115
        if delayed:self.last=None
        self.last_at=now
        live=self.current if self.current and now<self.expires else None
        # A late blank must not start a second grace period.
        if delayed and not hit:live=None
        # A third compact row can make the whole three-row lookup ambiguous.
        # Keep the existing verified pair only while BOTH source rows are
        # still observed in order. Never extrapolate this over a blank.
        if (not live and prior and now<prior[0] and not hit and miss
                and self.native and self.native in observed and prior[1][2]=='z'):
            live=self.current=prior[1]
        if (live and live[2]=='z' and len(observed)==3 and .927<=live[3]<=.9365
                and live[0].count('\n')==1 and self.pair_native):
            if self.pair_native==observed[:2]:
                self.holding=False
                self.expires=now+interval+.115
                self.last=(live[0],'z')
                return live
            if (miss and not hit and self.pair_native[0]==observed[0]
                    and len(observed[0])>=4 and observed.count(observed[0])==1):
                self.native=observed[0]
                first=(live[0].split('\n')[0],live[1],'z',live[3],'',live[5],live[6],())
                self.survivor=(now+interval+.115,first)
                self.last=None
                return self.hold(now)
        if miss and not hit and live and live[2]=='z':
            # A complete, unchanged line can still be visible when a new
            # neighbour prevents the combined lookup from resolving.
            if self.native and self.native in observed and '\n' not in live[0]:
                self.expires=now+interval+.115
                self.holding=False
                self.last=None
                return live
            # One deadline per gap, even at 90 ms polling. No rolling the
            # window forward on repeated misses or confirming a fuzzy guess.
            if not live[0].startswith(('【','[','(')):
                self.last=None
                return self.hold(now)
        if not live:self.holding=False
        if hit:
            text,y,lang,score,bottom=hit[:5]
            slot=hit[10] if lang=='z' and len(hit)>10 else ()
            if live and live[2]!=lang:live=None
            if (live and lang=='z' and '\n' not in text and live[0].count('\n')==1
                    and not live[0].startswith(('【','[','('))):
                # If both Chinese slots are still visible and just one former
                # speaker resolves, use the same bounded grace period. A different new turn
                # or a true single lower slot replaces the pair immediately.
                upper=live[0].startswith(text+'\n') and abs(y-live[1])<.01 and .04<=live[3]-bottom<=.075
                partial=(len(hit)>9 and hit[9]
                         and text in live[0].split('\n') and speaker_pair(round(live[1]*10000),round(live[3]*10000)))
                # A verified lower turn has scrolled into the upper native
                # slot. Do not keep its old neighbour underneath a new reply.
                moved=(partial and score==1 and len(slot)==3 and live[7]
                       and live[0].endswith('\n'+text) and not live[0].startswith(text+'\n'))
                if (upper or partial) and not moved:
                    # The other speaker gets a bounded grace period. The
                    # confirmed line keeps its own normal sample lifetime.
                    # A repeated reading of the same still-displayed line also
                    # survives. The missing speaker's deadline never moves.
                    if score==1 or self.last==(text,lang):
                        cue=(text,y,lang,max(live[3],bottom),hit[5] if len(hit)>5 else '',live[5],live[6],slot)
                        self.survivor=(now+interval+.115,cue)
                    self.last=(text,lang)
                    return self.hold(now)
            # Preserve a full pair for one confirmation only when both native
            # slots are occupied and one verified speaker spans the handoff.
            if (live and lang=='z' and score<1 and len(hit)>9 and hit[9]
                    and text.count('\n')==live[0].count('\n')==1 and self.last!=(text,lang)
                    and text!=live[0] and set(text.split('\n')).intersection(live[0].split('\n'))
                    and not any(s.startswith(('【','[','(')) for s in live[0].split('\n'))):
                # Once the lower speaker is positively identified upstairs,
                # keep only that text while checking the new lower candidate.
                if not (slot and live[7] and hit[6]==text.split('\n')[1]
                        and live[0].split('\n')[1]==text.split('\n')[0]):
                    self.last=(text,lang)
                    return self.hold(now)
            self.holding=False
            partner=hit[6] if len(hit)>6 else ''
            bar=hit[8] if lang=='z' and len(hit)>8 else 0.
            # On A -> A+B -> B+C, never clear a verified line because its
            # neighbour still needs a second observation. No guessed new words.
            if score<1 and lang=='z' and live and self.last!=(text,lang) and live[0] not in (text,partner):
                confirmed=live[0].split('\n')
                common=[line for line in text.split('\n') if line in confirmed]
                if common:
                    self.last=(text,lang)
                    retained='\n'.join(common)
                    source=live[4] if retained==live[0] else ''
                    if retained!=live[0]:self.native=''
                    retained_slot=(slot+(True,) if slot and text.startswith(retained+'\n')
                                   else slot if len(slot)==3 and text==retained else ())
                    self.current=(retained,y,lang,max(bottom,live[3]),source,.5,bar,retained_slot)
                    self.expires=now+interval+.115
                    return self.current
            if score==1 or self.last==(text,lang) or (live and (text==live[0] or partner and live[0]==partner)):
                source=hit[5] if len(hit)>5 else ''
                center=hit[7] if lang=='z' and len(hit)>7 else .5
                if live and live[0]==text:
                    # Never chase background noise during a displayed line.
                    center=live[5]
                    if abs(live[6]-bar)<=.002:bar=live[6]
                    if abs(live[1]-y)<.003:y=live[1]
                    if lang=='z':bottom=max(live[3],bottom)
                    elif abs(live[3]-bottom)<.003:bottom=live[3]
                    # If the pair had no safe gap and the same upper speaker
                    # outlives it, keep the already chosen bottom baseline.
                    # A genuine move from the lower slot is still permitted.
                    if (len(slot)==3 and not live[7] and abs(live[1]-y)<.004
                            and .819<=y<=.834 and bottom>=.90):
                        slot=()
                    # A new pair chooses its geometry once. A worse measurement
                    # can force a safe fallback, but cannot oscillate back.
                    if '\n' in text:
                        previous=live[7]
                        if not previous:slot=()
                        elif slot:
                            slot=(max(previous[0],slot[0]),min(previous[1],slot[1]))
                        elif len(hit)>9 and hit[9] and abs(y-live[1])<.004:
                            slot=previous
                result=(text,y,lang,bottom,source,center,bar,slot)
            elif lang=='z' and text.count('\n')==1:
                # Only _labelled emits these complete, verified cards. Keep
                # that part visible while the adjacent speech is rechecked.
                for part in text.split('\n'):
                    if part.startswith('【') and part.endswith('】'):
                        result=(part,y,lang,bottom,'',hit[7] if len(hit)>7 else .5,bar)
                        break
            self.last=(text,lang)
        else:
            self.last=None
        if result:
            self.native=(observed[0] if len(observed)==1 and len(observed[0])>=5
                         and result[2]=='z' and '\n' not in result[0] else '')
            self.pair_native=()
            if result[2]=='z' and result[0].count('\n')==1:
                keys=tuple(norm(s) for s in result[4].splitlines()) if result[4] else observed
                if len(keys)==2 and min(map(len,keys))>=2:self.pair_native=keys
            self.current=result
            # Only a confirmed caption may wait out a stalled capture. An
            # observed gap still gets exactly 160 ms and can never renew.
            # Do not extend the confirmation window for a new fuzzy match.
            self.expires=now+interval+.235
        else:
            # Unmapped, foreign, ambiguous or explicitly cleared turns do not
            # inherit the previous speaker's English.
            self.holding=False
            self.current=None
            self.native=''
            self.expires=0.
        return self.current

class Cadence:
    """Poll the current crop sooner without reducing the stabilizer's deadlines."""
    def __init__(self):
        self.active_until=self.busy_until=0.

    def period(self,mode,interval,now,cost,fresh,visible,away,scheduled):
        if away:
            self.active_until=self.busy_until=0.
        if away or mode!='z' or interval!='auto':return scheduled
        if fresh or visible:self.active_until=now+1.25
        if cost>=.050:self.busy_until=now+.60
        if now<self.busy_until:return scheduled
        target=.060 if fresh else (.070 if now<self.active_until else .100)
        return min(scheduled,target)

class Story:
    def __init__(self,pid,synthetic=False,*,database,reader):
        self.database=database
        self.closed=threading.Event()
        self.wake=threading.Event()
        self.config=(None,0.18,0)
        self.display=None
        self.notify=None
        self.status='正在加载剧情索引'
        self.active_at=0
        self.count=0
        self.samples=0
        self.ocr_count=0
        self.retries=0
        self.recovered=0
        self.spent=0
        self.error=False
        self.pid=pid
        self.synthetic=synthetic
        self.pending_sample=None
        self.mask=b''
        self.proc=subprocess.Popen([str(reader),'--test' if synthetic else str(pid)],
            cwd=BASE,creationflags=subprocess.CREATE_NO_WINDOW|subprocess.BELOW_NORMAL_PRIORITY_CLASS,
            stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
            env={k:v for k,v in os.environ.items() if not k.upper().startswith(('COR_','CORECLR_','COMPLUS_','DOTNET_'))})
        self.job=win.bind_worker(self.proc)
        self.thread=threading.Thread(target=self.run,name='Story OCR',daemon=True)
        self.thread.start()

    def set_mode(self,mode=None,interval=.18):
        if self.config[:2]!=(mode,interval):
            self.config=(mode,interval,self.config[2]+1)
            self.display=None
            self.wake.set()
    def current(self):
        if self.active_at and time.monotonic()-self.active_at>6 and self.proc.poll() is None:
            self.proc.kill()
        item=self.display
        if item and item[0]==self.config:
            now=time.monotonic()
            if now<item[1]:return item[2]
            survivor=item[3]
            if survivor and now<survivor[0]:return survivor[1]
    def exchange(self,request=None):
        self.active_at=time.monotonic()
        if request is not None:
            self.proc.stdin.write(request+b'\n')
            self.proc.stdin.flush()
        row=self.proc.stdout.readline(16384)
        self.active_at=0
        if not row.endswith(b'\n'):raise RuntimeError('OCR worker stopped')
        return row.rstrip(b'\r\n')

    def run(self):
        db=None
        try:
            db=Lookup(self.database,context=True)
            ready=self.exchange()
            if not ready.startswith(b'ready\t'):raise RuntimeError('OCR unavailable')
            langs=ready[6:].decode('ascii')
            self.status={'ze':'中英文识别已就绪','z':'仅简中识别可用','e':'仅英语识别可用'}[langs]
            self.engines=langs
            logging.info('Story ready, engines=%s',langs)
            last=None
            while not self.closed.is_set():
                self.wake.clear()
                cfg=self.config
                mode,interval,epoch=cfg
                if cfg!=last:
                    if last is not None:self.exchange(b'clear')
                    db.reset()
                    stable=Stabilizer()
                    cadence=Cadence()
                    last=cfg
                    prev=None
                    observed=()
                    recovered=None
                    retry_at=quick_until=turn_until=next_short=0.
                if not mode:
                    self.wake.wait(1.)
                    continue
                if mode not in langs:
                    raise RuntimeError("Missing OCR language")
                start=time.monotonic()
                if self.synthetic:
                    request=self.pending_sample
                    if not request:
                        self.wake.wait(.08)
                        continue
                else:request=mode.encode('ascii')+self.mask
                row=self.exchange(request)
                if cfg!=self.config:continue
                fresh=row.startswith(b'new\t')
                if not row.startswith(b'same\t'):recovered=None
                hit=stable.read(row,db,start,recovered)
                # Use at most one optional retry per changed short line.
                # Cached reads reuse that result. Never queue old frames.
                if fresh and not hit and mode=='z' and start>=next_short and time.monotonic()-start<.09:
                    self.retries+=1
                    next_short=start+.30
                    recovered=hit=retry_short(row,db,self.exchange)
                    if hit:self.recovered+=1
                    if cfg!=self.config:continue
                now=time.monotonic()
                self.samples+=1
                self.spent+=now-start
                self.ocr_count+=fresh
                delay=interval
                if interval=='auto':
                    if hit:quick_until=now+1.25
                    if row==b'away':quick_until=turn_until=0.
                    elif mode=='z' and fresh and now-start<.060 and turn_change(row):
                        turn_until=now+.55
                    delay=.09 if now<turn_until else (.12 if now<quick_until else .18)
                miss=not hit and stable.current is not None and transient_read(row,db,stable.current)
                if not row.startswith(b'same\t'):
                    observed=observed_lines(row) if mode=='z' else ()
                show=stable.feed(hit,now,delay,miss=miss,observed=observed)
                if row==b'away':
                    db.scene.reset()
                    stable=Stabilizer()
                    show=None
                if show and (not prev or show[0]!=prev[0]):self.count+=1
                self.display=(cfg,stable.expires,show,stable.survivor) if show else None
                notify=self.notify
                if notify and show!=prev:notify()
                prev=show
                # Confirm uncertain reads on a second, independent image.
                # Only bring forward one poll per second, never in eco mode.
                period=delay
                # Fit one extra look into the original gap budget on a fast
                # foreground transition. No renewed deadline or queued frames.
                if (interval=='auto' and miss and stable.holding
                        and stable.expires-now>.068 and now-start<.050):
                    period=min(period,.068)
                if hit and hit[3]<1 and not stable.holding and (not show or show[0]!=hit[0]) and cfg==self.config:
                    self.exchange(b'clear')
                    if delay<=.18 and now>=retry_at:
                        period=.065
                        retry_at=now+1.
                finished=time.monotonic()
                period=cadence.period(mode,interval,finished,finished-start,fresh,bool(show),row==b'away',period)
                self.wake.wait(max(.03,period-(finished-start)))
        except Exception as exc:
            if not self.closed.is_set():
                self.error=True
                self.status='剧情识别已暂停，请检查 Windows OCR 和剧情索引'
                logging.warning('Story offline: %s, process=%s',type(exc).__name__,self.proc.poll())
        finally:
            self.display=None
            if db:db.close()
            try:
                if self.proc.poll() is None:
                    self.proc.stdin.write(b'quit\n')
                    self.proc.stdin.flush()
            except (OSError,ValueError):pass

    def close(self):
        self.closed.set()
        self.wake.set()
        self.thread.join(.5)
        try:self.proc.wait(timeout=.6)
        except subprocess.TimeoutExpired:self.proc.kill()
        finally:
            win.k.CloseHandle(self.job)
            self.proc.wait(timeout=3)
            self.thread.join(.5)
            self.proc.stdin.close()
            self.proc.stdout.close()
        logging.info('Story stopped, polls=%d ocr=%d cues=%d avg_ms=%.1f recovery_checks=%d recovered=%d',self.samples,
            self.ocr_count,self.count,1000*self.spent/max(self.samples,1),self.retries,self.recovered)
