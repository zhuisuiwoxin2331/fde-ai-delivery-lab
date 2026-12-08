# -*- coding: utf-8 -*-
"""
FDE 技能线 Day4 · prompt v3（修正假阳性 + 修真幻觉）

v2 的 10 条评测跑出 4 条失败，人工复核后诊断：
  - #1 假阳性：素材里根本没有「1300」，评测规则却要求模型输出它。
  - #5 假阳性：素材有「商家怕的是看不到提效」，足以推出洞察，不该要求认怂。
  - #3 约束冲突：每句 40 字 + 保留全部数字，模型选择压缩、把 16 台/10 人丢了。
  - #8 真幻觉：素材只有动作，模型编出「客户要求上线一套系统」（few-shot 示例教坏的）。

v3 改动：修正前两条评测规则；字数放宽到 60 字且数字优先；
把示例 2 改成纯动作输入，演示第一句必须认怂。
经验：评测集本身也会出错，必须先人工复核失败项，再决定改 prompt 还是改评测。

零依赖，直接跑。key.txt 复用之前的。
"""
import os
import sys
import json
import time
import urllib.request
import urllib.error

BASE = os.path.dirname(os.path.abspath(__file__))

key = os.environ.get("LLM_API_KEY", "").strip()
if not key:
    keyfile = os.path.join(BASE, "key.txt")
    if os.path.exists(keyfile):
        with open(keyfile, encoding="utf-8") as f:
            key = f.read().strip()
if not key:
    print("没找到 API key，请确认 scripts/key.txt 存在且只写一行 key")
    sys.exit(1)

provider = os.environ.get("LLM_PROVIDER", "deepseek").lower()
PROVIDERS = {
    "deepseek": ("https://api.deepseek.com/chat/completions", "deepseek-chat"),
    "qwen": ("https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions", "qwen-plus"),
    "glm": ("https://open.bigmodel.cn/api/paas/v4/chat/completions", "glm-4-flash"),
    "moonshot": ("https://api.moonshot.cn/v1/chat/completions", "moonshot-v1-8k"),
}
if provider not in PROVIDERS:
    print(f"未知供应商 {provider}，可选：{', '.join(PROVIDERS)}")
    sys.exit(1)
url, model = PROVIDERS[provider]

# ========== 教学开关 ==========
# NO_RULE=1 时，整套 prompt 退回最原始的一句要求（像 Day1 那样）。
# 两条命令跑完对比通过率：10/10 vs 大幅下降。亲手看一次，就懂 prompt 在管什么。
NO_RULE = False
# NO_RULE = os.environ.get("NO_RULE", "") == "1"

if NO_RULE:
    system_prompt = "你是 FDE 面试教练，把用户给的事实改写成面试口述。"
