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
# 去广告源：GOODBYEADS + anti-AD + AWAvenue
AD_SOURCES = {
    "GOODBYEADS": "https://raw.githubusercontent.com/8680/GOODBYEADS/master/data/rules/dns.txt",
    "anti-AD": "https://raw.githubusercontent.com/privacy-protection-tools/anti-AD/master/anti-ad-domains.txt",
    "AWAvenue": "https://raw.githubusercontent.com/TG-Twilight/AWAvenue-Ads-Rule/main/Filters/AWAvenue-Ads-Rule-Clash.yaml",
}

# 酷开/创维电视专属精准广告、推送与日志域名（不误伤账号/影视源/应用商店）
CUSTOM_AD_DOMAINS = {
    "hoisin.coocaatv.com",
    "log.skysrt.com",
    "push.skysrt.com",
    "push.tc.skysrt.com",
    "push.tvos.skysrt.com",
    "active.tc.skysrt.com",
    "webapp.skysrt.com",
    "ad.skysrt.com",
    "ad.coocaa.com",
    "api.upgrade.skysrt.com",
    "update01.skyworth-cloud.com",
    "ads.huan.tv",
    "adlink-api.huan.tv",
}

# 去广告白名单保护：剔除高危误杀根域（酷开/百度静态资源）及 AI 特性开关/风控关键域
AD_WHITELIST = {
    "coocaatv.com",
    "baidustatic.com",
    "epson.com",
    "epson.com.cn",
    "epson.net",
    "epsonconnect.com",
    "gongfudou.com",
    "featuregates.org",
    "statsigapi.net",
    "api.statsig.com",
    "sentry.io",
    "segment.io",
    "cloudflareinsights.com",
    "static.cloudflareinsights.com",
    "browser-intake-datadoghq.com",
    "cdn.usefathom.com",
    "copilot-telemetry.githubusercontent.com",
    "openai.qualtrics.com",
    # 亚马逊购物风控/设备指标遥测白名单（保留 amazon-adsystem / aax-* 等展示广告拦截）
    "fls-na.amazon.com",
    "device-metrics-us.amazon.com",
    "device-metrics-us-2.amazon.com",
}

# 核心基础设施根域与多级公共后缀保护（仅保护根域本身不被上游投毒误封为 +.根域，不影响其下如 ad.skysrt.com / e.qq.com 等广告子域拦截）
PROTECTED_ROOT_DOMAINS = {
    # 多级公共后缀防投毒
    "com.cn", "net.cn", "org.cn", "gov.cn", "edu.cn", "ac.cn",
    "com.hk", "com.tw", "co.jp", "co.kr", "co.uk", "org.uk",
    "eu.org", "js.org", "github.io", "pages.dev", "workers.dev", "vercel.app", "run.app",
    "azureedge.net", "cloudfront.net", "akamaized.net", "akamaihd.net", "fastly.net",
    # 规则分发自身防自锁死
    "jsdelivr.net", "testingcf.jsdelivr.net", "github.com", "githubusercontent.com", "githubassets.com",
    # 国内核心民生与平台根域
    "qq.com", "wechat.com", "gtimg.com", "myqcloud.com",
    "taobao.com", "tmall.com", "alicdn.com", "alipay.com", "aliyun.com", "aliyuncs.com",
    "jd.com", "360buyimg.com", "bilibili.com", "hdslb.com", "bilivideo.com",
    "baidu.com", "bdstatic.com", "douyin.com", "bytedance.com", "163.com", "126.net", "weibo.com",
    # 系统/海外核心/游戏/矿池/电视业务主根域
    "apple.com", "icloud.com", "mzstatic.com", "cdn-apple.com",
    "microsoft.com", "live.com", "office.com", "windows.com", "windowsupdate.com", "bing.com", "msn.com",
    "google.com", "gstatic.com", "googleapis.com", "googleusercontent.com", "youtube.com", "googlevideo.com", "ytimg.com",
    "cloudflare.com", "steampowered.com", "steamcontent.com", "steamstatic.com", "steamserver.net", "steamcommunity.com",
    "pathofexile.com", "pathofexile2.com", "grindinggear.com", "poecdn.com", "vivox.com",
    "f2pool.com", "f2poooll.xyz", "66286688.xyz", "bringyour.com",
    "skysrt.com", "coocaa.com", "skyworth-cloud.com", "huan.tv",
    "amazon.com", "amazon.co.jp", "media-amazon.com", "ssl-images-amazon.com",
    "images-amazon.com", "amazonpay.com", "amazontrust.com", "a2z.com",
}

