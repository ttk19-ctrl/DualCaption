"""Read-only bilingual index. No ML, network, process access or disk cache."""
from collections import Counter
from functools import lru_cache
import re, sqlite3, time, unicodedata
from pathlib import Path

HAN = re.compile(r'[\u3400-\u9fff]')
TITLE = re.compile(r'^\s*(?:[\w.\- ]{1,18}[:：]\s*|[【\[(（][^】\])）]{1,18}[】\])）]\s*)')
def norm(s):
    return ''.join(c for c in unicodedata.normalize('NFKC',s).casefold() if c.isalnum())

# Match whole cards only. A spoken sentence can itself mention a duration.
CARD = re.compile(r'(?:[几一二两三四五六七八九十\d]{1,3}个?(?:月|年|天|周|星期|小时|分钟)(?:之|以)?[前后]'
                  r'|两年前罪恶城|第二天|稍后|序章|第[一二三四五六七八九十\d]{1,3}章'
                  r'|(?:nine|four|two|one|\d{1,2})(?:months?|years?|weeks?|days?)(?:earlier|ago|later)'
                  r'|thenextday|prologue)')
TAG = re.compile(r'[【〖〔［\[(（]([^】〗〕］\])）]{1,40})[】〗〕］\])）]')
LANGUAGES = ('西班牙语','意大利语','法语','俄语','葡萄牙语','德语','克里奥尔语','菲律宾语','阿尔巴尼亚语','土耳其语')
FOREIGN = re.compile('|'.join(LANGUAGES))
SPEAKER = re.compile(r'^\s*[\w.\-· ]{1,18}[:：]\s*')
PLAIN_TIME = re.compile(r'(?:[九四94]个月前|两年前[，,]罪恶城|两周后|两年后|几天后|一周后|第二天|序章|第[一二三四五1-5]章)')
CARD_DIGITS = str.maketrans('123459','一二三四五九')
TRUNCATED = {'九个月','9个月','四个月','4个月','ninemonths','fourmonths','个月前'}

def card(t):
    # The OCR can drop the brackets, the last glyph, or both.
    k=norm(t)
    return CARD.fullmatch(k) or (k in TRUNCATED and not t.endswith(('。','！','？','.','!','?')))

def strip_cards(s):
    if TAG.search(s):
        s=TAG.sub(lambda m:'' if card(m[1]) else m[0],s).strip()
    return '' if len(s)<=40 and card(s) else s

def grams(key):
    # Less common 2-character Chinese or 4-letter Latin spans narrow the search.
    size = 2 if key[0]=='z' else 4
    return dict.fromkeys(key[0]+key[i:i+size] for i in range(1,len(key)-size+1))

def distance(a,b):
    """Levenshtein distance, bit-parallel for short subtitle strings."""
    if not a:return len(b)
    masks={}
    for i,ch in enumerate(a):
        masks[ch]=masks.get(ch,0)|(1<<i)
    top,score=1<<(len(a)-1),len(a)
    pos,neg=-1,0
    for ch in b:
        m=masks.get(ch,0)
        v=m|neg
        h=(((m & pos)+pos)^pos)|m
        p,n=neg|~(h|pos),pos&h
        if p & top:score+=1
        elif n & top:score-=1
        p,n=(p<<1)|1,n<<1
        pos,neg=n|~(v|p),p&v
    return score

@lru_cache(96)
def foreign_turn(text):
    """A language marker belongs to this turn only. Never guess from audio."""
    if '语' not in text and not TAG.search(text):return False
    clean=''.join(text.split())
    raw=SPEAKER.sub('',clean,count=1)
    if FOREIGN.match(norm(raw)):return True
    for tag in TAG.finditer(clean):
        name=norm(tag[1])
        if name in LANGUAGES:return True
        if 3<=len(name)<=7 and any(len(k)>=4 and abs(len(k)-len(name))<=1
                                   and distance(k,name)==1 for k in LANGUAGES):
            return True
    return False

