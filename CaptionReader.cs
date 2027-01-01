// Local Windows OCR. The interactive path accepts only foreground requests for
// the PID assigned at startup. The self-test path draws synthetic text in RAM.
// No files, saved images, audio, networking, executable loading or input hooks.
using System;
using System.Text;
using System.Drawing;
using System.Drawing.Imaging;
using System.Drawing.Drawing2D;
using System.Drawing.Text;
using System.Diagnostics;
using System.Collections.Generic;
using System.Runtime.InteropServices;
using Windows.Graphics.Imaging;
using Windows.Media.Ocr;
using Windows.Globalization;
using System.Threading;
using System.ComponentModel;

class CaptionReader : IDisposable {
    OcrEngine zh, en;
    int pid,width,height,top,w,h,prevY,prevH,prevL,prevR,matte;
    Bitmap crop;
    Graphics gfx;
    byte[] mask, previous;
    int[] projection, columns;
    string cached="",geometry="",rowGap="";
    string Position(){return geometry+(matte>0 || rowGap.Length>0 ? ","+matte : "")+rowGap;}
    int lastMatte,pendingMatte,prevUpperEnd,prevLowerTop,prevDivider2;
    bool upperInk;
    Func<string,string> retry;
    readonly List<FontFamily> fonts=new List<FontFamily>();
    readonly Stopwatch held=new Stopwatch();
    [StructLayout(LayoutKind.Sequential)] struct Rect {public int left,top,right,bottom;}
    [DllImport("user32.dll")] static extern IntPtr GetForegroundWindow();
    [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr window,out int pid);
    [DllImport("user32.dll")] static extern bool IsIconic(IntPtr window);
    [DllImport("user32.dll")] static extern bool GetClientRect(IntPtr window,out Rect rect);
    [DllImport("user32.dll")] static extern bool ClientToScreen(IntPtr window,ref Point pt);
    [DllImport("user32.dll")] static extern bool SetProcessDpiAwarenessContext(IntPtr value);

    void Resize(int cx,int cy) {
        if(crop!=null && cx==width && cy==height)return;
        ReleaseCrop();
        width=cx;height=cy;
        // 16:9 safe zone, including cinematic letterbox captions.
        top=height*72/100;
        w=Math.Min(width*76/100,height*138/100)&~1;
        h=height*95/100-top;
        crop=new Bitmap(w,h,PixelFormat.Format32bppRgb);
        gfx=Graphics.FromImage(crop);
        projection=new int[h];
        columns=new int[w];
        mask=new byte[w*h];
        previous=new byte[w*h];
        Reset();
    }
    public void Dispose() {
        ReleaseCrop();
        foreach(var font in fonts)font.Dispose();
        fonts.Clear();
    }
    void ReleaseCrop() {
        if(gfx!=null)gfx.Dispose();
        if(crop!=null)crop.Dispose();
        gfx=null; crop=null;
    }
    void Reset(){cached="";held.Reset();prevH=0;retry=null;}
    void Pause() {
        Reset();
        if(crop==null)return;
        gfx.Clear(Color.Black);
        Array.Clear(previous,0,previous.Length);
        Array.Clear(mask,0,mask.Length);
    }
    bool Owner(IntPtr win) {
        int owner;
        return win!=IntPtr.Zero && GetWindowThreadProcessId(win,out owner)!=0 && owner==pid && !IsIconic(win);
    }
    bool Capture() {
        var hwnd=GetForegroundWindow();
        Rect r;Point p=new Point(0,0);
        if(!Owner(hwnd)||!GetClientRect(hwnd,out r)||!ClientToScreen(hwnd,ref p))return false;
        if(r.right<640||r.bottom<360||r.right>8192||r.bottom>4320)return false;
        Resize(r.right,r.bottom);
        if(hwnd!=GetForegroundWindow())return false;
        try{
            // SRCCOPY only. Do not include layered tool windows via CAPTUREBLT.
            gfx.CopyFromScreen(p.X+(width-w)/2,p.Y+top,0,0,crop.Size,CopyPixelOperation.SourceCopy);
        }catch(Win32Exception){return false;}
        return hwnd==GetForegroundWindow() && Owner(hwnd);
    }