# AI 分流源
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
    # AWS / Bedrock 控制台与相关（不含过宽的 amazonaws.com，避免误伤亚服游戏）
    "aws",
    "aws.amazon.com",
    "amazonwebservices.com",
    "aws.a2z.com",
    "uuapi.io",
    # 其他海外 AI 补齐
    "klingai.com",
    "hailuoai.video",
}

# 自定义 AI 精确域（无通配）：谷歌账号认证/付款/地区条款（防跨区跳 IP）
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

MIN_ADS_COUNT = 100000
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


def clean_ad_domain(d):
    d = d.split('#')[0].split('!')[0].split('@')[0].strip().lower()
    d = d.replace("'", "").replace('"', "").rstrip('.')
    for prefix in ('+.', '*.', '.'):
        if d.startswith(prefix):
            d = d[len(prefix):]
    if not d or is_ip(d):
        return None
    if not VALID_DOMAIN_RE.match(d):
        return None
    return d


def is_domain_or_sub(domain, rule_set):
    parts = domain.split('.')
    return any('.'.join(parts[i:]) in rule_set for i in range(len(parts)))


# ==================== 2. 生成 AI 分流规则（先行构建以自动交叉保护广告白名单） ====================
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

    all_ai_bare = {r[2:] if r.startswith("+.") else r for r in sorted_final if "." in (r[2:] if r.startswith("+.") else r)}
    print(f"[OK] AI 规则合并清洗完成: {len(sorted_final)} 条 -> 暂存 ai.txt.tmp & ai.list.tmp")
    return all_ai_bare


