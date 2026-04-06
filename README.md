# Simple React Agent

## 项目简介

Simple React Agent是一个基于ReAct（Reasoning + Acting）模式的AI助手，能够通过结构化的思考和行动步骤，高效地完成各种任务。它可以使用多种工具来获取信息、执行操作，并提供清晰、完整的最终答案。

### 核心功能

- **结构化思考**：使用<thought>标签进行详细思考
- **工具使用**：支持文件操作、终端命令执行等多种工具
- **安全执行**：终端命令白名单，防止任意代码执行
- **流式输出**：实时显示AI的思考和操作过程
- **环境感知**：能够感知当前项目的文件结构和环境信息

## 项目结构

```
simple_react_agent/
├── agent.py          # 核心Agent实现
├── prompt_template.py # 提示词模板
├── main.py          # 简单示例
├── pyproject.toml   # 项目依赖配置
├── .env             # 环境变量配置
└── README.md        # 项目说明
```

## 安装指南

### 方法一：使用pip安装依赖

```bash
# 安装依赖
pip install click openai python-dotenv ollama

# 运行
python agent.py <工作目录>
```

### 方法二：使用uv（推荐）

1. 安装uv：[https://docs.astral.sh/uv/guides/install-python/](https://docs.astral.sh/uv/guides/install-python/)

2. 安装依赖：

```bash
uv add click openai python-dotenv ollama

# 运行
uv run agent.py <工作目录>
```

## 配置说明

在项目根目录创建`.env`文件，配置以下环境变量：

```
# OLLAMA API配置
OLLAMA_HOST=https://ollama.com        # 或其他OLLAMA服务地址
OLLAMA_API_KEY=your_api_key_here      # 你的OLLAMA API Key
OLLAMA_MODEL=gpt-oss:120b             # 使用的模型
```

## 使用方法

1. **启动Agent**：

```bash
# 使用pip
python agent.py <工作目录>

# 使用uv
uv run agent.py <工作目录>
```

2. **输入任务**：启动后，会提示你输入任务，例如：

```
请输入任务：查看项目目录结构并统计Python文件数量
```

3. **观察执行过程**：Agent会展示思考过程和执行步骤

4. **查看结果**：最终会输出完整的答案

## 可用工具

### 1. read_file(file_path: str)

读取指定路径的文本文件内容。

**参数**：
- `file_path`：文件的绝对路径

**返回**：文件内容

### 2. write_to_file(file_path: str, content: str)

将内容写入指定路径的文件。

**参数**：
- `file_path`：文件的绝对路径
- `content`：要写入的内容，支持使用`\n`表示换行

**返回**：写入成功信息

### 3. run_terminal_command(command: str)

执行系统终端命令（仅允许白名单中的命令）。

**参数**：
- `command`：要执行的命令

**返回**：命令执行结果

**白名单命令**：`ls`, `dir`, `cat`, `pwd`, `whoami`, `echo`

## 使用示例

### 示例1：文件操作

**任务**：创建一个包含"Hello World"的文本文件

**执行过程**：

```
请输入任务：创建一个包含"Hello World"的文本文件
<thought>我需要创建一个文本文件并写入"Hello World"。我将使用write_to_file工具来完成这个任务。</thought>
<action>write_to_file("/tmp/hello.txt", "Hello World")</action>
<observation>写入成功</observation>
<thought>文件已成功创建并写入内容。我可以验证文件内容是否正确。</thought>
<action>read_file("/tmp/hello.txt")</action>
<observation>Hello World</observation>
<thought>文件内容已验证，任务完成。</thought>
<final_answer>已成功创建包含"Hello World"的文本文件，路径为/tmp/hello.txt。</final_answer>
```

### 示例2：查看项目信息

**任务**：查看项目目录结构并统计Python文件数量

**执行过程**：

```
请输入任务：查看项目目录结构并统计Python文件数量
<thought>我需要先查看项目目录结构，然后统计Python文件的数量。首先使用run_terminal_command工具查看目录结构。</thought>
<action>run_terminal_command("ls -la")</action>
<observation>total 28
drwxr-xr-x  5 user  group  160 Sep 10 14:23 .
drwxr-xr-x  3 user  group   96 Sep 10 14:22 ..
-rw-r--r--  1 user  group  120 Sep 10 14:23 README.md
-rw-r--r--  1 user  group  345 Sep 10 14:23 agent.py
-rw-r--r--  1 user  group  180 Sep 10 14:23 main.py
-rw-r--r--  1 user  group  560 Sep 10 14:23 prompt_template.py
</observation>
<thought>现在我看到了目录结构，有3个Python文件：agent.py、main.py和prompt_template.py。我将使用run_terminal_command工具来统计Python文件数量，以确认我的观察。</thought>
<action>run_terminal_command("find . -name '*.py' | wc -l")</action>
<observation>3</observation>
<thought>统计结果确认了项目中有3个Python文件。现在我可以提供完整答案。</thought>
<final_answer>项目目录结构包含3个Python文件：agent.py、main.py和prompt_template.py。</final_answer>
```

## 注意事项

1. **安全执行**：执行终端命令时会有安全确认，确保只执行安全的命令
2. **路径格式**：工具参数中的文件路径必须使用绝对路径
3. **工具限制**：终端命令仅限于白名单中的命令，以防止安全风险
4. **API Key**：使用前请确保配置了有效的OLLAMA API Key
5. **模型选择**：可以根据需要在.env文件中更改使用的模型

## 扩展与定制

### 添加新工具

要添加新工具，只需在`agent.py`文件中的`TOOLS`列表中添加新的函数即可。确保新函数有清晰的文档字符串，以便在提示词中正确显示。

### 自定义提示词

提示词模板位于`prompt_template.py`文件中，可以根据需要修改和定制，以适应不同的任务需求。

## 故障排除

### 常见问题

1. **ModuleNotFoundError**：缺少依赖包，请使用pip或uv安装所需依赖
2. **API Key错误**：请确保在.env文件中配置了正确的OLLAMA API Key
3. **命令执行失败**：确保执行的命令在白名单中，并且语法正确
4. **文件路径错误**：确保使用绝对路径，并且文件或目录存在

### 日志信息

Agent会输出详细的日志信息，包括：
- 客户端初始化状态
- 思考过程
- 执行的操作
- 工具执行结果
- 最终答案

这些日志信息有助于排查问题和了解Agent的执行过程。

---

希望这个React Agent能够帮助你更高效地完成各种任务！如果有任何问题或建议，欢迎提出。
