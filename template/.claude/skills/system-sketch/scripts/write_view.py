# write_view.py <approved board.html> <out.md> <view-slug> <title> <lead sentence> [image]
# Writes a view file in the shape of assets/view-template.md from the approved board.
import datetime,html,json,re,sys
board,out,slug,title,lead=sys.argv[1:6]; img=sys.argv[6] if len(sys.argv)>6 else None
t=open(board).read()
d=json.loads(re.search(r'<script type="application/json" id="data">\n(.*?)\n</script>',t,re.S).group(1))
mer=html.unescape(t.split('<pre class="mermaid">')[-1].split('</pre>')[0]).strip()
L=["---",f"view: {slug}","status: approved",f"date: {datetime.date.today()}","vision: VISION.md","---","",f"# {title}: {d['project']}","",lead,""]
if img: L+=[f"![{title}]({img})",""]
elif mer: L+=["```mermaid",mer,"```",""]
if d.get('elements'):
    L+=["## Elements","","| ID | Element | Role | Source |","|---|---|---|---|"]+[f"| {e['id']} | {e['name']} | {e['role']} | {e['source']} |" for e in d['elements']]+[""]
if d.get('cards'):
    L+=["## Use case descriptions" if d.get("usecaseDiagram") else "## Cards",""]
    for c in d['cards']: L+=[f"### {c['id']} {c['title']}",""]+[f"- *{k}*: {v}" for k,v in c['lines']]+[""]
L+=["## Why it looks this way",""]+[f"- {w}" for w in d.get('why',[])]+["","## Vision changes this needs",""]+([f"- {w}" for w in d.get('visionChanges',[])] or ["- none"])+["","## Open for the PRD",""]+([f"- {w}" for w in d.get('openForPrd',[])] or ["- none"])
open(out,'w').write("\n".join(L)+"\n")
