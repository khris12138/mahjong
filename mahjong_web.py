#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
日本麻将牌效率分析器 — Web 版。

启动后自动在浏览器打开界面，支持手动输入手牌进行分析。
"""

import html as _html_mod
import os
import re
import sys
import threading
import webbrowser
from pathlib import Path

try:
    from flask import Flask, jsonify, request

    HAS_FLASK = True
except ImportError:
    HAS_FLASK = False

from mahjong_efficiency import (
    ParseError,
    decompose_hand,
    describe_decomposition,
    format_tiles,
    parse_hand,
    report_13,
    report_14,
)


# ── HTML 模板 ────────────────────────────────────────────────────────────────
PAGE_HTML = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>麻将牌效率分析器</title>
<style>
  :root {
    --bg: #1a1a2e;
    --card: #16213e;
    --accent: #e94560;
    --accent2: #0f3460;
    --text: #eee;
    --text2: #aaa;
    --border: #2a2a4a;
    --success: #4ecca3;
  }
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body {
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC",
      "Microsoft YaHei", sans-serif;
    background: var(--bg);
    color: var(--text);
    min-height: 100vh;
    display: flex;
    justify-content: center;
    padding: 24px;
  }
  .app {
    max-width: 900px;
    width: 100%;
    display: flex;
    flex-direction: column;
    gap: 16px;
  }

  /* header */
  .header {
    display: flex;
    align-items: center;
    gap: 12px;
    flex-wrap: wrap;
  }
  .header h1 {
    font-size: 1.4rem;
    font-weight: 700;
    white-space: nowrap;
  }

  /* input area */
  .input-card {
    background: var(--card);
    border-radius: 14px;
    border: 1px solid var(--border);
    padding: 20px;
    display: flex;
    flex-direction: column;
    gap: 12px;
  }
  .input-row {
    display: flex;
    gap: 10px;
  }
  .input-row input {
    flex: 1;
    background: #0d1117;
    border: 2px solid var(--border);
    color: var(--text);
    padding: 12px 16px;
    border-radius: 10px;
    font-size: 1.05rem;
    font-family: "SF Mono", "Menlo", "Consolas", monospace;
    transition: border-color 0.15s;
  }
  .input-row input:focus {
    outline: none;
    border-color: var(--accent);
  }
  .btn {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    padding: 12px 24px;
    border: none;
    border-radius: 10px;
    font-size: 0.95rem;
    font-weight: 600;
    cursor: pointer;
    transition: 0.15s;
    white-space: nowrap;
  }
  .btn-primary {
    background: var(--accent);
    color: #fff;
  }
  .btn-primary:hover { filter: brightness(1.15); }
  .btn-outline {
    background: transparent;
    border: 1px solid var(--border);
    color: var(--text2);
    font-weight: 500;
  }
  .btn-outline:hover { border-color: var(--text); color: var(--text); }
  .btn:disabled { opacity: 0.45; cursor: not-allowed; }

  /* quick examples */
  .quick-examples {
    display: flex;
    gap: 8px;
    flex-wrap: wrap;
    align-items: center;
  }
  .quick-examples .label {
    font-size: 0.78rem;
    color: var(--text2);
  }
  .chip {
    font-size: 0.75rem;
    padding: 4px 12px;
    border-radius: 99px;
    background: var(--accent2);
    border: none;
    color: var(--text);
    cursor: pointer;
    transition: 0.15s;
    font-family: "SF Mono", "Menlo", monospace;
  }
  .chip:hover { background: #1a4a80; }

  /* hint */
  .hint {
    font-size: 0.82rem;
    color: var(--text2);
    line-height: 1.8;
  }
  .hint code {
    background: #0d1117;
    padding: 2px 6px;
    border-radius: 4px;
    font-size: 0.85rem;
    color: var(--success);
  }

  /* result */
  .result-card {
    background: var(--card);
    border-radius: 14px;
    border: 1px solid var(--border);
    padding: 16px;
  }
  .result-title {
    font-size: 0.82rem;
    text-transform: uppercase;
    letter-spacing: 0.06em;
    color: var(--text2);
    margin-bottom: 12px;
    font-weight: 600;
  }
  .result-box {
    background: #0d1117;
    border-radius: 10px;
    padding: 14px;
    font-family: "SF Mono", "Menlo", "Consolas", monospace;
    font-size: 0.85rem;
    line-height: 1.65;
    white-space: pre-wrap;
    overflow: auto;
    color: #d2d2d2;
    min-height: 100px;
    max-height: 600px;
  }
  .result-box.loading {
    color: var(--text2);
    font-family: -apple-system, sans-serif;
    font-size: 1rem;
    display: flex;
    align-items: center;
    justify-content: center;
  }
  .spinner {
    display: inline-block;
    width: 18px; height: 18px;
    border: 2px solid var(--text2);
    border-top-color: var(--accent);
    border-radius: 50%;
    animation: spin 0.7s linear infinite;
    margin-right: 8px;
    vertical-align: middle;
  }
  @keyframes spin { to { transform: rotate(360deg); } }

  /* ── analysis output colors ── */
  .result-box[rendered] { font-family: -apple-system, "PingFang SC", sans-serif; }
  .h-best { color: #ff4d6a; font-weight: 700; font-size: 1.05em; background: rgba(255,77,106,0.15); padding: 2px 6px; border-radius: 4px; }
  .h-second { color: #ff9f43; font-weight: 600; background: rgba(255,159,67,0.12); padding: 2px 6px; border-radius: 4px; }
  .h-discard { color: #ff6b81; font-weight: 700; }
  .h-risk-high { color: #ff4757; font-weight: 700; background: rgba(255,71,87,0.18); padding: 1px 6px; border-radius: 3px; }
  .h-risk-mid { color: #ffa502; font-weight: 700; background: rgba(255,165,2,0.15); padding: 1px 6px; border-radius: 3px; }
  .h-risk-low { color: #2ed573; font-weight: 600; background: rgba(46,213,115,0.12); padding: 1px 6px; border-radius: 3px; }
  .h-head { color: #e0e0e0; font-size: 1.02em; }
  .h-sep { border: none; border-top: 1px solid var(--border); margin: 8px 0; }

  /* footer */
  .footer {
    display: flex;
    justify-content: space-between;
    align-items: center;
    padding-top: 4px;
    font-size: 0.75rem;
    color: #666;
  }
  .footer .btn-stop {
    font-size: 0.78rem;
    padding: 5px 14px;
    border-radius: 6px;
    border: 1px solid #5a3a40;
    background: transparent;
    color: #c08080;
    cursor: pointer;
  }
  .footer .btn-stop:hover {
    background: rgba(233,69,96,0.12);
    border-color: var(--accent);
    color: var(--accent);
  }

  /* toast */
  .toast {
    position: fixed;
    bottom: 28px;
    left: 50%;
    transform: translateX(-50%);
    background: #333;
    color: #fff;
    padding: 10px 28px;
    border-radius: 99px;
    font-size: 0.88rem;
    opacity: 0;
    pointer-events: none;
    transition: opacity 0.25s;
    z-index: 999;
  }
  .toast.show { opacity: 1; }
  .toast.error { background: var(--accent); }
</style>
</head>
<body>
<div class="app">

  <!-- Header -->
  <div class="header">
    <h1>🀫 麻将牌效率分析器</h1>
  </div>

  <!-- Input -->
  <div class="input-card">
    <div class="input-row">
      <input id="handInput" type="text"
             placeholder="输入手牌，例如: 1m 2m 3m 4p 5p 6p 7s 8s 9s a1 a1 b2 b2"
             autofocus>
      <button id="analyzeBtn" class="btn btn-primary" onclick="analyze()">
        🔍 分析
      </button>
      <button class="btn btn-outline" onclick="clearAll()">清空</button>
    </div>
    <div class="quick-examples">
      <span class="label">快捷示例:</span>
      <button class="chip" onclick="fill('1m 2m 3m 4p 5p 6p 7s 8s 9s a1 a1 b2 b2')">13张·九莲</button>
      <button class="chip" onclick="fill('1m 2m 3m 4m 5m 6m 7m 8m 9m 1p 1p 2s 3s')">13张·听牌</button>
      <button class="chip" onclick="fill('123p 456s 789m a1 a1 b2 b3 5m')">14张·弃牌</button>
      <button class="chip" onclick="fill('1m 9m 1p 9p 1s 9s a1 a2 a3 a4 b1 b2 b3')">13张·国士</button>
      <button class="chip" onclick="fill('1p 2p 3p 4p 5p 6p 7p 8p 9p 1s 2s 3s 4s')">13张·纯全</button>
    </div>
    <div class="hint">
      <div><b>记法</b>：<code>1m-9m</code>=万　<code>1p-9p</code>=筒　<code>1s-9s</code>=索</div>
      <div>　　<code>a1</code>=东 <code>a2</code>=南 <code>a3</code>=西 <code>a4</code>=北　<code>b1</code>=白 <code>b2</code>=发 <code>b3</code>=中</div>
      <div><b>快捷输入</b>：<code>123p</code> = 1p 2p 3p　<code>456s</code> = 4s 5s 6s　<code>a12</code> = 东 南</div>
      <div>牌之间用空格隔开。输入 <b>13张</b>→进张分析　<b>14张</b>→弃牌建议。按 <b>Enter</b> 即分析。</div>
    </div>
  </div>

  <!-- Result -->
  <div class="result-card">
    <div class="result-title">📊 分析结果</div>
    <div class="result-box" id="result">输入手牌后按 Enter 或点击「分析」。</div>
  </div>

  <!-- Footer -->
  <div class="footer">
    <span>服务运行于 localhost:8742</span>
    <button class="btn-stop" onclick="shutdownServer()">⏻ 停止服务</button>
  </div>

  <!-- Toast -->
  <div class="toast" id="toast"></div>
</div>

<script>
const $ = id => document.getElementById(id);
const resultBox = $('result');
const inputEl   = $('handInput');
const analyzeBtn = $('analyzeBtn');
const toastEl    = $('toast');

let isBusy = false;
let toastTimer;

// ── toast ──
function toast(msg, isErr) {
  clearTimeout(toastTimer);
  toastEl.textContent = msg;
  toastEl.className = 'toast' + (isErr ? ' error' : '') + ' show';
  toastTimer = setTimeout(() => toastEl.classList.remove('show'), 2200);
}

// ── fill quick example ──
function fill(text) {
  inputEl.value = text;
  analyze();
}

// ── analyze ──
async function analyze() {
  const text = inputEl.value.trim();
  if (!text) { toast('请先输入手牌。', true); return; }
  if (isBusy) return;

  isBusy = true;
  analyzeBtn.disabled = true;
  resultBox.classList.add('loading');
  resultBox.innerHTML = '<span class="spinner"></span>分析中…';

  try {
    const resp = await fetch('/api/analyze-text', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ hand_text: text }),
    });
    const html = await resp.text();
    resultBox.innerHTML = html;
    resultBox.setAttribute('rendered', '');
  } catch (e) {
    resultBox.innerHTML = '<span style="color:#ff4757">[网络错误]</span><br>' + e;
    resultBox.removeAttribute('rendered');
  } finally {
    isBusy = false;
    analyzeBtn.disabled = false;
    resultBox.classList.remove('loading');
  }
}

// ── clear ──
function clearAll() {
  inputEl.value = '';
  resultBox.innerHTML = '输入手牌后按 Enter 或点击「分析」。';
  resultBox.removeAttribute('rendered');
  inputEl.focus();
}

// ── shutdown ──
async function shutdownServer() {
  if (!confirm('确定要停止后端服务吗？')) return;
  try {
    await fetch('/api/shutdown', { method: 'POST' });
    resultBox.innerHTML = '<div style="text-align:center;color:#888;padding:40px;">🛑 服务已停止。<br><br>关闭此页面即可。</div>';
    resultBox.removeAttribute('rendered');
    analyzeBtn.disabled = true;
  } catch (_) {
    resultBox.innerHTML = '<div style="text-align:center;color:#888;padding:40px;">🛑 服务已停止。</div>';
    resultBox.removeAttribute('rendered');
    analyzeBtn.disabled = true;
  }
}

// ── Enter key ──
inputEl.addEventListener('keydown', (e) => {
  if (e.key === 'Enter') {
    e.preventDefault();
    analyze();
  }
});

// ── init ──
inputEl.focus();
</script>
</body>
</html>"""