def english_rows(rows,separate=False):
    """Keep independent English turns and printed captions next to a foreign turn."""
    if not rows:return ()
    flags=tuple(foreign_turn(s) for s in rows)
    if not any(flags):
        if len(rows)>1 and foreign_turn(''.join(rows)):return ()
        return rows
    if flags[0] and norm(SPEAKER.sub('',rows[0].strip(),count=1)) in LANGUAGES:
        separate=False
    # The rest of a wrapped foreign sentence must not turn into dialogue.
    return tuple(s for s,foreign in zip(rows,flags) if not foreign and
                 (separate or TAG.fullmatch(s.strip()) or PLAIN_TIME.fullmatch(''.join(s.split()))))

class Scene:
    """Only disambiguate observed words. Never play a script on a timer."""
    def __init__(self,path):
        self.db=sqlite3.connect(path.as_uri()+'?mode=ro&immutable=1',uri=True)
        self.db.execute('pragma query_only=ON')
        self.db.execute('pragma trusted_schema=OFF')
        self.db.execute('pragma cache_size=-512')
        if self.db.execute('pragma user_version').fetchone()!=(1,):
            raise ValueError('剧情顺序索引版本错误')
        self.conflicts=frozenset(x for x, in self.db.execute('select src from conflict'))
        self.signs=dict(self.db.execute("select src,english from annotation where kind='sign'"))
        self.reset()

    def reset(self):
        self.zone=self.until=self.last_time=0
        self.token=self.last=''
        self.retry_token=''
        self.result=None

    def follow(self,token,key):
        if token:
            return self.db.execute('select english,token from follow where prev=? and src=?',(token,key)).fetchone()

    def retry_after(self,source):
        """A failed first read may use the prior anchor only on the same crop."""
        gap=time.monotonic()-self.last_time
        if not source and 0<=gap<=4.5:return self.token
        if self.last==(source,) and 0<=gap<=.2:return self.retry_token
        return ''

    def short_pair(self,token):
        if token:
            rows=self.db.execute('select src from follow where prev=? limit 2',(token,)).fetchall()
            if len(rows)==1 and len(rows[0][0])==2:return rows[0][0]

    def apply(self,lines,hit,now,lookup):
        if now>=self.until:self.zone=0
        gap=now-self.last_time
        self.last_time=now
        if self.last==lines and 0<=gap<.65:
            return self.result
        previous=self.token if 0<=gap<=4.5 else ''
        failed=self.retry_token if not previous and not self.result and 0<=gap<=2.25 else ''
        self.retry_token=''
        old,result=self.last,self.result
        self.last,self.result,self.token=lines,hit,''
        if len(lines) not in (1,2) or any(not t.strip() or TITLE.match(t) or TAG.search(t) or card(t) for t in lines):
            self.zone=0
            return hit
        raw=lines[0].strip()
        key=norm(raw)
        if len(lines)==2:
            # Never split a complete sentence or replace an existing pair.
            if hit and ('\n' in hit[0] or (hit[1]==1 and hit!=lookup.match(raw,'z'))):return hit
            if previous and old[-1]==lines[0] and result:
                first=(result[0].split('\n')[-1],previous)
            else:
                first=self.follow(previous,key)
                if not first:
                    anchor=self.db.execute('select token,zone,unique_scene from anchor where src=?',(key,)).fetchone()
                    exact=lookup.match(raw,'z') if anchor and anchor[0] else None
                    if exact and exact[1]==1 and (anchor[2] or self.zone in (0,anchor[1])):
                        first=(exact[0],anchor[0])
            second=self.follow(first[1],norm(lines[1])) if first else None
            if second:
                self.result=(first[0]+'\n'+second[0],1.)
                self.token=second[1]
            return self.result
        # Preserve the lower speaker when the upper one disappears first.
        if not hit and previous and gap<.65 and len(old)==2 and old[1]==lines[0] and result and '\n' in result[0]:
            self.token=previous
            self.result=(result[0].split('\n')[-1],1.)
            return self.result
        if hit:
            if hit[1]==1 and len(key)>=4:
                row=self.db.execute('select zone,token,unique_scene from anchor where src=?',(key,)).fetchone()
                if row:
                    zone,token,unique=row
                    if unique:self.zone,self.until=zone,now+35
                    if not self.zone or self.zone==zone:self.token=token
            return hit
        if len(key)<=8:self.retry_token=previous
        if not 2<=len(key)<=12 or len(HAN.findall(key))!=len(key):return None
        row=self.follow(previous,key)
        # One incomplete line may still identify the next *observed* line.
        # Require an exact prefix and two consecutive verified links. Never
        # display the fragment itself or continue across a second omission.
        if not row and failed and len(key)>=3 and len(old)==1:
            prefix=norm(old[0])
            if 2<=len(prefix)<=6 and len(HAN.findall(prefix))==len(prefix):
                links=self.db.execute(
                    'select a.src,b.english,b.token from follow a join follow b on b.prev=a.token '
                    'where a.prev=? and b.src=? limit 2',(failed,key)).fetchall()
                if len(links)==1:
                    middle,english,token=links[0]
                    if middle.startswith(prefix) and 1<=len(middle)-len(prefix)<=2:
                        row=(english,token)
        if not row and self.zone and (len(key)>=4 or 'z'+key in self.conflicts):
            query='select english,token from scene where zone=? and src=?'
            row=self.db.execute(query,(self.zone,key)).fetchone()
            if not row:
                precise=''.join(unicodedata.normalize('NFKC',raw).split())
                if precise!=key:row=self.db.execute(query,(self.zone,precise)).fetchone()
                internal=precise.rstrip('.。!?…')
                if not row and internal not in (key,precise):
                    row=self.db.execute(query,(self.zone,internal)).fetchone()
        if row:
            english,self.token=row
            self.result=(english,1.)
        return self.result

