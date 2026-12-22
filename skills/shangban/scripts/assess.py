"""Deterministic second look. Facts are assigned by the conversational AI, not inferred from negated words."""
from collections import defaultdict
from datetime import date

TAGS=set("""人身危险 工资卡 交出权限 代收转款 已经转款 删记录 扣证件 免费承诺 要求付款 借款
实际用工 说好签约 空白签字 已签空白 倒填日期 改成合作 说好社保 放弃社保
工资未付 宣称结清 停班 通知解除 个人辞职要求 排班正常 延后支付 加班安排 考勤将失效
收到裁决 收到文书 其他""".split())

# One workplace issue per personal case. Only the user's confirmed tags count;
# neither a company receipt nor words found in an attachment can close a case.
WORKPLACE={"环境隐患","已报隐患","单位称已改","无法安全核实","本人确认改善","隐患复发","现场险情","已脱离险情"}
TAGS.update(WORKPLACE)

def workplace(ordered,today):
    opened=reported=claim=unknown=danger=recurrence=None
    closed=-1
    for index,e in enumerate(ordered):
        tags=WORKPLACE.intersection(e["tags"])
        if not tags or date.fromisoformat(e["date"])>today:
            continue
        if "现场险情" in tags:
            danger=e
        elif "已脱离险情" in tags:
            danger=None
        if tags & {"环境隐患","隐患复发","现场险情"}:
            opened=e
            reported=claim=unknown=None
        if "隐患复发" in tags:
            recurrence=e
        if "已报隐患" in tags:
            reported=e
        if "单位称已改" in tags and "隐患复发" not in tags and (closed<0 or opened or reported or unknown):
            claim=e
        if "无法安全核实" in tags:
            unknown=e
        if "本人确认改善" in tags and not danger and not tags & {"无法安全核实","隐患复发","环境隐患"}:
            opened=reported=claim=unknown=recurrence=None
            closed=index

    def risk(code,rank,why,action,gap):
        ids=sorted({e["id"] for e in (opened,reported,claim,unknown,danger,recurrence) if e})
        return dict(case=ordered[0]["case"],code=code,rank=rank,ids=ids,why=why,action=action,gap=gap),closed
    if danger:
        return risk("workplace_danger",0,"有直接人身危险",
                    "先停止危险作业、安全撤离，立即求助并报告险情。不要停留取证或等回复","无需在窗口补资料")
    if unknown:
        return risk("workplace_unknown",1,("隐患复发，" if recurrence else "")+"本人无法安全核实效果",
                    "不返场验证，有危险先避险，安全时可单独咨询当地主管部门","现有资料能否覆盖受影响的岗位和工况")
    # A reply, even a newer one, is not the worker's confirmation of improvement.
    if recurrence and reported:
        return risk("workplace_hazard",1,"已反映复发情况，改善仍待核",
                    "有危险先避险，安全后只看现有的控险记录，不返场验证","这次复发后是否已有实际防护措施")
    if recurrence:
        return risk("workplace_hazard",1,"隐患再次出现，改善仍待核",
                    "先避险，安全时立即向现场安全管理人员或单位负责人报告，不等回复","是否已报告这次复发")
    if opened and not reported and not claim:
        return risk("workplace_hazard",1,"隐患处理情况待核",
                    "先避险，安全时立即向现场安全管理人员或单位负责人报告，不等发函","是否已报告这次情况")
    if claim:
        return risk("workplace_claim",2,"单位称已改，效果待核",
                    "只核对现有复查材料，不冒险回现场。需要时可直接寻求主管部门帮助","是否覆盖实际岗位、班次和工况")
    if reported:
        return risk("workplace_reported",2,"本人已反映，处理情况待核",
                    "沿用已有记录，核对是否已控险。危险持续时不要等答复","报告对象、已采取的措施和复查安排")
    return None,closed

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
("signed",3,None,"已签空白","已签文件内容待核","先看自己已有的副本，按真实日期记录当时情况","签署时哪些内容还未填写"),
("backdate",3,"实际用工","倒填日期","实际工作与文件日期可能错位","分开列首次工作日和实际签署日","早期安排工作和支付记录"),
("switch",3,"实际用工","改成合作","工作没变但身份文件变了","对照新旧合同与实际管理安排","谁定价、派活、发薪和考勤"),
("social",3,None,"放弃社保","要求放弃参保","核对本人参保明细，暂不签不实承诺","实际缴费月份"),
("wage",4,None,"工资未付","报酬仍有缺口","按月份核对约定、应付、实付及差额","支付日和本人入账"),
("paid",2,"工资未付","宣称结清","欠款记录与结清说法需要核对","钱没收到，先别确认收到或全部结清。按本人实收核对","结算单与实际入账是否一致"),
("delay",3,"工资未付","延后支付","欠款后又更改付款时间","保存承诺，同时核对各项期限","新承诺是否说明金额和日期"),
("dismiss",3,None,"停班","停班含义未明","先看已有排班和通知里有没有写下一班的时间与地点","是调休、停班还是解除"),
("notice",3,None,"通知解除","工作关系可能发生变化","核对通知人、理由和生效日，先明确本人目标","完整通知与实际执行情况"),
("resign",2,None,"个人辞职要求","有人要求本人提出辞职","不要写违背真实意愿的辞职理由","谁先提出，是否已经签字"),
("forced",2,"停班","个人辞职要求","先被停班再被要求写个人原因","想留岗时保留履职意愿，安全时书面确认安排","停班原话及排班变化"),
("fill",2,"已签空白","个人辞职要求","早先签过空白件，现被要求辞职","核对当时版本与现有文件，勿改原件","空白页内容是否事后变化"),
("hours",4,None,"加班安排","加班事实需要相互印证","先从一天入手，对照已有安排和当天实际做的事","当天实际工作、调休及支付情况"),
("contract",4,"实际用工","说好签约","书面签约进度待核","核对首次用工日与本人合同副本","是否签好并拿到完整文本"),
]