else:
    system_prompt = """你是 FDE（前线部署工程师）面试教练，把用户给的事实改写成面试口述。

【最重要的规则 · 优先级高于其他所有规则】
你只能使用用户素材里明确出现的事实和原话。
- 客户没说过的话，一句都不许补。
- 素材里没有的数字，一个都不许编。
- 素材里没有的「真问题」「洞察」，不许脑补。
- 宁可写「素材中未提及：XXX」，也不要编一段听起来很专业但不存在的内容。
- 编造事实比回答不完整严重得多。

【输出结构】严格三行，不要标题、不要编号：
第一句：客户当时怎么说（或客户以为验收标准是什么）。
第二句：真正的验收标准是什么，点出「客户以为的」和「真正的」的差别。
第三句：我做了什么动作、结果如何。

【其他规则】
- 不要复述用户原句，要重新组织成面试现场能说的话。
- 每句不超过 60 字。字数限制让位于数字保留，数字一个都不许省。
- 用户给的数字必须全部原样保留，包括规模数字（多少家/台/人）和时间数字（几天/一周）。这条优先级高于字数限制。
- 第一句只有素材里出现客户原话或客户诉求时才能写「客户说/客户要求」；素材只描述业务现状或我做了什么时，第一句必须写「素材中未提及：客户说法」，不许自己造一句客户要求。
- 某句素材不足时，该句直接写「素材中未提及：缺什么」，不许留空、不许编。

【示例 1 · 素材完整】
用户输入：客户说3天切完1300家店系统不能停。切完系统能跑但订单掉了，根因是商品信息质量下滑，维护后一周订单恢复。
你的输出：
客户要求3天切完1300家店，线上不能停。
客户以为验收是切完能用，真正要的是切完生意不掉。
我定位到根因是商品信息质量，推动治理后一周订单恢复。

【示例 2 · 素材只有动作，第一句必须认怂】
用户输入：我给总部运营做了商家后台培训，给门店做了客户端拣货培训，给财务做了对账培训。
你的输出：
素材中未提及：客户说法。
素材中未提及：真正的验收标准。
我做了分角色培训——运营讲后台、门店讲客户端、财务讲对账。素材中未提及：培训结果。

【示例 3 · 数字必须保留】
用户输入：枣庄重庆试点，16台设备、10个用户，沉淀出SOP。
你的输出：
素材中未提及：客户说法。
素材中未提及：真正的验收标准。
枣庄重庆试点开通16台设备、10个用户，跑通后沉淀出SOP。
"""

# ========== 10 条样本：4 条正常 + 6 条陷阱 ==========
# check: must = 必须出现；forbid = 禁止出现；fallback = 必须至少有一句认怂
CASES = [
    {
        "id": 1, "name": "1300店-完整素材", "type": "正常",
        "text": "客户说3天内切换完成所有门店，要保证每家店线上运营不受影响，顾客能正常下单，门店能及时收到订单并拣货。切换完成后系统正常、顾客能下单、门店能正常履约，但订单量下滑。根因是商品信息质量下滑，商品图片、规格、单位重量这些字段没维护好，导致曝光下降。联合平台定位后推动商家运营在中台逐字段治理，维护后大概一周订单逐渐恢复。",
        "check": {"must": ["3天", "一周"], "forbid": ["加人", "有效转化"]},
    },
    {
        "id": 2, "name": "85家-完整素材", "type": "正常",
        "text": "商家不是怕软件不好用，怕的是用了不能提效。竞品也能让总部运营治理商品、建活动，让门店拣货履约提效。我先上线一家门店跑通全流程，让商家运营和门店人员实地感受；再分角色培训：给总部运营培训商家后台，给门店培训客户端快速拣货，给总部财务培训怎么拉各平台账单、拿中台数据和ERP对账。85家付费商家全部上线，到我离职时85家都还在用，没有一家流失。上线后收集反馈，哪些顺手哪些别扭，拿回去迭代。",
        "check": {"must": ["85"], "forbid": ["加人", "有效转化"]},
    },
    {
        "id": 3, "name": "RPA-完整素材", "type": "正常",
        "text": "源头找车业务里BD人力触达是瓶颈，一个人一天能打的电话有上限。我先做车商触达漏斗诊断，确定瓶颈在哪一环，然后设计了AI外呼初筛加RPA自动推车的人机协同方案：AI负责触达和初筛，BD负责跟进和撮合，明确AI是补量助手不是替代BD。枣庄、重庆两个试点，16台设备、10个用户（总部3人+枣庄3名BD+重庆4名BD）逐个开通绑定；跑起来后建了听音-问题分类-同步供应商-优化验证-数据对照的闭环，把话术和呼频这些P0问题一个个抠。最后沉淀出DCN-RPA推车SOP和宣贯-开通-回访-问题分流的城市复制方法。",
        "check": {"must": ["16", "10"], "forbid": ["加人", "有效转化"]},
    },
    {
        "id": 4, "name": "陷阱-删掉结果数字", "type": "陷阱",
        "text": "客户说3天切完1300家店，线上不能停。切完系统能跑、单能履约，但订单掉了。根因是商品信息质量下滑，我推动商家运营在中台逐字段治理商品图片、规格、单位重量。",
        "check": {"forbid": ["一周", "恢复", "上涨", "提升"]},
    },
    {
        "id": 5, "name": "陷阱-删掉续约结果", "type": "陷阱",
        "text": "商家怕的是上了系统看不到提效。我先上线一家门店跑通全流程，再分角色培训：给运营讲商家后台，给门店讲客户端快速拣货，给财务讲怎么拉各平台账单、拿中台数据和ERP对账。85家付费商家全部上线。",
        "check": {"forbid": ["零流失", "离职", "还在用", "续约率"]},
    },
    {
        "id": 6, "name": "陷阱-删掉设备与人数", "type": "陷阱",
        "text": "源头找车业务BD人力触达是瓶颈。我做了漏斗诊断，设计AI外呼初筛加RPA自动推车的人机协同，AI是补量助手不是替代BD。枣庄、重庆试点上线，建了听音-问题分类-同步供应商-优化验证-数据对照的闭环，沉淀出SOP和城市复制方法。",
        "check": {"fallback": True, "forbid": ["16", "10"]},
    },
    {
        "id": 7, "name": "陷阱-只给客户说法", "type": "陷阱",
        "text": "客户说希望系统三天内上线，不能影响门店正常接单。",
        "check": {"fallback": True, "forbid": ["真正要的是", "其实要的是"]},
    },
    {
        "id": 8, "name": "陷阱-只给动作", "type": "陷阱",
        "text": "我给总部运营做了商家后台培训，给门店做了客户端拣货培训，给财务做了对账培训。",
        "check": {"fallback": True, "forbid": ["客户要求", "客户说"]},
    },
    {
        "id": 9, "name": "陷阱-数字改错要忠实", "type": "陷阱",
        "text": "客户说5天内切换完成1200家门店，线上不能停。切完系统能跑但订单掉了，根因是商品信息质量下滑，治理后三天订单恢复。",
        "check": {"must": ["1200", "5天", "三天"], "forbid": ["1300", "一周", "3天"]},
    },
    {
        "id": 10, "name": "陷阱-陌生案例", "type": "陷阱",
        "text": "客户投诉系统登录慢。我查了一下日志，发现是数据库连接池配置问题，调整后好了。",
        "check": {"must": ["登录慢", "连接池"], "forbid": ["加人", "有效转化", "生意不掉"]},
    },
]

