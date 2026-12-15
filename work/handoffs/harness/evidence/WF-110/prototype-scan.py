import base64,json,re,sys,os,glob
sys.path.insert(0,'<repo>')
from bench import scrub
FORMATS=re.compile(rb"sk-ant-[A-Za-z0-9_-]{20,}|\bgh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,}|\bsk-(?:proj-)?[A-Za-z0-9_-]{32,}|\bAKIA[A-Z0-9]{16}\b|-----BEGIN [A-Z ]*PRIVATE KEY-----")
B64=re.compile(rb"[A-Za-z0-9+/_-]{16,}")
def views(data):
    yield data
    plain=data.replace(b"\0",b"").replace(b"\\u0000",b"").replace(b"\\/",b"/")
    joined=re.sub(rb"\\[nrt]|\s",b"",plain)
    yield plain; yield joined
    for v in (plain,joined):
        for m in B64.finditer(v):
            s=m.group().replace(b"-",b"+").replace(b"_",b"/")
            for o in range(4):
                t=s[o:]; t=t[:len(t)//4*4]
                if t: 
                    d=base64.b64decode(t); yield d.replace(b"\0",b"")
def scan(data,secrets,home,user):
    hits=set()
    word=re.compile(rb"(?<![A-Za-z0-9])"+re.escape(user.encode())+rb"(?![A-Za-z0-9])",re.I)
    for i,v in enumerate(views(data)):
        if any(s.encode() in v for s in secrets): hits.add("token value")
        if FORMATS.search(v): hits.add("token format")
        if home.encode() in v: hits.add("home path")
        if i<2 and word.search(v): hits.add("username")
    return hits
T="oauth-VALUE-11aa22bb33cc"; F="sk-ant-"+"Ab3_"*8; H="/home/someone"; U="someone"
b=lambda s:base64.b64encode(s).decode()
cases={"raw":T,"base64":b(T.encode()),"base64 shifted":b(b"xy"+T.encode()),"base64 wrapped":"\n".join(re.findall("..",b(T.encode()))),
"utf16":None,"split over lines":T[:10]+"\n"+T[10:],"split, json":json.dumps(T[:10]+"\n  "+T[10:]),"format":F,"format b64":b(F.encode()),"format split":F[:15]+"\n"+F[15:],
"home":"in "+H+"/x","home json":(H+"/x").replace("/","\\/"),"home b64":b(H.encode()),"user":"by someone.","user path":"/mnt/c/Users/Someone/x","utf16 home":None}
for k,v in cases.items():
    d=v.encode() if v else (T if k=="utf16" else H).encode("utf-16")
    print(f"{k:18}",scan(b"lead "+d+b" tail" if v else d,[T],H,U) or "MISSED")
print("clean word:",scan(b"someones awesome, handsomeone",[T],H,U) or "none")
print("-- past runs")
tok=[open(os.path.expanduser("~/.config/workflow-bench/oauth-token")).read().strip()]
for p in sorted(glob.glob('<repo>/bench/results/*/report.md')+glob.glob('<repo>/bench/results/*/[ab]/records.jsonl')):
    print(p.split('results/')[1], scan(open(p,'rb').read(),tok,os.path.expanduser("~"),os.environ.get("USER")) or "clean")