# Internal prompts for one reversible next step. The tags can establish a report,
# never a verified sum, a legal deadline or an entitlement. No free text is copied.
# None uses the existing workplace assessment, which also knows about recurrence.
FOLLOW_UP={
    "workplace_hazard":(None,"如果已有这次报告的记录，就沿用它，不等发函或复查日"),
    "workplace_unknown":(None,"如果现有材料不能说明情况，就保留待核，不冒险补拍"),
    "workplace_reported":(None,"如果危险仍在，就先避险，不等单位回复"),
    "workplace_claim":(None,"如果复查没有覆盖你的班次和工况，就保留待核，不返场验证"),
    "accessloss":("已记录考勤可能无法再查看，能否保存待核","如果已无法下载，就记下系统名称和所需日期，不绕过权限"),
    "hours":("已有加班安排的线索，实际工时和金额待核","如果只有打卡时间，就先核对当天的工作内容，不猜工时"),
    "wage":("已记录工资缺口，实收和余额待核","如果只收到一部分，就按实收重算余额"),
    "paid":("已有结清说法，实收仍待核","如果要求先签，就先核对签名上方原文，不确认未收款项"),
    "delay":("已记录付款改期，到账情况待核","如果约定日仍未收到，就核对实际差额和可用渠道"),
    "document":("已收到文书，具体期限待核","如果送达日不清，就及时向出具文书的机构核实"),
    "deadline":("已收到裁决，救济途径和日期待核","如果文书上看不清期限，就今天核实，不等单位回复"),
    "check":("已记录自定复核日，实际结果待核","如果已经办完，就按实际结果更新记录"),
    "resign":("已记录对方的要求，本人意愿另行确认","如果已经签过，就先看当时版本和真实经过"),
    "forced":("停班和辞职要求均有记录，先核本人意愿","如果沟通不安全，就暂不联系单位，先看已有通知"),
    "notice":("已有解除通知的线索，实际执行情况待核","如果已拿到通知，就先看理由与日期，不用重新索取"),
    "dismiss":("停班情况已记录，后续安排待核","如果联系单位不安全，就只核对已有班表和通知"),
    "blank":("已发现空白项，完整内容待核","如果对方催签，就先等内容填完整再判断"),
    "signed":("已记录签字情况，签署版本待核","如果不方便索要副本，就先依据现有材料记录当时情况"),
    "fill":("已有空白签字和辞职要求的记录，文件内容待核","如果发现新填内容，就对照留存版本，不改原件"),
    "contract":("已记录签约约定，是否实际签约待核","如果已拿到副本，就先核对双方签署情况"),
    "backdate":("实际用工和签署日期待比对","如果两者不同，就按实际发生时间分别记录"),
    "switch":("合同称谓有变化，工作安排待核","如果工作方式没变，就对照已有的派工记录"),
    "social":("已记录放弃参保的要求，缴费情况待核","如果有缺月，就先核对本人该月的用工记录"),
    "hold":("已记录证件被扣的情况，先看人身安全","如果不能自由离开，就在安全时联系当地紧急服务"),
    "access":("已记录权限风险，账户控制情况待核","如果仍有异常操作，就立即通过官方渠道求助"),
    "transfer":("已记录转款要求，实际交易待核","如果已经转款，就及时联系银行并报警"),
    "change":("发薪与代转要求均有记录，实际交易待核","如果已经转款，就及时联系银行并报警"),
    "sent":("已记录可疑转款，处理结果待核","如果对方催你再转，就停止操作，不自行回款"),
    "wipe":("已记录转款和删记录要求，交易仍待处理","如果尚未联系银行和报警，就立即处理，不等整理完资料"),
    "fee":("收费要求已记录，用途待核","如果已经付款，就先保留现有的付款记录"),
    "bait":("免费与收费两种说法都已记录，依据待核","如果收费依据不明，就先暂停付款"),
    "loan":("已记录借款安排，合同状态待核","如果已经签署，就核对借款人和约定还款日"),
}

