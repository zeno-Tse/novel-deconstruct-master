#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""拆书总工 · 确定性工具层 (chaishu) v2.3

零依赖、零 LLM、可复现。子命令：

  prepare  编码归一 + 切章（自动识别卷名）+ 索引；默认不覆盖已有库
  profile  逐章/全书量化体检
  batch    按有效字符预算切阅读窗口（长书必备；不是 tokenizer token）
  status   进度：哪些章有 L1 产物、哪些缺
  xcheck   通道泄漏检测：三通道文件之间的 n-gram 重叠度
  sample   生成可复现的复读抽样计划
  recheck  抽样复读一致率
  verify   引文回查：claims.json 与报告正文里的（第N章｜"…"）全部回原文核对
  gate     六道质检门
  export   导出逐章表 / 片段表 CSV（Excel 可直接开）

用法：
  python3 chaishu.py prepare --src 原文.txt --out 拆文库/书名
  python3 chaishu.py profile --out 拆文库/书名
  python3 chaishu.py batch   --out 拆文库/书名 --budget 24000
  python3 chaishu.py status  --out 拆文库/书名
  python3 chaishu.py xcheck  --files 通道A.md 通道B.md 通道C.md
  python3 chaishu.py recheck --out 拆文库/书名 --second 复读/analysis
  python3 chaishu.py verify  --out 拆文库/书名 --claims claims.json --report 拆文报告.md
  python3 chaishu.py gate    --out 拆文库/书名 [--scope 1-10]
  python3 chaishu.py export  --out 拆文库/书名