class Lookup:
    def __init__(self,path=None,*,context=False):
        path=Path(path or Path(__file__).with_name('story.db')).resolve()
        self.db=sqlite3.connect(path.as_uri()+'?mode=ro&immutable=1',uri=True)
        self.db.execute('pragma query_only=ON')
        self.db.execute('pragma trusted_schema=OFF')
        self.db.execute('pragma cache_size=-6144')
        if self.db.execute("pragma user_version").fetchone()!=(2,):
            raise ValueError('剧情索引版本错误')
        self.find=lru_cache(160)(self._find)
        self.pair=lru_cache(64)(self._pair)
        self.resolve=lru_cache(32)(self._lines)
        self.annotation=lru_cache(96)(self._annotation)
        self.sign=lru_cache(48)(self._sign)
        self.scene=Scene(path.with_name('context.db')) if context else None
    def reset(self):
        if self.scene:self.scene.reset()
        self.find.cache_clear()
        self.pair.cache_clear()
        self.resolve.cache_clear()
        self.annotation.cache_clear()
        self.sign.cache_clear()
    def close(self):
        self.reset()
        if self.scene:self.scene.db.close()
        self.db.close()
    def _find(self,key):
        # A blank target is a known ambiguity. Never replace it with a fuzzy hit.
        if self.scene and key in self.scene.conflicts:return None
        row=self.db.execute('select dest from cue where src=?',(key,)).fetchone()
        if row is not None:
            return (row[0],1.0) if row[0] else None
        z=key[0]=='z'
        length=len(key)-1
        if length<(6 if z else 9) or length>200:return None
        spans=list(grams(key))
        if len(spans)>24:spans=[spans[(len(spans)-1)*i//23] for i in range(24)]
        q=','.join('?'*len(spans))
        votes=Counter()
        for data, in self.db.execute('select ids from gram where name in ('+q+')',spans):
            votes.update(memoryview(data).cast('I'))
        ids=[i for i,n in votes.most_common(24) if n>=max(2,len(spans)//6)]
        if not ids:return None
        matches=[]
        cutoff=max(1,int(length*(.23 if z else .19)))
        for src,dest in self.db.execute('select src,dest from cue where id in ('+','.join('?'*len(ids))+')',ids):
            if abs(len(src)-len(key))>cutoff:continue
            d=distance(key,src)
            if d<=cutoff:matches.append((d,dest))
        if not matches:return None
        d,dest=min(matches)
        if not dest or any(y!=dest and x-d<=(1 if length>10 else 0) for x,y in matches):
            return None
        return dest,1-d/length

    def match(self,text,lang):
        if lang=='z' and foreign_turn(text):return None
        return self._match(strip_cards(text.strip()),lang)

    def _match(self,text,lang):
        # Ignore punctuation, spacing, and the optional game's speaker field.
        best=None
        body=TITLE.sub('',text)
        if lang=='z' and body!=text and SPEAKER.match(text):
            # Try a complete exact body before a costly fuzzy search over
            # "speaker + body". Whole-line entries always take precedence.
            key=norm(body)
            if len(HAN.findall(key))>=3:
                whole=self.db.execute('select 1 from cue where src=?',('z'+norm(text),)).fetchone()
                if not whole:
                    direct=self.find('z'+key)
                    if direct and direct[1]==1:return direct
        for s in dict.fromkeys([text,body]):
            k=norm(s)
            if lang=='z':
                # Two Han characters only enter the exact, vetted short index.
                n=len(HAN.findall(k))
                if n<3 and not (n==len(k)==2 and not TITLE.fullmatch(s)):continue
            elif len(k)<5 or HAN.search(k):continue
            answer=self.find(lang+k)
            if answer and answer[1]==1:return answer
            if answer and (not best or answer[1]>best[1]):best=answer
        return best

    def _pair(self,text):
        """OCR can concatenate two speakers. Require one exact split, never two fuzzy halves."""
        if not 6<=len(text)<=48 or len(HAN.findall(text))!=len(text):return None
        options=[('z'+text[:i],'z'+text[i:]) for i in range(3,len(text)-2)]
        whole='z'+text
        keys={whole}
        for a,b in options:keys.update((a,b))
        marks=','.join('?'*len(keys))
        rows=dict(self.db.execute('select src,dest from cue where src in ('+marks+')',tuple(keys)))
        # An exact sentence, including a known ambiguous one, must never be split.
        if whole in rows:return None
        splits=[(a,b) for a,b in options if a in rows and b in rows]
        if len(splits)!=1:return None
        a,b=splits[0]
        if self.scene and (a in self.scene.conflicts or b in self.scene.conflicts):return None
        # The OCR sometimes merges the prologue card with the spoken row.
        # Check only an unambiguous split, never trim a duration from a quote.
        if rows[a] and rows[b]:
            keep=[rows[k] for k in (a,b) if not card(k[1:])]
            if keep:return '\n'.join(keep),1.0

    def _annotation(self,kind,key):
        if kind=='card':key=key.translate(CARD_DIGITS)
        item=self.scene.db.execute('select english from annotation where kind=? and src=?',(kind,key)).fetchone()
        if item:return item[0]

    @staticmethod
    def _sign_key(t):
        clean=''.join(t.split())
        named=SPEAKER.sub('',clean,count=1)
        if TAG.fullmatch(named):clean=named
        # A moving, bracketed sign can pick up one or two stray marks.
        # Require the complete brackets and no words outside either end.
        tag=TAG.search(clean)
        if tag and len(clean)-len(tag[0])<=2 and norm(clean)==norm(tag[1]):
            return norm(tag[1]),True
        return norm(clean),False

    def _sign(self,t):
        # Only the approved printed captions. Short names require brackets.
        key,boxed=self._sign_key(t)
        if boxed and key in self.scene.signs:return self.scene.signs[key],1.
        if len(key)<14 or len(key)>36:return
        # A missing parenthesis or a noisy character on a moving sign must
        # be confirmed twice. Never extend this tolerance to dialogue.
        limit=2 if len(key)>=18 else 1
        matches=[(distance(key,s),v) for s,v in self.scene.signs.items()
                 if len(s)>=14 and abs(len(s)-len(key))<=limit]
        close=[(n,t) for n,t in matches if n<=limit]
        if len(close)==1:
            n,text=close[0]
            return text,1-max(1,n)/len(key)

    def _labelled(self,rows):
        combined=''.join(rows)
        sign=self.sign(combined)
        if sign:return sign
        # An intact tagged utterance takes precedence over isolated effects.
        # A cue or time card alone must not advance the dialogue cursor.
        if any(TAG.search(t) for t in rows):
            full=self.annotation('line',norm(''.join(rows)))
            if full and not (len(rows)==1 and TAG.fullmatch(rows[0].strip())):return full,1.
        labels=[]
        speech=[]
        at_end=False
        for raw in rows:
            t=raw.strip()
            if len(rows)>1:
                sign=self.sign(t)
                if sign:
                    if sign[1]==1:
                        labels.append(sign[0])
                        at_end=bool(speech)
                    continue
            tag=TAG.fullmatch(t)
            if tag or PLAIN_TIME.fullmatch(''.join(t.split())):
                key=norm(t)
                label=self.annotation('card',key)
                if tag and not label:label=self.annotation('sound',key)
                if label:
                    labels.append(label)
                    at_end=bool(speech)
                continue
            # OCR can merge a title and its neighbouring spoken line.
            for m in TAG.finditer(t):
                label=self.annotation('card',norm(m[1]))
                if label:
                    at_end=bool(speech or m.start())
                    labels.append(label)
                    t=t.replace(m[0],'',1).strip()
            if t:speech.append(t)
        spoken=self._spoken(tuple(speech),'z') if speech else None
        if not labels:return spoken
        if not spoken:return '\n'.join(labels[:2]),1.
        # Keep the two-speaker layout and prioritise both real speakers.
        if '\n' in spoken[0]:return spoken
        if spoken[1]<1 and not labels[0].startswith('【'):return spoken
        pair=(spoken[0],labels[0]) if at_end else (labels[0],spoken[0])
        return '\n'.join(pair),spoken[1]

    def lines(self,lines,lang):
        rows=tuple(lines[:4])
        if lang=='z':
            rows=english_rows(rows)
            if not rows:return None
        if self.scene and lang=='z' and any(TAG.search(t)
                or '（' in t or '(' in t or (len(t)<20 and PLAIN_TIME.fullmatch(''.join(t.split()))) for t in rows):
            return self._labelled(rows)
        if self.scene and lang=='z' and sum(map(len,rows))>=14:
            sign=self.sign(''.join(rows))
            if sign:return sign
            if len(rows)==2:
                for i,raw in enumerate(rows):
                    one=self.sign(raw)
                    if not one:continue
                    other=self.match(rows[1-i],'z')
                    if other and other[1]==1:
                        pair=(other[0],one[0]) if i else (one[0],other[0])
                        return '\n'.join(pair),one[1]
                    return one
        return self._spoken(rows,lang)

    def _spoken(self,rows,lang):
        hit=self.resolve(rows,lang)
        if self.scene and lang=='z':
            return self.scene.apply(rows,hit,time.monotonic(),self)
        return hit

    def _lines(self,lines,lang):
        """Prefer a whole sentence, then an exact pair, then the old OCR fallbacks."""
        # Remove timing cards before joining, splitting or trying a fuzzy hit.
        # The layout still uses the original OCR bounds, including the card.
        lines=[t for s in lines if (t:=strip_cards(s.strip()))]
        if not lines:return None
        text=' '.join(lines)
        joined=self._match(text,lang)
        # Keep the unmodified wrapped text. A colon on the second row can
        # otherwise consume the first speaker as part of an apparent label.
        if joined and joined[1]==1 and not (len(lines)==2 and TITLE.match(lines[1])):return joined
        if lang=='z' and len(lines)>1:
            # A bracketed time/location card may share the crop with the
            # current dialogue. Retain the full geometry, only match the speech.
            speech=[s for s in lines if not TITLE.fullmatch(s)]
            if 0<len(speech)<len(lines):
                spoken=self._match(' '.join(speech),lang)
                if spoken and spoken[1]==1:return spoken
        if lang=='z':
            pair=self.pair(norm(text))
            if pair:return pair
        if len(lines)>1:
            parts=[self._match(s,lang) for s in lines]
            if len(parts)==2 and all(parts) and all(p[1]==1 for p in parts):
                return '\n'.join(p[0] for p in parts),1.0
            if joined:return joined
            if len(parts)==2 and all(parts):
                return '\n'.join(p[0] for p in parts),min(p[1] for p in parts)
            if len(lines)==3:
                for part in (lines[1:],lines[:2]):
                    hit=self._match(' '.join(part),lang)
                    if hit and hit[1]==1:return hit
            # Reject menu text with an unrelated word that happens to match.
            for s,hit in zip(lines,parts):
                if hit and hit[1]==1 and len(norm(s))>=(7 if lang=='z' else 13):return hit
            return None
        return joined
