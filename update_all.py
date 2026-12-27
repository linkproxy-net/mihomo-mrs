import sys
try:
    sys.stdout.reconfigure(encoding='utf-8')
except Exception:
    pass
import os
import re
import urllib.request
import subprocess
import ipaddress
import time
from datetime import datetime

# 确保脚本工作目录始终为当前脚本所在文件夹
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR:
    os.chdir(BASE_DIR)

LOG_FILE = os.path.join(BASE_DIR, "update.log")

# 严格合法域名校验（彻底过滤 a*.com、api.*.com、xhamster.*、.qq.c 及 HTML 错误页脏文本）
VALID_DOMAIN_RE = re.compile(
    r"^(?:[a-z0-9_](?:[a-z0-9_-]{0,61}[a-z0-9_])?\.)+(?:[a-z]{2,63}|xn--[a-z0-9-]{2,59})$"
)


class TeeLogger:
    """同时输出到控制台和本地 update.log，便于排查凌晨定时任务日志"""
    def __init__(self, stream, log_fp):
        self.stream = stream
        self.log_fp = log_fp

    def write(self, data):
        if self.stream:
            try:
                self.stream.write(data)
            except Exception:
                pass
        if self.log_fp:
            self.log_fp.write(data)
            self.log_fp.flush()

    def flush(self):
        if self.stream:
            try:
                self.stream.flush()
            except Exception:
                pass
        if self.log_fp:
            self.log_fp.flush()


# ==================== 1. 数据源配置 ====================
# AI 分流源（去广告已迁至路由器 AdGuard Home，本脚本仅维护 AI 分流规则）
V2FLY_BASE_URL = "https://raw.githubusercontent.com/v2fly/domain-list-community/master/data/"
VPSDANCE_URL = "https://raw.githubusercontent.com/VPSDance/ai-proxy-rules/main/rules/clash/global.yaml"

AI_CLASH_LISTS = {
    "ACL4SSR_AI": "https://raw.githubusercontent.com/ACL4SSR/ACL4SSR/master/Clash/Ruleset/AI.list",
    "BM7_OpenAI": "https://raw.githubusercontent.com/blackmatrix7/ios_rule_script/master/rule/Clash/OpenAI/OpenAI.list",
    "BM7_Claude": "https://raw.githubusercontent.com/blackmatrix7/ios_rule_script/master/rule/Clash/Claude/Claude.list",
    "BM7_Anthropic": "https://raw.githubusercontent.com/blackmatrix7/ios_rule_script/master/rule/Clash/Anthropic/Anthropic.list",
    "BM7_Gemini": "https://raw.githubusercontent.com/blackmatrix7/ios_rule_script/master/rule/Clash/BardAI/BardAI.list",
    "BM7_Copilot": "https://raw.githubusercontent.com/blackmatrix7/ios_rule_script/master/rule/Clash/Copilot/Copilot.list",
}

AI_METACUBEX_LISTS = {
    "MetaCubeX_Perplexity": "https://raw.githubusercontent.com/MetaCubeX/meta-rules-dat/meta/geo/geosite/perplexity.list",
    "MetaCubeX_xAI": "https://raw.githubusercontent.com/MetaCubeX/meta-rules-dat/meta/geo/geosite/xai.list",
    "MetaCubeX_Groq": "https://raw.githubusercontent.com/MetaCubeX/meta-rules-dat/meta/geo/geosite/groq.list",
    "MetaCubeX_Anthropic": "https://raw.githubusercontent.com/MetaCubeX/meta-rules-dat/meta/geo/geosite/anthropic.list",
}

