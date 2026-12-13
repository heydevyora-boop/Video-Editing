import json, sys
W = json.load(open(sys.argv[1]))
out = sys.argv[2]
idx = {}
for i, w in enumerate(W):
    idx.setdefault(w["word"].strip(".,?").lower(), []).append(i)

def span(a, b):
    """words[a..b] inclusive -> list of {w,s,e}"""
    return [{"w": W[i]["word"], "s": W[i]["start"], "e": W[i]["end"]} for i in range(a, b + 1)]

# display overrides: what is SHOWN for a spoken word (same meaning, caption convention)
DISP = {30: "60,000", 31: "SQ", 32: "FT", 35: "25+"}
DROP = {36}   # "plus" is folded into the glyph 25+
def line(a, b, tier, drop=()):
    ws = []
    for i in range(a, b + 1):
        if i in drop or i in DROP: continue
        t = DISP.get(i, W[i]["word"]).strip(".,?")
        ws.append({"w": t, "s": W[i]["start"], "e": W[i]["end"]})
    return {"tier": tier, "words": ws}

B = [
 # id, start, end, zone-y, align, style, lines
 {"id":"b1","s":0.44,"e":1.62,"y":0.150,"align":"center","style":"pop",
  "lines":[line(0,1,"mid")]},
 {"id":"b2","s":1.64,"e":3.16,"y":0.150,"align":"center","style":"pop",
  "lines":[line(2,4,"small"), line(5,5,"hero")]},
 {"id":"b3","s":3.26,"e":6.52,"y":0.600,"align":"center","style":"highlight",
  "lines":[line(6,12,"list")]},
 {"id":"b4","s":7.16,"e":8.34,"y":0.150,"align":"center","style":"pop",
  "lines":[line(13,14,"small"), line(15,15,"brand")]},
 {"id":"b5","s":8.36,"e":10.968,"y":0.150,"align":"center","style":"pop",
  "lines":[line(16,17,"small"), line(18,20,"hero")]},
 {"id":"b6","s":10.968,"e":15.05,"y":0.560,"align":"left","style":"highlight",
  "lines":[line(21,25,"list"), line(26,27,"small")]},
 {"id":"b7","s":15.66,"e":18.44,"y":0.700,"align":"center","style":"pop",
  "lines":[line(28,29,"small"), line(30,32,"hero"), line(33,33,"small")]},
 {"id":"b8","s":18.46,"e":20.84,"y":0.600,"align":"right","style":"pop",
  "lines":[line(34,34,"small"), line(35,37,"hero"), line(38,39,"small")]},
]
# sanity: beats must not overlap, and every word must appear exactly once
used = []
for b in B:
    for L in b["lines"]:
        for w in L["words"]:
            used.append(w["w"])
print("words in beats: %d  (spoken %d, %d folded into a glyph)" % (len(used), len(W), len(DROP)))
for i in range(1, len(B)):
    if B[i]["s"] < B[i-1]["e"]:
        print("!! overlap %s(%0.2f) < %s(%.2f)" % (B[i]["id"], B[i]["s"], B[i-1]["id"], B[i-1]["e"]))
for b in B:
    first = min(w["s"] for L in b["lines"] for w in L["words"])
    last  = max(w["e"] for L in b["lines"] for w in L["words"])
    if b["s"] > first + 1e-6 or b["e"] < last - 1e-6:
        print("!! %s does not contain its words (%.2f-%.2f vs %.2f-%.2f)" % (b["id"], b["s"], b["e"], first, last))
    print("  %-3s %5.2f-%5.2f  %-6s %-6s %-9s  %s" % (b["id"], b["s"], b["e"], b["align"],
          "y=%.2f" % b["y"], b["style"], " / ".join(" ".join(w["w"] for w in L["words"]) for L in b["lines"])))
json.dump({"fps":30,"w":1080,"h":1920,"beats":B}, open(out,"w"), indent=1)
