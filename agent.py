#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
ReAct Agent（全优化版）

- 统一使用 ollama.Client
- 环境变量统一管理（.env）
- 安全的 <action> 解析（ast.literal_eval）
- 流式输出 + 统一日志
- 终端命令白名单 + shlex.split（避免 shell 注入）
- Prompt 中强制 <action> 语法（无 markdown、单行函数调用）
- 文件列表过滤，只保留源码/文档（最多 200 条）
"""

import os
import re
import ast
import json
import logging
import platform
import inspect
import shlex
from string import Template
from typing import List, Callable, Tuple, Any, Dict

import click
from dotenv import load_dotenv
from ollama import Client   # 官方 Ollama SDK

# 导入外部提示词模板
from prompt_template import react_system_prompt_template as SYSTEM_PROMPT_TEMPLATE

# --------------------------------------------------------------
# 1️⃣ 配置 & 环境变量
# --------------------------------------------------------------
load_dotenv()   # 自动读取 .env（如果存在）

HOST = os.getenv("OLLAMA_HOST", "https://ollama.com")   # 官方 Cloud 可以改为 https://api.ollama.com
API_KEY = os.getenv("OLLAMA_API_KEY")                  # 公开实例可留空
MODEL = os.getenv("OLLAMA_MODEL", "gpt-oss:120b")       # 默认模型

# --------------------------------------------------------------
# 2️⃣ 日志系统（统一使用 logging）
# --------------------------------------------------------------
logger = logging.getLogger("ReActAgent")
handler = logging.StreamHandler()
formatter = logging.Formatter("%(asctime)s | %(levelname)s | %(message)s")
handler.setFormatter(formatter)
logger.addHandler(handler)
logger.setLevel(logging.INFO)   # 生产环境改成 INFO，调试改成 DEBUG

# --------------------------------------------------------------
# 3️⃣ 工具函数（安全、加上白名单）
# --------------------------------------------------------------
def read_file(file_path: str) -> str:
    """读取文本文件（utf‑8）"""
    with open(file_path, "r", encoding="utf-8") as f:
        return f.read()


def write_to_file(file_path: str, content: str) -> str:
    """写入文本，自动把 ``\\n`` 转为换行"""
    with open(file_path, "w", encoding="utf-8") as f:
        f.write(content.replace("\\n", "\n"))
    return "写入成功"


# 只允许运行这些命令，防止任意代码执行
ALLOWED_CMDS = {"ls", "dir", "cat", "pwd", "whoami", "echo"}

def run_terminal_command(command: str) -> str:
    """
    安全执行系统命令（不使用 shell），仅允许白名单中的指令。
    """
    argv = shlex.split(command, posix=os.name != "nt")
    if not argv:
        return "空命令"
    if argv[0] not in ALLOWED_CMDS:
        return f"命令 `{argv[0]}` 不在白名单中，已阻止执行"

    import subprocess
    result = subprocess.run(argv, capture_output=True, text=True, encoding="utf-8")
    return result.stdout if result.returncode == 0 else result.stderr


TOOLS: List[Callable] = [read_file, write_to_file, run_terminal_command]

# --------------------------------------------------------------
# 4️⃣ Prompt（强制 <action> 语法示例）
# --------------------------------------------------------------
# SYSTEM_PROMPT_TEMPLATE 已从 prompt_template.py 导入

# --------------------------------------------------------------
# 5️⃣ 安全的 <action> 解析器
# --------------------------------------------------------------
def parse_action(raw: str) -> Tuple[str, List[Any]]:
    """
    1. 去掉首尾空白、Markdown 代码块（```、`）  
    2. 匹配 ``func_name(arg1, arg2, ...)``  
    3. 通过手写的括号计数把参数切分（支持嵌套、换行）  
    4. 用 ``ast.literal_eval`` 逐个解析为 Python 对象  
    """
    # ① 清理噪声
    cleaned = raw.strip()
    cleaned = re.sub(r"^```+|\n```+$", "", cleaned)   # 去掉 ``` 包裹
    cleaned = cleaned.strip("`").strip()              # 去掉单个 `

    # ② 匹配函数名 + 参数（非贪婪）
    m = re.match(r"(?P<name>\w+)\s*\((?P<args>.*)\)$", cleaned, re.DOTALL)
    if not m:
        raise ValueError(f"无法解析 <action>：{repr(raw)}")

    func_name = m.group("name")
    args_body = m.group("args").strip()
    if not args_body:
        return func_name, []

    # ③ 参数切分（兼容嵌套括号、字符串内的逗号）
    args = []
    depth = 0
    cur = ""
    in_str = False
    quote = None
    for ch in args_body:
        if not in_str:
            if ch in ('"', "'"):
                in_str = True
                quote = ch
                cur += ch
            elif ch == "(":
                depth += 1
                cur += ch
            elif ch == ")":
                depth -= 1
                cur += ch
            elif ch == "," and depth == 0:
                args.append(cur.strip())
                cur = ""
            else:
                cur += ch
        else:
            cur += ch
            if ch == quote and cur[-2] != "\\":   # 前一个字符不是转义符
                in_str = False
                quote = None
    if cur.strip():
        args.append(cur.strip())

    # ④ ast.literal_eval 解析每个参数（安全的 eval）
    parsed = []
    for a in args:
        try:
            parsed.append(ast.literal_eval(a))
        except Exception:
            # 解析失败则保留原字符串（防止模型写的 “foo” 没加引号报错）
            parsed.append(a)
    return func_name, parsed


# --------------------------------------------------------------
# 6️⃣ ReActAgent（核心业务逻辑）
# --------------------------------------------------------------
class ReActAgent:
    """
    ReAct 循环的实现（统一使用 Ollama SDK、日志、流式输出）。
    """

    def __init__(
        self,
        tools: List[Callable],
        model: str,
        project_directory: str,
        host: str = HOST,
        api_key: str | None = API_KEY,
    ):
        # 把工具注册到字典，方便 later lookup
        self.tools = {fn.__name__: fn for fn in tools}
        self.model = model
        self.project_dir = os.path.abspath(project_directory)

        # ---------- ① 构造 Ollama 客户端 ----------
        # Ollama SDK 只接受 host + (可选) headers；没有 api_key 参数
        if api_key:
            # 必须手动把 Bearer token 放进 HTTP Header
            self.client = Client(
                host=host,
                headers={"Authorization": f"Bearer {api_key}"}
            )
        else:
            # 公开实例（不需要鉴权）直接使用 host
            self.client = Client(host=host)

        logger.info(
            "✅ Ollama client 初始化完成 – host=%s – auth=%s",
            host,
            "已提供" if api_key else "无"
        )
    # -----------------------------------------------------------------
    # Public API
    # -----------------------------------------------------------------
    def run(self, user_input: str) -> str:
        """
        主循环：
        1️⃣ 发送 system+question → 得到模型回复（流式）  
        2️⃣ 若出现 <thought> → 打印思考  
        3️⃣ 若出现 <final_answer> → 直接返回  
        4️⃣ 若出现 <action> → 解析并执行工具  
        5️⃣ 若既没有 <action> 也没有 <final_answer> → 把整个回复当作“额外信息”并结束循环
        """
        messages = [
            {"role": "system", "content": self._render_system_prompt()},
            {"role": "user",   "content": f"<question>{user_input}</question>"},
        ]

        while True:
            # ---------- 1️⃣ 与模型对话（流式） ----------
            content = self._chat(messages)

            # ---------- 2️⃣ Thought ----------
            thought = self._extract_tag(content, "thought")
            if thought:
                logger.info("💭 Thought: %s", thought)

            # ---------- 3️⃣ Final Answer ----------
            final = self._extract_tag(content, "final_answer")
            if final:
                logger.info("✅ Final Answer 收到")
                return final

            # ---------- 4️⃣ Action ----------
            raw_action = self._extract_tag(content, "action")
            if raw_action:
                # 正常的 ReAct 步骤：解析并执行工具
                logger.debug("原始 <action> 内容: %s", repr(raw_action))
                try:
                    tool_name, args = parse_action(raw_action)
                except Exception as exc:
                    raise RuntimeError(
                        f"解析 <action> 失败: {exc}\n原始内容: {repr(raw_action)}"
                    )

                logger.info("🔧 Action: %s(%s)", tool_name, ", ".join(map(repr, args)))

                # 终端命令安全确认（白名单已在工具里实现）
                if tool_name == "run_terminal_command":
                    confirm = input("\n执行系统命令？确认 (Y/N) ").strip().lower()
                    if confirm != "y":
                        logger.warning("用户拒绝执行系统命令")
                        return "用户取消执行"

                # 调用实际工具
                try:
                    observation = self.tools[tool_name](*args)
                except Exception as exc:
                    observation = f"工具执行异常: {exc}"
                    logger.exception("工具 %s 调用出错", tool_name)

                logger.info("🔍 Observation: %s", observation)

                # 把本轮模型输出 + 观察结果写回历史，继续下一轮
                messages.append({"role": "assistant", "content": content})
                messages.append(
                    {"role": "user", "content": f"<observation>{observation}</observation>"}
                )
                # 继续循环，模型会基于新历史继续思考
                continue

            # ---------- 5️⃣ 没有 <action> 也没有 <final_answer> ----------
            # 这通常说明模型已经把所有信息写进了正文（可能是“已完成”“没有更多操作”等）
            logger.warning(
                "模型返回既无 <final_answer> 也无 <action>，将返回完整内容作为 fallback。"
            )
            # 把整段内容直接返回（或自行决定其它处理方式）
            return content

    # -----------------------------------------------------------------
    # Private helpers
    # -----------------------------------------------------------------
    def _chat(self, msgs: List[Dict]) -> str:
        """
        使用流式方式向 Ollama 请求模型，并在终端实时打印 token。
        这里额外把模型返回的文字转义序列 ``\\n``（两个字符）替换成真实的换行符。
        """
        logger.info("🟢 正在请求模型 %s …", self.model)
        full = ""

        for part in self.client.chat(model=self.model, messages=msgs, stream=True):
            # part["message"]["content"] 可能包含:
            #   - 真正的换行符 "\n"
            #   - 转义序列 "\\" + "n"  即 "\\n"
            raw_chunk = part["message"]["content"]

            # ① 先把转义序列变成真实换行
            #    （如果已经是换行，这一步不影响；如果是 \"\\n\"，就会被替换）
            chunk = raw_chunk.replace("\\n", "\n")

            # ② 打印到终端（实时）
            print(chunk, end="", flush=True)

            # ③ 收集完整答案，供后续解析使用
            full += chunk

        print()      # 最后补一个换行，把提示光标移到新行
        return full

    @staticmethod
    def _extract_tag(text: str, tag: str) -> str | None:
        """从文本中提取 <tag>…</tag>（不区分大小写）"""
        m = re.search(rf"<{tag}>(.*?)</{tag}>", text, re.DOTALL | re.IGNORECASE)
        return m.group(1).strip() if m else None

    def _render_system_prompt(self) -> str:
        """渲染系统 Prompt（包括工具列表、文件列表、OS）"""
        tool_list = self._tool_descriptions()
        file_list = self._project_files()
        return Template(SYSTEM_PROMPT_TEMPLATE).substitute(
            operating_system=self._os_name(),
            tool_list=tool_list,
            file_list=file_list,
        )

    def _tool_descriptions(self) -> str:
        lines = []
        for fn in self.tools.values():
            name = fn.__name__
            sig = str(inspect.signature(fn))
            doc = (inspect.getdoc(fn) or "").splitlines()[0]
            lines.append(f"- {name}{sig}: {doc}")
        return "\n".join(lines)

    def _project_files(self) -> str:
        """
        返回项目根目录下的文件列表（过滤无关目录/后缀），最多 200 条，
        用逗号分隔，适合放进 Prompt。
        """
        ignore_dirs = {".git", "__pycache__", ".venv", "node_modules", "dist", "build"}
        ignore_exts = {".pyc", ".pyo", ".lock", ".log", ".png", ".jpg", ".jpeg",
                       ".gif", ".svg", ".ico", ".zip", ".tar", ".gz"}

        files = []
        for root, dirs, fnames in os.walk(self.project_dir):
            dirs[:] = [d for d in dirs if d not in ignore_dirs]
            for f in fnames:
                if any(f.lower().endswith(ext) for ext in ignore_exts):
                    continue
                files.append(os.path.abspath(os.path.join(root, f)))

        if len(files) > 200:
            logger.warning("项目文件超过 200 条，仅取前 200 条用于 Prompt")
            files = files[:200]

        return ", ".join(files)

    @staticmethod
    def _os_name() -> str:
        mapping = {"Darwin": "macOS", "Windows": "Windows", "Linux": "Linux"}
        return mapping.get(platform.system(), "Unknown")


# --------------------------------------------------------------
# 7️⃣ CLI 入口（保持原有 click 接口）
# --------------------------------------------------------------
@click.command()
@click.argument(
    "project_directory",
    type=click.Path(exists=True, file_okay=False, dir_okay=True),
)
def main(project_directory: str):
    """启动 ReAct Agent"""
    logger.info("项目目录: %s", project_directory)

    agent = ReActAgent(
        tools=TOOLS,
        model=MODEL,
        project_directory=project_directory,
        host=HOST,
        api_key=API_KEY,
    )

    task = input("请输入任务：")
    answer = agent.run(task)
    print("\n\n✅ Final Answer:\n", answer)


if __name__ == "__main__":
    main()