"""
import argparse
import csv
import difflib
import hashlib
import json
import math
import os
import random
import re
import shutil
import statistics
import sys
import unicodedata

BOOK_META = "meta.json"
INDEX_CSV = "chapter_index.csv"
CHAPTER_DIR = "chapters"
ANALYSIS_DIR = "analysis"
METRICS_JSON = "metrics.json"
METRICS_MD = "metrics.md"
GATE_JSON = "gate_report.json"
VERIFY_JSON = "gate_verify.json"
RECHECK_JSON = "recheck.json"
RECHECK_PLAN_JSON = "recheck_plan.json"

DEFAULT_CHAPTER_RE = (
    r"^\s*(?:第\s*[0-9０-９一二三四五六七八九十百千万零〇两]{1,10}\s*[章回节集篇]"
    r"|Chapter\s+\d+|CHAPTER\s+\d+)"
)
DEFAULT_VOLUME_RE = (
    r"^\s*(?:第\s*[0-9０-９一二三四五六七八九十百千万零〇两]{1,10}\s*[卷部]"
    r"|(?:卷|Volume)\s*[0-9０-９一二三四五六七八九十]+)"
)

CONFLICT_WORDS = [
    "死", "杀", "打", "骂", "退婚", "休", "废", "抢", "偷", "追", "逃", "怒", "吼",
    "血", "刀", "剑", "拳", "跪", "辱", "嘲", "陷害", "背叛", "破产", "欠", "逼",
    "危机", "危险", "爆炸", "坠", "撞", "哭", "喊", "救命", "不可能", "凭什么",
    "滚", "闭嘴", "废物", "垃圾", "找死",
]
SENSORY_WORDS = ["看", "望", "盯", "听", "闻", "嗅", "尝", "触", "冷", "热", "烫",
                 "冰", "疼", "痛", "麻", "颤", "抖", "腥", "香", "苦", "甜", "光",
                 "暗", "亮", "声", "响", "沉", "轻"]
METAPHOR_MARKERS = ["仿佛", "宛如", "如同", "好似", "犹如", "像是", "似的", "一般",
                    "像", "如", "般", "若"]

EMPTY_PHRASES = [
    "节奏很好", "节奏紧凑", "人物鲜明", "人物丰满", "画面感强", "文笔优美",
    "文笔流畅", "情节跌宕起伏", "引人入胜", "值得学习", "非常精彩", "很有张力",
    "语言生动", "可圈可点", "颇具匠心", "功底深厚", "细腻入微", "堪称经典",
    "不愧是", "可见一斑", "跃然纸上",
]
PLACEHOLDERS = ["[LLM:FILL]", "{{", "TODO", "待填", "<待补>", "【待补】"]

# 硬字段：空即阻断。其余字段空则计入空字段率告警。
HARD_KEYS = ["chapter_outline", "functions", "conflict", "shuang", "hook_tail",
             "events", "character_delta", "voice"]
SOFT_KEYS = ["new_entities", "clues", "assets", "info"]
ALL_KEYS = HARD_KEYS + SOFT_KEYS


# ---------------------------------------------------------------- 基础

def read_text(path):
    with open(path, "rb") as f:
        raw = f.read()
    for enc in ("utf-8-sig", "utf-8", "gb18030", "gbk"):
        try:
            return raw.decode(enc), enc
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace"), "utf-8(replace)"


def norm_text(text):
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    return text.replace("\u3000", " ").replace("\ufeff", "")


def eff_len(s):
    return len(re.sub(r"\s", "", s))


def write_json(path, obj):
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def load_json(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def read_lines(path):
    with open(path, "r", encoding="utf-8") as f:
        return f.read().split("\n")


def die(msg, code=2):
    print("✗ " + msg)
    sys.exit(code)


def parse_scope(s, n):
    """'1-10' / '5' / 'all' / [a,b] / None → (a,b) 1-based inclusive"""
    if n < 1:
        raise ValueError("章节总数必须大于 0")
    if s is None or s == "all":
        a, b = 1, n
    elif isinstance(s, (list, tuple)):
        if len(s) != 2:
            raise ValueError("scope 列表必须是 [起章,止章]")
        a, b = int(s[0]), int(s[1])
    elif re.match(r"^\d+\s*-\s*\d+$", str(s)):
        x, y = re.split(r"\s*-\s*", str(s), maxsplit=1)
        a, b = int(x), int(y)
    else:
        a = b = int(s)
    if a < 1 or b < 1 or a > b or b > n:
        raise ValueError("scope 越界或顺序错误：%s（有效范围 1-%d）" % (s, n))
    return a, b


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _ordered_file_fingerprint(paths, labels=None):
    """对有序文件集合做稳定指纹；缺失文件也参与，避免缺失/补回被忽略。"""
    h = hashlib.sha256()
    labels = labels or paths
    for label, path in zip(labels, paths):
        h.update((str(label) + ":").encode("utf-8"))
        h.update(sha256_file(path).encode("ascii") if os.path.isfile(path) else b"MISSING")
    return h.hexdigest()


def corpus_fingerprint(out, scope=None):
    """对参与校验的章节文件生成顺序敏感指纹，防止复用过期 verify 结果。"""
    meta = load_json(os.path.join(out, BOOK_META))
    a, b = scope or (1, meta["chapter_count"])
    paths = [os.path.join(out, CHAPTER_DIR, "%04d.txt" % i) for i in range(a, b + 1)]
    return _ordered_file_fingerprint(paths, ["chapter:%d" % i for i in range(a, b + 1)])


def analysis_fingerprint(out, scope):
    """绑定范围内所有 L1 JSON，防止 verify 后改分析文件仍沿用旧 PASS。"""
    a, b = scope
    paths = [os.path.join(out, ANALYSIS_DIR, "%04d.json" % i) for i in range(a, b + 1)]
    return _ordered_file_fingerprint(paths, ["analysis:%d" % i for i in range(a, b + 1)])


def directory_json_fingerprint(directory, chapters):
    """绑定第二轮复读目录内指定章节 JSON；路径缺失也会反映在指纹中。"""
    paths = [os.path.join(directory, "%04d.json" % i) for i in chapters]
    return _ordered_file_fingerprint(paths, ["second:%d" % i for i in chapters])


def chapter_index_integrity_problems(out, meta):
    """检查章节切分副本及索引未被静默修改。旧库缺 hash 时返回可见降级提示。"""
    index_path = os.path.join(out, INDEX_CSV)
    expected_index_hash = meta.get("chapter_index_sha256")
    if not expected_index_hash:
        return [], ["旧版 meta 缺少 chapter_index_sha256，无法确认 chapter_index.csv 未被修改"]
    if not os.path.isfile(index_path) or sha256_file(index_path) != expected_index_hash:
        return ["chapter_index.csv 缺失或在 prepare 后被修改"], []
    rows = list(csv.DictReader(open(index_path, encoding="utf-8-sig")))
    problems = []
    numbers = []
    for row in rows:
        try:
            numbers.append(int(row["no"]))
        except (KeyError, TypeError, ValueError):
            problems.append("chapter_index.csv 存在无效章号")
    expected_numbers = list(range(1, int(meta["chapter_count"]) + 1))
    if sorted(numbers) != expected_numbers:
        problems.append("chapter_index.csv 章号集合与 meta.json 的 chapter_count 不一致")
    by_no = {int(r["no"]): r for r in rows if str(r.get("no", "")).isdigit()}
    chapter_dir = os.path.join(out, CHAPTER_DIR)
    actual_files = sorted(
        name for name in os.listdir(chapter_dir)
        if re.match(r"^\d{4,}\.txt$", name)
    ) if os.path.isdir(chapter_dir) else []
    expected_files = ["%04d.txt" % i for i in expected_numbers]
    if len(actual_files) != len(expected_files) or set(actual_files) != set(expected_files):
        problems.append("chapters/ 文件集合与 meta.json 的 chapter_count 不一致（存在缺失或孤儿章节）")
    for i in range(1, int(meta["chapter_count"]) + 1):
        row = by_no.get(i)
        chapter_path = os.path.join(out, CHAPTER_DIR, "%04d.txt" % i)
        if not os.path.isfile(chapter_path):
            problems.append("第%d章切分正文缺失" % i)
        elif not row or not row.get("sha256"):
            problems.append("第%d章索引缺少正文 hash" % i)
        elif sha256_file(chapter_path) != row["sha256"]:
            problems.append("第%d章切分正文 hash 不一致" % i)
    return problems, []


def percentile(values, p):
    """Nearest-rank percentile (p in [0,1])."""
    if not values:
        return 0
    vals = sorted(values)
    index = max(0, min(len(vals) - 1, int(math.ceil(p * len(vals))) - 1))
    return vals[index]


# ---------------------------------------------------------------- prepare

def split_chapters(text, chapter_re, volume_re):
    """单遍扫描：章标题 / 卷标题都是切分点；卷标题不进正文，只作为后续章的 volume 标签。

    返回 (chapters, front_matter, toc_dropped)
    """
    lines = text.split("\n")
    cpat, vpat = re.compile(chapter_re), re.compile(volume_re)
    marks = []
    for i, ln in enumerate(lines):
        if cpat.match(ln):
            marks.append(("ch", i, ln.strip()))
        elif vpat.match(ln):
            marks.append(("vol", i, ln.strip()))

    front = "\n".join(lines[:marks[0][1]]).strip("\n") if marks else text.strip("\n")
    chapters, cur_vol, dropped = [], "", []

    for k, (kind, idx, title) in enumerate(marks):
        if kind == "vol":
            cur_vol = title
            continue
        end = marks[k + 1][1] if k + 1 < len(marks) else len(lines)
        chapters.append({"title": title, "volume": cur_vol,
                         "line_start": idx + 1, "line_end": end,
                         "body": "\n".join(lines[idx + 1:end]).strip("\n")})

    if not chapters:
        return ([{"title": "全书", "volume": "", "line_start": 1,
                  "line_end": len(lines), "body": text.strip("\n")}], "", [])

    # Only discard empty leading chapter markers when a volume marker later
    # proves that these are likely TOC headings. Never drop a short, non-empty
    # chapter or reinterpret a chapter heading as a volume heading.
    has_volume_marker = any(kind == "vol" for kind, _, _ in marks)
    if has_volume_marker:
        while len(chapters) > 1 and eff_len(chapters[0]["body"]) == 0:
            dropped.append(chapters.pop(0)["title"])

    # Chapter regex matches remain chapters. Short chapters are preserved and
    # surfaced as warnings by prepare; the parser must not silently merge them.
    return chapters, front, dropped


def cmd_prepare(args):
    out = args.out
    os.makedirs(out, exist_ok=True)
    meta_path = os.path.join(out, BOOK_META)
    generated = [
        BOOK_META, INDEX_CSV, CHAPTER_DIR, ANALYSIS_DIR, METRICS_JSON,
        METRICS_MD, "windows.json", GATE_JSON, VERIFY_JSON, RECHECK_JSON,
        RECHECK_PLAN_JSON, "front_matter.txt", "conflicts.json",
        "_style-sample.txt", "拆文报告.md", "segments.json",
        "逐章拆解表.csv", "片段表.csv", "通道A.md", "通道B.md", "通道C.md",
        "run_manifest.json", "agent_tasks", "通道A", "通道B", "通道C", "red_team",
    ]
    existing = [name for name in generated if os.path.exists(os.path.join(out, name))]
    if existing and not args.force:
        die("输出目录已有拆解产物（%s）。为防止旧章混入新书库，续跑请用 status/gate；重建请加 --force。"
            % ", ".join(existing[:8]))

    # Validate/read the source before archiving a valid existing workspace.
    source_hash_before = sha256_file(args.src)
    raw, enc = read_text(args.src)
    source_hash_after = sha256_file(args.src)
    if source_hash_before != source_hash_after:
        die("原文在 prepare 读取期间发生变化；请确认文件稳定后重试")

    # Rebuild must never leave old L1/L2/L3 results beside a new chapter corpus.
    # Archive known generated artifacts even if meta.json is missing (partial/corrupt library).
    if existing and args.force:
        import time
        archive_root = os.path.join(out, "_archive")
        os.makedirs(archive_root, exist_ok=True)
        stamp = time.strftime("rebuild-%Y%m%d-%H%M%S")
        archive = os.path.join(archive_root, stamp)
        suffix = 1
        while os.path.exists(archive):
            archive = os.path.join(archive_root, "%s-%d" % (stamp, suffix))
            suffix += 1
        os.makedirs(archive)
        for name in generated:
            p = os.path.join(out, name)
            if os.path.exists(p):
                shutil.move(p, os.path.join(archive, name))
        print("旧拆解产物已归档：%s" % archive)

    text = norm_text(raw)
    if eff_len(text) == 0:
        die("原文为空或仅含空白字符；未建立空拆解库")
    chapters, front, toc = split_chapters(
        text, args.chapter_regex, args.volume_regex)

    os.makedirs(os.path.join(out, CHAPTER_DIR), exist_ok=True)
    warnings = []
    if enc == "utf-8(replace)" or "\ufffd" in text:
        warnings.append("编码解码出现替换字符 U+FFFD；请检查原文是否有乱码，切章结果不能视为完整")
    if toc:
        warnings.append("开头识别出 %d 行目录（如：%s），已整体丢弃，不占章号。" % (
            len(toc), "、".join(toc[:3])))
    if front:
        open(os.path.join(out, "front_matter.txt"), "w", encoding="utf-8").write(front)
        warnings.append("首个章节标题之前有 %d 字前言（书名/简介/楔子），已存 front_matter.txt。"
                        % eff_len(front))
    short_run, run_start = 0, None
    for ch in chapters:
        if eff_len(ch["body"]) < 30:
            short_run += 1
            run_start = run_start or ch["title"]
        else:
            short_run = 0
            run_start = None
        if short_run >= 3:
            warnings.append("疑似目录块：从「%s」起连续多章正文不足30字，可能把目录切成了章节。"
                            "请调整 --chapter-regex 或删掉目录段后重跑。" % run_start)
            break
    if any(eff_len(ch["body"]) < 30 for ch in chapters):
        warnings.append("存在正文不足30个有效字符的短章；已保留章号，请人工确认是否为目录/作者的话。")

    rows = []
    for idx, ch in enumerate(chapters, 1):
        with open(os.path.join(out, CHAPTER_DIR, "%04d.txt" % idx), "w", encoding="utf-8") as f:
            f.write(ch["body"])
        rows.append({"no": idx, "volume": ch.get("volume", ""), "title": ch["title"],
                     "line_start": ch["line_start"], "line_end": ch["line_end"],
                     "chars": eff_len(ch["body"]),
                     "sha256": sha256_file(os.path.join(out, CHAPTER_DIR, "%04d.txt" % idx))})

    index_path = os.path.join(out, INDEX_CSV)
    with open(index_path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["no", "volume", "title", "line_start", "line_end", "chars", "sha256"])
        w.writeheader()
        w.writerows(rows)

    total = sum(r["chars"] for r in rows)
    meta = {
        "schema_version": "2.3",
        "source": os.path.abspath(args.src),
        "source_sha256": source_hash_before,
        "chapter_index_sha256": sha256_file(index_path),
        "encoding_read_as": enc,
        "chapter_count": len(rows),
        "total_chars": total,
        "avg_chapter_chars": round(total / len(rows), 1) if rows else 0,
        "scope": [1, len(rows)],
        "warnings": warnings,
    }
    write_json(meta_path, meta)
    print("章节数：%d　总字数：%d　平均章长：%s 字" % (len(rows), total, meta["avg_chapter_chars"]))
    for wm in warnings:
        print("⚠️ " + wm)
    return 0


# ---------------------------------------------------------------- profile

def split_paras(s):
    return [p for p in re.split(r"\n+", s) if eff_len(p) > 0]


def dialogue_ratio(s):
    total, in_q, dial = eff_len(s), False, 0
    for ch in s:
        if ch in "“「『":
            in_q = not in_q
            continue
        if ch in "”」』":
            in_q = False
            continue
        if in_q and not ch.isspace():
            dial += 1
    return round(dial / total, 3) if total else 0.0


def count_markers(s, markers):
    c, i = 0, 0
    ms = sorted(markers, key=len, reverse=True)
    while i < len(s):
        for m in ms:
            if s.startswith(m, i):
                c += 1
                i += len(m)
                break
        else:
            i += 1
    return c


def first_conflict_offset(s):
    hits = [s.find(w) for w in CONFLICT_WORDS]
    hits = [h for h in hits if h != -1]
    return min(hits) if hits else None


def hook_tail(body):
    paras = split_paras(body)
    if not paras:
        return "无"
    tail = paras[-1].strip()
    if re.search(r"[？?]\s*[”」]?\s*$", tail):
        return "疑问悬念"
    if re.search(r"(…|\.\.\.|——)\s*[”」]?\s*$", tail):
        return "省略留白"
    if re.search(r"(突然|忽然|竟然|居然|原来|没想到|却见|只见|就在这时|竟是)", tail):
        return "新信息"
    if re.search(r"[”」]\s*$", tail):
        return "对话卡点"
    if eff_len(tail) <= 15:
        return "短句卡点"
    return "平收"


def chapter_metrics(body):
    chars = eff_len(body)
    paras = split_paras(body)
    plens = [eff_len(p) for p in paras]
    sents = re.findall(r"[^。！？；…]+[。！？；…]+", body) or [body]
    slens = [eff_len(x) for x in sents] or [0]
    k = max(chars, 1) / 1000.0
    return {
        "chars": chars,
        "paras": len(paras),
        "para_len_median": statistics.median(plens) if plens else 0,
        "short30_ratio": round(sum(1 for x in plens if x < 30) / len(plens), 3) if plens else 0,
        "short50_ratio": round(sum(1 for x in plens if x < 50) / len(plens), 3) if plens else 0,
        "single_sentence_para_ratio": round(
            sum(1 for p in paras if len(re.findall(r"[。！？；…]", p)) <= 1) / len(paras), 3
        ) if paras else 0,
        "sentence_len_mean": round(sum(slens) / len(slens), 1),
        "sentence_len_p90": percentile(slens, 0.90),
        "dialogue_ratio": dialogue_ratio(body),
        "excl_per_kchar": round((body.count("！") + body.count("？")) / k, 2),
        "ellipsis_per_kchar": round((body.count("…") / 2 + body.count("...")) / k, 2),
        "metaphor_per_kchar": round(count_markers(body, METAPHOR_MARKERS) / k, 2),
        "sensory_per_kchar": round(count_markers(body, SENSORY_WORDS) / k, 2),
        "first_conflict_char": first_conflict_offset(body),
        "hook_tail_type": hook_tail(body),
    }


def cmd_profile(args):
    out = args.out
    meta = load_json(os.path.join(out, BOOK_META))
    a, b = parse_scope(args.scope, meta["chapter_count"])
    rows, all_para_lengths = [], []
    for i in range(a, b + 1):
        p = os.path.join(out, CHAPTER_DIR, "%04d.txt" % i)
        if not os.path.exists(p):
            continue
        with open(p, encoding="utf-8") as f:
            body = f.read()
        m = chapter_metrics(body)
        all_para_lengths.extend(eff_len(x) for x in split_paras(body))
        m["no"] = i
        rows.append(m)
    if not rows:
        die("范围内没有章节")

    def avg(k):
        return round(sum(r[k] for r in rows) / len(rows), 3)

    agg = {
        "scope": [a, b], "chapters": len(rows),
        "total_chars": sum(r["chars"] for r in rows),
        "avg_chars": avg("chars"), "para_len_median": statistics.median(all_para_lengths)
        if all_para_lengths else 0,
        "short30_ratio": avg("short30_ratio"),
        "single_sentence_para_ratio": avg("single_sentence_para_ratio"),
        "dialogue_ratio": avg("dialogue_ratio"),
        "sentence_len_mean": avg("sentence_len_mean"),
        "hook_present_rate": round(
            sum(1 for r in rows if r["hook_tail_type"] not in ("平收", "无")) / len(rows), 3),
        "hook_type_dist": {},
        "dialogue_ratio_p10": round(percentile([r["dialogue_ratio"] for r in rows], 0.10), 3),
        "dialogue_ratio_p90": round(percentile([r["dialogue_ratio"] for r in rows], 0.90), 3),
    }
    for r in rows:
        agg["hook_type_dist"][r["hook_tail_type"]] = agg["hook_type_dist"].get(r["hook_tail_type"], 0) + 1

    write_json(os.path.join(out, METRICS_JSON), {"aggregate": agg, "per_chapter": rows})

    L = ["# 量化体检：%s（第%d–%d章）" % (os.path.basename(os.path.abspath(out)), a, b), "",
         "> 确定性统计，只作结构对照，不判优劣。首冲突字位/章末落点为启发式，需人工复核。", "",
         "## 全书", "", "| 指标 | 值 |", "|---|---|"]
    for k in ("chapters", "total_chars", "avg_chars", "para_len_median", "short30_ratio",
              "single_sentence_para_ratio", "dialogue_ratio", "dialogue_ratio_p10",
              "dialogue_ratio_p90", "sentence_len_mean", "hook_present_rate"):
        L.append("| %s | %s |" % (k, agg[k]))
    L += ["", "章末落点分布：" + json.dumps(agg["hook_type_dist"], ensure_ascii=False), "",
          "## 前三章逐章", "",
          "| 章 | 字数 | 段长中位 | ≤30字段占比 | 单句成段率 | 对话占比 | 平均句长 | 句长P90 | 首冲突字位 | 章末落点 |",
          "|---|---|---|---|---|---|---|---|---|---|"]
    for r in rows[:3]:
        L.append("| %d | %d | %s | %s | %s | %s | %s | %s | %s | %s |" % (
            r["no"], r["chars"], r["para_len_median"], r["short30_ratio"],
            r["single_sentence_para_ratio"], r["dialogue_ratio"], r["sentence_len_mean"],
            r["sentence_len_p90"], r["first_conflict_char"], r["hook_tail_type"]))
    with open(os.path.join(out, METRICS_MD), "w", encoding="utf-8") as f:
        f.write("\n".join(L) + "\n")

    print("体检 %d 章 → metrics.md｜平均章长 %s｜对话占比 %s｜章末有钩率 %s" % (
        len(rows), agg["avg_chars"], agg["dialogue_ratio"], agg["hook_present_rate"]))
    return 0


# ---------------------------------------------------------------- batch / status

def cmd_batch(args):
    out = args.out
    if args.budget <= 0:
        die("--budget 必须为正整数；单位是去空白后的有效字符数，不是模型 token 数。")
    meta = load_json(os.path.join(out, BOOK_META))
    a, b = parse_scope(args.scope, meta["chapter_count"])
    rows = list(csv.DictReader(open(os.path.join(out, INDEX_CSV), encoding="utf-8-sig")))
    rows = [r for r in rows if a <= int(r["no"]) <= b]
    wins, cur, cur_chars = [], [], 0
    for r in rows:
        c = int(r["chars"])
        if cur and cur_chars + c > args.budget:
            wins.append({"chapters": [cur[0], cur[-1]], "chars": cur_chars,
                         "over_budget": cur_chars > args.budget})
            cur, cur_chars = [], 0
        cur.append(int(r["no"]))
        cur_chars += c
    if cur:
        wins.append({"chapters": [cur[0], cur[-1]], "chars": cur_chars,
                     "over_budget": cur_chars > args.budget})
    oversized = [int(r["no"]) for r in rows if int(r["chars"]) > args.budget]
    write_json(os.path.join(out, "windows.json"), {
        "budget_effective_chars": args.budget,
        "unit": "non_whitespace_characters",
        "scope": [a, b], "windows": wins,
        "oversized_chapters": oversized,
    })
    print("预算 %d 有效字符/窗 → %d 个窗口" % (args.budget, len(wins)))
    for w in wins:
        extra = " ⚠️单章超预算" if w["over_budget"] else ""
        print("  第%d–%d章　%d 有效字符%s" % (w["chapters"][0], w["chapters"][1], w["chars"], extra))
    print("提示：此预算按有效字符估算，不等于模型 token；每窗读完立刻落盘 L1，再进下一窗。")
    return 0


def cmd_status(args):
    out = args.out
    meta = load_json(os.path.join(out, BOOK_META))
    a, b = parse_scope(args.scope or meta.get("scope"), meta["chapter_count"])
    done = [i for i in range(a, b + 1)
            if os.path.exists(os.path.join(out, ANALYSIS_DIR, "%04d.json" % i))]
    total = b - a + 1
    done_set = set(done)
    miss = [i for i in range(a, b + 1) if i not in done_set]
    print("范围 第%d–%d章｜L1 完成 %d/%d（%.0f%%）" % (a, b, len(done), total, 100.0 * len(done) / max(total, 1)))
    if miss:
        segs, s = [], miss[0]
        for i, v in enumerate(miss[1:], 1):
            if v != miss[i - 1] + 1:
                segs.append((s, miss[i - 1]))
                s = v
        segs.append((s, miss[-1]))
        print("缺口：" + "、".join("%d" % x if x == y else "%d–%d" % (x, y) for x, y in segs))
    for f in ("conflicts.json", "recheck.json", "_style-sample.txt", "拆文报告.md"):
        print("  %-18s %s" % (f, "有" if os.path.exists(os.path.join(out, f)) else "—"))
    return 0


# ---------------------------------------------------------------- xcheck

def _grams(text, n=4):
    # Normalize width/case so English case and full-width forms do not evade
    # leakage checks. Adapt n for short texts instead of returning an empty set.
    t = unicodedata.normalize("NFKC", str(text)).casefold()
    t = re.sub(r"[^\w]", "", t, flags=re.UNICODE).replace("_", "")
    if not t:
        return set()
    width = max(1, min(int(n), len(t)))
    return set(t[i:i + width] for i in range(len(t) - width + 1))


def _strip_quotes(text):
    pattern = r'''(?:[“「"'])[^”」"']{0,120}(?:[”」"'])|(?:‘)[^’]{0,120}(?:’)'''
    return re.sub(pattern, "", text)


def cmd_xcheck(args):
    files = args.files
    if len(files) < 2:
        die("xcheck 至少需要两个通道文件")
    if not 0.0 <= args.threshold <= 1.0:
        die("--threshold 必须在 0 到 1 之间")
    texts = {}
    for f in files:
        if not os.path.exists(f):
            die("文件不存在：%s" % f)
        label = os.path.abspath(f)
        if label in texts:
            die("xcheck 文件不能重复：%s" % f)
        texts[label] = open(f, encoding="utf-8").read()
    names = list(texts)
    res, worst = [], 0.0
    for i in range(len(names)):
        for j in range(i + 1, len(names)):
            ga, gb = _grams(_strip_quotes(texts[names[i]])), _grams(_strip_quotes(texts[names[j]]))
            inter = ga & gb
            jac = len(inter) / len(ga | gb) if (ga | gb) else 0.0
            containment = len(inter) / min(len(ga), len(gb)) if min(len(ga), len(gb)) else 0.0
            worst = max(worst, containment)
            top = sorted(inter)[:8]
            res.append({"pair": [names[i], names[j]], "jaccard": round(jac, 3),
                        "containment": round(containment, 3),
                        "shared_top": top,
                        "verdict": "疑似高重合" if containment > args.threshold else "ok"})
    print("通道文本重合检测（包含率阈值 %.2f）" % args.threshold)
    for r in res:
        flag = "⚠️ " if r["verdict"] != "ok" else "  "
        print("%s%s ↔ %s　Jaccard %.3f / 包含率 %.3f　%s" % (
            flag, r["pair"][0], r["pair"][1], r["jaccard"], r["containment"],
            "；".join(r["shared_top"][:4])))
    if worst > args.threshold:
        print("→ 有较高文本重合：回看是否复用了相同措辞或模板；文本差异不等于认知独立。")
        return 1
    print("→ 未发现高文本重合；这不能证明视角独立，仍需检查上下文隔离记录。")
    return 0


# ---------------------------------------------------------------- recheck

def build_recheck_plan(out, scope, rate=0.05, min_count=3, max_count=10, seed=None):
    meta = load_json(os.path.join(out, BOOK_META))
    a, b = scope
    n = b - a + 1
    count = min(n, max(min_count, min(max_count, int(math.ceil(n * rate)))))
    if seed is None:
        seed = int((meta.get("source_sha256") or "0" * 8)[:8], 16) ^ (a * 100003 + b)
    chosen = sorted(random.Random(seed).sample(list(range(a, b + 1)), count))
    plan = {
        "scope": [a, b], "rate": rate, "min_count": min_count,
        "max_count": max_count, "seed": seed, "selected_chapters": chosen,
        "source_sha256": meta.get("source_sha256"),
        "note": "固定抽样计划；必须逐章复读计划内所有章节，不得挑选容易通过的章节。",
    }
    write_json(os.path.join(out, RECHECK_PLAN_JSON), plan)
    return plan


def cmd_sample(args):
    meta = load_json(os.path.join(args.out, BOOK_META))
    scope = parse_scope(args.scope or meta.get("scope"), meta["chapter_count"])
    if not 0 < args.rate <= 1 or args.min_count < 1 or args.max_count < args.min_count:
        die("rate 必须在 (0,1]；min-count ≥1；max-count ≥ min-count")
    plan = build_recheck_plan(args.out, scope, args.rate, args.min_count,
                              args.max_count, args.seed)
    print("复读计划：第%d–%d章范围，抽取 %d 章：%s" % (
        scope[0], scope[1], len(plan["selected_chapters"]),
        ", ".join(map(str, plan["selected_chapters"]))))
    print("请按计划逐章复读，不得临时替换样本；完成后运行 recheck。")
    return 0

def _codes(d):
    return "".join(f.get("code", "?") for f in (d.get("functions") or []) if isinstance(f, dict))


def _text_similarity(left, right, n=3):
    """Character n-gram Jaccard; an empty-vs-empty field is a match."""
    ga, gb = _grams(left, n), _grams(right, n)
    if not ga and not gb:
        return 1.0
    if not ga or not gb:
        return 0.0
    return len(ga & gb) / float(len(ga | gb))


def _list_similarity(left, right, signature):
    """Compare stable identities/states in list fields without order bias."""
    sa = {signature(item) for item in (left or []) if isinstance(item, dict)}
    sb = {signature(item) for item in (right or []) if isinstance(item, dict)}
    if not sa and not sb:
        return 1.0
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / float(len(sa | sb))


def _recheck_dimensions(first, second):
    codes_a, codes_b = _codes(first), _codes(second)
    functions = difflib.SequenceMatcher(None, codes_a, codes_b).ratio() >= 0.8
    hook = (first.get("hook_tail") or {}).get("type") == (second.get("hook_tail") or {}).get("type")
    outline = _text_similarity(first.get("chapter_outline", ""), second.get("chapter_outline", ""))

    ca, cb = first.get("conflict") or {}, second.get("conflict") or {}
    conflict_text_a = "|".join(str(ca.get(k, "")) for k in ("want", "obstacle", "cost", "escalation"))
    conflict_text_b = "|".join(str(cb.get(k, "")) for k in ("want", "obstacle", "cost", "escalation"))
    conflict = _text_similarity(conflict_text_a, conflict_text_b)

    event_keys = ("what", "choice", "result", "state", "next")
    events_a = first.get("events") or []
    events_b = second.get("events") or []
    event_text_a = "|".join("|".join(str(ev.get(k, "")) for k in event_keys)
                             for ev in events_a if isinstance(ev, dict))
    event_text_b = "|".join("|".join(str(ev.get(k, "")) for k in event_keys)
                             for ev in events_b if isinstance(ev, dict))
    event_text = _text_similarity(event_text_a, event_text_b)
    event_count = (1.0 if len(events_a) == len(events_b) else
                   min(len(events_a), len(events_b)) / float(max(len(events_a), len(events_b), 1)))
    events = 0.8 * event_text + 0.2 * event_count

    character_delta = _list_similarity(
        first.get("character_delta"), second.get("character_delta"),
        lambda x: (x.get("id"), x.get("before"), x.get("after"), x.get("reversible")))
    entities = _list_similarity(
        first.get("new_entities"), second.get("new_entities"),
        lambda x: (x.get("id"), x.get("type"), x.get("name")))
    clues = _list_similarity(
        first.get("clues"), second.get("clues"),
        lambda x: (x.get("id"), x.get("state")))

    # Weighted stability proxy, not a truth score. Core causal/continuity fields
    # receive more weight than stylistic or optional observations.
    weighted = {
        "functions": (functions, 0.10),
        "hook": (hook, 0.10),
        "outline": (outline, 0.10),
        "conflict": (conflict, 0.15),
        "events": (events, 0.20),
        "character_delta": (character_delta, 0.15),
        "new_entities": (entities, 0.10),
        "clues": (clues, 0.10),
    }
    score = sum((float(value) if isinstance(value, bool) else value) * weight
                for value, weight in weighted.values())
    return {
        "functions": functions, "hook": hook,
        "outline_sim": round(outline, 3), "conflict_sim": round(conflict, 3),
        "events_sim": round(events, 3), "character_delta_sim": round(character_delta, 3),
        "entities_sim": round(entities, 3), "clues_sim": round(clues, 3),
        "score": round(score, 3),
    }


def cmd_recheck(args):
    out, sec = args.out, args.second
    meta = load_json(os.path.join(out, BOOK_META))
    a, b = parse_scope(args.scope or meta.get("scope"), meta["chapter_count"])
    plan_path = os.path.join(out, RECHECK_PLAN_JSON)
    if os.path.exists(plan_path):
        plan = load_json(plan_path)
        if plan.get("scope") != [a, b] or plan.get("source_sha256") != meta.get("source_sha256"):
            die("复读计划与当前 scope/原文版本不一致，请重新运行 sample")
    else:
        plan = build_recheck_plan(out, (a, b))

    selected = plan.get("selected_chapters") or []
    if (not isinstance(selected, list) or not selected or
            selected != sorted(set(selected)) or
            any(not isinstance(i, int) or i < a or i > b for i in selected)):
        die("复读计划样本列表无效：必须是范围内不重复且升序的章节号")
    if len(selected) < min(3, b - a + 1):
        die("复读样本量不足，不能计算一致率")

    rows, agree_n, missing, invalid = [], 0, [], []
    for i in selected:
        p1 = os.path.join(sec, "%04d.json" % i)
        p2 = os.path.join(out, ANALYSIS_DIR, "%04d.json" % i)
        if not os.path.exists(p1) or not os.path.exists(p2):
            missing.append(i)
            continue
        try:
            d1, d2 = load_json(p1), load_json(p2)
        except (OSError, ValueError, TypeError) as exc:
            invalid.append({"no": i, "reason": "JSON 解析失败：%s" % exc})
            continue
        if not isinstance(d1, dict) or not isinstance(d2, dict):
            invalid.append({"no": i, "reason": "复读或首轮 L1 顶层不是对象"})
            continue
        if d1.get("no") != i or d2.get("no") != i:
            invalid.append({"no": i, "reason": "L1 文件内 no 字段与文件章号不一致"})
            continue
        p_first, _ = chapter_field_problems(d2, expected_chapter=i)
        p_second, _ = chapter_field_problems(d1, expected_chapter=i)
        if p_first or p_second:
            invalid.append({"no": i, "reason": "首轮/复读 L1 结构不合规",
                            "first_pass": p_first[:5], "second_pass": p_second[:5]})
            continue

        dimensions = _recheck_dimensions(d1, d2)
        sc = dimensions["score"]
        agree_n += 1 if sc >= 0.70 else 0
        rows.append({"no": i, **dimensions})

    if missing or invalid:
        res = {"scope": [a, b], "selected_chapters": selected,
               "compared": len(rows), "missing_chapters": missing,
               "invalid_chapters": invalid, "agreement": None, "verdict": "INCOMPLETE",
               "plan_sha256": sha256_file(plan_path),
               "first_pass_sha256": analysis_fingerprint(out, (a, b)),
               "second_dir": os.path.abspath(sec),
               "second_pass_sha256": directory_json_fingerprint(sec, selected),
               "action": "补齐全部计划样本并修复无效 L1；不得用已完成的子集计算通过率。"}
        write_json(os.path.join(out, RECHECK_JSON), res)
        print("复读未完成：缺失 %s，结构无效 %s → BLOCK" % (
            ",".join(map(str, missing)) or "无",
            ",".join(str(x["no"]) for x in invalid) or "无"))
        return 1

    if not rows:
        die("两个目录没有可比对的计划样本章")
    agr = agree_n / float(len(rows))
    limited = len(selected) < 3
    if limited:
        verdict = "LIMITED_SAMPLE"
        action = "样本不足3章；一致率仅作描述性提示，不得宣称复读稳定性已验证。"
    else:
        verdict = ("可信" if agr >= 0.85 else
                   "局部漂移" if agr >= 0.70 else "系统性偏差")
        action = {"可信": "继续聚合，但不得把一致率解释成结论正确率",
                  "局部漂移": "重跑不一致章的 L1，报告标注该章判定不稳定",
                  "系统性偏差": "停止聚合，回查是否只读开头/套模板/把推断写成事实"}[verdict]
    res = {"scope": [a, b], "selected_chapters": selected,
           "agreement": round(agr, 3), "compared": len(rows), "verdict": verdict,
           "limited_sample": limited, "rows": rows,
           "plan_sha256": sha256_file(plan_path),
           "first_pass_sha256": analysis_fingerprint(out, (a, b)),
           "second_dir": os.path.abspath(sec),
           "second_pass_sha256": directory_json_fingerprint(sec, selected),
           "action": action}
    write_json(os.path.join(out, RECHECK_JSON), res)
    print("复读一致率 %.0f%%（%d 章）→ %s" % (agr * 100, len(rows), verdict))
    for r in rows:
        if r["score"] < 0.70:
            print("  ⚠️ 第%d章：功能%s 钩子%s 章纲%.2f 冲突%.2f 事件%.2f 人物%.2f 实体%.2f 伏笔%.2f" % (
                r["no"], "✓" if r["functions"] else "✗",
                "✓" if r["hook"] else "✗", r["outline_sim"], r["conflict_sim"],
                r["events_sim"], r["character_delta_sim"], r["entities_sim"], r["clues_sim"]))
    print("→ " + action)
    return 0 if (limited or agr >= 0.70) else 1


# ---------------------------------------------------------------- verify

def norm_for_match(s):
    # Whitespace may differ because of paragraph wrapping; punctuation and wording may not.
    return re.sub(r"\s+", "", s)


def find_quote(body, quote, body_is_normalized=False):
    q = norm_for_match(quote)
    if not q:
        return "missing", 0.0
    nb = body if body_is_normalized else norm_for_match(body)
    if q in nb:
        return "exact", 1.0
    L, best, step = len(q), 0.0, max(1, len(q) // 8)
    last = max(0, len(nb) - L)
    positions = list(range(0, last + 1, step))
    # Near-match feedback is diagnostic only. Bound work on very long chapters;
    # a missed fuzzy hint never changes exact-match acceptance or causes a false PASS.
    if len(positions) > 256:
        stride = int(math.ceil(len(positions) / 256.0))
        positions = positions[::stride]
    for i in positions:
        r = difflib.SequenceMatcher(None, q, nb[i:i + L], autojunk=False).ratio()
        if r > best:
            best = r
    return ("near" if best >= 0.85 else "missing"), round(best, 3)


CITE_PATTERNS = [
    # Do not cap the capture length: long report quotes must be captured and BLOCKed,
    # rather than silently escaping the verifier because they exceed a regex bound.
    re.compile(r"第\s*(\d{1,4})\s*章\s*[｜|:,，]?\s*[“\"]([^”\"\n]*)[”\"]"),
    re.compile(r"ch=(\d{1,4})\s*\|\s*(?:L=[\d\-]+\s*\|\s*)?q=\"([^\"\n]*)\""),
]


def collect_report_cites(text):
    out = []
    for pat in CITE_PATTERNS:
        for m in pat.finditer(text):
            out.append((int(m.group(1)), m.group(2).strip()))
    seen, uniq = set(), []
    for ch, q in out:
        k = (ch, q)
        if k not in seen:
            seen.add(k)
            uniq.append((ch, q))
    return uniq


def _check_one(out, chno, quote, normalized_cache=None):
    p = os.path.join(out, CHAPTER_DIR, "%04d.txt" % int(chno))
    if not os.path.exists(p):
        return "missing", 0.0, "第%s章不存在" % chno
    if normalized_cache is None:
        body = norm_for_match(open(p, encoding="utf-8").read())
    else:
        key = int(chno)
        if key not in normalized_cache:
            normalized_cache[key] = norm_for_match(open(p, encoding="utf-8").read())
        body = normalized_cache[key]
    st, r = find_quote(body, quote, body_is_normalized=True)
    return st, r, ""


def cmd_verify(args):
    out = args.out
    meta = load_json(os.path.join(out, BOOK_META))
    a, b = parse_scope(args.scope or meta.get("scope"), meta["chapter_count"])
    items, srcs = [], []
    if args.claims:
        if not os.path.exists(args.claims):
            die("claims 文件不存在：%s" % args.claims)
        data = load_json(args.claims)
        cl = data.get("claims", data) if isinstance(data, dict) else data
        if not isinstance(cl, list) or not cl:
            die("claims.json 顶层必须是非空 claims 数组")
        allowed_confidence = ("F", "I2", "I1", "U", "C")
        allowed_kind = ("fact", "interpretation", "causal", "prediction", "market_external")
        claim_ids = []
        for item in cl:
            if not isinstance(item, dict):
                die("claims.json 中每条命题都必须是对象")
            cid = item.get("id")
            if not isinstance(cid, str) or not cid.strip():
                die("claims.json 每条命题都必须有非空字符串 id")
            claim_ids.append(cid)
        if len(claim_ids) != len(set(claim_ids)):
            die("claims.json 存在重复 claim id；稳定命题 ID 必须唯一")
        for ix, c in enumerate(cl, 1):
            if not isinstance(c, dict):
                die("claims[%d] 必须是对象" % ix)
            required = ("id", "scope", "kind", "statement", "confidence", "evidence",
                        "counterevidence", "alternative_explanations", "falsifier", "source",
                        "external_evidence")
            absent = [k for k in required if k not in c]
            if absent:
                die("claims[%d] 缺必需字段：%s" % (ix, ",".join(absent)))
            if not c.get("id") or not isinstance(c.get("statement"), str) or not c["statement"].strip():
                die("claims[%d] 缺 id 或 statement" % ix)
            if c.get("confidence") not in allowed_confidence or c.get("kind") not in allowed_kind:
                die("claims[%d] confidence/kind 不在允许枚举中" % ix)
            if (not isinstance(c.get("counterevidence"), list) or
                    not isinstance(c.get("alternative_explanations"), list) or
                    not isinstance(c.get("external_evidence"), list)):
                die("claims[%d] counterevidence/alternative_explanations/external_evidence 必须是数组" % ix)
            if not isinstance(c.get("falsifier"), str) or not c["falsifier"].strip():
                die("claims[%d] 必须写 falsifier（什么证据会推翻该命题）" % ix)
            raw_scope = c.get("scope")
            if (not isinstance(raw_scope, list) or len(raw_scope) != 2 or
                    any(type(x) is not int for x in raw_scope)):
                die("claims[%d] scope 必须是 [起章,止章] 两个整数" % ix)
            try:
                cscope = parse_scope(raw_scope, meta["chapter_count"])
            except (TypeError, ValueError):
                die("claims[%d] scope 无效" % ix)
            if cscope[0] < a or cscope[1] > b:
                die("claims[%d] 的 scope 超出本次 verify 范围" % ix)
            evidence = c.get("evidence")
            if not isinstance(evidence, list):
                die("claims[%d] evidence 必须是数组" % ix)
            need = {"F": 1, "I2": 2, "I1": 1, "U": 0, "C": 2}[c["confidence"]]
            if c.get("kind") == "market_external":
                ext = c.get("external_evidence") or []
                if not ext or c.get("source") != "external":
                    die("claims[%d] market_external 必须有 external_evidence 且 source=external" % ix)
                if len(ext) < need:
                    die("claims[%d] %s 至少需要 %d 条外部来源记录" % (ix, c["confidence"], need))
                external_urls = []
                for source in ext:
                    if not isinstance(source, dict) or not all(source.get(k) for k in ("url", "publisher", "accessed_at")):
                        die("claims[%d] 外部来源必须含 url/publisher/accessed_at" % ix)
                    if not re.match(r"^https?://\S+$", str(source.get("url", "")), re.I):
                        die("claims[%d] 外部来源 url 必须是 http(s) URL" % ix)
                    if not re.match(r"^\d{4}-\d{2}-\d{2}$", str(source.get("accessed_at", ""))):
                        die("claims[%d] 外部来源 accessed_at 必须使用 YYYY-MM-DD" % ix)
                    external_urls.append(source["url"].strip().rstrip("/"))
                if len(external_urls) != len(set(external_urls)):
                    die("claims[%d] 外部来源 URL 不得重复冒充独立来源" % ix)
            else:
                if c.get("source") != "novel_text":
                    die("claims[%d] 非市场外部命题的 source 必须为 novel_text" % ix)
                if len(evidence) < need:
                    die("claims[%d] %s 至少需要 %d 条 evidence" % (ix, c["confidence"], need))
                for ev in evidence:
                    if (not isinstance(ev, dict) or type(ev.get("chapter")) is not int or
                            not isinstance(ev.get("quote"), str)):
                        die("claims[%d] 每条 evidence 的 chapter 必须是整数，且必须包含字符串 quote" % ix)
                if c["confidence"] in ("I2", "C"):
                    unique_evidence = {(str(ev.get("chapter")), ev.get("quote")) for ev in evidence}
                    if len(unique_evidence) < need:
                        die("claims[%d] I2/C 证据不得重复同一章同一句" % ix)
                for ev in evidence:
                    items.append((ev.get("chapter"), ev.get("quote") or "", "claims:" + str(c.get("id"))))
        srcs.append(args.claims)
    if args.report:
        if not os.path.exists(args.report):
            die("报告文件不存在：%s" % args.report)
        report_cites = collect_report_cites(open(args.report, encoding="utf-8").read())
        if not report_cites:
            die("报告中没有可识别的原文引用；请使用‘第N章｜\“短引文\”’或标准 locator 格式", code=1)
        for ch, q in report_cites:
            items.append((ch, q, "report"))
        srcs.append(args.report)
    if args.analysis:
        for i in range(a, b + 1):
            p = os.path.join(out, ANALYSIS_DIR, "%04d.json" % i)
            if not os.path.exists(p):
                continue
            acc = []
            collect_q(load_json(p), acc, default_ch=i)
            items.extend((c, q, "analysis:%04d" % i) for c, q in acc)
        srcs.append("analysis/*.json")

    if not items:
        die("没有可回查的引文（检查 --claims / --report / --analysis）")

    ok = near = miss = 0
    bad = []
    normalized_cache = {}
    for chno, quote, src in items:
        if not chno or not quote:
            miss += 1
            bad.append({"src": src, "reason": "缺章号或引文", "quote": quote})
            continue
        try:
            cite_chapter = int(chno)
        except (TypeError, ValueError):
            miss += 1
            bad.append({"src": src, "reason": "章号不是整数", "chapter": chno, "quote": quote})
            continue
        if cite_chapter < a or cite_chapter > b:
            miss += 1
            bad.append({"src": src, "chapter": cite_chapter,
                        "reason": "引文超出本次 verify scope（第%d–%d章）" % (a, b), "quote": quote})
            continue
        if eff_len(quote) < 2 or eff_len(quote) > 25:
            miss += 1
            bad.append({"src": src, "chapter": chno,
                        "reason": "引文长度不合规（要求 2–25 个非空白字符）",
                        "quote": quote})
            continue
        st, r, why = _check_one(out, chno, quote, normalized_cache)
        if st == "exact":
            ok += 1
        elif st == "near":
            near += 1
            miss += 1
            bad.append({"src": src, "chapter": chno,
                        "reason": "仅近似命中 %.2f；不计为证据通过" % r, "quote": quote})
        else:
            miss += 1
            bad.append({"src": src, "chapter": chno, "reason": why or "未命中 %.2f" % r, "quote": quote})

    total = len(items)
    hit = ok / float(total)
    report_hash = sha256_file(args.report) if args.report else None
    res = {
        "sources": srcs, "total": total, "exact": ok, "near_only": near,
        "missing": miss, "hit_rate": round(hit, 3),
        "scope": [a, b], "corpus_sha256": corpus_fingerprint(out, (a, b)),
        "analysis_sha256": analysis_fingerprint(out, (a, b)) if args.analysis else None,
        "report_path": os.path.abspath(args.report) if args.report else None,
        "report_sha256": report_hash,
        "claims_path": os.path.abspath(args.claims) if args.claims else None,
        "claims_sha256": sha256_file(args.claims) if args.claims else None,
        "verdict": "PASS" if (miss == 0 and hit >= 0.95) else "BLOCK",
        "problems": bad[:300],
    }
    write_json(os.path.join(out, VERIFY_JSON), res)
    verdict = res["verdict"]
    print("引文回查：%d 条（claims+报告+逐章）｜精确 %d｜近似但不通过 %d｜未命中/不合规 %d → %s" % (
        total, ok, near, miss, verdict))
    for b in bad[:12]:
        print("  ⚠️ %s" % json.dumps(b, ensure_ascii=False))
    return 0 if verdict == "PASS" else 1


def collect_q(obj, acc, default_ch=None):
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k in ("q", "quote") and isinstance(v, str) and v.strip():
                acc.append((default_ch, v.strip()))
            else:
                collect_q(v, acc, default_ch)
    elif isinstance(obj, list):
        for it in obj:
            collect_q(it, acc, default_ch)
    elif isinstance(obj, str):
        for m in re.finditer(r'ch=(\d{1,4})\s*\|.*?\bq="([^"]*)"', obj):
            acc.append((int(m.group(1)), m.group(2)))


# ---------------------------------------------------------------- gate

def _valid_locator(value, expected_chapter=None):
    if not isinstance(value, str):
        return False
    m = re.search(r"ch=(\d{1,4})\s*\|.*?q=\"([^\"]+)\"", value)
    if not m:
        return False
    if expected_chapter is not None and int(m.group(1)) != int(expected_chapter):
        return False
    return 2 <= eff_len(m.group(2)) <= 25


def chapter_field_problems(d, expected_chapter=None):
    """Validate the L1 contract. Hard-contract violations block; omissions do not become WARN."""
    severe, minor = [], []
    if not isinstance(d, dict):
        return ["L1 顶层必须是 JSON object"], []

    if type(d.get("no")) is not int:
        severe.append("no 必须是整数章号")
    elif expected_chapter is not None and d.get("no") != int(expected_chapter):
        severe.append("no 字段与当前分析文件章号不一致")
    if not isinstance(d.get("title"), str) or not d.get("title", "").strip():
        severe.append("title 必须是非空字符串")
    if type(d.get("chars")) is not int or d.get("chars", -1) < 0:
        severe.append("chars 必须是非负整数")

    for k in ALL_KEYS:
        if k not in d:
            severe.append("缺字段 %s" % k)
        elif d[k] in ("", [], {}, None):
            if k == "character_delta" and d[k] == [] and d.get("character_delta_none_reason"):
                continue
            (severe if k in HARD_KEYS else minor).append(
                ("字段 %s 为空" % k) if k in HARD_KEYS else ("软字段 %s 为空" % k))

    outline = d.get("chapter_outline")
    if not isinstance(outline, str) or not outline.strip():
        severe.append("chapter_outline 必须是非空字符串")
    elif eff_len(outline) > 120:
        severe.append("chapter_outline 超过 120 个有效字符")

    fns = d.get("functions")
    if not isinstance(fns, list) or not fns:
        severe.append("functions 必须是非空数组")
    else:
        ratio_sum = 0.0
        for j, f in enumerate(fns, 1):
            if not isinstance(f, dict):
                severe.append("functions[%d] 必须是对象" % j)
                continue
            if f.get("code") not in ("I", "A", "E", "R", "S", "Q", "K"):
                severe.append("functions[%d] 功能码无效" % j)
            if not isinstance(f.get("summary"), str) or not f.get("summary", "").strip():
                severe.append("functions[%d] 缺 summary" % j)
            raw_ratio = f.get("ratio")
            try:
                if isinstance(raw_ratio, bool) or not isinstance(raw_ratio, (int, float)):
                    raise ValueError()
                ratio = float(raw_ratio)
                if not 0 <= ratio <= 1:
                    raise ValueError()
                ratio_sum += ratio
            except (TypeError, ValueError):
                severe.append("functions[%d] ratio 必须是 0–1 的 JSON 数值（不能是字符串/布尔值）" % j)
            if not _valid_locator(f.get("locator"), expected_chapter):
                severe.append("functions[%d] locator 无效或不属于本章" % j)
        if abs(ratio_sum - 1.0) > 0.05:
            severe.append("functions ratio 合计 %.3f（要求 1.0±0.05）" % ratio_sum)

    conflict = d.get("conflict")
    if not isinstance(conflict, dict):
        severe.append("conflict 必须是对象")
    else:
        for key in ("want", "obstacle", "cost", "escalation"):
            if not isinstance(conflict.get(key), str) or not conflict.get(key, "").strip():
                severe.append("conflict 缺少 %s" % key)
        if not _valid_locator(conflict.get("locator"), expected_chapter):
            severe.append("conflict locator 无效或不属于本章")

    shuang = d.get("shuang")
    if not isinstance(shuang, dict) or not isinstance(shuang.get("has_shuang"), bool):
        severe.append("shuang 必须是含 has_shuang 布尔值的对象")
    elif shuang["has_shuang"]:
        for key in ("setup", "release", "reaction", "link"):
            part = shuang.get(key)
            if not isinstance(part, dict) or not part.get("how"):
                severe.append("shuang.%s 缺少 how" % key)
                continue
            if not _valid_locator(part.get("locator"), expected_chapter):
                severe.append("shuang.%s locator 无效或不属于本章" % key)
            if key in ("setup", "release") and (
                    type(part.get("chars")) is not int or part.get("chars", -1) < 0):
                severe.append("shuang.%s.chars 必须是非负整数" % key)
            if key == "reaction":
                ratio = part.get("ratio")
                if ratio is not None and (isinstance(ratio, bool) or not isinstance(ratio, (int, float)) or ratio < 0):
                    severe.append("shuang.reaction.ratio 必须是非负数或 null")
    elif not (shuang.get("absence_reason") or shuang.get("reason")):
        severe.append("has_shuang=false 时必须说明本章的结构功能/无爽点原因")

    hook = d.get("hook_tail")
    valid_hooks = ("疑问悬念", "省略留白", "对话卡点", "新信息", "短句卡点", "平收")
    if not isinstance(hook, dict):
        severe.append("hook_tail 必须是对象")
    else:
        if hook.get("type") not in valid_hooks:
            severe.append("hook_tail.type 不在允许枚举中")
        if not isinstance(hook.get("question"), str) or not hook.get("question", "").strip():
            severe.append("hook_tail 缺具体 question")
        if not _valid_locator(hook.get("locator"), expected_chapter):
            severe.append("hook_tail locator 无效或不属于本章")

    events = d.get("events")
    if not isinstance(events, list) or not events:
        severe.append("events 必须至少有一条因果事件")
    else:
        for j, ev in enumerate(events, 1):
            if not isinstance(ev, dict):
                severe.append("events[%d] 必须是对象" % j)
                continue
            for key in ("what", "choice", "result", "state", "next"):
                if not isinstance(ev.get(key), str) or not ev.get(key, "").strip():
                    severe.append("events[%d] 缺少 %s" % (j, key))
            if not _valid_locator(ev.get("locator"), expected_chapter):
                severe.append("events[%d] locator 无效或不属于本章" % j)

    deltas = d.get("character_delta")
    if not isinstance(deltas, list):
        severe.append("character_delta 必须是数组")
    elif not deltas:
        if not isinstance(d.get("character_delta_none_reason"), str) or not d.get("character_delta_none_reason", "").strip():
            severe.append("character_delta 为空时必须填写 character_delta_none_reason，不能编造人物变化")
    else:
        for j, delta in enumerate(deltas, 1):
            if not isinstance(delta, dict):
                severe.append("character_delta[%d] 必须是对象" % j)
                continue
            for key in ("id", "before", "trigger", "after"):
                if not delta.get(key):
                    severe.append("character_delta[%d] 缺少 %s" % (j, key))
            if not isinstance(delta.get("reversible"), bool):
                severe.append("character_delta[%d].reversible 必须是布尔值" % j)
            if not _valid_locator(delta.get("locator"), expected_chapter):
                severe.append("character_delta[%d] locator 无效或不属于本章" % j)

    voice = d.get("voice")
    if not isinstance(voice, list) or not voice:
        severe.append("voice 必须至少包含一条可观察特征")
    else:
        for j, item in enumerate(voice, 1):
            if not isinstance(item, dict) or not item.get("feature") or not item.get("function"):
                severe.append("voice[%d] 缺 feature/function" % j)
            elif not _valid_locator(item.get("example_locator"), expected_chapter):
                severe.append("voice[%d] example_locator 无效或不属于本章" % j)

    # Soft fields may legitimately be empty, but their shape must remain predictable.
    for key in ("new_entities", "clues", "assets"):
        if key in d and not isinstance(d[key], list):
            severe.append("%s 必须是数组" % key)
    for entity in (d.get("new_entities") or []):
        if not isinstance(entity, dict) or not all(entity.get(k) for k in ("id", "type", "name")):
            severe.append("new_entities 每项必须有 id/type/name")
        elif not _valid_locator(entity.get("locator"), expected_chapter):
            severe.append("new_entities locator 无效或不属于本章")
    for clue in (d.get("clues") or []):
        if not isinstance(clue, dict) or not all(clue.get(k) for k in ("id", "state", "what")):
            severe.append("clues 每项必须有 id/state/what")
        elif clue.get("state") not in ("出现", "强化", "揭晓", "未回收"):
            severe.append("clues.state 不在允许枚举中")
        elif not _valid_locator(clue.get("locator"), expected_chapter):
            severe.append("clues locator 无效或不属于本章")
    for asset in (d.get("assets") or []):
        if not isinstance(asset, dict) or not all(asset.get(k) for k in ("type", "q", "portable")):
            severe.append("assets 每项必须有 type/q/portable")
        elif asset.get("type") == "梗" and not all(asset.get(k) for k in ("setup", "burst", "sublime", "follow")):
            severe.append("梗类 assets 必须有 setup/burst/sublime/follow 四段")
    info = d.get("info")
    if not isinstance(info, dict):
        severe.append("info 必须是对象")
    else:
        info_empty = True
        for key in ("new", "hidden", "mislead", "reveal"):
            if key not in info or not isinstance(info[key], list):
                severe.append("info.%s 必须是数组" % key)
            elif info[key]:
                info_empty = False
        if info_empty:
            minor.append("软字段 info 为空")
    inference = d.get("inference", [])
    if not isinstance(inference, list):
        severe.append("inference 必须是数组（可为空）")
    else:
        for j, inf in enumerate(inference, 1):
            if not isinstance(inf, dict) or inf.get("confidence") not in ("I2", "I1") or not isinstance(inf.get("evidence"), list):
                severe.append("inference[%d] 必须标 I2/I1 且 evidence 为数组" % j)
                continue
            minimum = 2 if inf.get("confidence") == "I2" else 1
            if len(inf["evidence"]) < minimum:
                severe.append("inference[%d] %s 至少需要 %d 条证据 locator" % (j, inf.get("confidence"), minimum))
            if inf.get("confidence") == "I2" and len(set(inf["evidence"])) != len(inf["evidence"]):
                severe.append("inference[%d] I2 证据 locator 不得重复" % j)
            for ev in inf["evidence"]:
                if not _valid_locator(ev, expected_chapter):
                    severe.append("inference[%d] 存在无效或不属于本章的 evidence locator" % j)
    return severe, minor


def strip_code_fences(text):
    return re.sub(r"```.*?```", "", text, flags=re.S)


def cmd_gate(args):
    out = args.out
    meta = load_json(os.path.join(out, BOOK_META))
    n = meta["chapter_count"]
    scope = parse_scope(args.scope or meta.get("scope"), n)
    a, b = scope
    blocks, warns = [], []

    # Source drift: a changed original file invalidates every downstream conclusion.
    source_path = meta.get("source")
    if source_path and os.path.exists(source_path):
        if meta.get("source_sha256") and sha256_file(source_path) != meta.get("source_sha256"):
            blocks.append("原始源文件已变化：请重新 prepare（旧分析不能用于新正文）")
    elif source_path:
        warns.append("原始源文件当前不可访问；仅基于 chapters/ 切章副本校验")

    # The index hash binds each extracted chapter to its prepared corpus.
    index_blocks, index_warns = chapter_index_integrity_problems(out, meta)
    blocks.extend("源文本完整性：" + x for x in index_blocks)
    warns.extend("源文本完整性：" + x for x in index_warns)

    # 门1 覆盖（只看范围内）
    missing = [i for i in range(a, b + 1)
               if not os.path.exists(os.path.join(out, ANALYSIS_DIR, "%04d.json" % i))]
    if missing:
        blocks.append("门1-覆盖：范围内 %d 章缺 L1（首个第%d章）" % (len(missing), missing[0]))
    else:
        bad, soft_empty, field_warns = [], 0, []
        for i in range(a, b + 1):
            try:
                d = load_json(os.path.join(out, ANALYSIS_DIR, "%04d.json" % i))
            except Exception as e:
                bad.append((i, "JSON 解析失败 %s" % e))
                continue
            severe, minor = chapter_field_problems(d, expected_chapter=i)
            soft_empty += sum(1 for m in minor if m.startswith("软字段"))
            if severe:
                bad.append((i, "；".join(severe[:3])))
            field_warns += ["第%d章 %s" % (i, m) for m in minor if not m.startswith("软字段")]
        if bad:
            blocks.append("门1-覆盖：L1 不合契约 %d 章（首个第%s章 %s）" % (
                len(bad), bad[0][0], bad[0][1]))
        if field_warns:
            warns.append("门1-覆盖：字段质量 %d 条（例：%s）" % (len(field_warns), field_warns[0]))
        if soft_empty > 0.3 * (b - a + 1) * len(SOFT_KEYS):
            warns.append("门1-覆盖：软字段空值偏多（%d 处），可能没认真找资产/伏笔" % soft_empty)

    # 门2 证据
    vp = os.path.join(out, VERIFY_JSON)
    verify = None
    if not os.path.exists(vp):
        blocks.append("门2-证据：未跑 verify（缺 %s）" % VERIFY_JSON)
    else:
        verify = load_json(vp)
        if not isinstance(verify, dict):
            blocks.append("门2-证据：gate_verify.json 格式错误")
            verify = None
        elif verify.get("verdict") != "PASS":
            blocks.append("门2-证据：引文回查未过（命中 %s%%，未命中 %s）" % (
                round(float(verify.get("hit_rate", 0)) * 100, 1), verify.get("missing", "未知")))
        if verify is not None:
            if verify.get("scope") != [a, b]:
                blocks.append("门2-证据：verify 范围与本次 gate 不一致")
            if verify.get("corpus_sha256") != corpus_fingerprint(out, (a, b)):
                blocks.append("门2-证据：verify 之后章节正文发生变化，必须重新 verify")
            if verify.get("analysis_sha256") != analysis_fingerprint(out, (a, b)):
                blocks.append("门2-证据：verify 之后逐章 L1 文件发生变化，必须重新 verify")
            if "analysis/*.json" not in (verify.get("sources") or []):
                blocks.append("门2-证据：verify 未包含逐章 L1 locator，请加 --analysis 重跑")
            claims_path = verify.get("claims_path")
            if claims_path and not os.path.exists(claims_path):
                blocks.append("门2-证据：verify 使用的 claims 文件已不存在，无法确认验证结果仍有效")
            elif claims_path and verify.get("claims_sha256") != sha256_file(claims_path):
                blocks.append("门2-证据：claims 文件在 verify 后被修改，必须重新 verify")

    # Recheck is optional for quick runs, but once a plan exists it becomes a contract.
    plan_path = os.path.join(out, RECHECK_PLAN_JSON)
    recheck_path = os.path.join(out, RECHECK_JSON)
    recheck_for_report = None
    if os.path.exists(plan_path):
        if not os.path.exists(recheck_path):
            blocks.append("复读：已有抽样计划但没有 recheck.json，必须完成计划内全部章节")
        else:
            plan = load_json(plan_path)
            rr = load_json(recheck_path)
            if not isinstance(plan, dict) or not isinstance(rr, dict):
                blocks.append("复读：recheck_plan.json 与 recheck.json 顶层必须是 JSON object")
                plan, rr = {}, {}
            else:
                recheck_for_report = rr
            selected = plan.get("selected_chapters") or []
            selected_valid = (
                isinstance(selected, list) and
                all(type(i) is int and a <= i <= b for i in selected) and
                selected == sorted(set(selected))
            )
            if not selected_valid:
                blocks.append("复读：抽样计划 selected_chapters 必须是范围内、不重复且升序的整数数组")
                selected = []
            if plan.get("scope") != [a, b] or plan.get("source_sha256") != meta.get("source_sha256"):
                blocks.append("复读：抽样计划与 gate scope/源版本不一致")
            if rr.get("plan_sha256") != sha256_file(plan_path):
                blocks.append("复读：抽样计划在复读后被修改，必须重新执行 recheck")
            if rr.get("scope") != [a, b] or rr.get("selected_chapters") != selected:
                blocks.append("复读：recheck 结果与抽样计划不一致")
            if rr.get("first_pass_sha256") != analysis_fingerprint(out, (a, b)):
                blocks.append("复读：首轮 L1 在复读后发生变化，必须重新执行 recheck")
            second_dir = rr.get("second_dir")
            if not second_dir or not os.path.isdir(second_dir):
                blocks.append("复读：第二轮复读目录不可访问，无法复核")
            elif selected_valid and rr.get("second_pass_sha256") != directory_json_fingerprint(second_dir, selected):
                blocks.append("复读：第二轮 L1 在 recheck 后发生变化，必须重新执行 recheck")
            if rr.get("verdict") == "INCOMPLETE":
                blocks.append("复读：抽样计划未完成或存在无效 L1")
            elif rr.get("verdict") == "系统性偏差":
                blocks.append("复读：一致率低于 0.70，停止宏观归因并修复首轮分析")
            elif rr.get("verdict") == "局部漂移":
                warns.append("复读：存在局部漂移，必须在报告披露并重审不一致章节")
            elif rr.get("verdict") == "LIMITED_SAMPLE":
                warns.append("复读：样本不足3章，一致率仅作描述性提示")
            elif rr.get("verdict") != "可信":
                blocks.append("复读：recheck.json 的 verdict 无效")

    # 门3 冲突（修正：列出即合格，藏起来才阻断）
    cp = os.path.join(out, "conflicts.json")
    rtxt = ""
    rp = args.report or os.path.join(out, "拆文报告.md")
    if os.path.exists(rp):
        rtxt = open(rp, encoding="utf-8").read()
    if recheck_for_report:
        rv = recheck_for_report.get("verdict")
        if rv == "局部漂移" and not re.search(r"复读.{0,20}(?:局部漂移|不一致|不稳定)|(?:局部漂移|不一致|不稳定).{0,20}复读", rtxt):
            blocks.append("复读：存在局部漂移，但报告未披露复读不稳定章节")
        if rv == "LIMITED_SAMPLE" and not re.search(r"复读.{0,20}(?:样本不足|描述性|局限)|(?:样本不足|描述性|局限).{0,20}复读", rtxt):
            blocks.append("复读：样本不足3章，但报告未披露该结果仅作描述性提示")
    if not os.path.exists(cp):
        blocks.append("门3-冲突：缺 conflicts.json；即使没有冲突，也必须写 {\"unresolved\": [], \"resolved\": []}")
    else:
        cd = load_json(cp)
        if not isinstance(cd, dict) or not isinstance(cd.get("unresolved"), list) or not isinstance(cd.get("resolved"), list):
            blocks.append("门3-冲突：conflicts.json 必须包含 unresolved/resolved 两个数组")
            cd = {"unresolved": []}
        un = cd.get("unresolved") or []
        hidden = [c for c in un
                  if not isinstance(c, dict) or (
                      (not c.get("id") or str(c.get("id")) not in rtxt) and
                      (not c.get("topic") or str(c.get("topic")) not in rtxt))]
        if hidden:
            blocks.append("门3-冲突：%d 条 C 级冲突未写进报告（%s）——冲突必须并列呈现，不许静默"
                          % (len(hidden), ",".join(str(c.get("id", "?")) for c in hidden[:5])))
        else:
            print("  门3：%d 条 C 级冲突已全部并列呈现 ✓" % len(un))

    # 门4 反空话 / 门5 模板
    if not os.path.exists(rp):
        blocks.append("门5-模板：缺拆文报告 %s" % rp)
    else:
        body = strip_code_fences(rtxt)

        # The verification artifact must bind to this exact report version.
        if verify:
            if verify.get("report_path") != os.path.abspath(rp):
                blocks.append("门2-证据：verify 未绑定当前报告文件，请使用相同 --report 路径重跑")
            elif verify.get("report_sha256") != sha256_file(rp):
                blocks.append("门2-证据：报告在 verify 后被修改，必须重新 verify")

        hits = []
        for p in EMPTY_PHRASES:
            for m in re.finditer(re.escape(p), body):
                before = body[max(0, m.start() - 6):m.start()]
                if not re.search(r"[不勿非莫无]", before):
                    hits.append(p)
                    break
        if hits:
            blocks.append("门4-反空话：报告含无证据套话 %s（须换成\"事实+位置+数字\"）"
                          % "/".join(sorted(set(hits))))
        ph = [p for p in PLACEHOLDERS if p in body]
        if ph:
            blocks.append("门5-模板：残留占位符 %s" % "/".join(ph))
        for sec in ("## 一、", "## 二、", "## 三、", "## 四、", "## 五、",
                    "## 六、", "## 七、", "## 八、", "## 九、"):
            if sec not in body:
                blocks.append("门5-模板：缺章节 %s" % sec)
        if not re.search(r"失效|不能照搬|不适用", body):
            blocks.append("门5-模板：缺「失效条件 / 不能照搬」——只教怎么抄的报告不合格")
        if not re.search(r"明天就能改", body):
            blocks.append("门5-模板：缺「明天就能改的五条」")
        if not re.search(r"覆盖范围", body):
            blocks.append("门6-口径：报告未声明覆盖范围")
        if not re.search(r"素材完整度", body):
            blocks.append("门6-口径：报告未声明素材完整度")
        range_match = re.search(
            r"覆盖范围\s*[:：]\s*(?:第\s*)?(\d+)\s*[-–—~至]\s*(\d+)\s*章", body)
        if not range_match:
            blocks.append("门6-口径：覆盖范围必须明确写出起止章号，例如‘第1–10章’")
        elif (int(range_match.group(1)), int(range_match.group(2))) != (a, b):
            blocks.append("门6-口径：报告声明范围与 gate scope 不一致")
        mentioned = set(int(x) for x in re.findall(r"第\s*(\d{1,4})\s*章", body))
        if (b - a + 1) > 10 and mentioned:
            cov = len([x for x in mentioned if a <= x <= b]) / float(b - a + 1)
            if cov < 0.5:
                warns.append("门5-模板：显式引用章号覆盖 %.0f%%，长书建议按片段给区间" % (cov * 100))

    res = {"scope": [a, b], "chapters": n, "verdict": "PASS" if not blocks else "BLOCK",
           "blocks": blocks, "warnings": warns, "verify": verify}
    write_json(os.path.join(out, GATE_JSON), res)
    print("质检（第%d–%d章 / 全书%d章）→ %s" % (a, b, n, res["verdict"]))
    for x in blocks:
        print("  ❌ " + x)
    for x in warns:
        print("  ⚠️ " + x)
    return 0 if res["verdict"] == "PASS" else 1


# ---------------------------------------------------------------- export

def cmd_export(args):
    out = args.out
    meta = load_json(os.path.join(out, BOOK_META))
    a, b = parse_scope(args.scope or meta.get("scope"), meta["chapter_count"])
    p1 = os.path.join(out, "逐章拆解表.csv")
    cols = ["no", "title", "chars", "chapter_outline", "functions", "hook_type",
            "hook_question", "shuang_release", "conflict_want", "conflict_obstacle",
            "events", "new_entities", "assets"]
    with open(p1, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["章号", "标题", "字数", "章纲", "功能序列", "章末落点", "读者追问",
                    "爽点释放", "诉求", "阻碍", "事件增量", "新实体", "资产"])
        for i in range(a, b + 1):
            p = os.path.join(out, ANALYSIS_DIR, "%04d.json" % i)
            if not os.path.exists(p):
                continue
            d = load_json(p)
            w.writerow([
                d.get("no", i), d.get("title", ""), d.get("chars", ""),
                d.get("chapter_outline", ""),
                "→".join(f.get("code", "") for f in (d.get("functions") or []) if isinstance(f, dict)),
                (d.get("hook_tail") or {}).get("type", ""),
                (d.get("hook_tail") or {}).get("question", ""),
                ((d.get("shuang") or {}).get("release") or {}).get("how", ""),
                (d.get("conflict") or {}).get("want", ""),
                (d.get("conflict") or {}).get("obstacle", ""),
                "；".join(e.get("what", "") for e in (d.get("events") or []) if isinstance(e, dict)),
                "；".join(e.get("name", "") for e in (d.get("new_entities") or []) if isinstance(e, dict)),
                "；".join(a.get("portable", "") for a in (d.get("assets") or []) if isinstance(a, dict)),
            ])
    print("已导出 %s" % p1)
    sp = os.path.join(out, "segments.json")
    if os.path.exists(sp):
        p2 = os.path.join(out, "片段表.csv")
        segs = load_json(sp).get("segments", [])
        with open(p2, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            w.writerow(["片段", "起章", "止章", "核心事件", "段内目标", "段末状态", "高潮章"])
            for s in segs:
                w.writerow([s.get("id", ""), s.get("from", ""), s.get("to", ""),
                            s.get("event", ""), s.get("goal", ""), s.get("end_state", ""),
                            s.get("climax", "")])
        print("已导出 %s" % p2)
    return 0


# ---------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser(prog="chaishu", description="拆书总工·确定性工具层 v2.3")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("prepare")
    p.add_argument("--src", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--chapter-regex", default=DEFAULT_CHAPTER_RE)
    p.add_argument("--volume-regex", default=DEFAULT_VOLUME_RE)
    p.add_argument("--force", action="store_true", help="重建并归档旧派生结果（不静默丢弃分析产物）")
    p.set_defaults(func=cmd_prepare)

    p = sub.add_parser("profile")
    p.add_argument("--out", required=True)
    p.add_argument("--scope", default=None)
    p.set_defaults(func=cmd_profile)

    p = sub.add_parser("batch")
    p.add_argument("--out", required=True)
    p.add_argument("--budget", type=int, default=24000,
                   help="每窗最大有效字符数（去空白字符），不是模型 token 数")
    p.add_argument("--scope", default=None)
    p.set_defaults(func=cmd_batch)

    p = sub.add_parser("status")
    p.add_argument("--out", required=True)
    p.add_argument("--scope", default=None)
    p.set_defaults(func=cmd_status)

    p = sub.add_parser("xcheck")
    p.add_argument("--files", nargs="+", required=True)
    p.add_argument("--threshold", type=float, default=0.35)
    p.set_defaults(func=cmd_xcheck)

    p = sub.add_parser("recheck")
    p.add_argument("--out", required=True)
    p.add_argument("--second", required=True, help="第二轮 L1 目录")
    p.add_argument("--scope", default=None)
    p.set_defaults(func=cmd_recheck)

    p = sub.add_parser("sample")
    p.add_argument("--out", required=True)
    p.add_argument("--scope", default=None)
    p.add_argument("--rate", type=float, default=0.05)
    p.add_argument("--min-count", type=int, default=3)
    p.add_argument("--max-count", type=int, default=10)
    p.add_argument("--seed", type=int, default=None)
    p.set_defaults(func=cmd_sample)

    p = sub.add_parser("verify")
    p.add_argument("--out", required=True)
    p.add_argument("--claims", default=None)
    p.add_argument("--report", default=None)
    p.add_argument("--analysis", action="store_true", help="同时回查 analysis/*.json 的 locator")
    p.add_argument("--scope", default=None, help="与 gate 一致的核验范围")
    p.set_defaults(func=cmd_verify)

    p = sub.add_parser("gate")
    p.add_argument("--out", required=True)
    p.add_argument("--scope", default=None)
    p.add_argument("--report", default=None)
    p.set_defaults(func=cmd_gate)

    p = sub.add_parser("export")
    p.add_argument("--out", required=True)
    p.add_argument("--scope", default=None)
    p.set_defaults(func=cmd_export)

    args = ap.parse_args()
    try:
        code = args.func(args)
        sys.exit(code)
    except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError) as exc:
        die("输入或工作库异常：%s" % exc)


if __name__ == "__main__":
    main()
