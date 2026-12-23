"""V53 — cabeçalhos recortados dos 11 modelos aprovados em 04/12/2026.
Os exemplos de números, datas, rateios e placares nunca fazem parte dos assets.
"""
from pathlib import Path
import base64
import io
import unicodedata
import re
from PIL import Image, ImageDraw, ImageFont, ImageOps
from lottery_result_v18 import parse_lottery_result, team_name_without_code

ROOT = Path(__file__).resolve().parent / "assets" / "templates_aprovados" / "v53"
COLORS = {
    "megasena":(13,170,88), "quina":(24,117,245), "lotofacil":(180,34,210),
    "duplasena":(220,32,45), "lotomania":(245,119,16), "timemania":(37,155,41),
    "federal":(22,105,220), "diadesorte":(232,132,13), "supersete":(126,200,22),
    "maismilionaria":(148,55,214), "loteca":(221,35,36),
}
GOLD=(255,215,65)
WHITE=(250,252,255)

def slug(name):
    s=unicodedata.normalize("NFKD",str(name)).encode("ascii","ignore").decode().lower().replace("+","mais")
    s=re.sub("[^a-z0-9]","",s)
    return {"loteriafederal":"federal","milionaria":"maismilionaria"}.get(s,s)

def font(size):
    return ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",max(12,int(size)))

def label(draw, xy, value, width, size=60, fill=WHITE, anchor="mm"):
    value=str(value)
    while size>12 and draw.textlength(value,font=font(size))>width:
        size-=2
    draw.text(xy,value,font=font(size),fill=fill,anchor=anchor,stroke_width=1,stroke_fill=(4,7,12))

def panel(draw, box, color, radius=22):
    draw.rounded_rectangle(box,radius=radius,fill=tuple(max(7,int(v*.23)) for v in color),outline=GOLD,width=3)

def header(name):
    key=slug(name)
    if key not in COLORS:
        raise ValueError("Modalidade sem arte aprovada: "+str(name))
    path=ROOT/(key+".b64")
    return Image.open(io.BytesIO(base64.b64decode(path.read_text(),validate=True))).convert("RGB")