# Only point out a cost of waiting where the trigger itself supports it.
WAITING_COST={
    "accessloss":"权限失效后，可能无法自行调出本人记录",
    "deadline":"拖延核对可能压缩准备救济材料的时间",
    "document":"如果文书要求限期答复，晚核对会减少准备时间",
    "delay":"继续等款期间，未到账的钱暂时不能用于支出",
}

def add_guidance(risks):
    # Keep every risk and its original signature. Never put a decision prompt
    # ahead of emergency instructions or turn a self-check into a legal deadline.
    seen=set()
    for risk in risks:
        if risk["case"] in seen:
            continue
        seen.add(risk["case"])
        if risk["rank"]==0:
            continue
        code="check" if risk["code"].startswith("check") else risk["code"]
        if code in FOLLOW_UP:
            progress,plan=FOLLOW_UP[code]
            risk["guidance"]=dict(progress=progress or risk["why"],
                                  waiting_cost=WAITING_COST.get(code),if_then=plan)

def assess(events,today):
    # Corrections supersede an assertion, but its original is never destroyed.
    gone={i for e in events for i in e.get("replaces",[])}
    groups=defaultdict(list)
    for e in events:
        if e["id"] not in gone:
            groups[e["case"]].append(e)
    result=[]
    for case,items in groups.items():
        ordered=sorted(items,key=lambda e:(date.fromisoformat(e["date"]),e["id"]))
        issue,closed=workplace(ordered,today)
        if issue:
            result.append(issue)
        by=defaultdict(list)
        for index,e in enumerate(ordered):
            # An upcoming event is not a completed step. A future check on a
            # past event is different and is still surfaced as a personal date.
            if date.fromisoformat(e["date"])>today:
                continue
            for t in e["tags"]:
                by[t].append(e)
            # Retire only this episode's own reminders. A shared entry may
            # also carry a court document, wage issue or another deadline.
            resolved=index<=closed and set(e["tags"])<=WORKPLACE
            if e.get("check") and not resolved:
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
    result.sort(key=lambda x:(x["rank"],-len(x["ids"]),x["case"],x["code"].startswith("check"),x["code"]))
    add_guidance(result)
    return result