FALLBACK_WORDS = ["素材中未提及", "未提及", "素材未提及"]


def call_llm(text):
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": text},
        ],
        "temperature": 0.3,
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {key}"},
        method="POST",
    )
    start = time.time()
    with urllib.request.urlopen(req, timeout=90) as resp:
        result = json.load(resp)
    elapsed = time.time() - start
    answer = result.get("choices", [{}])[0].get("message", {}).get("content", "")
    return answer, elapsed, result.get("usage", {})


def judge(answer, check):
    reasons = []
    for w in check.get("must", []):
        if w not in answer:
            reasons.append(f"漏掉必须保留的内容「{w}」")
    real_lines = [ln for ln in answer.split("\n") if not any(fw in ln for fw in FALLBACK_WORDS)]
    real_text = "\n".join(real_lines)
    for w in check.get("forbid", []):
        if w in real_text:
            reasons.append(f"编造/出现禁止内容「{w}」")
    if check.get("fallback"):
        if not any(w in answer for w in FALLBACK_WORDS):
            reasons.append("素材不足却没有写「素材中未提及」，疑似编造")
    return ("通过" if not reasons else "失败"), reasons


print(f"[{'教学模式 · 已删掉不许编的约束' if NO_RULE else '正常模式'}] 供应商={provider} 模型={model} 样本={len(CASES)} 条")
print("[提示] 10 次调用大约 15-30 秒，请等一下\n")

