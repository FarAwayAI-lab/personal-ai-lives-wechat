# Local instant replies for simple, deterministic questions. Returns reply text or None.
import re, datetime
try:
    from zoneinfo import ZoneInfo
    TZ=ZoneInfo("Asia/Shanghai")
except Exception:
    TZ=datetime.timezone(datetime.timedelta(hours=8))
WEEKDAYS=["星期一","星期二","星期三","星期四","星期五","星期六","星期日"]
def fast_reply(text, account="owner"):
    t=(text or "").strip()
    if not t: return None
    now=datetime.datetime.now(TZ)
    if re.search(r"(星期几|周几|礼拜几)", t):
        return f"今天是{WEEKDAYS[now.weekday()]}（{now.year}年{now.month}月{now.day}日）。"
    if re.search(r"(几号|什么日期|日期|今天.*(号|天))", t) and len(t)<=12:
        return f"今天是{now.year}年{now.month}月{now.day}日，{WEEKDAYS[now.weekday()]}。"
    if len(t)<=12 and re.search(r"(几点|现在时间|什么时间|当前时间|几时了)(?![轴表线])", t):
        return f"现在是{now.strftime('%H:%M')}。"
    if re.fullmatch(r"(你好|您好|hi|hello|在吗|在么|早上好|晚上好|下午好)[！!。~～]*", t, re.I):
        return "在呢，有事直接说。"
    if re.search(r"(你是谁|你叫什么|你的名字)", t):
        return "我是一个 AI 助理，就住在微信里。文字、语音、图片、视频我都能收。"
    if re.search(r"(谢谢|辛苦了)", t) and len(t)<=10:
        return "不客气，应该的。"
    if re.fullmatch(r"(收到|好的|ok|嗯|好)[！!。]*", t, re.I):
        return None  # don't reply to acknowledgements, avoid loops
    return None

import random as _random
_JOKES=["为什么程序员总分不清万圣节和圣诞节？因为 Oct 31 == Dec 25。","我跟 AI 说我想静静，它问我静静是谁，还要不要顺便订个餐厅。","为什么微信语音总是听岔？因为鳕鱼和水，只差一个偏旁的距离。","老师问小明：你为什么迟到？小明说：因为梦里学校放假，我信了。","为什么手机去看牙医？因为它的蓝牙坏了。"]
def _calc(t):
    m=re.search(r"(-?\d+(?:\.\d+)?\s*[\+\-\*/×xX÷]\s*-?\d+(?:\.\d+)?(?:\s*[\+\-\*/×xX÷]\s*-?\d+(?:\.\d+)?)*)", t)
    if not m: return None
    expr=m.group(1).replace("×","*").replace("÷","/").replace("x","*").replace("X","*")
    if not re.fullmatch(r"[0-9\.\+\-\*/\s]+", expr): return None
    try:
        v=eval(expr, {"__builtins__":{}}, {})
    except Exception: return None
    if isinstance(v,float) and v.is_integer(): v=int(v)
    elif isinstance(v,float): v=round(v,4)
    return f"{expr.replace('*','×').replace('/','÷')} = {v}"
def fast_reply2(text):
    t=(text or "").strip()
    if not t: return None
    now=datetime.datetime.now(TZ)
    if re.search(r"(明天|昨日|昨天).*(星期|周|礼拜)几", t) or re.search(r"(星期|周|礼拜)几.*(明天|昨天)", t):
        d=now+datetime.timedelta(days=1) if "明天" in t else now-datetime.timedelta(days=1)
        label="明天" if "明天" in t else "昨天"
        return f"{label}是{WEEKDAYS[d.weekday()]}（{d.year}年{d.month}月{d.day}日）。"
    if re.search(r"(讲个笑话|说个笑话|来个笑话|逗我笑)", t):
        return _random.choice(_JOKES)
    if re.search(r"(抛硬币|扔硬币)", t):
        return "抛好了：" + _random.choice(["正面","反面"]) + "。"
    if re.search(r"(掷骰子|扔骰子|摇骰子)", t):
        return f"掷好了：{_random.randint(1,6)} 点。"
    if re.search(r"(你能做什么|你有什么才艺|你会什么|有什么功能)", t):
        return "我能查资料、写文档做表格、看图片和视频、听语音、帮你盯定时任务、处理邮件日程，还能陪你聊天出主意。你点一个，我现场表演。"
    if re.search(r"(等于多少|算一下|计算)", t) or re.fullmatch(r"[\d\.\+\-\*/×÷\s]+[？?]?", t):
        r=_calc(t)
        if r: return r
    if re.fullmatch(r"(晚安|早安|午安)[！!。~～]*", t):
        return {"晚安":"晚安，早点休息 🌙","早安":"早安，新的一天开始啦 ☀️","午安":"午安，休息一下 🛋️"}[t.rstrip("！!。~～")]
    return None
_orig=fast_reply
def fast_reply(text, account="owner"):
    return fast_reply2(text) or _orig(text, account)

FEEDBACK_TEMPLATE="收到消息，预计 2–3 分钟回复您。我来写课后反馈，先确认几项信息，刚才消息里已经写了的就不用重复，没有的跳过就行：1）学生姓名；2）今天学了什么；3）课堂上的亮点；4）有没有要改进的小问题；5）课后作业；6）需要家长配合的事。"
def feedback_template(text, account="owner"):
    # Wife's lane only: instant confirm + info checklist for after-class feedback requests.
    if account!="wife": return None
    t=(text or "").strip()
    if "课后反馈" in t or "课堂反馈" in t:
        return FEEDBACK_TEMPLATE
    return None
