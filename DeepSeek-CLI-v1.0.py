# -*- coding: utf-8 -*-
"""
DeepSeekCLI 
"""

import os, sys, json, re, subprocess, tempfile, platform, traceback, shutil
from pathlib import Path
from typing import List, Dict, Optional, Tuple

try:
    from openai import OpenAI
except ImportError as e:
    print("=" * 60)
    print("错误: 需要安装 openai 库。请运行: pip install openai")
    print(str(e))
    print("=" * 60)
    input("按回车键退出...")
    sys.exit(1)

CONFIG_DIR = Path.home() / ".deepseek_cli"
CONFIG_FILE = CONFIG_DIR / "config.json"
DEFAULT_URL = "https://api.deepseek.com"

AVAILABLE_MODELS = {
    "deepseek-v4-flash": "DeepSeek V4 Flash (快速)",
    "deepseek-v4-pro": "DeepSeek V4 Pro (专业)",
    "deepseek-chat": "DeepSeek Chat (将于 2026/07/24 弃用)",
    "deepseek-reasoner": "DeepSeek Reasoner (将于 2026/07/24 弃用)"
}
DEFAULT_MODEL = "deepseek-v4-flash"

SUPPORTED_LANGUAGES = {
    "python": {"ext": ".py", "hint": "https://python.org 下载安装"},
    "javascript": {"ext": ".js", "hint": "https://nodejs.org 下载安装"},
    "typescript": {"ext": ".ts", "hint": "安装 Node.js 后: npm i -g ts-node typescript"},
    "bash": {"ext": ".sh", "hint": "安装 Git Bash 或 WSL"},
    "cmd": {"ext": ".bat", "hint": "Windows 系统自带"},
    "powershell": {"ext": ".ps1", "hint": "Windows 系统自带 PowerShell"}
}

if platform.system() == "Windows":
    try:
        import ctypes
        ctypes.windll.kernel32.SetConsoleMode(ctypes.windll.kernel32.GetStdHandle(-11), 7)
    except:
        pass

class C:
    R = "\033[0m"; B = "\033[1m"; D = "\033[2m"
    RD = "\033[91m"; GN = "\033[92m"; YW = "\033[93m"
    BU = "\033[94m"; MG = "\033[95m"; CY = "\033[96m"; GY = "\033[90m"

class APIManager:
    def __init__(self):
        self.config = self._load()
        self.current = 0

    def _load(self):
        default = {"api_keys": ["", "", ""], "api_url": DEFAULT_URL, "model": DEFAULT_MODEL, "auto": False}
        if CONFIG_FILE.exists():
            try:
                data = json.loads(CONFIG_FILE.read_text(encoding='utf-8'))
                if "auto_execute_code" in data and "auto" not in data:
                    data["auto"] = data.pop("auto_execute_code")
                for k, v in default.items():
                    if k not in data:
                        data[k] = v
                return data
            except:
                pass
        return default

    def save(self):
        CONFIG_DIR.mkdir(exist_ok=True)
        CONFIG_FILE.write_text(json.dumps(self.config, indent=2, ensure_ascii=False), encoding='utf-8')

    def get_key(self):
        for i, k in enumerate(self.config["api_keys"]):
            if k.strip():
                self.current = i
                return k.strip()
        return None

    def set_key(self, i, k):
        while len(self.config["api_keys"]) <= i:
            self.config["api_keys"].append("")
        self.config["api_keys"][i] = k
        self.save()

    def get_url(self):
        return self.config["api_url"]

    def set_url(self, u):
        self.config["api_url"] = u
        self.save()

    def get_model(self):
        return self.config["model"]

    def set_model(self, m):
        if m in AVAILABLE_MODELS:
            self.config["model"] = m
            self.save()
            return True
        return False

    def get_auto(self):
        return self.config.get("auto", False)

    def set_auto(self, v):
        self.config["auto"] = v
        self.save()