# 自定义 AI 补充域（后缀通配 +.）：收口 config.yaml 手写域 + 补齐遗漏 AI 域
CUSTOM_AI_SUFFIX_DOMAINS = {
    # Antigravity / Google AI 补齐与后缀升级
    "cloudaicompanion.googleapis.com",
    "alkalimakersuite-pa.clients6.google.com",
    "ai.google",
    "idx.google.com",
    "firebase.studio",
    "mariner.google",
    # Meta（按需保留整域锁美国）
    "meta.com",
    # AWS / Kiro / Bedrock 控制台与认证域（不含过宽的 amazonaws.com 与零售 amazon.com，避免误伤亚服游戏与美亚日亚）
    "aws",
    "aws.amazon.com",
    "amazonwebservices.com",
    "aws.a2z.com",
    "harmony.a2z.com",
    "awswaf.com",
    "amazoncognito.com",
    "sso.us-east-1.amazonaws.com",
    "sso.us-west-2.amazonaws.com",
    "sso.eu-central-1.amazonaws.com",
    "sso-portal.us-east-1.amazonaws.com",
    "sso-portal.us-west-2.amazonaws.com",
    "sso-portal.eu-central-1.amazonaws.com",
    "uuapi.io",
    # 其他海外 AI 补齐（含 Pickle 全家桶与认证）
    "klingai.com",
    "hailuoai.video",
    "pickle.com",
    "picklemem.com",
    "getpickle.ai",
    "stytch.com",
}

# 自定义 AI 精确域（无通配）：谷歌账号认证/付款/地区条款 + Kiro/AWS 认证与身份接口（防跨区跳 IP）
CUSTOM_AI_EXACT_DOMAINS = {
    "accounts.google.com",
    "oauth2.googleapis.com",
    "myaccount.google.com",
    "policies.google.com",
    "pay.google.com",
    "payments.google.com",
    "one.google.com",
    "play.google.com",
    "autopush-cloudcode-pa.googleapis.com",
    # Kiro / AWS Builder ID / SSO OIDC / Cognito / STS / IAM / Captcha
    "oidc.us-east-1.amazonaws.com",
    "oidc.us-west-2.amazonaws.com",
    "oidc.eu-central-1.amazonaws.com",
    "sso-oidc.us-east-1.amazonaws.com",
    "sso-oidc.us-west-2.amazonaws.com",
    "sso-oidc.eu-central-1.amazonaws.com",
    "codewhisperer.eu-central-1.amazonaws.com",
    "cognito-idp.us-east-1.amazonaws.com",
    "cognito-idp.us-west-2.amazonaws.com",
    "cognito-idp.eu-central-1.amazonaws.com",
    "cognito-identity-fips.us-east-1.amazonaws.com",
    "cognito-identity-fips.us-west-2.amazonaws.com",
    "sts.amazonaws.com",
    "sts.us-east-1.amazonaws.com",
    "sts.us-west-2.amazonaws.com",
    "iam.amazonaws.com",
    "amcs-captcha-prod-us-east-1.s3.dualstack.us-east-1.amazonaws.com",
    # Pickle 实时音视频 LiveKit 通道
    "pickle-u5w3ao7e.livekit.cloud",
    "pickle-u5w3ao7e.turn.livekit.cloud",
}

# AI 剔除脏域名：避免把国内必应/Office、字节静态 CDN、GCP 存储、CF API 等非 AI 流量劫去美国
AI_BLACKLIST = {
    "www.bing.com",
    "r.bing.com",
    "api.msn.com",
    "assets.msn.com",
    "odc.officeapps.live.com",
    "location.microsoft.com",
    "self.events.data.microsoft.com",
    "storage.googleapis.com",
    "api.cloudflare.com",
    "lf3-static.bytednsdoc.com",
    "starling.zijieapi.com",
    "byteoversea.com",
    "envato.com",
    "envato-static.com",
    "envatousercontent.com",
    "themeforest.net",
    "spacexsi.com",
    "sillylittleguy.org",
}

MIN_AI_COUNT = 250


def to_jsdelivr_url(raw_url):
    """将 raw.githubusercontent.com 转换为 testingcf.jsdelivr.net 镜像地址"""
    m = re.match(r"^https://raw\.githubusercontent\.com/([^/]+)/([^/]+)/([^/]+)/(.*)$", raw_url)
    if not m:
        return None
    owner, repo, branch, path = m.groups()
    return f"https://testingcf.jsdelivr.net/gh/{owner}/{repo}@{branch}/{path}"