    // Inspect the two outer portions of the existing subtitle crop. Require
    // a level, near-black strip with a visible boundary on both sides.
    unsafe int BlackEdge(BitmapData bits) {
        int min=height*81/100-top,step=Math.Max(1,height/1080);
        int boundary=h;
        for(int y=h-2;y>=min;y-=step) {
            byte* row=(byte*)bits.Scan0+y*bits.Stride;
            int left=0,right=0;
            for(int i=1;i<=24;i++) {
                int x=i*w/132;
                byte* a=row+4*x;
                byte* b=row+4*(w-1-x);
                if((a[0]|a[1]|a[2])<16)left++;
                if((b[0]|b[1]|b[2])<16)right++;
            }
            if(left>=21 && right>=21){boundary=y;continue;}
            if(h-boundary<Math.Max(3,height/360))return 0;
            // Ignore a dark or fading scene without a clear horizontal edge.
            row=(byte*)bits.Scan0+Math.Max(0,y-3*step)*bits.Stride;
            left=right=0;
            for(int i=1;i<=24;i++) {
                int x=i*w/132;
                byte* a=row+4*x;
                byte* b=row+4*(w-1-x);
                if(a[0]+a[1]+a[2]>72)left++;
                if(b[0]+b[1]+b[2]>72)right++;
            }
            return left>=8 && right>=8 ? (top+boundary)*10000/height : 0;
        }
        return 0;
    }
    // White glyph cores against dark outlines. Discard broad bright surfaces.
    // All memory access is bounded by a locked 32-bpp internal Bitmap.
    unsafe void Filter(bool foreign) {
        var bits=crop.LockBits(new Rectangle(0,0,w,h),ImageLockMode.ReadOnly,PixelFormat.Format32bppRgb);
        try {
            matte=BlackEdge(bits);
            int d=Math.Max(2,(height+190)/375);
            Array.Clear(mask,0,mask.Length);
            Array.Clear(projection,0,h);
            for(int y=d;y<h-d;y++) {
                byte* p=(byte*)bits.Scan0+y*bits.Stride+d*4;
                int count=0,dy=d*bits.Stride,dx=d*4;
                for(int x=d;x<w-d;x++,p+=4) {
                    int g=p[1];
                    if(g<201 && !(foreign && g>=174 && p[2]>=232 && p[0]<=125))continue;
                    bool white=g>=201 && p[0]>=193 && p[2]>=193 && Math.Abs(g-p[0])<=22 &&
                               Math.Abs(g-p[2])<=22 && Math.Abs(p[0]-p[2])<=19;
                    // Bright yellow / cyan foreign-caption accents. Keep the
                    // same outline, geometry and dictionary requirements.
                    if(!white && !(foreign && (p[2]>=228 && p[0]<180 ||
                                               p[0]>=228 && p[2]<180)))continue;
                    int dark=g-76;
                    if(p[1-dx]>dark && p[1+dx]>dark && p[1-dy]>dark && p[1+dy]>dark
                       && p[1-dx-dy]>dark && p[1+dx+dy]>dark && p[1-dx+dy]>dark && p[1+dx-dy]>dark
                       && p[1-4*(d/2)]>dark && p[1+4*(d/2)]>dark
                       && p[1-bits.Stride*(d/2)]>dark && p[1+bits.Stride*(d/2)]>dark) continue;
                    mask[y*w+x]=(byte)Math.Min(255,(g-121)*3);count++;
                }
                projection[y]=count;
            }
        }finally{crop.UnlockBits(bits);}
    }
    struct Band {public int l,t,r,b,score,split,divider,upperEnd,lowerTop,ul,ur,ll,lr,divider2,middleTop,middleEnd;public bool multiline;}
    // The game pushes older turns upwards by ~5.66% of the client height.
    // The newest short reply can have much less white ink than the older row,
    // especially with a coloured speaker name. Use this rule only in the two
    // observed bottom slots, not for word wrapping (~4.86%) or title cards.
    bool SpeakerRow(Band row) {
        int size=(row.b-row.t+1)*10000/height;
        return size>=215 && size<=336 && Math.Abs(row.l+row.r+1-w)<=width/8;
    }
    Band RecentSpeakers(List<Band> blocks) {
        for(int k=blocks.Count-1;k>0;k--) {
            Band lower=blocks[k],upper=blocks[k-1];
            int bottom=(top+lower.b+1)*10000/height;
            if(bottom<8480)break;
            if(bottom>9150 || !SpeakerRow(lower) || !SpeakerRow(upper))continue;
            int pitch=(lower.b-upper.b)*10000/height;
            // Keep all three physical rows in this single OCR pass. Separate
            // turns have a larger pitch than the two halves of a long line.
            if(bottom>=9030 && k>=2 && SpeakerRow(blocks[k-2])) {
                Band a=blocks[k-2];
                // Tops stay legible when a tail or subtitle mask clips a baseline.
                int prev=(upper.t-a.t)*10000/height,next=(lower.t-upper.t)*10000/height;
                bool p1=prev>=532 && prev<=602,p2=next>=532 && next<=602;
                if((p1 && p2) || (p1 && next>=450 && next<=515) ||
                        (p2 && prev>=450 && prev<=515)) {
                    return new Band{l=Math.Min(a.l,Math.Min(upper.l,lower.l)),r=Math.Max(a.r,Math.Max(upper.r,lower.r)),
                        t=a.t,b=lower.b,score=a.score+upper.score+lower.score,multiline=true,
                        divider=(a.b+upper.t)/2,divider2=(upper.b+lower.t)/2,
                        upperEnd=a.b+1,middleTop=upper.t,middleEnd=upper.b+1,lowerTop=lower.t};
                }
            }
            // The lower row can expire before the two above it. Keep the
            // middle speaker instead of letting a longer, older top line win
            // by ink count, only to disappear again on the next reply.
            if(bottom<=8580 && pitch>=532 && pitch<=602)return lower;
            if(bottom<9030)continue;
            // Two independent speakers can also straddle an empty middle slot.
            // Read them together; the layout will use the stacked fallback.
            bool spaced=pitch>=1095 && pitch<=1160 && k==1;
            if(!spaced && (pitch<532 || pitch>602))continue;
            // The upper row might be just the end of a wrapped sentence.
            // Do not pair that fragment with a new independent speaker.
            if(k>=2 && SpeakerRow(blocks[k-2])) {
                int previous=(upper.b-blocks[k-2].b)*10000/height;
                if(previous>=450 && previous<532)return lower;
            }
            int mid=(upper.b+lower.t)/2;
            int glyph=Math.Min(upper.b-upper.t+1,lower.b-lower.t+1);
            return new Band{l=Math.Min(upper.l,lower.l),r=Math.Max(upper.r,lower.r),
                t=upper.t,b=lower.b,score=upper.score+lower.score,multiline=true,
                divider=mid,upperEnd=upper.b+1,lowerTop=lower.t,ul=upper.l,ur=upper.r,ll=lower.l,lr=lower.r,
                split=Math.Abs(upper.l-lower.l)<glyph/2 ? mid : 0};
        }
        return new Band();
    }
    // Locate up to three centered text lines. Use local horizontal density
    // rather than the total number of white points in an outdoor scene.
    Band Locate(bool chinese) {
        int low=Math.Max(3,height/240),high=Math.Max(16,height/18);
        int minH=Math.Max(6,height/95),gap=Math.Max(2,height/440);
        var blocks=new List<Band>();
        // Estimate background clutter outside rows of text. A flat average can
        // incorrectly include an entire bright street in a single row.
        int[] noise=new int[(h+3)/4];
        for(int y=0;y<h;y+=4)noise[y/4]=projection[y];
        Array.Sort(noise);
        int floor=noise[noise.Length/2];
        int cut=low+floor+(int)Math.Sqrt(floor);
        for(int y=0;y<h;) {
            if(projection[y]<cut){y++;continue;}
            int start=y,end=y;
            while(++y<h && y-end<=gap)if(projection[y]>=cut)end=y;
            int ht=end-start+1;
            if(ht<minH||ht>high)continue;
            Array.Clear(columns,0,w);
            for(int j=start;j<=end;j++)
                for(int i=0;i<w;i++)if(mask[j*w+i]>0)columns[i]++;
            int minCol=Math.Max(2,ht/14);
            Band best=new Band();
            for(int i=0;i<w;) {
                if(columns[i]<minCol){i++;continue;}
                int left=i,right=i,sum=columns[i];
                while(++i<w && i-right<=Math.Max(height/32,ht*3/2)) {
                    if(columns[i]>=minCol){right=i;sum+=columns[i];}
                }
                int len=right+1-left,offset=Math.Abs(w-right-left);
                if(len<Math.Max(height/30,ht) || sum<len*ht/18 || sum>len*ht*7/10)continue;
                if(offset>Math.Max(w/5,len*2/3))continue;
                if(sum>best.score)best=new Band{l=left,r=right,t=start,b=end,score=sum};
            }
            if(best.score>0)blocks.Add(best);
        }
        if(chinese && blocks.Count>=2) {
            Band recent=RecentSpeakers(blocks);
            if(recent.score>0)return recent;
        }
        Band target=new Band();
        foreach(var line in blocks)if(line.score>target.score)target=line;
        if(target.score==0)return target;
        // A large block above both speaker slots must not displace a live,
        // centered bottom reply. Adjacent wrapping is still joined below.
        if(chinese && (top+target.b+1)*10000/height<8200) {
            foreach(var line in blocks) {
                int end=(top+line.b+1)*10000/height;
                // A bright credit above 80% can outweigh the white ink
                // of a short upper reply with a coloured name. Prefer its
                // actual strokes, then let the lower slot win as usual.
                int start=(top+line.t)*10000/height;
                bool upper=(top+target.b+1)*10000/height<8000 &&
                    start>=8270 && start<=8370 && end>=8580 && end<=8650;
                if((upper || (end>=9030 && end<=9150)) && SpeakerRow(line) &&
                        Math.Abs(line.l+line.r+1-w)<=width/25)target=line;
            }
        }
        int count=1;
        foreach(var line in blocks) {
            if((line.t>=target.t && line.b<=target.b) || count>=3)continue;
            int sep=Math.Max(line.t-target.b,target.t-line.b);
            if(sep>height/42) {
                // The two native speaker rows have a wider gap than a wrap.
                // Only join centered, similarly sized glyphs in the bottom lanes.
                int a=target.b-target.t+1,b=line.b-line.t+1;
                if(count!=1 || sep>height/28 || Math.Min(line.t,target.t)+top<height*80/100 ||
                   Math.Max(line.b,target.b)+top<height*88/100 ||
                   Math.Min(a,b)*3<Math.Max(a,b)*2 || Math.Min(a,b)<height/60 ||
                   Math.Abs(line.l+line.r+1-w)>width/25 ||
                   Math.Abs(target.l+target.r+1-w)>width/25)continue;
                if(Math.Abs(line.l-target.l)<Math.Min(a,b)/2)
                    target.split=(Math.Max(line.t,target.t)+Math.Min(line.b,target.b))/2;
            }
            target.l=Math.Min(target.l,line.l);target.r=Math.Max(target.r,line.r);
            target.t=Math.Min(target.t,line.t);target.b=Math.Max(target.b,line.b);
            count++;
        }
        target.multiline=count>1;
        if(count!=2)target.split=0;
        return target;
    }
    // The lower dialogue row can merge into bright scenery. Only re-use
    // the previous OCR if its central strokes still match in all thirds.
    // A blank screen, a resized window or a new lower row fails this test.
    bool StillVisible(Band b) {
        if(prevH==0 || !held.IsRunning || held.ElapsedMilliseconds>=2600 ||
            prevUpperEnd!=0 || prevR-prevL<height/12 || cached.EndsWith("\t\t"))return false;
        int oldTop=(top+prevY)*10000/height,oldEnd=(top+prevY+prevH+1)*10000/height;
        if(oldTop<8600 || oldTop>8900 || oldEnd<9000 || oldEnd>9240)return false;
        // Never hide a newly arrived second speaker or a wrapped sentence.
        if(b.multiline || b.divider!=0)return false;
        if(b.score>0) {
            int end=(top+b.b+1)*10000/height;
            if(end>=8000 && end<9000)return false;
            if(end>=9000 && (Math.Abs(b.l-prevL)>height/70 ||
                              Math.Abs(b.r-prevR)>height/70))return false;
        }
        int y0=Math.Max(prevY,height*879/1000-top);
        int y1=Math.Min(prevY+prevH,height*911/1000-top);
        if(y1-y0<height/62)return false;
        int pad=Math.Min(height/32,Math.Min(prevL,w-1-prevR));
        int start=prevL-pad,span=prevR+1+pad-start;
        for(int part=0;part<3;part++){
            int left=start+span*part/3,right=start+span*(part+1)/3;
            int overlap=0,oldInk=0,newInk=0;
            for(int y=y0;y<=y1;y+=2)
                for(int x=left;x<right;x+=2) {
                    int index=y*w+x;
                    bool before=previous[index]>90,now=mask[index]>90;
                    if(before)oldInk++;
                    if(now)newInk++;
                    if(before && now)overlap++;
                }
            if(oldInk<12 || overlap*100<oldInk*94 || overlap*100<newInk*88)return false;
        }
        return true;
    }
    bool Same(Band band) {
        if(prevH==0||Math.Abs(prevY-band.t)>3||Math.Abs(prevH-(band.b-band.t))>4
           ||Math.Abs(prevL-band.l)>height/95||Math.Abs(prevR-band.r)>height/95)return false;
        // Compare the two turns separately. A long unchanged speaker must
        // not hide a change of just a few characters in the other row.
        if(band.divider2>0)return SameInk(band,band.t,band.divider) &&
                              SameInk(band,band.divider+1,band.divider2) &&
                              SameInk(band,band.divider2+1,band.b);
        if(band.divider>0)return SameInk(band,band.t,band.divider) &&
                                SameInk(band,band.divider+1,band.b);
        return SameInk(band,band.t,band.b);
    }
    bool SameInk(Band band,int start,int end) {
        int same=0,total=0;
        for(int y=start;y<=end;y+=2)
            for(int x=band.l;x<=band.r;x+=2){
                int i=y*w+x;
                bool a=mask[i]>90,b=previous[i]>90;
                if(a||b)total++;
                if(a&&b)same++;
            }
        // On a short caption, a punctuation change can select a different take.
        bool shortRow=!band.multiline && band.r-band.l<7*(band.b-band.t+1);
        return total>15 && (shortRow ? same*1000>=total*996 : same*100>=total*93);
    }
    static string Encode(string str){return Convert.ToBase64String(Encoding.UTF8.GetBytes(str));}
    // Windows may skip a very short isolated phrase. The three strips occupy
    // one small OCR image. Never join the strips or vote individual letters.
    static bool Han(char c){return c>=0x3400 && c<=0x9fff;}
    static bool Bracketed(string t) {
        return t.Length>=3 && "[【〖〔(（［".IndexOf(t[0])>=0 && "]】〗〕)）］".IndexOf(t[t.Length-1])>=0;
    }
    static string ShortLine(OcrResult result,int width,int pitch,int firstLimit,int split,bool lower,int glyph) {
        string[] text={"","",""},key={"","",""};
        bool[] seenLeft=new bool[3];
        double[] right=new double[3];
        bool[] gap=new bool[3];
        foreach(var line in result.Lines)foreach(var word in line.Words) {
            var box=word.BoundingRect;
            if(split>0 && (box.Y+box.Height*.5>=split)!=lower)continue;
            double center=box.X+box.Width*.5;
            int i=center<(width-pitch)*.5 ? 0 : center<(width+pitch)*.5 ? 1 : 2;
            if(box.X-i*pitch<=firstLimit)seenLeft[i]=true;
            // Reject a missing Han glyph inside a short line, before an
            // accidentally valid shorter phrase reaches the dictionary.
            if(glyph>0 && text[i].Length>0 && word.Text.Length>0 &&
               Han(text[i][text[i].Length-1]) && Han(word.Text[0]) &&
               box.X-right[i]>.78*glyph)gap[i]=true;
            right[i]=box.X+box.Width;
            text[i]+=word.Text;
            foreach(char ch in word.Text)if(char.IsLetterOrDigit(ch))key[i]+=ch;
        }
        // A missing first glyph could turn the rest into a different valid
        // sentence. Use two whole readings that include the leading ink.
        for(int i=0;i<2;i++)if(!gap[i] && seenLeft[i] &&
                (key[i].Length>=2 || (key[i].Length==1 && Bracketed(text[i]))))
            for(int j=i+1;j<3;j++)
                if(!gap[j] && seenLeft[j] && key[i]==key[j] &&
                   (key[i].Length>=2 || Bracketed(text[j])))return text[i];
        return "";
    }
    static string Recognize(SoftwareBitmap image,OcrEngine engine,int pitch=0,int firstLimit=0,int split=0,int glyph=0,bool keepRows=false,int split2=0) {
        if(engine==null)return "";
        var op=engine.RecognizeAsync(image);
        try{
            using(var signal=new ManualResetEventSlim(false)) {
                op.Completed=(operation,status)=>signal.Set();
                signal.Wait();
            }
            var result=op.GetResults();
            if(pitch>0) {
                string first=ShortLine(result,image.PixelWidth,pitch,firstLimit,split,false,glyph);
                if(split==0)return Encode(first);
                string second=ShortLine(result,image.PixelWidth,pitch,firstLimit,split,true,0);
                string both=first+"\n"+second;
                return Encode(keepRows ? both : both.Trim());
            }
            if(split>0) {
                // OCR may split a long speaker into fragments or return the
                // short reply first. Reassemble only within the two known rows.
                var rows=new List<OcrWord>[split2>0 ? 3 : 2];
                for(int i=0;i<rows.Length;i++)rows[i]=new List<OcrWord>();
                foreach(var line in result.Lines)foreach(var word in line.Words) {
                    var box=word.BoundingRect;
                    double mid=box.Y+box.Height*.5;
                    rows[mid<split ? 0 : split2>0 && mid>=split2 ? 2 : 1].Add(word);
                }
                string[] turns=new string[rows.Length];
                for(int i=0;i<rows.Length;i++) {
                    rows[i].Sort((a,b)=>a.BoundingRect.X.CompareTo(b.BoundingRect.X));
                    string text=String.Join(" ",rows[i].ConvertAll(word=>word.Text));
                    if(text.Length<600)turns[i]=text;
                }
                string both=String.Join("\n",turns);
                return Encode(keepRows ? both : both.Trim());
            }
            var lines=new List<string>();
            foreach(var l in result.Lines) {
                if(l.Text.Length<600)lines.Add(l.Text);
                if(lines.Count==4)break;
            }
            return Encode(String.Join("\n",lines));
        }finally{op.Close();}
    }
    // One on-demand re-read from the same small monochrome crop. No
    // desktop access here. Slightly reinforce incomplete stroke edges.
    bool VerticalEdge(Band b,int edge,int step) {
        int rows=0;
        for(int j=b.t;j<=b.b;j++) {
            int k=j*w+edge;
            if(mask[k]>90 || mask[k+step]>90 || mask[k+step*2]>90)rows++;
        }
        return rows>.84*(b.b-b.t+1);
    }
    // For an isolated two-character reply, compare both visible glyphs
    // independently with their local font shapes. Only run on demand.
    static void DrawGlyph(Graphics g,char ch,FontFamily font) {
        using(var shape=new GraphicsPath())
        using(var fmt=StringFormat.GenericTypographic) {
            shape.AddString(ch.ToString(),font,0,64,PointF.Empty,fmt);
            var box=shape.GetBounds();
            if(box.Width<=0 || box.Height<=0)return;
            g.ScaleTransform(48/box.Width,48/box.Height);
            g.TranslateTransform(-box.X,-box.Y);
            g.FillPath(Brushes.White,shape);
        }
    }
    void PrimeFonts() {
        // Open local fonts and initialise GDI+ once, before the first read.
        foreach(string name in new[]{"Noto Sans SC","Microsoft YaHei UI"}) {
            FontFamily font=null;
            try {
                font=new FontFamily(name);
                using(var bmp=new Bitmap(48,48))
                using(var g=Graphics.FromImage(bmp))DrawGlyph(g,'字',font);
                fonts.Add(font);
            } catch(ArgumentException) {if(font!=null)font.Dispose();}
        }
    }
    double GlyphScore(Band band,int left,int right,char ch,FontFamily font,int offset=0) {
        int x0=right,x1=left,y0=band.b,y1=band.t;
        for(int j=band.t;j<=band.b;j++)for(int i=left;i<=right;i++)
            if(mask[j*w+i]>90) {
                x0=Math.Min(x0,i);x1=Math.Max(x1,i);
                y0=Math.Min(y0,j);y1=Math.Max(y1,j);
            }
        int dx=x1-x0+1,dy=y1-y0+1;
        if(dy<.75*(band.b-band.t+1) || dx<.68*dy || dx>1.3*dy)return 0;
        // Compare ink in 12 x 12 cells. Normalise away glyph size and weight.
        const int size=48;
        double xx=0,yy=0,xy=0,x=0,y=0;
        using(var bmp=new Bitmap(size,size))
        using(var g=Graphics.FromImage(bmp)) {
            DrawGlyph(g,ch,font);
            for(int j=0;j<size;j+=4)for(int i=0;i<size;i+=4) {
                double a=0,b=0;
                for(int v=j;v<j+4;v++)for(int u=i;u<i+4;u++) {
                    if(bmp.GetPixel(u,v).A>127)a++;
                    int px=x0+(2*u+1)*dx/(size*2),py=y0+Math.Max(0,(2*v+1)*dy/(size*2)-offset);
                    if(mask[py*w+px]>90)b++;
                }
                x+=a;y+=b;xx+=a*a;yy+=b*b;xy+=a*b;
            }
        }
        double d=(xx-x*x/144)*(yy-y*y/144);
        return d>0 ? (xy-x*y/144)/Math.Sqrt(d) : 0;
    }
    // For a named reply the label and its colon precede two complete glyphs.
    // Require a detached, short colon before the candidate, then run exactly
    // the same independent shape checks as for a bare reply.
    bool VerifyNamedPair(Band b,string pair,int ht) {
        int previous=b.l-1,left=b.l,topInk=b.b,bottomInk=b.t;
        for(int x=b.l;x<=b.r;x++) {
            int hi=b.b+1,lo=b.t-1;
            for(int y=b.t;y<=b.b;y++)if(mask[y*w+x]>90) {
                hi=Math.Min(hi,y);lo=Math.Max(lo,y);
            }
            if(hi>lo)continue;
            // The colour label can end only 0.15 em from its colon.
            if(x-previous>ht/10) {
                int tail=b.r-x+1;
                if(tail>=1.7*ht && tail<=3.95*ht && previous-left<.4*ht &&
                    topInk>b.t+.08*ht && bottomInk<b.b-.045*ht &&
                    bottomInk-topInk>.25*ht && bottomInk-topInk<.82*ht) {
                    Band suffix=b;suffix.l=x;
                    if(VerifyPair(suffix,pair))return true;
                }
                left=x;topInk=b.b;bottomInk=b.t;
            }
            topInk=Math.Min(topInk,hi);bottomInk=Math.Max(bottomInk,lo);
            previous=x;
        }
        return false;
    }
    bool VerifyPair(Band b,string pair) {
        int ht=b.b-b.t+1,len=b.r-b.l+1;
        if(pair.Length!=2 || !Han(pair[0]) || !Han(pair[1]) ||
           ht<24 || len<1.7*ht)return false;
        if(len>3.95*ht)return len>=5*ht && len<=8.5*ht && VerifyNamedPair(b,pair,ht);
        // Full-width comma in a two-character turn. Require a short, low
        // punctuation mark and no other ink in the gap between the words.
        bool comma=len>2.85*ht;
        if(comma) {
            int dots=0;
            for(int i=b.l+ht*11/10;i<b.l+ht*19/10;i++)
                for(int j=b.t;j<=b.b;j++)if(mask[j*w+i]>90) {
                    if(j<b.t+ht*6/10)return false;
                    dots++;
                }
            if(dots<3 || dots>ht*ht/8)return false;
        }
        int split=-1,end=b.r;
        for(int i=b.l;i<=b.r;i++) {
            int j=b.t;
            while(j<=b.b && mask[j*w+i]<=90)j++;
            if(j<=b.b)continue;
            int dx=i-b.l;
            if(dx>.8*ht && dx<1.28*ht &&
               (split<0 || Math.Abs(dx-ht)<Math.Abs(split-b.l-ht)))split=i;
            if(dx>(comma?2.76:1.76)*ht && i<b.r && b.r-i<.48*ht) {
                // Remove a small, detached full stop only.
                for(int y=b.t;y<b.t+ht*6/10;y++)for(int x=i+1;x<=b.r;x++)
                    if(mask[y*w+x]>90)return false;
                end=i-1;break;
            }
        }
        if(split<0)return false;
        foreach(var font in fonts) {
            try {
                double a=GlyphScore(b,b.l,split-1,pair[0],font);
                double c=GlyphScore(b,comma?b.l+ht*19/10:split+1,end,pair[1],font);
                if(Math.Min(a,c)>=.67 && a+c>=1.45)return true;
                // A single antialiased bottom row shifts small text. Reuse
                // the same mask, same offset for BOTH glyphs and same gates.
                if(!comma && ht<=80 && a+c>=1.35 && Math.Min(a,c)>=.58) {
                    a=GlyphScore(b,b.l,split-1,pair[0],font,1);
                    c=GlyphScore(b,split+1,end,pair[1],font,1);
                    if(Math.Min(a,c)>=.67 && a+c>=1.45)return true;
                }
            } catch(ArgumentException){continue;}
        }
        return false;
    }
    string RetryShort(byte[] pixels,int ow,int oh,int pitch,int limit,int glyph,bool boxed) {
        byte[] ink=(byte[])pixels.Clone();
        for(int j=1;j<oh-1;j++)for(int i=1;i<ow-1;i++) {
            int k=j*ow+i;
            if(!boxed && pixels[k]!=255)continue;
            int avg=(pixels[k-1]+pixels[k+1]+pixels[k-ow]+pixels[k+ow])/4;
            // For a pair of heavy brackets, soften both edges instead of
            // thickening them. Still just one OCR attempt on the same crop.
            if(boxed)ink[k]=(byte)((pixels[k]+avg)/2);
            else if(avg<=191)ink[k]=(byte)avg;
        }
        using(var writer=new Windows.Storage.Streams.DataWriter()) {
            writer.WriteBytes(ink);
            using(var image=SoftwareBitmap.CreateCopyFromBuffer(writer.DetachBuffer(),BitmapPixelFormat.Gray8,ow,oh)){
                string text=Recognize(image,zh,pitch,limit,0,glyph);
                return text.Length==0 ? "empty" : "new\t"+cached.Split('\t')[0]+"\t"+text+"\t";
            }
        }
    }
    // Only for two independently located speakers and one empty OCR row.
    // Use the same frame, crop just that row, and never re-read a cached frame.
    string RecoverRow(string encoded,Band b) {
        string[] rows=Encoding.UTF8.GetString(Convert.FromBase64String(encoded)).Split('\n');
        if(rows.Length!=2)return encoded;
        if((rows[0].Length==0)!=(rows[1].Length==0)) {
            int i=rows[0].Length==0 ? 0 : 1;
            int left=i==0?b.ul:b.ll,right=i==0?b.ur:b.lr;
            int start=i==0?b.t:b.lowerTop,end=i==0?b.upperEnd:b.b+1;
            int glyph=end-start,cw=right-left+7,pitch=cw+glyph;
            int ow=96+cw+2*pitch,oh=32+glyph;
            if(glyph>=18 && cw<=9.5*glyph && left>=3 && right+3<w &&
                    ow<=OcrEngine.MaxImageDimension && oh<=OcrEngine.MaxImageDimension) {
                byte[] pixels=new byte[ow*oh];
                for(int k=0;k<pixels.Length;k++)pixels[k]=255;
                for(int y=0;y<glyph;y++) {
                    int src=(start+y)*w+left-3,dst=(16+y)*ow+48;
                    for(int x=0;x<cw;x++)pixels[dst+x]=(byte)(255-mask[src+x]);
                    Buffer.BlockCopy(pixels,dst,pixels,dst+pitch,cw);
                    Buffer.BlockCopy(pixels,dst,pixels,dst+2*pitch,cw);
                }
                string ans=RetryShort(pixels,ow,oh,pitch,51+glyph*3/4,glyph,false);
                if(ans!="empty")rows[i]=Encoding.UTF8.GetString(Convert.FromBase64String(ans.Split('\t')[2]));
            }
        }
        return Encode(String.Join("\n",rows).Trim());
    }
    // A new Chinese row may arrive above a still-visible lower line.
    // Before masking our own text, look for the exposed tops of its glyphs
    // in the centre of the same crop. Only react to a rising edge.
    bool NeedsClearance(int from,int to) {
        bool overlaps=from>=8300 && to>=8610 && to<=8900;
        int end=overlaps ? Math.Min(8440,from+39) : 8440;
        int lines=0,mid=w/2,span=Math.Min(w/2,height/8);
        for(int y=height*822/1000-top;y<end*height/10000-top;y++) {
            int count=0;
            for(int x=mid-span;x<mid+span;x++)if(mask[y*w+x]>90)count++;
            if(count>=Math.Max(4,height/220))lines++;
        }
        bool visible=lines>=Math.Max(3,height/185);
        bool reveal=visible && !upperInk && overlaps && prevH>0 && top+prevY>=height*865/1000;
        upperInk=visible;
        return reveal;
    }
    // The assistant now draws white glyphs, too. Exclude its actual painted
    // row interval from both row detection and recognition before grouping.
    void Exclude(int from,int to) {
        if(to<=from)return;
        int first=Math.Max(0,from*height/10000-top);
        int last=Math.Min(h,(to*height+9999)/10000-top);
        if(last<=first)return;
        Array.Clear(mask,first*w,(last-first)*w);
        Array.Clear(projection,first,last-first);
    }
    string Read(char mode,int from,int to,int gapFrom,int gapTo,int highFrom,int highTo) {
        Filter(mode=='z');
        // Release the old overlay for one normal sample, then recognise
        // both native rows together. Never read or infer the clipped text.
        if(mode!='e' && NeedsClearance(from,to)){Reset();return "empty";}
        Exclude(from,to);
        Exclude(gapFrom,gapTo);
        Exclude(highFrom,highTo);
        Band band=Locate(mode=='z');
        bool uncertain=band.score==0 || top+band.b<height*80/100 ||
                       band.b-band.t+1>height*34/1000;
        if(mode=='z' && uncertain && StillVisible(band))return "same\t"+cached;
        if(band.score==0){Reset();return "empty";}
        if(held.IsRunning && held.ElapsedMilliseconds<2600 &&
           Math.Abs(band.divider2-prevDivider2)<=1 && Math.Abs(band.upperEnd-prevUpperEnd)<=1 &&
           Math.Abs(band.lowerTop-prevLowerTop)<=1 && Same(band)) {
            // A cut can introduce bars during one long sentence. Confirm the
            // new edge twice without doing extra OCR or following single flashes.
            if(Math.Abs(lastMatte-matte)>20 && Math.Abs(pendingMatte-matte)<=20) {
                lastMatte=matte;
                cached=Position()+cached.Substring(cached.IndexOf('\t'));
            }
            pendingMatte=matte;
            return "same\t"+cached;
        }
        int x=Math.Max(0,band.l-height/60),y=Math.Max(0,band.t-height/128);
        int cw=Math.Min(w,band.r+height/60)-x,ch=Math.Min(h,band.b+height/128)-y;
        int scale=height<1050?2:1;
        int padX=16,pitch=0,inkH=band.b-band.t+1,inkW=band.r-band.l+1;
        bool smallPair=band.split>0 && inkW<=height/10;
        int glyphH=smallPair?inkH/3:inkH;
        if(mode=='z' && (smallPair || (!band.multiline && inkH<=height/18 && inkW<=9.5*inkH))
           && band.l>=3 && band.r+3<w
           && (3*(inkW+6)+2*glyphH)*scale+96<=OcrEngine.MaxImageDimension) {
            x=band.l-3;cw=inkW+6;
            padX=48;
            pitch=(cw+glyphH)*scale;
        }else if(mode=='z' && inkH<=height/18) {
            // Preserve the existing multi-line crop, including time cards.
            if(inkW<3*inkH)padX=48;
            else if(inkW<4*inkH)padX=24;
        }
        int ow=cw*scale+2*padX+2*pitch,oh=ch*scale+32;
        if(ow>OcrEngine.MaxImageDimension || oh>OcrEngine.MaxImageDimension)return "empty";
        byte[] pixels=new byte[ow*oh];
        for(int i=0;i<pixels.Length;i++)pixels[i]=255;
        for(int j=0;j<ch*scale;j++){
            int original=(y+j/scale)*w+x;
            int row=(j+16)*ow+padX;
            for(int i=0;i<cw*scale;i++)pixels[row+i]=(byte)(255-mask[original+i/scale]);
            if(pitch>0) {
                Buffer.BlockCopy(pixels,row,pixels,row+pitch,cw*scale);
                Buffer.BlockCopy(pixels,row,pixels,row+2*pitch,cw*scale);
            }
        }
        using(var writer=new Windows.Storage.Streams.DataWriter()) {
            writer.WriteBytes(pixels);
            using(var image=SoftwareBitmap.CreateCopyFromBuffer(writer.DetachBuffer(),BitmapPixelFormat.Gray8,ow,oh)){
                int limit=padX+scale*(3+glyphH*3/4);
                // pitch already limits short single rows to 9.5 glyph heights,
                // including the game's wide ellipses and full-width punctuation.
                int glyph=mode=='z' && pitch>0 && !band.multiline ? glyphH*scale : 0;
                int divider=smallPair ? band.split : (pitch==0 ? band.divider : 0);
                bool triple=band.divider2>0;
                bool recover=!triple && mode=='z' && band.divider>0 && divider>0;
                string cn=mode=='e'?"":Recognize(image,zh,pitch,limit,
                    divider>0?16+(divider-y)*scale:0,glyph,recover || triple,
                    triple?16+(band.divider2-y)*scale:0);
                if(recover)cn=RecoverRow(cn,band);
                // An empty OCR result is inconclusive even for a normal-height
                // crop. Re-check ink before discarding the last readable row.
                if(mode=='z' && cn.Length==0 && !uncertain && StillVisible(band))return "same\t"+cached;
                if(glyph>0)retry=pair=>VerifyPair(band,pair)
                    ? "new\t"+cached.Split('\t')[0]+"\t"+Encode(pair)+"\t"
                    : RetryShort(pixels,ow,oh,pitch,limit,glyph,
                        cn.Length==0 && VerticalEdge(band,band.l,1) && VerticalEdge(band,band.r,-1));
                string us=mode=='z'?"":Recognize(image,en);
                // Locate() already knows the visible left/right edges. Keep the
                // half-pixel centre for odd client widths and full-width stops.
                int center=(int)Math.Round((2*((width-w)/2)+band.l+band.r+1)*5000.0/width);
                if(band.l<=3 || band.r>=w-4 || Math.Abs(center-5000)>120)center=5000;
                geometry=((top+band.t)*10000/height).ToString()+","+
                         (((top+band.b+1)*10000+height-1)/height).ToString()+","+center;
                lastMatte=pendingMatte=matte;
                prevUpperEnd=band.upperEnd;prevLowerTop=band.lowerTop;prevDivider2=band.divider2;
                rowGap=band.divider>0 ? ","+((top+band.upperEnd)*10000+height-1)/height+
                                        (triple ? ","+(top+band.middleTop)*10000/height+
                                             ","+((top+band.middleEnd)*10000+height-1)/height : "")+
                                        ","+(top+band.lowerTop)*10000/height : "";
                cached=Position()+"\t"+cn+"\t"+us;
            }
        }
        Buffer.BlockCopy(mask,0,previous,0,mask.Length);
        prevH=band.b-band.t;prevY=band.t;prevL=band.l;prevR=band.r;
        held.Restart();
        return "new\t"+cached;
    }