# ── Flask 应用 ───────────────────────────────────────────────────────────────
app = Flask(__name__)
PROJECT_DIR = Path(__file__).resolve().parent


@app.route("/")
def index():
    return PAGE_HTML, 200, {"Content-Type": "text/html; charset=utf-8"}


@app.route("/api/analyze-text", methods=["POST"])
def api_analyze_text():
    """手动输入手牌文本，返回效率分析。"""
    data = request.get_json(silent=True) or {}
    text = data.get("hand_text", "").strip()
    if not text:
        return "[错误] 未收到手牌文本。", 400

    try:
        counts, _ordered = parse_hand(text)
    except ParseError as e:
        result = f"[输入有误]\n{e}"
        return format_analysis_html(result), 200, {"Content-Type": "text/html; charset=utf-8"}

    n = sum(counts)
    lines = [f"已确认 {n} 张: {format_tiles(counts)}", "-" * 53]

    # 加入手牌结构分解
    try:
        dec = decompose_hand(counts)
        lines.append("")
        lines.append(describe_decomposition(dec))
        lines.append("-" * 53)
    except Exception:
        pass  # 分解失败不影响分析

    if n == 13:
        lines.append(report_13(counts))
    elif n == 14:
        lines.append(report_14(counts))
    else:
        lines.append(f"暂不能分析 {n} 张手牌（需 13 或 14 张）。")

    result = "\n".join(lines)
    return format_analysis_html(result), 200, {"Content-Type": "text/html; charset=utf-8"}