def fetch(url, retries=3):
    urls_to_try = [url]
    if "raw.githubusercontent.com" in url:
        mirror = to_jsdelivr_url(url)
        if mirror:
            urls_to_try.append(mirror)

    for target_url in urls_to_try:
        for attempt in range(retries):
            try:
                req = urllib.request.Request(target_url, headers={'User-Agent': 'Mozilla/5.0'})
                with urllib.request.urlopen(req, timeout=15) as resp:
                    if getattr(resp, 'status', 200) != 200:
                        continue
                    body = resp.read().decode('utf-8', errors='ignore')
                    head = body.lstrip()[:64].lower()
                    if not body.strip() or head.startswith(('<!doctype', '<html', '<head')):
                        continue
                    return body
            except Exception:
                time.sleep(1)

    print(f"[-] 拉取失败: {url}")
    return ""


def is_ip(addr):
    try:
        ipaddress.ip_address(addr)
        return True
    except ValueError:
        return False


def is_domain_or_sub(domain, rule_set):
    parts = domain.split('.')
    return any('.'.join(parts[i:]) in rule_set for i in range(len(parts)))


# ==================== 2. 生成 AI 分流规则 ====================
ai_domains = set()
ai_exact_domains = set()


def add_ai_domain(d, exact=False):
    d = d.split('#')[0].split('@')[0].strip().lower()
    d = d.replace("'", "").replace('"', "").rstrip('.')
    for prefix in ('+.', '*.', '.'):
        if d.startswith(prefix):
            d = d[len(prefix):]
            exact = False
    if not d or is_ip(d):
        return
    if d not in CUSTOM_AI_SUFFIX_DOMAINS and not VALID_DOMAIN_RE.match(d):
        return
    if exact:
        ai_exact_domains.add(d)
    else:
        ai_domains.add(d)


def parse_v2fly(name, visited=None, require_non_empty=False):
    if visited is None:
        visited = set()
    if name in visited:
        return
    visited.add(name)
    content = fetch(V2FLY_BASE_URL + name)
    if require_non_empty and not content:
        raise RuntimeError(f"AI 核心上游源拉取失败: v2fly/{name}")
    for line in content.splitlines():
        line = line.split('#')[0].strip()
        if not line:
            continue
        if line.startswith('include:'):
            parse_v2fly(line.split(':', 1)[1].split('@')[0].strip(), visited, require_non_empty=False)
        elif line.startswith('full:'):
            add_ai_domain(line.split(':', 1)[1], exact=True)
        elif line.startswith('domain:'):
            add_ai_domain(line.split(':', 1)[1], exact=False)
        elif ':' not in line:
            add_ai_domain(line, exact=False)


