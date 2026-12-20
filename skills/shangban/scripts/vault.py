"""Windows current-user sealed records. Only standard-library code."""
import ctypes as c
from ctypes import wintypes as w
import datetime as dt
import json, os, pathlib, sqlite3
from contextlib import contextmanager

class Blob(c.Structure):
    _fields_=[("n",w.DWORD),("p",c.c_void_p)]

def protect(value, decrypt=False):
    if os.name!="nt":
        raise RuntimeError("Windows only")
    buf=c.create_string_buffer(value)
    src=Blob(len(value), c.addressof(buf))
    dst=Blob()
    name="CryptUnprotectData" if decrypt else "CryptProtectData"
    func=getattr(c.WinDLL("crypt32",use_last_error=True),name)
    func.argtypes=[c.POINTER(Blob),c.c_void_p,c.c_void_p,c.c_void_p,c.c_void_p,w.DWORD,c.POINTER(Blob)]
    func.restype=w.BOOL
    if not func(c.byref(src),None,None,None,None,1,c.byref(dst)):
        raise c.WinError(c.get_last_error())
    try:
        return c.string_at(dst.p,dst.n)
    finally:
        free=c.windll.kernel32.LocalFree
        free.argtypes=[c.c_void_p]
        free.restype=c.c_void_p
        free(dst.p)

def folder():
    return pathlib.Path(os.environ["LOCALAPPDATA"])/"Shangban"

def seal(item):
    return protect(json.dumps(item,ensure_ascii=False).encode())

def unseal(data):
    return json.loads(protect(data,True))

@contextmanager
def database(root=None):
    root=root or folder()
    root.mkdir(parents=True,exist_ok=True)
    db=sqlite3.connect(root/"private.sqlite",timeout=12)
    try:
        with db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("CREATE TABLE IF NOT EXISTS items(id INTEGER PRIMARY KEY, data BLOB NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS state(k TEXT PRIMARY KEY, data BLOB NOT NULL)")
            yield db
    finally:
        db.close()

def get(db,k,default=None):
    row=db.execute("SELECT data FROM state WHERE k=?",(k,)).fetchone()
    return unseal(row[0]) if row else default

def put(db,k,x):
    db.execute("INSERT OR REPLACE INTO state VALUES(?,?)",(k,seal(x)))

def rows(db):
    return [dict(unseal(b),id=i) for i,b in db.execute("SELECT id,data FROM items ORDER BY id")]

def append(db,x):
    return db.execute("INSERT INTO items(data) VALUES(?)",(seal(x),)).lastrowid

def now():
    return dt.datetime.now(dt.timezone.utc)
