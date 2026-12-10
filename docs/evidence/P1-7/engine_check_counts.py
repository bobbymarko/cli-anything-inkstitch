import json, subprocess, sys, tempfile, os
for svg in sys.argv[1:]:
    with tempfile.TemporaryDirectory() as t:
        p=os.path.join(t,'p.json')
        subprocess.run([sys.executable,'-m','cli_anything_inkstitch','document','open','--svg',svg,'--project',p],capture_output=True)
        r=subprocess.run([sys.executable,'-m','cli_anything_inkstitch','--json','export','file','--project',p,'--format','dst','--out',os.path.join(t,'x.dst')],capture_output=True,text=True)
        c=json.loads(r.stdout)['engine_check']
        names={}
        for i in c['issues']: names[i['name']]=names.get(i['name'],0)+1
        print(os.path.basename(os.path.dirname(svg)) or '', os.path.basename(svg), c['errors'], c['warnings'], names)
