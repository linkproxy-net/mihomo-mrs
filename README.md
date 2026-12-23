# Mihomo Ruleset (MRS)

用于在 **Mihomo (Clash.Meta)** 与 **Shadowrocket / Surge** 中统一维护 AI 专用二进制规则集 (`ai.mrs`)、明文规则列表 (`ai.txt`) 及 iOS 分流列表 (`ai.list`)，每日自动构建并同步。

> 去广告规则已迁移至路由器 AdGuard Home 原生订阅维护，本仓库不再生成 `ads.*`。

---

## 路由列表构建与数据源

### AI 专用分流 (`ai.mrs` / `ai.txt` / `ai.list`)

用于将主流大模型、代码助手及 AI 推理接口统一导向指定代理策略组，避免地区限制或延迟波动。

* **涵盖服务商**：
* **Anthropic / Claude / Claude Code** (`claude.ai`, `anthropic.com`, `claude.com`, `claude.site` 等相关域名与子域)
* **OpenAI** (ChatGPT、Sora、OpenAI API)
* **Google Gemini / DeepMind** (Gemini、AI Studio、Bard、NotebookLM)
* **Microsoft Copilot** (GitHub Copilot、Windows Copilot)
* **xAI (Grok)** (`grok.com`, `x.ai`, `grokipedia.com`)
* **Perplexity AI** (`perplexity.ai`, `pplx.ai`)
* **Groq / Midjourney / Poe / Windsurf / Cursor / MiniMax** 等


* **上游数据源**：
1. [v2fly/domain-list-community](https://github.com/v2fly/domain-list-community)（提取 `category-ai-!cn`）
2. [ACL4SSR](https://github.com/ACL4SSR/ACL4SSR) (`Clash/Ruleset/AI.list`)
3. [VPSDance/ai-proxy-rules](https://github.com/VPSDance/ai-proxy-rules) (`rules/clash/global.yaml`)
4. [blackmatrix7/ios_rule_script](https://github.com/blackmatrix7/ios_rule_script) (OpenAI / Claude / Anthropic / Gemini / Copilot)
5. [MetaCubeX/meta-rules-dat](https://github.com/MetaCubeX/meta-rules-dat) (Perplexity / xAI / Groq / Anthropic)


* **构建过滤原则**：
* **去重合并**：对多源域名进行规范化与去重。
* **避免过度泛化**：慎用过于宽泛的根域名或第三方 CDN 域名（除非明确仅用于相关服务），防止误伤其他正常流量。



---

## Mihomo 配置示例

在 Mihomo (Clash.Meta) 的 `config.yaml` 中添加以下配置：

```yaml
rule-providers:
  ai:
    type: http
    behavior: domain
    format: mrs
    path: ./ruleset/ai.mrs
    url: "https://testingcf.jsdelivr.net/gh/LinkProxy-net/mihomo-mrs@main/ai.mrs"
    interval: 86400

rules:
  - RULE-SET,ai,AI 平台
  # 其他分流规则...
  - MATCH,漏网之鱼
```

> **提示**：如果你在本地用 `mihomo convert-ruleset domain text/yaml input.txt output.mrs` 生成 `.mrs` 文件，请确保源文件为纯 UTF-8 编码，且每条规则格式符合 `behavior: domain` 规范（如 `+.example.com` 或 `example.com`）。
