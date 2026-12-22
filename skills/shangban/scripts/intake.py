"""Local-only, read-only intake. Classifier output is a lead, never a finding."""
from pathlib import Path
from collections import Counter,defaultdict
from datetime import datetime, timezone, timedelta
import re, os, json, hashlib, math, stat, zipfile, io
from xml.etree import ElementTree as ET
from functools import lru_cache
from vault import get,put,seal,unseal
from assess import TAGS

BJ=timezone(timedelta(hours=8))
TOPIC=re.compile(r"招聘|入职|离职|解聘|解雇|辞退|工资|薪资|欠薪|考勤|加班|劳动|劳务|仲裁|裁决书|解除合同|社保|录用|调岗|排班|打卡记录|试用期|用工|培训贷|人事通知|经济补偿|offer\b",re.I)
BLOCK=re.compile(r"密码|密钥|验证码|口令|备份|账号库|通讯录|客户名单|人员名册|花名册|病历|病例|backup|codex|chatgpt|archive|node_modules|appdata|wxwork|weflow|wechat|微信|qqfiles|wpsdrive|onedrive|github|private|secret|token|password",re.I)
TYPES={".txt",".md",".csv",".log",".docx",".xlsx",".pdf",".png",".jpeg",".jpg",".webp",".heic",".doc",".xls"}
# Only flag leads within the existing consented selection. Never infer
# an individual's confirmation, date, receipt or resolution from file contents.
WORK_SIGNAL = re.compile(r"除尘(?:器|设备|风机)?.{0,6}(?:停转|失效|故障|不工作)|(?:岗位|上班|车间|工位|开机|夜班).{0,9}(?:粉尘大|粉尘很大|全是灰|噪声刺耳|没有防护)|(?:防护罩|安全联锁|急停按钮).{0,5}(?:失效|损坏|被拆)|(?:疏散通道|消防通道|安全出口).{0,5}(?:被堵|堵塞|锁死)|(?:胶水|治具).{0,5}喷溅")
WORK_NEG = re.compile(r"没有出现|并无|未出现|不存在|未发现|未发生|已排除|已经解决|已恢复|已消除|无异常|已修好|自查模板|规章制度")
POS={
 "人身危险":r"不让(?:我|我们)?(?:离开|走|出去|回家)|限制人身自由|被关在|被人看守|锁了车门",
 "扣证件":r"扣(?:住|押|下).{0,6}(?:身份证|护照)|(?:身份证|护照).{0,5}(?:不还|扣着|扣了)",
 "代收转款":r"跑分|刷流水|代收.{0,7}(?:转账|货款|客户款)|收.{0,6}(?:款|钱|元|账).{0,5}(?:再转|转给|转出去)|个人卡.{0,6}过账",
 "工资卡":r"工资卡号|发工资.{0,6}卡号",
 "删记录":r"删(?:除|掉)?.{0,4}(?:聊天|记录)|清空聊天",
 "空白签字":r"签.{0,6}空白|先签.{0,9}(?:再填|以后填|后补|回头填)",
 "个人辞职要求":r"(要求|让|叫|逼).{0,8}(个人原因|自愿离职|辞职申请|辞职信)",
 "工资未付":r"欠薪|拖欠工资|工资.{0,5}(没发|未付|没给)",
 "停班":r"明天.{0,3}(不用来|别来)|取消.{0,4}排班",
 "收到裁决":r"收到.{0,8}裁决书",
 "要求付款":r"交.{0,3}(押金|保证金|服装费|入职费)",
 "放弃社保":r"自愿放弃.{0,4}(社保|社会保险)",
 "宣称结清":r"签.{0,8}(已结清|全部结清|再无争议)"
}
NEG=re.compile(r"不需要|无需|没(?:有)?让|从未|严禁|禁止|不要|不许|不能|没有要求|拒绝了|没收取|未收取|没有收取|不收|不涉及|并未|已澄清|防范|反诈|警方提醒|安全教育|如果|假如|案例|举例|演练|辟谣|不是让|并非")
def grams(s):
    s=re.sub(r"\W+","",s)
    return set(s[i:i+n] for n in (2,3) for i in range(len(s)-n+1))

@lru_cache(maxsize=1)
def corpus():
    entries=json.loads(Path(__file__).with_name("samples.json").read_text(encoding="utf-8-sig"))
    index=defaultdict(list)
    for i,(tag,text) in enumerate(entries):
        assert tag in TAGS
        for gram in grams(text):
            index[gram].append(i)
    weights={g:(1+math.log((1+len(entries))/(1+len(ids))))**2 for g,ids in index.items()}
    norms=Counter()
    for g,ids in index.items():
        for i in ids:norms[i]+=weights[g]
    return entries,index,weights,norms

def classify(text):
    entries,index,weights,norms=corpus()
    found=set()
    for raw in re.split(r"[。！？\n；]+",text)[:2500]:
        for j in range(0,len(raw),100):
            line=raw[j:j+125].strip()
            if len(line)<3:continue
            if NEG.search(line):
                chunks=re.split(r"但是|然而|可是|实际却|现在却|却要求|但|后来",line)
                if len(chunks)<2 or NEG.search(chunks[-1]):continue
                line=chunks[-1]
            hints={tag for tag,pattern in POS.items() if re.search(pattern,line)}
            if WORK_SIGNAL.search(line) and not WORK_NEG.search(line):
                hints.add("环境隐患")
            score=Counter()
            length=0
            for g in grams(line):
                length+=weights.get(g,12)
                for i in index.get(g,()):score[i]+=weights[g]
            if score:
                sims=sorted(((s/math.sqrt(norms[i]*length),entries[i][0]) for i,s in score.items()),reverse=True)
                val,tag=sims[0]
                if tag=="其他" and val>.47:continue
                if val>=.46 and tag!="其他" and not hints:
                    hints.add(tag)
            found.update(hints)
    return sorted(found)