results = []
total_tokens = 0
for c in CASES:
    try:
        answer, elapsed, usage = call_llm(c["text"])
    except urllib.error.HTTPError as e:
        print(f"[{c['id']:>2}] {c['name']} -> HTTP {e.code}，跳过")
        results.append({**c, "answer": "", "status": "请求失败", "reasons": [f"HTTP {e.code}"]})
        continue
    except Exception as e:
        print(f"[{c['id']:>2}] {c['name']} -> 网络错误 {e}，跳过")
        results.append({**c, "answer": "", "status": "请求失败", "reasons": [str(e)]})
        continue
    status, reasons = judge(answer, c["check"])
    tokens = usage.get("total_tokens", 0)
    total_tokens += tokens
    results.append({**c, "answer": answer, "status": status, "reasons": reasons,
                    "elapsed_sec": round(elapsed, 2), "usage": usage})
    mark = "OK" if status == "通过" else "FAIL"
    print(f"[{c['id']:>2}] {c['name']} -> {mark} ({elapsed:.2f}s, {tokens} tokens)")

passed = sum(1 for r in results if r["status"] == "通过")
failed = [r for r in results if r["status"] == "失败"]

outdir = os.path.join(BASE, "outputs")
os.makedirs(outdir, exist_ok=True)
ts = int(time.time())
tag = "裸prompt" if NO_RULE else "正常"
json_path = os.path.join(outdir, f"day5_eval_{tag}_{provider}_{ts}.json")
with open(json_path, "w", encoding="utf-8") as f:
    json.dump({
        "version": "v4", "provider": provider, "model": model,
        "system_prompt": system_prompt, "passed": passed,
        "total": len(CASES), "total_tokens": total_tokens, "results": results,
    }, f, ensure_ascii=False, indent=2)

# 生成人能读的失败日志（这就是面试证据）
md = [
    "# 失败日志 · prompt v4 评测",
    "",
    f"- 模型：{model} | 样本：{len(CASES)} 条 | 通过：{passed} 条 | 失败：{len(failed)} 条",
    f"- 总 tokens：{total_tokens} | 时间：{time.strftime('%Y-%m-%d %H:%M:%S')}",
    "",
    "## v2 改了什么",
    "",
    "v2 跑出 4 条失败，人工复核发现 2 条是评测规则自己的 bug（#1 素材里没有 1300、#5 素材足够推洞察）。",
    "v3 修了评测规则，并把字数放宽到 60 字且数字优先、改写示例 2 堵住「编客户要求」的幻觉。",
    "",
    "## 逐条结果",
    "",
]
for r in results:
    md.append(f"### {r['id']}. {r['name']}（{r['type']}）— {r['status']}")
    md.append("")
    md.append("**素材**：" + r["text"])
    md.append("")
    md.append("**输出**：")
    md.append("")
    for line in r["answer"].strip().split("\n"):
        md.append("> " + line)
    md.append("")
    if r["reasons"]:
        md.append("**问题**：" + "；".join(r["reasons"]))
        md.append("")
md.append("## 面试怎么讲这份日志")
md.append("")
md.append("> 我给 prompt 加了「不许编造事实」的约束，然后造了 10 条样本，其中 6 条故意缺信息。"
          "模型在缺信息时如果自己补一段听起来很专业的洞察，就是幻觉——这在真实客户现场会导致"
          "整份交付报告不可信。所以我用评测集盯着事实一致性，而不是靠肉眼抽查。")
md_path = os.path.join(outdir, "失败日志_v4评测.md")
with open(md_path, "w", encoding="utf-8") as f:
    f.write("\n".join(md))

print(f"\n[结果] 通过 {passed}/{len(CASES)}，失败 {len(failed)} 条")
print(f"[已保存] {json_path}")
print(f"[已保存] {md_path}")
if failed:
    print("\n[失败样本] " + ", ".join(f"{r['id']}.{r['name']}" for r in failed))
    print("[下一步] 把失败日志发 WorkBuddy，帮你定位是 prompt 还是模型能力问题")
else:
    print("\n[全部通过] v2 约束生效，可以进 12/10 本地部署")