class RuntimeDetector:
    def __init__(self):
        self.available = {}
        self.detect()

    def detect(self):
        print(f"\n{C.CY}{'─'*50}{C.R}")
        print(f"{C.B}正在检测系统运行时环境...{C.R}")
        for lang, info in SUPPORTED_LANGUAGES.items():
            ok = False
            if lang == "python":
                for c in ("python", "python3", "py"):
                    if shutil.which(c):
                        ok = True
                        break
            elif lang == "javascript":
                if shutil.which("node"):
                    ok = True
            elif lang == "typescript":
                if shutil.which("ts-node"):
                    ok = True
            elif lang == "bash":
                if shutil.which("bash"):
                    ok = True
            elif lang == "cmd":
                if platform.system() == "Windows":
                    ok = True
            elif lang == "powershell":
                if shutil.which("powershell") or shutil.which("pwsh"):
                    ok = True
            self.available[lang] = ok
            status = f"{C.GN}已安装{C.R}" if ok else f"{C.RD}未安装{C.R}"
            print(f"  {status} {lang}")
        print(f"{C.CY}{'─'*50}{C.R}\n")

    def has(self, lang):
        return self.available.get(lang, False)

class CodeExecutor:
    def __init__(self, detector):
        self.det = detector

    def extract(self, text):
        return [(l.lower().strip() or 'python', c.strip()) for l, c in re.findall(r'```(\w*)\n(.*?)```', text, re.DOTALL)]

    def detect_lang(self, hint, code):
        h = hint.lower()
        m = {"py": "python", "js": "javascript", "ts": "typescript", "sh": "bash", "bat": "cmd", "ps1": "powershell"}
        if h in m:
            return m[h]
        if h in m.values():
            return h
        if code.startswith("#!/bin/bash"):
            return "bash"
        if "Write-Host" in code:
            return "powershell"
        if code.startswith("@echo"):
            return "cmd"
        return "python"

    def run(self, lang, code, timeout=30):
        if not self.det.has(lang):
            return False, f"运行时未安装: {lang}"
        try:
            return getattr(self, f"_run_{lang}")(code, timeout)
        except Exception as e:
            return False, str(e)

    def _tmp(self, code, ext):
        with tempfile.NamedTemporaryFile(mode='w', suffix=ext, delete=False, encoding='utf-8') as f:
            f.write(code)
            return f.name

    def _exec(self, cmd, timeout):
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, encoding='utf-8', errors='replace')
        out = (r.stdout or "") + ("\n[stderr]\n" + r.stderr if r.stderr else "")
        return r.returncode, out or "执行完成（无输出）"

    def _clean(self, p):
        if p:
            try:
                Path(p).unlink()
            except:
                pass

    def _run_python(self, c, t):
        p = self._tmp(c, '.py')
        try:
            return (lambda rc, o: (rc == 0, o))(*self._exec([shutil.which("python") or "python", p], t))
        except subprocess.TimeoutExpired:
            return False, f"执行超时（{t}秒）"
        finally:
            self._clean(p)

    def _run_javascript(self, c, t):
        p = self._tmp(c, '.js')
        try:
            return (lambda rc, o: (rc == 0, o))(*self._exec(["node", p], t))
        except subprocess.TimeoutExpired:
            return False, f"执行超时（{t}秒）"
        finally:
            self._clean(p)

    def _run_typescript(self, c, t):
        p = self._tmp(c, '.ts')
        try:
            return (lambda rc, o: (rc == 0, o))(*self._exec(["npx", "ts-node", p], t))
        except subprocess.TimeoutExpired:
            return False, f"执行超时（{t}秒）"
        finally:
            self._clean(p)

    def _run_bash(self, c, t):
        p = self._tmp(c, '.sh')
        os.chmod(p, 0o755)
        try:
            return (lambda rc, o: (rc == 0, o))(*self._exec(["bash", p], t))
        except subprocess.TimeoutExpired:
            return False, f"执行超时（{t}秒）"
        finally:
            self._clean(p)

    def _run_cmd(self, c, t):
        p = self._tmp(c, '.bat')
        try:
            return (lambda rc, o: (rc == 0, o))(*self._exec(["cmd.exe", "/c", p], t))
        except subprocess.TimeoutExpired:
            return False, f"执行超时（{t}秒）"
        finally:
            self._clean(p)

    def _run_powershell(self, c, t):
        p = self._tmp(c, '.ps1')
        try:
            return (lambda rc, o: (rc == 0, o))(*self._exec(["powershell", "-ExecutionPolicy", "Bypass", "-File", p], t))
        except subprocess.TimeoutExpired:
            return False, f"执行超时（{t}秒）"
        finally:
            self._clean(p)

