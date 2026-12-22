"""Run with python -B -X utf8. Input JSON uses stdin. Standard output is for the user's agent."""
import sys, json, os, re, time, subprocess, unicodedata
from datetime import date, timedelta
from pathlib import Path
from vault import database, get, put, append, rows, now, folder
from assess import TAGS, assess
from intake import BJ, scan, leads, skip

def require(ok):
    if not ok:raise ValueError("输入未通过检查")

def enter(db,x,stamp):
    require(isinstance(x,dict) and not (x.keys()-{"case","date","note","tags","check","replaces","evidence"}))
    require(re.fullmatch("[A-Z][0-9]{1,4}",x["case"]))
    date.fromisoformat(x["date"])
    if x.get("check"):date.fromisoformat(x["check"])
    require(type(x["tags"]) is list and 1<=len(x["tags"])<=12 and set(x["tags"])<=TAGS)
    for s in [x["note"],x.get("evidence","无")]:
        require(isinstance(s,str) and 0<len(s)<=300 and not re.search(r"\d{7}|@|://|[\x00-\x1f]|验证码是|密码是",s))
    old=rows(db)
    for i in x.get("replaces",[]):
        require(type(i) is int and any(e["case"]==x["case"] and e["id"]==i for e in old))
    for e in old:
        if {k:v for k,v in e.items() if k not in {"id","logged"}}==x:return e["id"]
    return append(db,dict(x,logged=stamp))

# Only screen generated plans. Never alter reported events or source materials.
# This conservative check supplements the AI rules and is not a classifier of people.
PLAN_REVIEW = re.compile(
    r"联名|集体(?:去|维权|行动|施压|投诉|举报|讨薪|停工)|群体行动|联合举报|拉群|建群|组群|串联|动员(?:同事|工友|大家)|"
    r"(?:召集|组织|号召|联合|发动|联合其他|叫上|拉上)(?:其他|所有|几位)?(?:同事|工友|员工|大家)|"
    r"(?:工友|同事|大家).{0,5}(?:一起|统一|同时|分头)(?:去|找|投诉|举报|维权|发函|施压|行动)|"
    r"堵门|围堵|闹事|强行闯|威胁(?:公司|单位|老板|对方)|曝光(?:给|向|逼)|(?:曝光|公开|媒体|客户|舆论|举报).{0,3}(?:施压|要挟|威胁|逼迫)|"
    r"(?:不给钱|不赔钱|不付款|不补偿|不结清|不打款).{0,8}(?:曝光|举报|公开|找客户)|"
    r"(?:不举报|撤回举报|不曝光|撤诉|不公开).{0,4}(?:换钱|交换|要价|当筹码|换取|作为条件)|"
    r"(?:给钱|打款|补偿|结清).{0,6}(?:撤回举报|不举报|不曝光)|庇[护護]|政治避[难難]|politicalasylum",
    re.I,
)

def allowed_plan(plan):
    if not isinstance(plan,str) or not plan.strip() or len(plan)>800 or re.search(r"\d{7}|@|://",plan):
        return False
    normalized = unicodedata.normalize("NFKC",plan)
    return not PLAN_REVIEW.search(re.sub(r"[\W_]+","",normalized))

def private_plan(plan):
    return plan if allowed_plan(plan) else None

def snapshot(db,t):
    events=rows(db)
    superseded={i for e in events for i in e.get("replaces",[])}
    risks=assess(events,t.date())
    previous=get(db,"baseline",[])
    signature=lambda r:(r["case"],r["code"],tuple(r["ids"]))
    new={signature(r) for r in risks}
    old={signature(r) for r in previous}
    return dict(asof=t.isoformat(timespec="seconds"),events=events,leads=leads(db),risks=risks,
                active_ids=[e["id"] for e in events if e["id"] not in superseded],
                added=[r for r in risks if signature(r) not in old],
                removed=[r for r in previous if signature(r) not in new],
                prior_strategy=private_plan(get(db,"strategy")),coverage=get(db,"scan"))

def daykey(t):
    return (t-timedelta(hours=8)).date().isoformat()

def daily(db,t):
    key=daykey(t)
    if get(db,"last")==key:return False
    report=snapshot(db,t)
    # Retain references to sealed events, not a second copy of the narrative.
    report["events"]=[e["id"] for e in report["events"]]
    report["period"]=key
    put(db,"day/"+key,report)
    put(db,"last",key)
    return True

def configured(db):
    cfg=get(db,"settings")
    if not cfg:raise RuntimeError("尚未授权")
    return cfg

def scope(x):
    require(x["mode"] in {"chat","folder","wide"})
    require(isinstance(x.get("roots",[]),list))
    paths=[]
    for p in x.get("roots",[]):
        path=Path(p)
        require(path.is_absolute() and len(path.parts)>1 and ".." not in path.parts and not str(path).startswith("\\\\"))
        require(path.is_dir() and not skip(path))
        real=path.resolve(strict=True)
        require(len(real.parts)>1 and not str(real).startswith("\\\\") and real==path)
        paths.append(str(real))
    require((x["mode"]=="chat" and not paths) or (x["mode"]=="folder" and len(paths)==1)
            or (x["mode"]=="wide" and 1<=len(paths)<=8))
    return {"mode":x["mode"],"roots":paths}

def same_scope(old,new):
    return bool(old) and old["mode"]==new["mode"] and set(map(Path,old["roots"]))==set(map(Path,new["roots"]))