    void Synthetic(string request) {
        // A stand-in subtitle renderer; no desktop capture in test mode.
        var parts=request.Split('\t');
        int cy=int.Parse(parts[1]),style=int.Parse(parts[2]);
        if(cy<480||cy>2880||parts[3].Length>4096)throw new ArgumentException();
        string text=Encoding.UTF8.GetString(Convert.FromBase64String(parts[3]));
        Resize(cy*16/9,cy);
        gfx.Clear(Color.FromArgb(24,27,36));
        gfx.SmoothingMode=SmoothingMode.AntiAlias;
        if(style>0) {
            using(var sky=new LinearGradientBrush(new Rectangle(0,0,w,h),Color.FromArgb(52,86,112),Color.FromArgb(242,228,212),18f))
                gfx.FillRectangle(sky,0,0,w,h);
            Random r=new Random(style);
            for(int i=0;i<48;i++)
                using(var b=new SolidBrush(Color.FromArgb(165,r.Next(20,255),r.Next(20,255),r.Next(20,255))))
                    gfx.FillRectangle(b,r.Next(w),r.Next(h),r.Next(20,w/4),r.Next(14,h/3));
        }
        if(text.Length==0)return;
        float size=height*(style==2?.020f:style==3?.031f:.025f);
        using(var path=new GraphicsPath())
        using(var family=new FontFamily(parts[0]=="e"?"Arial":"Microsoft YaHei UI"))
        using(var format=new StringFormat())
        using(var edge=new Pen(Color.FromArgb(8,9,10),Math.Max(2f,size*.155f))){
            edge.LineJoin=LineJoin.Round;
            format.Alignment=StringAlignment.Center;
            format.LineAlignment=StringAlignment.Center;
            if(style>=7 && style<=9) {
                float[] centers=style==7 ? new[]{.7815f,.838f,.895f} :
                    style==8 ? new[]{.7894f,.838f,.895f} : new[]{.7894f,.8464f,.895f};
                int row=0;
                foreach(var s in text.Split('\n')) {
                    float mid=height*centers[row++]-top;
                    path.AddString(s,family,0,height*.029f,new RectangleF(0,mid-h*.5f,w,h),format);
                }
            } else if(style==4 || style==5 || style==6) {
                int row=0;
                foreach(var s in text.Split('\n')){
                    float first=style==4?.838f:.7815f,second=style==5?.838f:.895f;
                    float mid=height*(row++==0?first:second)-top;
                    path.AddString(s,family,0,height*.029f,new RectangleF(0,mid-h*.5f,w,h),format);
                }
            } else path.AddString(text,family,style==3?1:0,size,new RectangleF(0,0,w,h),format);
            gfx.DrawPath(edge,path);
            gfx.FillPath(style==2?Brushes.WhiteSmoke:Brushes.White,path);
        }
    }
    int Run(string[] args) {
        bool test=args.Length==1 && args[0]=="--test";
        if(!test && (args.Length!=1||!int.TryParse(args[0],out pid)||pid<=0))return 2;
        zh=OcrEngine.TryCreateFromLanguage(new Language("zh-Hans-CN"));
        en=OcrEngine.TryCreateFromLanguage(new Language("en-US"));
        if(zh==null && en==null)return 3;
        if(zh!=null)PrimeFonts();
        Console.WriteLine("ready\t"+(zh==null?"":"z")+(en==null?"":"e"));
        string req;
        while((req=Console.ReadLine())!=null){
            if(req=="quit")break;
            var pending=retry;
            retry=null;
            if(req=="retry" || (req.Length==14 && req.StartsWith("retry\t",StringComparison.Ordinal))){
                string alt="empty";
                if(pending!=null && (test || Owner(GetForegroundWindow()))) {
                    string pair=req.Length==14 ? Encoding.UTF8.GetString(Convert.FromBase64String(req.Substring(6))) : "";
                    alt=pending(pair);
                    if(!test&&!Owner(GetForegroundWindow())){Pause();alt="away";}
                }
                Console.WriteLine(alt);
                continue;
            }
            if(req=="clear"){Pause();Console.WriteLine("empty");continue;}
            if(req.Length==0||"zea".IndexOf(req[0])<0)return 2;
            int from=0,to=0,gapFrom=0,gapTo=0,highFrom=0,highTo=0;
            if(!test && req.Length!=1){
                var parts=req.Split('\t');
                if((parts.Length!=3 && parts.Length!=5 && parts.Length!=7)||parts[0].Length!=1||!int.TryParse(parts[1],out from)||
                   !int.TryParse(parts[2],out to)||from<0||from>=to||to>10000)return 2;
                if(parts.Length>=5 && (!int.TryParse(parts[3],out gapFrom)||!int.TryParse(parts[4],out gapTo)||
                   gapFrom>=gapTo||gapTo>=from||
                   !((gapFrom>=8300&&gapTo<=9000)||
                     (gapFrom>=7300&&gapTo<=8310&&gapTo-gapFrom<=650))))return 2;
                if(parts.Length==7 && (!int.TryParse(parts[5],out highFrom)||!int.TryParse(parts[6],out highTo)||
                    highFrom<7200 || highTo>7800 || highTo<=highFrom || highTo-highFrom>550 ||
                    highTo>=gapFrom || gapFrom<7850 || gapTo>8310 || from<9100))return 2;
            }
            if(test)Synthetic(req);
            else if(!Capture()){Pause();Console.WriteLine("away");continue;}
            string answer=Read(req[0],from,to,gapFrom,gapTo,highFrom,highTo);
            if(!test&&!Owner(GetForegroundWindow())){Pause();answer="away";}
            Console.WriteLine(answer);
        }
        return 0;
    }
    [MTAThread]
    static int Main(string[] args) {
        Console.OutputEncoding=new UTF8Encoding(false);
        try{
            SetProcessDpiAwarenessContext(new IntPtr(-4));
            using(var reader=new CaptionReader())return reader.Run(args);
        }catch(Exception e){
            Console.Error.WriteLine(e.GetType().Name+" "+e.HResult);
            return 1;
        }
    }
}
