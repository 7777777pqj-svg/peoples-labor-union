"""Scenario calculator. No probabilities are generated. All amounts must use the same currency."""
import json,math,sys

def num(v):
    if type(v) not in (int,float) or not math.isfinite(v) or not 0<=v<=1e12:
        raise ValueError("invalid nonnegative input")
    return v

def compare(x):
    due,paid,offer=[num(x[k]) for k in ("due","paid","offer")]
    if paid+offer>due:raise ValueError("先拆分工资、补偿等不同项目，或核查重复入账")
    result={"尚未支付":round(due-paid,2),"若新承诺足额到账后尚差":round(due-paid-offer,2),"方案":[]}
    benchmark=x.get("benchmark")
    if benchmark is not None:num(benchmark)
    for a in x["options"]:
        low,high,fee,hours,rate,delay,wait=[num(a[k]) for k in ("low","high","fee","hours","rate","days","daily")]
        if high<low:raise ValueError("cash range")
        cost=fee+hours*rate+delay*wait
        lo,hi=low-cost,high-cost
        r={"方案":a["name"],"全部成本":round(cost,2),"较差净额":round(lo,2),"较好净额":round(hi,2),"等待天数":delay}
        if benchmark is not None and hi>lo:
            t=(benchmark-lo)/(hi-lo)
            r["两种结果下追平参照所需较好结果概率"]=round(t,5) if 0<=t<=1 else ("两端都较低" if t>1 else "两端都较高")
        if "p" in a:
            p=num(a["p"])
            if p>1 or not a.get("basis"):raise ValueError("probability requires basis")
            r["假设下期望净额"]=round(p*hi+(1-p)*lo,2)
            if "buffer" in x:
                w=num(x["buffer"])
                r["对数效用等价净额"]=round(math.exp(p*math.log(w+hi)+(1-p)*math.log(w+lo))-w,2) if w>0 and w+lo>0 else "超出可用缓冲，不计算"
        result["方案"].append(r)
    return result

if __name__=="__main__":
    print(json.dumps(compare(json.load(sys.stdin)),ensure_ascii=False))