def stage_ai():
    ai_domains.clear()
    ai_exact_domains.clear()
    print("\n[+] 开始处理 AI 分流规则 (v2fly + Clash Lists + MetaCubeX + VPSDance + 自定义补齐)...")

    # 1. v2fly 递归
    print(" -> 抓取 v2fly category-ai-!cn...")
    parse_v2fly('category-ai-!cn', require_non_empty=True)

    # 2. Clash Lists (OpenAI, Claude, Anthropic, Gemini, Copilot, ACL4SSR)
    for name, url in AI_CLASH_LISTS.items():
        print(f" -> 抓取 {name}...")
        content = fetch(url)
        if not content:
            raise RuntimeError(f"AI 上游源拉取失败: {name} ({url})")
        for line in content.splitlines():
            line = line.split('#')[0].strip()
            if not line:
                continue
            parts = line.split(',')
            if len(parts) >= 2:
                t, val = parts[0].strip().upper(), parts[1].strip()
                if t == 'DOMAIN-SUFFIX':
                    add_ai_domain(val, exact=False)
                elif t == 'DOMAIN':
                    add_ai_domain(val, exact=True)

    # 3. MetaCubeX 扩展 (Perplexity, xAI/Grok, Groq, Anthropic/Claude Code)
    for name, url in AI_METACUBEX_LISTS.items():
        print(f" -> 抓取 {name}...")
        content = fetch(url)
        if not content:
            raise RuntimeError(f"AI 上游源拉取失败: {name} ({url})")
        for line in content.splitlines():
            line = line.split('#')[0].strip()
            if not line:
                continue
            if line.startswith(('+.', '*.', '.')):
                add_ai_domain(line, exact=False)
            else:
                add_ai_domain(line, exact=True)

    # 4. VPSDance
    print(" -> 抓取 VPSDance...")
    content = fetch(VPSDANCE_URL)
    if not content:
        raise RuntimeError(f"AI 上游源拉取失败: VPSDance ({VPSDANCE_URL})")
    for line in content.splitlines():
        line = line.strip()
        if line.startswith('- '):
            parts = line[2:].strip().split(',')
            if len(parts) >= 2:
                t, val = parts[0].strip().upper(), parts[1].strip()
                if t == 'DOMAIN-SUFFIX':
                    add_ai_domain(val, exact=False)
                elif t == 'DOMAIN':
                    add_ai_domain(val, exact=True)

    # 5. 注入自定义 AI / 谷歌账号 / Meta / AWS 补充域
    for d in CUSTOM_AI_SUFFIX_DOMAINS:
        ai_domains.add(d)
    for d in CUSTOM_AI_EXACT_DOMAINS:
        ai_exact_domains.add(d)

    # 6. 剔除越界脏域名
    cleaned_suffix = {d for d in ai_domains if not is_domain_or_sub(d, AI_BLACKLIST)}
    cleaned_exact = {d for d in ai_exact_domains if not is_domain_or_sub(d, AI_BLACKLIST)}

    # 7. 上下级智能包含去重
    sorted_d = sorted(cleaned_suffix, key=lambda x: len(x.split('.')))
    optimized = set()
    for d in sorted_d:
        parts = d.split('.')
        covered = any('.'.join(parts[i:]) in optimized for i in range(1, len(parts)))
        if not covered:
            optimized.add(d)

    final_rules = {f"+.{d}" for d in optimized}
    for d in cleaned_exact:
        parts = d.split('.')
        if not any('.'.join(parts[i:]) in optimized for i in range(len(parts))):
            final_rules.add(d)

    if len(final_rules) < MIN_AI_COUNT:
        raise RuntimeError(f"AI 规则条目异常过少 ({len(final_rules)} < {MIN_AI_COUNT})，已中止写入防止覆盖旧规则！")

    sorted_final = sorted(final_rules)
    with open("ai.txt.tmp", "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(sorted_final) + "\n")

    # 同步输出 Shadowrocket / Surge 专用 RULE-SET 格式（DOMAIN-SUFFIX / DOMAIN）
    sr_ai_rules = [
        f"DOMAIN-SUFFIX,{r[2:]}" if r.startswith("+.") else f"DOMAIN,{r}"
        for r in sorted_final
    ]
    with open("ai.list.tmp", "w", encoding="utf-8", newline="\n") as f:
        f.write("# Shadowrocket / Surge RULE-SET (auto-generated)\n")
        f.write("\n".join(sr_ai_rules) + "\n")

    print(f"[OK] AI 规则合并清洗完成: {len(sorted_final)} 条 -> 暂存 ai.txt.tmp & ai.list.tmp")


# ==================== 3. 调用 Mihomo 编译为 .mrs 并原子替换 ====================
def compile_mrs_staged(txt_tmp, mrs_tmp):
    mihomo_bin = "mihomo.exe" if os.name == 'nt' else "mihomo"
    if not os.path.exists(mihomo_bin):
        mihomo_bin = "mihomo"

    cmd = [mihomo_bin, "convert-ruleset", "domain", "text", txt_tmp, mrs_tmp]
    subprocess.run(cmd, check=True)
    size_kb = os.path.getsize(mrs_tmp) / 1024
    if size_kb <= 0:
        raise RuntimeError(f"编译产物 {mrs_tmp} 大小为 0 KB！")
    print(f"[OK] 成功编译 {mrs_tmp} ({size_kb:.2f} KB)")


def commit_staged_files(targets):
    for dst in targets:
        os.replace(f"{dst}.tmp", dst)
    print(f"[OK] 已原子更新全部规则文件: {', '.join(targets)}")


def cleanup_temp_files(targets):
    for dst in targets:
        tmp = f"{dst}.tmp"
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except Exception:
                pass


def purge_jsdelivr_cache():
    files = ["ai.mrs", "ai.list"]
    print("[+] 正在刷新 jsDelivr CDN 边缘缓存...")
    for fname in files:
        url = f"https://purge.jsdelivr.net/gh/linkproxy-net/mihomo-mrs@main/{fname}"
        try:
            req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
            with urllib.request.urlopen(req, timeout=10) as resp:
                resp.read()
            print(f" -> 已刷新缓存: {fname}")
        except Exception as e:
            print(f" -> [WARN] 缓存刷新跳过 ({fname}): {e}")


# ==================== 4. 自动提交并推送到 Git ====================
def auto_push():
    cwd = os.path.dirname(os.path.abspath(__file__))
    print("\n[+] 正在检查变动并同步推送到 Git 远程仓库...")
    res = subprocess.run(["git", "status"], cwd=cwd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError("当前目录尚未关联 Git 仓库。")

    subprocess.run(
        ["git", "add", "ai.mrs", "ai.txt", "ai.list", "README.md", "update_all.py", ".gitignore"],
        cwd=cwd,
        check=True,
    )
    diff = subprocess.run(["git", "diff", "--cached", "--quiet"], cwd=cwd)
    if diff.returncode != 0:
        subprocess.run(["git", "commit", "-m", "chore: auto update ai rules"], cwd=cwd, check=True)
    else:
        print("[INFO] 本次规则文件无新变动，继续检查是否有未推送的历史提交...")

    # 先拉取远端最新提交并变基，避免网页端改 README 等造成 non-fast-forward 拒推
    subprocess.run(["git", "pull", "--rebase", "--autostash", "origin", "main"], cwd=cwd, check=True)

    ahead = subprocess.run(
        ["git", "rev-list", "--count", "origin/main..HEAD"],
        cwd=cwd, capture_output=True, text=True, check=True
    ).stdout.strip()
    if int(ahead) == 0:
        print("[OK] 本地与远程仓库已完全同步，无需推送。")
        return

    subprocess.run(["git", "push", "origin", "main"], cwd=cwd, check=True)
    print(f"[OK] 成功推送 {ahead} 个提交到 Git 远程仓库！")
    purge_jsdelivr_cache()


if __name__ == "__main__":
    staged_targets = ["ai.txt", "ai.list", "ai.mrs"]
    orig_out, orig_err = sys.stdout, sys.stderr
    exit_code = 0
    with open(LOG_FILE, "w", encoding="utf-8", newline="\n") as log_fp:
        sys.stdout = TeeLogger(orig_out, log_fp)
        sys.stderr = TeeLogger(orig_err, log_fp)
        print(f"=== Run started at {datetime.now().strftime('%Y-%m-%d %H:%M:%S')} (Python {sys.version.split()[0]}) ===")
        try:
            cleanup_temp_files(staged_targets)
            stage_ai()
            print("\n[+] 正在编译为二进制 MRS 规则集...")
            compile_mrs_staged("ai.txt.tmp", "ai.mrs.tmp")
            commit_staged_files(staged_targets)
            auto_push()
            print("\n全部处理完毕！")
        except Exception as e:
            print(f"\n[ERROR] 执行失败: {e}", file=sys.stderr)
            exit_code = 1
        finally:
            cleanup_temp_files(staged_targets)
            sys.stdout = orig_out
            sys.stderr = orig_err
    if exit_code != 0:
        sys.exit(exit_code)
