import subprocess,tempfile,sys
sys.path.insert(0,"tests")
d=tempfile.mkdtemp()
import pathlib
from bench_ab_support import GIT, INSTALL_OK
r=pathlib.Path(d)/"repo"; r.mkdir()
subprocess.run(["git","init","-q","-b","base",str(r)],check=True)
(r/"install.py").write_text(INSTALL_OK)
def g(*a):
    p=subprocess.run(GIT+["-C",str(r),*a],capture_output=True,text=True); print(a,p.returncode,p.stderr.strip()); 
g("add","-A");g("commit","-qm","base");g("switch","-qc","head");g("switch","-qc","badinstall")
