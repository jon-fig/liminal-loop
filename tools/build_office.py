"""Rebuild the original 32 px atlas and initial Tiled map (requires Pillow)."""
import json
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1] / "src/liminal_loop/assets"
atlas = Image.new("RGBA", (8 * 32, 3 * 32))
names = []

def tile(name, painter):
    im = Image.new("RGBA", (32, 32))
    painter(ImageDraw.Draw(im))
    idx = len(names)
    names.append(name)
    atlas.paste(im, ((idx % 8) * 32, (idx // 8) * 32))

def draw(name):
    def paint(d):
        r, l, e = d.rectangle, d.line, d.ellipse
        def label(x, y, s, color):
            d.text((x, y), s, fill=color, font=ImageFont.load_default(size=9))
        ink = "#263637"
        if name in ("carpet", "carpet2", "hall", "terrazzo"):
            base, weave = {"carpet":("#65736b","#718076"),"carpet2":("#68766e","#748379"),
                           "hall":("#a29e87","#b2ac93"), "terrazzo":("#8c938b","#9ea497")}[name]
            r((0,0,31,31),fill=base)
            for y in range(2,32,5):
                for x in range(y%7,32,9):
                    l((x,y,x+2,y),fill=weave)
            l((0,31,31,31),fill=weave)
        elif name == "partition":
            r((0,0,31,31),fill="#5e7168")
            r((5,0,26,31),fill="#899587")
            l((4,0,4,31),fill="#bcc0a8")
            l((27,0,27,31),fill="#3b4e46")
        elif name == "bench":
            r((1,10,30,25),fill=ink)
            r((2,7,29,19),fill="#8b7560")
            r((4,8,27,13),fill="#739083")
            r((4,16,27,20),fill="#566e67")
            for x in (3,27): r((x,23,x+1,28),fill="#645d4d")
        elif name == "runner":
            r((0,0,31,31),fill="#607878")
            for x in (2,5,26,29): l((x,0,x,31),fill="#a9ad91")
            for y in (6,22): l((14,y,16,y+2,18,y),fill="#83918a")
        elif name in ("wall","light","board","sign","terminal","painting"):
            r((0,0,31,31),fill="#434f4b"); r((0,4,31,24),fill="#969f8f")
            r((0,15,31,23),fill="#65776c"); l((0,14,31,14),fill="#c6c5aa")
            r((0,26,31,28),fill="#364743")
            if name=="light":
                r((3,6,28,11),fill=ink); r((5,7,26,9),fill="#fff1bf")
            if name=="board":
                r((2,5,29,22),fill="#644c3c"); r((4,7,27,20),fill="#ab9877")
                r((10,7,21,20),fill="#e1dec5")
                for y in (10,12,15,17): l((12,y,19,y),fill="#888e7a")
            if name=="painting":
                r((1,2,30,25),fill="#584535"); r((2,3,29,24),outline="#d2b37c")
                r((4,5,27,21),fill="#a8c4b2"); r((4,15,27,21),fill="#789164")
                r((16,10,18,19),fill="#76583e"); e((10,5,23,13),fill="#486b53")
                l((18,10,16,12,19,14,17,16),fill="#debf68")
                for x in (8,23):
                    e((x,13,x+2,15),fill="#e2b68d"); l((x+1,16,x+1,19),fill="#ae805e",width=2)
            if name=="sign":
                r((2,6,29,18),fill="#355a56"); label(7,6,"B  >", "#f1e9cb")
            if name=="terminal":
                r((2,2,29,26),fill=ink); r((4,4,27,18),fill="#87c7a7")
                r((6,6,25,16),fill="#284e49")
                for x in (8,11,16,20,23): l((x,13,x+1,13),fill="#e4d5a6")
                for x in range(6,27,4): r((x,21,x+1,23),fill="#c5c5a6")
        elif name=="desk":
            r((1,8,30,28),fill=ink); r((0,6,31,24),fill="#b59775")
            l((1,7,30,7),fill="#d7bc91"); r((7,2,23,15),fill="#464e46")
            r((9,4,21,12),fill="#89aa98"); l((10,6,18,6),fill="#c1d3b3")
            r((12,15,19,17),fill=ink); r((9,19,22,22),fill="#ded8bd")
            l((10,20,20,20),fill="#8b9181")
        elif name=="chair":
            l((15,20,15,28),fill=ink,width=3); l((7,28,24,28),fill=ink,width=2)
            r((7,8,24,21),fill=ink); r((9,9,22,18),fill="#4d7271")
            r((6,18,25,24),fill="#385859")
        elif name in ("file","printer","books"):
            r((2,4,29,29),fill=ink); r((3,2,28,25),fill="#98a296")
            if name=="file":
                for y in (6,16):
                    r((5,y,26,y+7),outline="#5e7168"); r((12,y+2,18,y+3),fill="#dcdac4")
            if name=="books":
                for y in (4,15):
                    for i,c in enumerate(["#8f5944","#6e7972","#b69e69","#47686a","#926957"]):
                        r((4+i*5,y,7+i*5,y+8),fill=c)
                    l((3,y+9,28,y+9),fill="#5c493b")
            if name=="printer":
                r((5,1,26,11),fill="#4c5d57"); r((8,0,22,7),fill="#ebead9")
                r((7,16,24,21),fill=ink); r((21,12,25,14),fill="#94cbac")
        elif name=="plant":
            r((10,19,22,29),fill="#986c52")
            for x,y,c in [(3,9,"#3d6150"),(14,4,"#48755c"),(8,1,"#638469"),(15,12,"#55795b"),(5,15,"#729272")]:
                e((x,y,x+12,y+8),fill=c); l((x+3,y+3,16,21),fill="#486952")
        elif name=="bin":
            e((9,10,23,26),fill="#525e55"); e((8,9,24,17),fill="#889386"); e((10,11,22,15),fill=ink)
        elif name.startswith("door"):
            r((0,0,31,31),fill="#354440")
            if name=="door_open": r((5,0,26,31),fill="#92998e"); r((3,1,7,30),fill="#886e50")
            else:
                r((3,1,28,29),fill="#977859"); r((6,3,25,27),outline="#b09775")
                r((10,6,21,14),fill="#344745"); r((12,8,19,12),fill="#a1b6aa")
                r((23,18,26,20),fill="#e2c89a")
                r((0,5,2,9),fill="#ef9b73" if name=="door_locked" else "#eed485")
        elif name=="collision": r((0,0,31,31),fill="#c15f65")
    tile(name, paint)

for n in "carpet carpet2 hall terrazzo wall light board sign desk painting chair file printer books plant bin door_locked door_closed door_open collision partition bench runner terminal".split(): draw(n)
atlas.save(ROOT/"tilesets/office.png")
def save(path, data): path.write_text(json.dumps(data,indent=2)+"\n")
tiles = [dict(id=i, type=n) for i, n in enumerate(names)]
for entry in tiles:
    if entry["type"] in {"file", "books"}:
        entry["properties"] = [dict(name="blocks_sight", type="bool", value=True)]
save(ROOT/"tilesets/office.tsj", dict(type="tileset",version="1.10",tiledversion="1.10.2",name="Registry",tilewidth=32,tileheight=32,tilecount=24,columns=8,spacing=0,margin=0,image="office.png",imagewidth=256,imageheight=96,tiles=tiles))
W,H=40,22
layers={}
def put(layer,x,y,name):
    layers.setdefault(layer,[0]*(W*H))[y*W+x]=names.index(name)+1
walk={}
def room(x1,y1,x2,y2,floor):
    for y in range(y1,y2+1):
        for x in range(x1,x2+1): walk[x,y]=floor
room(2,9,17,19,"carpet"); room(18,13,23,15,"hall"); room(21,6,23,15,"hall")
room(24,6,27,8,"hall"); room(28,4,37,13,"terrazzo")
for x in (30,35): room(x,1,x,3,"terrazzo")
for (x,y),f in walk.items():
    put("Floors",x,y,"carpet2" if f=="carpet" and (x+y)%2 else f)
    for a in (-1,0,1):
        for b in (-1,0,1):
            if (x+a,y+b) not in walk:
                put("Walls",x+a,y+b,"wall"); put("Collision",x+a,y+b,"collision")
for y in range(1,H-1):
    for x in range(1,W-1):
        if (x,y) not in walk and ((x-1,y) in walk or (x+1,y) in walk):
            put("Walls",x,y,"partition")
for x in (30,35):
    for y in range(4,10):
        put("Floors",x,y,"runner")
for x,y,n in [(4,8,"light"),(9,8,"painting"),(14,8,"light"),(22,5,"board"),(32,3,"terminal"),(18,12,"sign")]: put("Walls",x,y,n)
def prop(x,y,n):
    put("Furniture",x,y,n); put("Collision",x,y,"collision")
for x,y in [(5,12),(10,12),(5,16),(10,16)]:
    prop(x,y,"desk"); prop(x,y+1,"chair")
for x,y,n in [(2,9,"plant"),(3,9,"books"),(4,9,"books"),(12,9,"file"),(13,9,"file"),(16,10,"printer"),(17,10,"bin"),(2,18,"file"),(16,19,"plant"),(28,4,"plant"),(37,4,"plant"),(37,13,"books"),(30,13,"bench"),(31,13,"bench"),(34,13,"bench"),(35,13,"bench"),(32,13,"plant")]: prop(x,y,n)
objects=[]
def obj(id,kind,x,y,gid=None,door=None):
    o=dict(id=len(objects)+1,name=id,type=kind,x=x*32,y=(y+bool(gid))*32,width=32,height=32,rotation=0,visible=True)
    if gid:o["gid"]=names.index(gid)+1
    if door:o["properties"]=[dict(name="door",type="string",value=door)]
    objects.append(o)
for id,x,y in [("jay",7,14),("mark",8,14),("stan",9,14)]: obj(id,"spawn",x,y)
obj("release_record","document",16,10)
obj("eden_painting","painting",9,8)
obj("metal_wings","document",22,5)
obj("hangman_terminal","terminal",32,3)
for id,x in [("left",30),("right",35)]: obj(id,"door",x,3,"door_locked")
for door,x in [("left",30),("right",35)]: obj(door+"_exit","exit",x,2,door=door)
obj("west_threshold","passage",18,14)
obj("east_threshold","passage",27,7)
regions = []
for name, x, y, w, h in [
    ("starting_office",2,9,16,11), ("corridor",18,13,6,3),
    ("corridor",21,6,3,7), ("corridor",24,6,4,3), ("exit_lobby",28,4,10,10),
    ("west_passage",30,1,1,3), ("east_passage",35,1,1,3)
]:
    regions.append(dict(id=len(objects)+len(regions)+1, name=name, type="room",
                        x=x*32, y=y*32, width=w*32, height=h*32, rotation=0, visible=True))
out=[]
for n in ["Floors","Walls","Furniture","Collision"]:
    out.append(dict(id=len(out)+1,name=n,type="tilelayer",width=W,height=H,x=0,y=0,visible=n!="Collision",opacity=1,data=layers[n]))
out.append(dict(id=6,name="Rooms",type="objectgroup",draworder="topdown",x=0,y=0,visible=False,opacity=1,objects=regions))
out.append(dict(id=5,name="Objects",type="objectgroup",draworder="topdown",x=0,y=0,visible=True,opacity=1,objects=objects))
save(ROOT/"maps/office.tmj",dict(type="map",version="1.10",tiledversion="1.10.2",orientation="orthogonal",renderorder="right-down",width=W,height=H,tilewidth=32,tileheight=32,infinite=False,nextlayerid=7,nextobjectid=len(objects)+len(regions)+1,layers=out,tilesets=[dict(firstgid=1,source="../tilesets/office.tsj")]))