def extract(blob,ext):
    if ext in {".txt",".md",".csv",".log"}:
        for enc in ("utf-8-sig","gb18030"):
            try:return blob.decode(enc)
            except UnicodeError:pass
        raise ValueError()
    if ext in {".docx",".xlsx"}:
        texts=[]
        with zipfile.ZipFile(io.BytesIO(blob)) as z:
            if sum(i.file_size for i in z.infolist())>12_000_000:raise ValueError()
            for name in z.namelist():
                if (name in ("word/document.xml","xl/sharedStrings.xml") or re.fullmatch(r"xl/worksheets/sheet\d+\.xml",name)):
                    xml=z.read(name)
                    if b"<!DOCTYPE" in xml or b"<!ENTITY" in xml:raise ValueError()
                    tree=ET.fromstring(xml)
                    for node in tree.iter():
                        if node.tag.endswith(("}p","}si","}is")):
                            texts.append("".join(n.text or "" for n in node.iter() if n.tag.endswith("}t")))
        return "\n".join(texts)
    if ext==".pdf":
        import pymupdf
        with pymupdf.open(stream=blob,filetype="pdf") as doc:
            return "\n".join(doc[i].get_text()[:25000] for i in range(min(20,len(doc))))
    return ""

def skip(p):
    s=p.lstat()
    return bool(getattr(s,"st_file_attributes",0)&(0x400|0x1000|0x40000|0x400000)) or p.is_symlink()

def candidates(roots,stats):
    seen=set()
    for root,strict in roots:
        root=Path(root)
        if not root.is_dir() or skip(root) or root.resolve()!=root:
            stats["unavailable"]+=1
            continue
        def onerror(_):stats["inaccessible"]+=1
        for here,dirs,files in os.walk(root,onerror=onerror,followlinks=False):
            parent=Path(here)
            depth=len(parent.relative_to(root).parts)
            keep=[]
            for name in dirs:
                try:
                    if depth<4 and not name.startswith(".") and not BLOCK.search(name) and not skip(parent/name):
                        keep.append(name)
                except OSError:stats["inaccessible"]+=1
            dirs[:]=keep
            for name in files:
                p=parent/name
                if name.startswith((".","~")) or BLOCK.search(name) or p.suffix.lower() not in TYPES:continue
                if strict and not TOPIC.search(name):continue
                try:
                    if p in seen or skip(p) or not p.is_file() or p.stat().st_nlink>1:continue
                    seen.add(p)
                    yield p
                except OSError:stats["inaccessible"]+=1

def permitted_files(db):
    cfg=get(db,"settings",{})
    if not cfg.get("enabled") or cfg.get("mode")=="chat":return
    roots=[Path(p) for p in cfg.get("roots",[])]
    for i,b in db.execute("SELECT id,data FROM files WHERE id>? ORDER BY id",(get(db,"file_cutoff",0),)):
        item=unseal(b)
        path=Path(item["path"])
        if any(path.is_relative_to(r) for r in roots) and (cfg["mode"]!="wide" or TOPIC.search(path.name)):
            yield i,item

def scan(db,roots,stamp,force=False):
    db.execute("CREATE TABLE IF NOT EXISTS files(id INTEGER PRIMARY KEY,data BLOB NOT NULL)")
    old={r["path"]:(i,r) for i,r in permitted_files(db)}
    stats=Counter()
    new=[]
    for p in candidates(roots,stats):
        stats["eligible"]+=1
        try:
            s=p.stat()
            ver=[s.st_mtime_ns,s.st_size]
            key=str(p)
            idx,prior=old.get(key,(None,{}))
            if not force and prior.get("ver")==ver and prior.get("method")==3:continue
            if s.st_size>6_000_000:
                blob=b""
                method="过大待看"
            else:
                blob=p.read_bytes()
                if p.stat().st_mtime_ns!=s.st_mtime_ns:continue
                method="文本初筛"
            digest=hashlib.sha256(blob).hexdigest() if blob else None
            try:
                content=extract(blob,p.suffix.lower()) if blob else ""
                if not content.strip() and blob:method="图片或无文本，待看"
            except Exception:
                content=""
                method="解析失败，待看"
            if len(content)>85000:method="长文仅初筛前段"
            tags=classify(content[:85000])
            record=dict(path=key,ver=ver,sha256=digest,tags=tags,coverage=method,method=3,
                        detected=stamp,modified=datetime.fromtimestamp(s.st_mtime,BJ).date().isoformat())
            if prior.get("sha256")==digest and prior.get("ver")==ver:
                if prior.get("tags")==tags and prior.get("coverage")==method:continue
            n=db.execute("INSERT INTO files(data) VALUES(?)",(seal(record),)).lastrowid
            if tags or method!="文本初筛":new.append(n)
        except (OSError,ValueError):stats["inaccessible"]+=1
    info={"time":stamp,"changed":len(new),**stats}
    put(db,"scan",info)
    return info,new

def leads(db,details=False):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='files'").fetchone():return []
    dismissed=set(get(db,"handled",[]))
    out=[]
    for i,item in permitted_files(db):
        if i in dismissed:continue
        if details or item["tags"] or item["coverage"]!="文本初筛":
            row={"source":"F"+str(i),"tags":item["tags"],"coverage":item["coverage"],"file_date":item["modified"]}
            if details:row.update(path=item["path"],sha256=item["sha256"])
            out.append(row)
    return out