def result_card(data, size=(1280,720)):
    name=data.get("loteria") or ""
    key=slug(name); color=COLORS[key]
    W,H=size
    portrait=H>W
    # Render natively in a standard canvas, then scale without distortion.
    w,h=(1080,1920) if portrait else (1280,720)
    img=Image.new("RGB",(w,h))
    draw=ImageDraw.Draw(img)
    for y in range(h):
        fade=.24*(1-y/h)+.06
        draw.line((0,y,w,y),fill=tuple(max(5,int(c*fade)) for c in color))
    art=header(name)
    aw=w if portrait else 590
    ah=round(art.height*aw/art.width)
    art=art.resize((aw,ah),Image.Resampling.LANCZOS)
    img.paste(art,(0,0))
    draw=ImageDraw.Draw(img)
    if portrait:
        x1,x2=40,1040; top=ah+18
        panel(draw,(x1,top,x2,top+135),color)
        label(draw,(290,top+31),"CONCURSO",450,33)
        label(draw,(290,top+91),data.get("concurso",""),450,64,GOLD)
        label(draw,(790,top+31),"DATA DO SORTEIO",450,30)
        label(draw,(790,top+91),data.get("data",""),450,44)
        bounds=(x1,top+170,x2,1690)
    else:
        panel(draw,(28,ah+25,565,ah+165),color)
        label(draw,(296,ah+58),"CONCURSO",495,33)
        label(draw,(296,ah+117),data.get("concurso",""),495,67,GOLD)
        panel(draw,(28,ah+185,565,ah+275),color)
        label(draw,(296,ah+230),data.get("data",""),490,48)
        label(draw,(296,660),"PORTAL SIMONSPORTS",530,28,GOLD)
        bounds=(605,35,1250,685)
    x1,y1,x2,y2=bounds; cx=(x1+x2)//2
    panel(draw,bounds,color)
    raw=data.get("numeros") or data.get("resultado") or data.get("descricao") or data.get("Descrição") or ""
    parsed=parse_lottery_result(str(name),raw)
    def grid(nums, top, bottom, columns):
        if not nums:return
        rows=(len(nums)+columns-1)//columns
        cellw=(x2-x1-38)/columns; cellh=(bottom-top)/rows
        rad=int(min(cellw*(.41 if portrait else .46),cellh*(.40 if portrait else .44)))
        for n,value in enumerate(nums):
            row,col=divmod(n,columns); count=min(columns,len(nums)-row*columns)
            xx=cx+(col-(count-1)/2)*cellw; yy=top+(row+.5)*cellh
            draw.ellipse((xx-rad,yy-rad,xx+rad,yy+rad),fill=color,outline=GOLD,width=4)
            draw.ellipse((xx-rad+7,yy-rad+7,xx+rad-7,yy+rad-7),outline=WHITE,width=2)
            label(draw,(xx,yy),str(value).zfill(2),rad*1.7,int(rad*(.95 if portrait else 1.20)))
    if parsed.loteca_games:
        label(draw,(cx,y1+36),"JOGO • PLACAR • RESULTADO",x2-x1-30,32,GOLD)
        step=(y2-y1-65)/len(parsed.loteca_games)
        for i,g in enumerate(parsed.loteca_games):
            yy=y1+62+(i+.5)*step
            draw.rounded_rectangle((x1+12,yy-step*.43,x2-12,yy+step*.43),radius=8,fill=(244,244,244))
            left=team_name_without_code(g.home); right=team_name_without_code(g.away)
            # Placares e equipes estão sempre nos mesmos campos, na ordem mandante/visitante.
            def black(x,v,maxw):
                sz=int(min(32,step*.66))
                while sz>12 and draw.textlength(str(v),font=font(sz))>maxw:sz-=2
                draw.text((x,yy),str(v),font=font(sz),fill=(22,22,22),anchor="mm")
            width=x2-x1
            black(x1+width*.06,f"{g.index:02d}",width*.10)
            black(x1+width*.28,left,width*.32)
            black(x1+width*.51,f"{g.home_score} X {g.away_score}",width*.19)
            black(x1+width*.74,right,width*.30)
            black(x1+width*.94,"X" if g.home_score==g.away_score else ("1" if g.home_score>g.away_score else "2"),width*.10)
    elif key=="federal":
        label(draw,(cx,y1+45),"RESULTADO DO SORTEIO",x2-x1-30,35,GOLD)
        nums=parsed.main_numbers
        step=(y2-y1-100)/max(5,len(nums))
        for i,n in enumerate(nums):
            yy=y1+86+(i+.5)*step
            label(draw,(x1+(x2-x1)*.22,yy),f"{i+1}º PRÊMIO",(x2-x1)*.39,36,GOLD)
            label(draw,(x1+(x2-x1)*.72,yy),str(n).zfill(5),(x2-x1)*.48,64)
    elif parsed.second_draw_numbers:
        mid=(y1+y2)//2
        label(draw,(cx,y1+45),"1º SORTEIO",x2-x1-30,38,GOLD)
        grid(parsed.main_numbers,y1+80,mid-12,3 if not portrait else 6)
        label(draw,(cx,mid+39),"2º SORTEIO",x2-x1-30,38,GOLD)
        grid(parsed.second_draw_numbers,mid+76,y2-15,3 if not portrait else 6)
    else:
        label(draw,(cx,y1+45),"COLUNAS SORTEADAS" if key=="supersete" else "NÚMEROS SORTEADOS",x2-x1-30,40,GOLD)
        extra=""; nums=parsed.main_numbers
        if parsed.trevos: extra="TREVOS DA SORTE: "+"  •  ".join(parsed.trevos)
        elif parsed.team: extra="TIME DO CORAÇÃO: "+parsed.team
        elif parsed.lucky_month: extra="MÊS DA SORTE: "+parsed.lucky_month
        bottom=y2-150 if extra else y2-25
        cols=5 if len(nums)>10 else (7 if key=="supersete" else min(6,max(1,len(nums))))
        if not portrait and len(nums)>5 and len(nums)<=10: cols=4
        if key=="supersete":
            cols=7
            cellw=(x2-x1-38)/cols
            for i in range(min(7,len(nums))):label(draw,(cx+(i-3)*cellw,y1+105),f"{i+1}ª",cellw-5,24,GOLD)
        if nums:grid(nums,y1+(140 if key=="supersete" else 90),bottom,cols)
        else:label(draw,(cx,(y1+y2)//2),"AGUARDANDO RESULTADO",x2-x1-35,34,GOLD)
        if extra:label(draw,(cx,y2-72),extra,x2-x1-40,36,GOLD)
    if portrait:
        label(draw,(w//2,1790),"PORTAL SIMONSPORTS",w-100,46,GOLD)
        label(draw,(w//2,1855),"RESULTADOS DAS LOTERIAS CAIXA",w-110,31)
    return ImageOps.pad(img,size,method=Image.Resampling.LANCZOS,color=(5,9,15))

def cover(results,size):
    if not results:raise ValueError("Sem concursos")
    if len(results)==1:return result_card(results[0],size)
    # Consolidado: não apresenta uma modalidade como se fosse o conjunto inteiro.
    W,H=size; img=Image.new("RGB",size,(7,19,35));d=ImageDraw.Draw(img)
    label(d,(W//2,int(H*.10)),"RESULTADOS CONSOLIDADOS",W*.94,int(H*.065),GOLD)
    label(d,(W//2,int(H*.19))," • ".join(dict.fromkeys(str(r.get("data","")) for r in results)),W*.85,int(H*.055))
    cols=2 if H>W else 3; rows=(len(results)+cols-1)//cols
    cw=W/cols; ch=H*.70/rows
    for i,r in enumerate(results):
        a=header(r["loteria"]); a.thumbnail((int(cw*.92),int(ch*.72)),Image.Resampling.LANCZOS)
        x=int((i%cols+.5)*cw); y=int(H*.25+(i//cols)*ch)
        img.paste(a,(x-a.width//2,y))
        label(d,(x,y+a.height+int(ch*.12)),f"CONCURSO {r.get('concurso','')}",cw*.9,int(ch*.15),GOLD)
    return img