# ==================== 3. 生成去广告规则 ====================
def stage_ads(ai_protected_domains):
    print("\n[+] 开始处理去广告规则 (GOODBYEADS + anti-AD + AWAvenue + 酷开专属)...")
    domains = set()
    abp_exceptions = set()

    # 1. GOODBYEADS (ABP 格式)
    print(" -> 抓取 GOODBYEADS...")
    c1 = fetch(AD_SOURCES["GOODBYEADS"])
    if not c1:
        raise RuntimeError("去广告核心源 GOODBYEADS 拉取失败，已中止防止残缺覆盖！")
    pat = re.compile(r"^\|\|([a-zA-Z0-9_\-\.\*]+)\^")
    pat_exc = re.compile(r"^@@\|\|([a-zA-Z0-9_\-\.\*]+)\^")
    for line in c1.splitlines():
        line = line.strip()
        if not line or line.startswith(('!', '[', '#')):
            continue
        if line.startswith('@@'):
            me = pat_exc.match(line)
            if me:
                cd = clean_ad_domain(me.group(1))
                if cd:
                    abp_exceptions.add(cd)
            continue
        m = pat.match(line)
        if m:
            cd = clean_ad_domain(m.group(1))
            if cd:
                domains.add(cd)

    # 2. anti-AD (纯域名列表)
    print(" -> 抓取 anti-AD...")
    c2 = fetch(AD_SOURCES["anti-AD"])
    if not c2:
        raise RuntimeError("去广告核心源 anti-AD 拉取失败，已中止防止残缺覆盖！")
    for line in c2.splitlines():
        line = line.strip()
        if not line or line.startswith('#'):
            continue
        cd = clean_ad_domain(line)
        if cd:
            domains.add(cd)

    # 3. AWAvenue (Clash 列表)
    print(" -> 抓取 AWAvenue...")
    c3 = fetch(AD_SOURCES["AWAvenue"])
    if not c3:
        raise RuntimeError("去广告核心源 AWAvenue 拉取失败，已中止防止残缺覆盖！")
    for line in c3.splitlines():
        line = line.strip()
        if line.startswith('- '):
            cd = clean_ad_domain(line[2:])
            if cd:
                domains.add(cd)

    # 4. 注入酷开/创维电视专属精准广告域
    domains.update(CUSTOM_AD_DOMAINS)

    # 5. 剔除白名单、AI 全量域、ABP 例外域及核心基础设施/公共后缀根域（及其父域防通配误杀）
    whitelist = AD_WHITELIST | abp_exceptions | ai_protected_domains | PROTECTED_ROOT_DOMAINS
    whitelist_parents = set()
    for w in whitelist:
        parts = w.split('.')
        for i in range(len(parts) - 1):
            whitelist_parents.add('.'.join(parts[i:]))
    domains -= whitelist
    domains -= whitelist_parents

    # 6. 上下级父子去重，并统一加上 +. 实现 Mihomo 子域名通配
    sorted_d = sorted(domains, key=lambda x: len(x.split('.')))
    optimized = set()
    for d in sorted_d:
        parts = d.split('.')
        if not any('.'.join(parts[i:]) in optimized for i in range(1, len(parts))):
            optimized.add(d)

    if len(optimized) < MIN_ADS_COUNT:
        raise RuntimeError(f"去广告规则条目异常过少 ({len(optimized)} < {MIN_ADS_COUNT})，已中止写入防止覆盖旧规则！")

    final_rules = sorted(f"+.{d}" for d in optimized)
    with open("ads.txt.tmp", "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(final_rules) + "\n")

    # 同步输出 Shadowrocket / Surge 专用 DOMAIN-SET 格式（.example.com，严格无中缀/后缀 *，极低 iOS 内存占用）
    sr_ads_rules = sorted(f".{d}" for d in optimized)
    with open("ads.list.tmp", "w", encoding="utf-8", newline="\n") as f:
        f.write("# Shadowrocket / Surge DOMAIN-SET (auto-generated)\n")
        f.write("\n".join(sr_ads_rules) + "\n")

    print(f"[OK] 去广告规则提取并去重完成: {len(final_rules)} 条 (全部带 +. 通配且已过白名单/根域保护) -> 暂存 ads.txt.tmp & ads.list.tmp")


# ==================== 4. 调用 Mihomo 编译为 .mrs 并原子替换 ====================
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
    files = ["ads.mrs", "ai.mrs", "ads.list", "ai.list"]
    print("[+] 正在刷新 jsDelivr CDN 边缘缓存...")
    for fname in files:
        url = f"https://purge.jsdelivr.net/gh/LinkProxy-net/mihomo-mrs@main/{fname}"
        try:
            req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
            with urllib.request.urlopen(req, timeout=10) as resp:
                resp.read()
            print(f" -> 已刷新缓存: {fname}")
        except Exception as e:
            print(f" -> [WARN] 缓存刷新跳过 ({fname}): {e}")


# ==================== 5. 自动提交并推送到 Git ====================
def auto_push():
    cwd = os.path.dirname(os.path.abspath(__file__))
    print("\n[+] 正在检查变动并同步推送到 Git 远程仓库...")
    res = subprocess.run(["git", "status"], cwd=cwd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError("当前目录尚未关联 Git 仓库。")

    subprocess.run(
        ["git", "add", "ads.mrs", "ads.txt", "ads.list", "ai.mrs", "ai.txt", "ai.list", "README.md", "update_all.py", ".gitignore"],
        cwd=cwd,
        check=True,
    )
    diff = subprocess.run(["git", "diff", "--cached", "--quiet"], cwd=cwd)
    if diff.returncode != 0:
        subprocess.run(["git", "commit", "-m", "chore: auto update rules"], cwd=cwd, check=True)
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
    staged_targets = ["ai.txt", "ai.list", "ads.txt", "ads.list", "ai.mrs", "ads.mrs"]
    orig_out, orig_err = sys.stdout, sys.stderr
    exit_code = 0
    with open(LOG_FILE, "w", encoding="utf-8", newline="\n") as log_fp:
        sys.stdout = TeeLogger(orig_out, log_fp)
        sys.stderr = TeeLogger(orig_err, log_fp)
        print(f"=== Run started at {datetime.now().strftime('%Y-%m-%d %H:%M:%S')} (Python {sys.version.split()[0]}) ===")
        try:
            cleanup_temp_files(staged_targets)
            ai_bare = stage_ai()
            stage_ads(ai_bare)
            print("\n[+] 正在编译为二进制 MRS 规则集...")
            compile_mrs_staged("ai.txt.tmp", "ai.mrs.tmp")
            compile_mrs_staged("ads.txt.tmp", "ads.mrs.tmp")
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
