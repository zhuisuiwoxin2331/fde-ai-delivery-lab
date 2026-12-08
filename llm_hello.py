# -*- coding: utf-8 -*-
"""
FDE 技能线 Day 1 · 跑通第一次 LLM API 调用
零依赖：只用 Python 标准库，不需要 pip install 任何包。

用法三步见同目录 README，或飞书《今日任务 · 11/28》。
"""
import os
import sys
import json
import time
import urllib.request
import urllib.error

BASE = os.path.dirname(os.path.abspath(__file__))

# ---------- 1. 读取 API key（二选一，不要写进脚本里）----------
key = os.environ.get("LLM_API_KEY", "").strip()
if not key:
    keyfile = os.path.join(BASE, "key.txt")
    if os.path.exists(keyfile):
        with open(keyfile, encoding="utf-8") as f:
            key = f.read().strip()

if not key:
    print("=" * 60)
    print("没找到 API key。二选一：")
    print("  1) 在本脚本同目录新建 key.txt，只写一行你的 API key，保存")
    print("  2) 或在终端先执行：export LLM_API_KEY=你的key（Git Bash）")
    print("=" * 60)
    sys.exit(1)

# ---------- 2. 选择供应商（认不到的默认 DeepSeek）----------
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

# ---------- 3. 构造请求 ----------
# 这段 prompt 就是你的第一个「技能线」产出：把案例改写成客户能听懂的话
system_prompt = "你是 FDE 面试教练。用 3 句话把用户给的事实改写成面试口述，每句不超过 40 字，不要编造数字。"
user_prompt = (
    "客户说3天切完1300家店线上不能受影响。切完系统能跑、单能履约，"
    "但订单掉了，根因是商品信息质量下滑，维护后一周订单恢复。"
)

payload = {
    "model": model,
    "messages": [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ],
    "temperature": 0.7,
}

print(f"[请求] 供应商={provider} 模型={model}")
print(f"[请求] system: {system_prompt}")
print(f"[请求] user: {user_prompt}\n")

# ---------- 4. 发起调用 ----------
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
    body = e.read().decode("utf-8", errors="replace")
    print(f"[失败] HTTP {e.code}: {body[:500]}")
    sys.exit(1)
except urllib.error.URLError as e:
    print(f"[失败] 网络错误: {e.reason}")
    sys.exit(1)
elapsed = time.time() - start

answer = result.get("choices", [{}])[0].get("message", {}).get("content", "")
usage = result.get("usage", {})

print(f"[成功] 耗时 {elapsed:.2f}s")
print(f"[用量] {json.dumps(usage, ensure_ascii=False)}")
print("\n[模型回答]\n" + answer)

# ---------- 5. 存成文件 = 你的第一个可交付物 ----------
outdir = os.path.join(BASE, "outputs")
os.makedirs(outdir, exist_ok=True)
outfile = os.path.join(outdir, f"day1_{provider}_{int(time.time())}.json")
with open(outfile, "w", encoding="utf-8") as f:
    json.dump(
        {
            "provider": provider,
            "model": model,
            "request": payload,
            "elapsed_sec": round(elapsed, 2),
            "usage": usage,
            "answer": answer,
        },
        f,
        ensure_ascii=False,
        indent=2,
    )
print(f"\n[已保存] {outfile}")
