"""豆包（火山方舟）LLM 客户端封装，使用 OpenAI 兼容接口。"""
import json
import os
import re
import time

from openai import OpenAI


class LLMClient:
    def __init__(self, llm_cfg: dict):
        api_key = os.environ.get("ARK_API_KEY")
        if not api_key:
            raise SystemExit(
                "未找到 ARK_API_KEY 环境变量。\n"
                "请先在火山方舟控制台创建 API Key，然后在命令行执行：\n"
                "  set ARK_API_KEY=你的key   （Windows CMD）\n"
                "  $env:ARK_API_KEY=\"你的key\"   （PowerShell）"
            )
        self.client = OpenAI(base_url=llm_cfg["base_url"], api_key=api_key)
        self.model = llm_cfg["model"]
        self.temperature = float(llm_cfg.get("temperature", 0.2))

    def chat(self, system: str, user: str, retries: int = 3) -> str:
        last_err = None
        for attempt in range(retries):
            try:
                resp = self.client.chat.completions.create(
                    model=self.model,
                    temperature=self.temperature,
                    messages=[
                        {"role": "system", "content": system},
                        {"role": "user", "content": user},
                    ],
                )
                return resp.choices[0].message.content or ""
            except Exception as e:
                last_err = e
                wait = 2 ** (attempt + 1)
                print(f"[LLM] 调用失败（{e}），{wait} 秒后重试…")
                time.sleep(wait)
        raise RuntimeError(f"LLM 调用连续失败：{last_err}")


def extract_json(text: str):
    """从 LLM 回复中提取 JSON（容忍 markdown 代码块和前后废话）。"""
    text = re.sub(r"```(?:json)?", "", text).strip("` \n")
    # 按最外层括号类型判断是对象还是数组（谁先出现用谁）
    pos_arr, pos_obj = text.find("["), text.find("{")
    candidates = [("[", "]"), ("{", "}")]
    if pos_obj != -1 and (pos_arr == -1 or pos_obj < pos_arr):
        candidates.reverse()
    for open_ch, close_ch in candidates:
        start = text.find(open_ch)
        end = text.rfind(close_ch)
        if start != -1 and end > start:
            try:
                return json.loads(text[start:end + 1])
            except json.JSONDecodeError:
                continue
    raise ValueError(f"无法从 LLM 回复中解析 JSON：{text[:200]}")