@app.route("/api/shutdown", methods=["POST"])
def api_shutdown():
    """安全关闭服务（从网页触发）。"""

    def _stop():
        import time as _time
        _time.sleep(0.3)
        os._exit(0)

    t = threading.Thread(target=_stop, daemon=True)
    t.start()
    return "ok"


# ── 输出 HTML 渲染 ───────────────────────────────────────────────────────────
# 将纯文本分析结果转为带颜色高亮的 HTML

# 中文牌名正则（用于高亮）
_TILE_RE = re.compile(
    r'[一-鿿㐀-䶿]*[万筒索]|'
    r'[东南西北白发中]'
)

_STYLE_RESET = "</span>"


def _highlight_line(line: str) -> str:
    """对一行文本做颜色标注。"""
    escaped = _html_mod.escape(line)

    # ── 风险等级 ──
    escaped = escaped.replace("风险高", '<span class="h-risk-high">风险高' + _STYLE_RESET)
    escaped = escaped.replace("风险中", '<span class="h-risk-mid">风险中' + _STYLE_RESET)
    escaped = escaped.replace("风险低", '<span class="h-risk-low">风险低' + _STYLE_RESET)

    # ── 最该扔的牌 ──
    escaped = re.sub(
        r'(最该扔的牌:)(\s*)(' + _TILE_RE.pattern + r')',
        r'\1\2<span class="h-best">\3' + _STYLE_RESET,
        escaped,
    )

    # ── 次选可扔 ──
    escaped = re.sub(
        r'(次选可扔:)(\s*)(' + _TILE_RE.pattern + r')',
        r'\1\2<span class="h-second">\3' + _STYLE_RESET,
        escaped,
    )

    # ── 打 X（14 张模式下的弃牌选项） ──
    escaped = re.sub(
        r'(打\s*)(' + _TILE_RE.pattern + r')',
        r'\1<span class="h-discard">\2' + _STYLE_RESET,
        escaped,
    )

    # ── 全行危险牌提示 ──
    if "危险牌" in escaped:
        escaped = '<span class="h-danger-line">' + escaped + _STYLE_RESET
    # ── 全行现物 / 安全提示 ──
    if "现物" in escaped:
        escaped = '<span class="h-safe-line">' + escaped + _STYLE_RESET

    # ── 立直 / 副露 / 听牌 关键词 ──
    for kw, cls in [
        ("立直", "h-riichi"),
        ("副露", "h-meld"),
        ("听牌", "h-tenpai"),
        ("已和牌", "h-agari"),
    ]:
        escaped = escaped.replace(kw, f'<span class="{cls}">{kw}' + _STYLE_RESET)

    # ── 分隔线 ──
    if escaped.strip().startswith("---"):
        escaped = '<hr class="h-sep">'

    # ── 小节标题（加粗） ──
    for title_prefix in ("防守/读牌", "识别到自家", "向听数:", "理由:", "最佳弃牌", "次优弃牌"):
        if escaped.strip().startswith(_html_mod.escape(title_prefix)):
            escaped = '<strong class="h-head">' + escaped + _STYLE_RESET
            break

    return escaped


def format_analysis_html(plain_text: str) -> str:
    """把纯文本分析结果转为带颜色标注的 HTML。"""
    lines = plain_text.split("\n")
    out = []
    for line in lines:
        if not line.strip():
            out.append("<br>")
        else:
            out.append("<div>" + _highlight_line(line) + "</div>")
    return "\n".join(out)


def open_browser(port):
    """延迟打开浏览器（等 Flask 就绪）。"""
    webbrowser.open(f"http://localhost:{port}")


def main():
    if not HAS_FLASK:
        print("缺少 Flask。请先安装: python3 -m pip install flask")
        sys.exit(1)

    port = 8742
    print(f"🀫  麻将牌效率分析器  Web 版")
    print(f"   服务启动中: http://localhost:{port}")
    print(f"   按 Ctrl+C 退出。")

    # 延迟一小段时间后自动打开浏览器
    threading.Timer(0.8, open_browser, args=(port,)).start()

    app.run(host="127.0.0.1", port=port, debug=False)


if __name__ == "__main__":
    main()