class DeepSeekCLI:
    def __init__(self):
        self.api = APIManager()
        self.rt = RuntimeDetector()
        self.exec = CodeExecutor(self.rt)
        self.client = None
        self.msgs = []
        self.last_exec = None
        self._init_client()

    def _init_client(self):
        key = self.api.get_key()
        if key:
            self.client = OpenAI(api_key=key, base_url=self.api.get_url())

    def setup(self):
        print(f"\n{C.B}{C.CY}╔══════════════════════════════════════════╗{C.R}")
        print(f"{C.B}{C.CY}║     DeepSeek CLI 设置向导   需管理员(右键管理员模式运行)    ║{C.R}")
        print(f"{C.B}{C.CY}╚══════════════════════════════════════════╝{C.R}\n")

        print(f"{C.YW}提示: 可使用管理员权限运行以创建系统环境变量{C.R}")
        print(f"{C.YW}或直接在本软件内配置 API 密钥\n{C.R}")

        # 步骤 1: API 地址
        print(f"{C.B}步骤 1: 设置 API 地址{C.R}")
        url = input(f"DeepSeekURL [{DEFAULT_URL}]: ").strip()
        self.api.set_url(url or DEFAULT_URL)
        print(f"{C.GN}✓ API 地址已设置{C.R}")

        # 步骤 2: API 密钥
        print(f"\n{C.B}步骤 2: 设置 API 密钥（最多 3 个）{C.R}")
        print(f"{C.D}至少需要输入 1 个密钥{C.R}\n")
        for i in range(3):
            key_name = f"DeepseekApiKey{i+1}"
            old = self.api.config["api_keys"][i] if i < len(self.api.config["api_keys"]) else ""
            if old:
                masked = old[:8] + "..." + old[-4:] if len(old) > 12 else "***"
                prompt = f"{key_name} (当前: {masked})"
            else:
                prompt = key_name
            key = input(f"{prompt}: ").strip()
            if key:
                self.api.set_key(i, key)
                print(f"{C.GN}✓ 已保存{C.R}")
            elif not old and i == 0:
                while not key:
                    key = input(f"{C.RD}至少需要一个密钥，请重新输入: {C.R}").strip()
                self.api.set_key(0, key)

        # 步骤 3: 模型选择
        print(f"\n{C.B}步骤 3: 选择默认模型{C.R}")
        for j, (name, desc) in enumerate(AVAILABLE_MODELS.items(), 1):
            print(f"  {j}. {C.CY}{name}{C.R} - {desc}")
        choice = input(f"请选择 [1-{len(AVAILABLE_MODELS)}，默认 1]: ").strip()
        mdl_list = list(AVAILABLE_MODELS.keys())
        selected = mdl_list[int(choice) - 1] if choice.isdigit() and 1 <= int(choice) <= len(mdl_list) else DEFAULT_MODEL
        self.api.set_model(selected)
        print(f"{C.GN}✓ 当前模型: {self.api.get_model()}{C.R}")

        # 步骤 4: 自动执行
        print(f"\n{C.B}步骤 4: 代码执行设置{C.R}")
        print(f"{C.YW}⚠ 自动执行代码可能存在安全风险{C.R}")
        auto = input("自动执行 AI 生成的代码？(y/N): ").strip().lower() in ('y', 'yes')
        self.api.set_auto(auto)
        mode = f"{C.GN}自动执行{C.R}" if auto else f"{C.YW}手动确认{C.R}"
        print(f"{C.GN}✓ 代码执行模式: {mode}{C.R}")

        print(f"\n{C.GN}设置完成！正在启动...{C.R}\n")
        self._init_client()

    def banner(self):
        print(f"\n{C.B}{C.CY}╔══════════════════════════════════╗{C.R}")
        print(f"{C.B}{C.CY}║      DeepSeek CLI v1.0           ║{C.R}")
        print(f"{C.B}{C.CY}║  Made by LYM2394,YMXH4682       ║{C.R}")
        print(f"{C.B}{C.CY}╚══════════════════════════════════╝{C.R}")
        avail = sum(self.rt.available.values())
        auto = f"{C.GN}自动{C.R}" if self.api.get_auto() else f"{C.YW}确认模式{C.R}"
        print(f"模型: {C.CY}{self.api.get_model()}{C.R}  |  运行时: {C.GN}{avail}{C.R}/{len(SUPPORTED_LANGUAGES)}")
        print(f"代码执行: {auto}")
        print(f"输入 {C.GN}/help{C.R} 查看命令 | {C.GN}/exit{C.R} 退出\n")
        print(f"输入 {C.GN}/fxsc{C.R} 分析命令输出 | {C.GN}/save{C.R} 保存对话\n")
        print(f"输入 {C.GN}/models [模型]{C.R} 分析命令输出 | {C.GN}/load{C.R} 加载对话\n")
        print('''
模型列表:
DeepSeek V4 Flash (快速)
DeepSeek V4 Pro (专业)
DeepSeek Chat (将于 2026/07/24 弃用)
DeepSeek Reasoner (将于 2026/07/24 弃用)
默认模型deepseek-v4-flash
''')

    def help(self):
        print(f"""
{C.B}可用命令:{C.R}
  {C.GN}/help{C.R}           显示帮助
  {C.GN}/exit{C.R}           退出程序
  {C.GN}/clear{C.R}          清除对话历史
  {C.GN}/models{C.R}         查看可用模型
  {C.GN}/model <名称>{C.R}   切换模型
  {C.GN}/runtimes{C.R}       查看运行时状态
  {C.GN}/keys{C.R}           查看 API 密钥
  {C.GN}/key <1-3>{C.R}      切换 API 密钥
  {C.GN}/autoexec{C.R}       切换自动执行
  {C.GN}/fxsc{C.R}           AI 分析上次执行结果
  {C.GN}/setup{C.R}          重新设置向导
  {C.GN}/save{C.R}           保存对话
  {C.GN}/load{C.R}           加载对话

{C.B}支持的语言:{C.R}
  Python, JavaScript, TypeScript, Bash, CMD, PowerShell
""")

    def cmd(self, inp):
        p = inp.strip().split(maxsplit=1)
        c = p[0].lower()
        a = p[1] if len(p) > 1 else ""
        if c == "/exit":
            print(f"{C.CY}再见！{C.R}")
            return True
        elif c == "/help":
            self.help()
        elif c == "/clear":
            self.msgs.clear()
            self.last_exec = None
            print(f"{C.GN}✓ 对话历史已清除{C.R}")
        elif c == "/models":
            for n, d in AVAILABLE_MODELS.items():
                cur = f" {C.GN}← 当前{C.R}" if n == self.api.get_model() else ""
                print(f"  {C.CY}{n}{C.R} - {d}{cur}")
        elif c == "/model":
            if a in AVAILABLE_MODELS:
                self.api.set_model(a)
                print(f"{C.GN}✓ 已切换到: {a}{C.R}")
            elif a:
                print(f"{C.RD}未知模型: {a}{C.R}")
            else:
                print(f"当前模型: {C.CY}{self.api.get_model()}{C.R}")
        elif c == "/runtimes":
            for l, ok in self.rt.available.items():
                status = f"{C.GN}已安装{C.R}" if ok else f"{C.RD}未安装{C.R}"
                print(f"  {status} {l}")
        elif c == "/keys":
            for i, k in enumerate(self.api.config["api_keys"]):
                if k:
                    masked = k[:8] + "..." + k[-4:]
                    cur = f" {C.GN}← 当前{C.R}" if i == self.api.current else ""
                    print(f"  Key{i+1}: {masked}{cur}")
                else:
                    print(f"  Key{i+1}: {C.GY}未设置{C.R}")
        elif c == "/key":
            if a.isdigit() and 1 <= int(a) <= 3:
                idx = int(a) - 1
                if idx < len(self.api.config["api_keys"]) and self.api.config["api_keys"][idx]:
                    self.api.current = idx
                    self._init_client()
                    print(f"{C.GN}✓ 已切换到 Key {a}{C.R}")
                else:
                    print(f"{C.RD}Key {a} 未设置{C.R}")
            else:
                print(f"{C.YW}用法: /key <1-3>{C.R}")
        elif c == "/autoexec":
            cur = self.api.get_auto()
            self.api.set_auto(not cur)
            mode = f"{C.GN}自动执行{C.R}" if not cur else f"{C.YW}手动确认{C.R}"
            print(f"代码执行模式: {mode}")
        elif c == "/fxsc":
            self._analyze()
        elif c == "/setup":
            self.setup()
        elif c == "/save":
            fn = a or "conversation.json"
            data = {"model": self.api.get_model(), "messages": self.msgs}
            (CONFIG_DIR / fn).write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding='utf-8')
            print(f"{C.GN}✓ 已保存至: {fn}{C.R}")
        elif c == "/load":
            fn = a or "conversation.json"
            pth = CONFIG_DIR / fn
            if pth.exists():
                d = json.loads(pth.read_text(encoding='utf-8'))
                self.msgs = d.get("messages", [])
                if "model" in d:
                    self.api.set_model(d["model"])
                print(f"{C.GN}✓ 已加载 ({len(self.msgs)} 条消息){C.R}")
            else:
                print(f"{C.RD}文件不存在: {fn}{C.R}")
        else:
            print(f"{C.RD}未知命令: {c}{C.R}")
        return False

    def _input(self):
        try:
            line = input(f"{C.B}{C.BU}你 > {C.R}")
            if line.endswith("\\") and not line.endswith("\\\\"):
                lines = [line[:-1]]
                while True:
                    nxt = input(f"{C.D}... {C.R}")
                    if nxt.endswith("\\") and not nxt.endswith("\\\\"):
                        lines.append(nxt[:-1])
                    else:
                        lines.append(nxt[:-1] if nxt.endswith("\\\\") else nxt)
                        break
                return "\n".join(lines)
            return line[:-1] if line.endswith("\\\\") else line
        except (EOFError, KeyboardInterrupt):
            return None

    def _do_code_blocks(self, content):
        blocks = self.exec.extract(content)
        if not blocks:
            return False
        auto = self.api.get_auto()
        for i, (lang_hint, code) in enumerate(blocks):
            lang = self.exec.detect_lang(lang_hint, code)
            print(f"\n{C.YW}{'─'*40}{C.R}")
            print(f"{C.B}检测到代码块 #{i+1}: {C.CY}{lang}{C.R}")
            preview = code[:200] + ('...' if len(code) > 200 else '')
            print(f"{C.D}{preview}{C.R}")
            if not self.rt.has(lang):
                hint = SUPPORTED_LANGUAGES.get(lang, {}).get("hint", "未知")
                print(f"{C.RD}✗ {lang} 运行时未安装{C.R}")
                print(f"{C.YW}安装提示: {hint}{C.R}")
                self.last_exec = {"ok": False, "lang": lang, "code": code, "out": f"运行时未安装: {lang}"}
                continue
            doit = auto
            if not auto:
                ch = input(f"{C.B}是否执行？[y/N/e(编辑)]: {C.R}").strip().lower()
                if ch in ('y', 'yes'):
                    doit = True
                elif ch == 'e':
                    print(f"{C.CY}请输入修改后的代码 (输入 END 结束):{C.R}")
                    new_lines = []
                    while True:
                        l = input()
                        if l.strip().upper() == 'END':
                            break
                        new_lines.append(l)
                    code = '\n'.join(new_lines)
                    doit = True
            if doit:
                print(f"{C.CY}正在执行...{C.R}")
                ok, out = self.exec.run(lang, code)
                result = f"{C.GN}✓ 执行成功{C.R}" if ok else f"{C.RD}✗ 执行失败{C.R}"
                print(result)
                print(f"{C.D}{out[:300]}{C.R}")
                self.last_exec = {"ok": ok, "lang": lang, "code": code, "out": out}
                status_text = "成功" if ok else "失败"
                self.msgs.append({
                    "role": "user",
                    "content": f"[系统] 代码执行结果 ({lang}, {status_text}):\n{out}\n\n请继续。"
                })
                if i == len(blocks) - 1:
                    self._stream()
                    return True
        return False

    def _analyze(self):
        if not self.last_exec:
            print(f"{C.YW}没有可分析的执行结果。请先让 AI 生成并执行代码。{C.R}")
            return
        r = self.last_exec
        status = "成功" if r["ok"] else "失败"
        lines = [
            "请分析以下代码执行结果：",
            f"语言: {r['lang']}",
            f"状态: {status}",
            "代码:",
            "```",
            r["code"][:1000],
            "```",
            "输出:",
            "```",
            r["out"][:2000],
            "```",
            "分析结果,改进代码"
        ]
        prompt = "\n".join(lines)
        self.msgs.append({"role": "user", "content": prompt})
        self._stream()

    def _stream(self):
        if not self.client:
            print(f"{C.RD}API 客户端未初始化，请检查 API 密钥{C.R}")
            return
        print(f"{C.B}{C.MG}Deepseek > {C.R}", end="", flush=True)
        try:
            resp = self.client.chat.completions.create(
                model=self.api.get_model(),
                messages=self.msgs,
                stream=True
            )
            full = ""
            for chunk in resp:
                if chunk.choices and chunk.choices[0].delta.content:
                    txt = chunk.choices[0].delta.content
                    print(txt, end="", flush=True)
                    full += txt
            print()
            if full:
                self.msgs.append({"role": "assistant", "content": full})
                if '```' in full:
                    self._do_code_blocks(full)
        except Exception as e:
            print(f"\n{C.RD}请求错误: {e}{C.R}")
            traceback.print_exc()

    def run(self):
        if not self.api.get_key():
            self.setup()
            if not self.client:
                print(f"{C.RD}无法初始化，请检查配置{C.R}")
                input("按回车退出...")
                return

        self.banner()
        while True:
            try:
                u = self._input()
                if u is None:
                    print(f"{C.CY}再见！{C.R}")
                    break
                if not u.strip():
                    continue
                if u.startswith("/"):
                    if self.cmd(u):
                        break
                    continue
                self.msgs.append({"role": "user", "content": u})
                self._stream()
            except KeyboardInterrupt:
                print(f"\n{C.YW}操作中断{C.R}")
                continue
            except Exception as e:
                print(f"{C.RD}发生错误: {e}{C.R}")
        input(f"\n{C.CY}按回车键退出...{C.R}")

def main():
    if sys.version_info < (3, 7):
        print("需要 Python 3.7 或更高版本")
        input("按回车退出...")
        sys.exit(1)
    DeepSeekCLI().run()

if __name__ == "__main__":
    main()
