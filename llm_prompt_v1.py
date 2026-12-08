# -*- coding: utf-8 -*-
"""
FDE 技能线 Day2 · prompt v1：解决模型「复读机」问题

Day1 的问题：prompt 只说「改写成面试口述」，太抽象，模型把输入原样复述了一遍。

v1 的三个改动：
  1. 给角色 + 给明确的输出结构（第一句/第二句/第三句各干什么）
  2. 给一个完整示例（few-shot），让模型照着格式走
  3. 明确禁止「复述输入」，要求必须出现一句洞察

零依赖，直接跑。key.txt 复用 Day1 的。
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

# ========== 核心改动：prompt v1 ==========
# 角色 + 结构 + 示例 + 禁止复述
system_prompt = """你是 FDE（前线部署工程师）面试教练，擅长把事实改写成候选人能当面说出口的面试口述。

严格按下面三步输出，每步一句话，不要加标题、不要编号：

第一句：客户当时怎么说（客户以为验收标准是什么）。
第二句：真正的验收标准是什么，必须点出「客户以为的」和「真正的」之间的差别。这是关键洞察，不能省略。
第三句：我做了什么动作、结果如何，落在可验证的证据上。

规则：
- 不要复述用户给你的原句，要重新组织成面试现场能说的话。
- 每句不超过 40 字。
- 用户给的数字必须保留，不要编造数字。
- 第二句如果写不出洞察，就写「客户以为 X，其实要的是 Y」这个句式。

示例：
用户输入：客户说3天切完1300家店系统不能停。切完系统能跑但订单掉了，根因是商品信息质量下滑，维护后一周订单恢复。
你的输出：
客户要求3天切完1300家店，线上不能停。
客户以为验收是切完能用，真正要的是切完生意不掉——订单掉了。
我定位到根因是商品信息质量，推动治理后一周订单恢复。"""

user_prompt = (
    "源头找车业务里 BD 人力触达是瓶颈。我做漏斗诊断后设计了 AI 外呼初筛+RPA 自动推车的人机协同，"
    "AI 是补量助手不是替代 BD。枣庄重庆试点，16 台设备、10 个用户。建了听音-分类-同步供应商-验证-数据对照的闭环。"
    "沉淀出 SOP 和宣贯-开通-回访-问题分流的城市复制方法，把能打通但不想聊、开通了但没跑通这类模糊问题拆成可验收动作。"
)

payload = {
    "model": model,
    "messages": [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ],
    "temperature": 0.3,  # 降低随机性，让模型更遵守格式
}

print(f"[请求] 供应商={provider} 模型={model} temperature=0.3\n")

req = urllib.request.Request(
    url,
    data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
    headers={
        "Content-Type": "application/json",
        "Authorization": f"Bearer {key}",
    },
    method="POST",
)

start = time.time()
try:
    with urllib.request.urlopen(req, timeout=90) as resp:
        result = json.load(resp)
except urllib.error.HTTPError as e:
    print(f"[失败] HTTP {e.code}: {e.read().decode('utf-8', errors='replace')[:500]}")
    sys.exit(1)
except urllib.error.URLError as e:
    print(f"[失败] 网络错误: {e.reason}")
    sys.exit(1)
elapsed = time.time() - start

answer = result.get("choices", [{}])[0].get("message", {}).get("content", "")
usage = result.get("usage", {})

print(f"[成功] 耗时 {elapsed:.2f}s | tokens {usage.get('total_tokens', '?')}")
print("\n[模型回答]\n" + answer)

outdir = os.path.join(BASE, "outputs")
os.makedirs(outdir, exist_ok=True)
outfile = os.path.join(outdir, f"day2_prompt_v1_{provider}_{int(time.time())}.json")
with open(outfile, "w", encoding="utf-8") as f:
    json.dump(
        {
            "version": "v1",
            "provider": provider,
            "model": model,
            "system_prompt": system_prompt,
            "user_prompt": user_prompt,
            "elapsed_sec": round(elapsed, 2),
            "usage": usage,
            "answer": answer,
        },
        f,
        ensure_ascii=False,
        indent=2,
    )
print(f"\n[已保存] {outfile}")
print("\n[对比] 打开 outputs 里的 day1_*.json，看两次回答的差别")