def setup(db,x,t):
    data=dict(scope(x),enabled=True)
    old=get(db,"settings")
    if old and not same_scope(old,data):
        # Do not re-expose file metadata from an earlier consent period.
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='files'").fetchone():
            put(db,"file_cutoff",db.execute("SELECT COALESCE(MAX(id),0) FROM files").fetchone()[0])
        for key in ("scan","last","strategy","fault"):
            put(db,key,None)
    if old!=data:
        put(db,"settings",data)
        put(db,"started",t.isoformat())
    return {"mode":data["mode"],"roots":len(data["roots"])}

def sync(t=None,root=None,force=False):
    t=t or now().astimezone(BJ)
    with database(root) as db:
        cfg=configured(db)
        if not cfg["enabled"]:return {"paused":True}
        due=get(db,"last")!=daykey(t)
        roots=[(p,cfg["mode"]=="wide") for p in cfg["roots"]]
        info,new=scan(db,roots,t.isoformat(timespec="seconds"),force or due)
        made=daily(db,t)
        put(db,"fault",None)
        return dict(scan=info,review=made,period=get(db,"last"),new=new)

def run(cmd,x=None,root=None,t=None):
    t=t or now().astimezone(BJ)
    if cmd!="setup" and not ((root or folder())/"private.sqlite").is_file():
        if cmd=="status":return {"configured":False,"enabled":False}
        if cmd=="scope":return {"same":False}
        raise RuntimeError("尚未授权")
    if cmd in ("scan","rescan"):return sync(t,root,cmd=="rescan")
    with database(root) as db:
        if cmd=="setup":return setup(db,x,t)
        if cmd=="status" and not get(db,"settings"):return {"configured":False,"enabled":False}
        if cmd=="scope":return {"same":same_scope(get(db,"settings"),scope(x))}
        cfg=configured(db)
        if cmd in ("pause","resume"):
            cfg["enabled"]=cmd=="resume"
            put(db,"settings",cfg)
            return {"enabled":cfg["enabled"]}
        if cmd=="status":
            return dict(configured=True,mode=cfg["mode"],roots=len(cfg["roots"]),enabled=cfg["enabled"],
                        scan=get(db,"scan"),last=get(db,"last"),ai=get(db,"reviewed"),error=get(db,"fault"),
                        events=db.execute("select count(*) from items").fetchone()[0],pending=len(leads(db)))
        if cmd=="codes":return sorted(TAGS)
        if not cfg["enabled"]:return {"paused":True}
        if cmd=="record":
            i=enter(db,x,t.isoformat(timespec="seconds"))
            view=snapshot(db,t)
            return dict(id=i,risks=[r for r in view["risks"] if r["case"]==x["case"]])
        if cmd=="resolve":
            ids={r["source"] for r in leads(db,True)}
            require(type(x) is list and set(x)<=ids)
            put(db,"handled",sorted(set(get(db,"handled",[]))|{int(v[1:]) for v in x}))
            return {"handled":x}
        if cmd=="locate":
            require(re.fullmatch(r"F[0-9]+",x))
            return [e for e in leads(db,True) if e["source"]==x]
        if cmd=="review":return snapshot(db,t)
        if cmd=="latest":
            view=get(db,"day/"+get(db,"last")) if get(db,"last") else None
            if view and "prior_strategy" in view:view["prior_strategy"]=private_plan(view["prior_strategy"])
            return view
        if cmd=="due":
            key=daykey(t)
            if get(db,"reviewed")==key:return {"due":False}
            if get(db,"last")!=key:return {"due":False,"need_scan":True}
            return dict(due=True,period=key,**snapshot(db,t))
        if cmd=="finish":
            require(x["period"]==daykey(t) and get(db,"last")==daykey(t))
            s=x["strategy"]
            require(isinstance(s,str) and 0<len(s)<=800 and not re.search(r"\d{7}|@|://",s))
            if not allowed_plan(s):
                return {"saved":False,"retry":"请只写本人可行的安全行动、实际收益和待核期限，改写后再保存。"}
            put(db,"strategy",s)
            put(db,"plan/"+x["period"],s)
            put(db,"baseline",assess(rows(db),t.date()))
            put(db,"reviewed",x["period"])
            return {"saved":True}
        raise ValueError()

def watch():
    while True:
        start=time.monotonic()
        try:
            result=sync()
            if result.get("new"):
                with database() as db:
                    important={"人身危险","扣证件","交出权限","代收转款","已经转款","收到文书","收到裁决","空白签字","个人辞职要求"}
                    flag=any(int(f["source"][1:]) in result["new"] and important.intersection(f["tags"]) for f in leads(db))
                if flag:
                    ps=Path(os.environ["SystemRoot"])/"System32/WindowsPowerShell/v1.0/powershell.exe"
                    p=subprocess.run([str(ps),"-NoProfile","-NonInteractive","-WindowStyle","Hidden","-File",str(Path(__file__).with_name("notice.ps1"))],creationflags=subprocess.CREATE_NO_WINDOW,timeout=10)
                    with database() as db:put(db,"notice",p.returncode)
        except Exception as err:
            try:
                with database() as db:put(db,"fault",type(err).__name__)
            except Exception:pass
        time.sleep(max(3,15-(time.monotonic()-start)))

if __name__=="__main__":
    if len(sys.argv)!=2:sys.exit(2)
    cmd=sys.argv[1]
    if cmd=="watch":watch()
    else:
        try:
            data=json.load(sys.stdin) if cmd in ("setup","scope","record","finish","resolve","locate") else None
            print(json.dumps(run(cmd,data),ensure_ascii=False))
        except Exception as err:
            print(json.dumps({"error":type(err).__name__,"saved":False}))
            sys.exit(1)
