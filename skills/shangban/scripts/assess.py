"""Deterministic second look. Facts are assigned by the conversational AI, not inferred from negated words."""
from collections import defaultdict
from datetime import date

TAGS=set("""人身危险 工资卡 交出权限 代收转款 已经转款 删记录 扣证件 免费承诺 要求付款 借款
实际用工 说好签约 空白签字 已签空白 倒填日期 改成合作 说好社保 放弃社保
工资未付 宣称结清 停班 通知解除 个人辞职要求 排班正常 延后支付 加班安排 考勤将失效
收到裁决 收到文书 其他""".split())

# code, priority, existing fact (optional), trigger, concern, next step, missing detail
RULES=[
("danger",0,None,"人身危险","人身安全优先","不冒险留证，安全时向当地紧急服务求助","无需在窗口补资料"),
("hold",1,None,"扣证件","证件不在自己手里","避免单独对峙，先确认能否安全离开","现在是否可自由行动"),
("access",1,None,"交出权限","账户控制权可能已转移","安全设备联系官方机构保护账户","哪些权限还在别人手中"),
("transfer",1,None,"代收转款","个人账户被要求代收转出","暂停操作，不自行退回不明款","钱是否已经过本人账户"),
("sent",1,None,"已经转款","可疑转款已发生","停止后续转款，及时报警并联系银行，保留记录","交易时间及指令先后"),
("change",1,"工资卡","代收转款","用途从发薪变为替他人过账","停止代收转出，对照当时的用途说明","谁改变了用途"),
("wipe",1,"已经转款","删记录","转款后又被要求清理痕迹","不要删除，保存完整上下文","要求删除的时间与身份"),
("deadline",2,None,"收到裁决","仲裁裁决可能涉及短期救济","今天核对收件、救济告知和法院提交渠道","文书类型及实际送达日期"),
("document",2,None,"收到文书","文书可能有答复期限","立即核对文书末页与送达记录","救济途径与最早风险日"),
("accessloss",2,None,"考勤将失效","本人记录可能很快无法查看","安全合法时先保留本人相关记录","哪些记录由单位控制"),
("fee",3,None,"要求付款","入职前后出现收费","暂停向陌生收款人付款，核实用途","谁收款，是否属于招用条件"),
("bait",3,"免费承诺","要求付款","从免费变成收费","对照招聘承诺与新要求，暂缓支付","收费依据和退款条件"),
("loan",2,None,"借款","工作安排牵涉个人债务","先不要新增借款或刷脸确认，已签则查合同及还款日","谁借款、谁收到钱"),
("blank",2,None,"空白签字","签字内容未填全","先拿到填完整的版本再决定","哪些栏空着"),
("signed",3,None,"已签空白","已签文件内容待核","索要本人副本，按真实日期记录当时情况","签署时哪些内容还未填写"),
("backdate",3,"实际用工","倒填日期","实际工作与文件日期可能错位","分开列首次工作日和实际签署日","早期安排工作和支付记录"),
("switch",3,"实际用工","改成合作","工作没变但身份文件变了","对照新旧合同与实际管理安排","谁定价、派活、发薪和考勤"),
("social",3,None,"放弃社保","要求放弃参保","核对本人参保明细，暂不签不实承诺","实际缴费月份"),
("wage",4,None,"工资未付","报酬仍有缺口","按月份核对约定、应付、实付及差额","支付日和本人入账"),
("paid",2,"工资未付","宣称结清","账上未付却要确认结清","先核实到账，不确认与事实不符的收款内容","结算单与实际入账是否一致"),
("delay",3,"工资未付","延后支付","欠款后又更改付款时间","保存承诺，同时核对各项期限","新承诺是否说明金额和日期"),
("dismiss",3,None,"停班","停班含义未明","安全时书面确认班次和报到地点","是调休、停班还是解除"),
("notice",3,None,"通知解除","工作关系可能发生变化","核对通知人、理由和生效日，先明确本人目标","完整通知与实际执行情况"),
("resign",2,None,"个人辞职要求","有人要求本人提出辞职","不要写违背真实意愿的辞职理由","谁先提出，是否已经签字"),
("forced",2,"停班","个人辞职要求","先被停班再被要求写个人原因","想留岗时保留履职意愿，安全时书面确认安排","停班原话及排班变化"),
("fill",2,"已签空白","个人辞职要求","早先签过空白件，现被要求辞职","核对当时版本与现有文件，勿改原件","空白页内容是否事后变化"),
("hours",4,None,"加班安排","加班事实需要相互印证","把安排、实际工作和调休按天对齐","本人考勤、任务及薪资记录"),
("contract",4,"实际用工","说好签约","书面签约进度待核","核对首次用工日与本人合同副本","是否签好并拿到完整文本"),
]

def assess(events,today):
    # Corrections supersede an assertion, but its original is never destroyed.
    gone={i for e in events for i in e.get("replaces",[])}
    groups=defaultdict(list)
    for e in events:
        if e["id"] not in gone:
            groups[e["case"]].append(e)
    result=[]
    for case,items in groups.items():
        ordered=sorted(items,key=lambda e:(e["date"],e["id"]))
        by=defaultdict(list)
        for e in ordered:
            for t in e["tags"]:
                by[t].append(e)
            if e.get("check"):
                days=(date.fromisoformat(e["check"])-today).days
                if days<=3:
                    result.append(dict(case=case,code="check"+str(e["id"]),rank=2,ids=[e["id"]],
                        why="自定复核日 "+e["check"]+"，并非法定截止日",action="尽快核实进展及实际期限",gap="事项是否已完成"))
        for code,rank,before,trigger,why,action,gap in RULES:
            if not by[trigger]:
                continue
            last=by[trigger][-1]
            ids=[last["id"]]
            if before:
                prior=[e for e in by[before] if e["date"]<=last["date"]]
                if not prior:
                    continue
                ids=sorted({prior[0]["id"],last["id"]})
                if prior[0]["date"]==last["date"]:
                    why+="（同日先后需核）"
            result.append(dict(case=case,code=code,rank=rank,ids=ids,why=why,action=action,gap=gap))
    return sorted(result,key=lambda x:(x["rank"],-len(x["ids"]),x["case"],x["code"]))
