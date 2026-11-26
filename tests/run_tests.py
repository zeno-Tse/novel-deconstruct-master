#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""回归测试：一条命令跑完全部子命令的通过路径与失败路径。

    python3 tests/run_tests.py
"""
import contextlib
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "..", "scripts", "chaishu.py")
# Import the CLI once and dispatch each command in-process. Starting a fresh
# Python interpreter for every assertion makes the suite needlessly slow in
# constrained Agent containers; a single subprocess smoke test still checks
# that the executable entry point works.
_SPEC = importlib.util.spec_from_file_location("chaishu_cli", SCRIPT)
if _SPEC is None or _SPEC.loader is None:
    raise RuntimeError("无法加载 CLI 脚本：%s" % SCRIPT)
CLI = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(CLI)
TMP = os.path.join(tempfile.gettempdir(), "chaishu_tests_%d" % os.getpid())

PASS = FAIL = 0


def run(*args, expect=0):
    global PASS, FAIL
    print("RUN  %s" % " ".join(args), flush=True)
    old_argv = sys.argv[:]
    stdout, stderr = io.StringIO(), io.StringIO()
    code = 0
    try:
        sys.argv = [SCRIPT] + list(args)
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            try:
                CLI.main()
            except SystemExit as exc:
                if exc.code is None:
                    code = 0
                elif isinstance(exc.code, int):
                    code = exc.code
                else:
                    code = 1
    except Exception as exc:
        code = 99
        stderr.write("未捕获异常：%r\n" % (exc,))
    finally:
        sys.argv = old_argv
    r = subprocess.CompletedProcess([SCRIPT] + list(args), code,
                                    stdout.getvalue(), stderr.getvalue())
    ok = (r.returncode == expect)
    if ok:
        PASS += 1
    else:
        FAIL += 1
        print("FAIL  %s\n  exit=%s (expect %s)\n  %s\n  %s" % (
            " ".join(args), r.returncode, expect, r.stdout[-600:], r.stderr[-600:]))
    return r


def make_book(path, n=24, volume=True):
    """造一本含卷名、含目录块的书。"""
    L = []
    if volume:
        L += ["《测试书》", "目录", "第一章 起点", "第二章 转折", "", "第一卷 风起", ""]
    for i in range(1, n + 1):
        L.append("第%d章 试炼%d" % (i, i))
        L.append("　　林昭睁开眼，血还在流。")
        L.append("　　他撑着墙站起来，“这是哪儿？”")
        L.append("　　远处传来脚步声，一下，又一下。")
        L.append("　　他攥紧手里那截断刀，指节发白。")
        L.append("　　门开了。站在门口的人，穿紫袍。")
        L.append("　　林昭笑了：“原来是你。”")
        L.append("")
    open(path, "w", encoding="utf-8").write("\n".join(L))


def make_l1(out, n, good=True):
    d = os.path.join(out, "analysis")
    os.makedirs(d, exist_ok=True)
    for i in range(1, n + 1):
        q = "血还在流" if good else "根本不存在的引文内容"
        json.dump({
            "no": i, "title": "第%d章" % i, "chars": 120,
            "chapter_outline": "林昭醒来后逃到巷口，撞见紫袍人，对方放他离开。",
            "functions": [{"code": "A", "ratio": 0.4, "summary": "求生", "locator": "ch=%03d|q=\"%s\"" % (i, q)},
                          {"code": "K", "ratio": 0.6, "summary": "身份卡点", "locator": "ch=%03d|q=\"原来是你\"" % i}],
            "conflict": {"want": "离开", "obstacle": "失血", "cost": "死",
                         "escalation": "升级为身份问题", "locator": "ch=%03d|q=\"血还在流\"" % i},
            "shuang": {"setup": {"chars": 30, "how": "压", "locator": "ch=%03d|q=\"血还在流\"" % i},
                       "release": {"chars": 12, "how": "认出对方", "locator": "ch=%03d|q=\"原来是你\"" % i},
                       "reaction": {"ratio": None, "how": "无围观", "locator": "ch=%03d|q=\"门开了\"" % i},
                       "link": {"how": "身份悬念", "locator": "ch=%03d|q=\"原来是你\"" % i}, "has_shuang": True},
            "info": {"new": ["紫袍人认识他"], "hidden": [], "mislead": [], "reveal": []},
            "hook_tail": {"type": "对话卡点", "quote": "原来是你", "strength": "强",
                          "question": "紫袍人是谁", "locator": "ch=%03d|q=\"原来是你\"" % i},
            "events": [{"what": "被识别", "choice": "开口认人", "result": "对方放行",
                        "state": "由逃转为被注视", "next": "查明身份",
                        "locator": "ch=%03d|q=\"原来是你\"" % i}],
            "character_delta": [{"id": "char-linzhao", "before": "昏迷", "trigger": "脚步声",
                                 "after": "主动", "reversible": False,
                                 "locator": "ch=%03d|q=\"指节发白\"" % i}],
            "new_entities": [{"id": "char-zipao", "type": "人物", "name": "紫袍人",
                              "locator": "ch=%03d|q=\"穿紫袍\"" % i}],
            "clues": [{"id": "clue-a", "state": "出现", "what": "紫袍人身份",
                       "locator": "ch=%03d|q=\"原来是你\"" % i}],
            "assets": [{"type": "梗", "q": "原来是你", "setup": "绝境", "burst": "认出", 
                        "sublime": "沉默", "follow": "身份悬念",
                        "portable": "弱势者先认出对方以换取生机"}],
            "voice": [{"feature": "短句为主", "example_locator": "ch=%03d|q=\"门开了\"" % i, "function": "提速"}],
        }, open(os.path.join(d, "%04d.json" % i), "w"), ensure_ascii=False)


def main():
    global PASS, FAIL
    smoke = subprocess.run([sys.executable, SCRIPT, "--help"],
                            capture_output=True, text=True, timeout=12)
    if smoke.returncode == 0 and "prepare" in smoke.stdout and "verify" in smoke.stdout:
        PASS += 1
    else:
        FAIL += 1
        print("FAIL  CLI subprocess smoke test\n  exit=%s\n  %s" %
              (smoke.returncode, smoke.stderr[-600:]))
    shutil.rmtree(TMP, ignore_errors=True)
    os.makedirs(TMP)

    # Direct unit checks for locator syntax and short/case-insensitive n-grams.
    parsed = []
    CLI.collect_q({"locator": 'ch=001 | L=12-18 | q="逐字引文"'}, parsed, default_ch=1)
    assert (1, "逐字引文") in parsed, "带 L= 行号的标准 locator 没有被 verify 解析"
    assert CLI._grams("ABC") == CLI._grams("abc"), "xcheck 应忽略英文大小写"
    assert CLI._grams("甲乙丙"), "少于默认 n-gram 长度的短文本不可漏检"
    long_body = "甲乙丙丁" * 50000
    assert CLI.find_quote(long_body, "甲乙丙戊")[0] != "exact", "长文本近似诊断误报精确命中"
    PASS += 4

    book = os.path.join(TMP, "book.txt")
    make_book(book)

    B = os.path.join(TMP, "lib")
    run("prepare", "--src", book, "--out", B)
    meta = json.load(open(os.path.join(B, "meta.json")))
    assert meta["chapter_count"] == 24, meta["chapter_count"]
    assert meta.get("chapter_index_sha256"), "缺少章节索引指纹"
    idx = open(os.path.join(B, "chapter_index.csv"), encoding="utf-8-sig").read()
    assert "sha256" in idx.splitlines()[0], "章节索引没有逐章 hash"
    assert "第一卷 风起" in idx, "卷名未被记录"

    empty_source = os.path.join(TMP, "empty.txt")
    open(empty_source, "w", encoding="utf-8").write("  \n\t")
    empty_lib = os.path.join(TMP, "empty_lib")
    run("prepare", "--src", empty_source, "--out", empty_lib, expect=2)
    assert not os.path.exists(os.path.join(empty_lib, "meta.json")), "空源文件不应生成可用拆解库"

    # 已有库不许覆盖
    run("prepare", "--src", book, "--out", B, expect=2)
    os.makedirs(os.path.join(B, "analysis"))
    open(os.path.join(B, "analysis", "0001.json"), "w").write("stale")
    run("prepare", "--src", book, "--out", B, "--force")
    assert os.path.isdir(os.path.join(B, "_archive")), "--force 未归档旧产物"
    assert any(os.path.exists(os.path.join(root, "analysis", "0001.json"))
               for root, dirs, files in os.walk(os.path.join(B, "_archive"))), "--force 未归档旧 L1"

    run("profile", "--out", B)
    run("batch", "--out", B, "--budget", "600")
    run("status", "--out", B)
    run("export", "--out", B)

    # 全书缺 L1 → 门1 阻断
    run("gate", "--out", B, expect=1)

    make_l1(B, 24)
    # Strict JSON data types must not be silently coerced (bool is a subclass of int in Python).
    valid_l1 = json.load(open(os.path.join(B, "analysis", "0001.json"), encoding="utf-8"))
    for label, mutate, expected_fragment in (
        ("ratio-string", lambda d: d["functions"][0].update(ratio="0.4"), "ratio 必须"),
        ("ratio-bool", lambda d: d["functions"][0].update(ratio=True), "ratio 必须"),
        ("chars-bool", lambda d: d.update(chars=True), "chars 必须"),
        ("wrong-chapter", lambda d: d.update(no=2), "章号不一致"),
    ):
        candidate = json.loads(json.dumps(valid_l1))
        mutate(candidate)
        severe, _ = CLI.chapter_field_problems(candidate, expected_chapter=1)
        assert any(expected_fragment in problem for problem in severe), label + " 未被结构门禁阻断"
        PASS += 1
    # 冲突被藏起来 → 门3 阻断
    json.dump({"unresolved": [{"id": "C-1", "topic": "紫袍人身份"}], "resolved": []},
              open(os.path.join(B, "conflicts.json"), "w"), ensure_ascii=False)
    report = os.path.join(B, "拆文报告.md")
    open(report, "w", encoding="utf-8").write(
        "# 拆文报告\n覆盖范围：第1–24章\n素材完整度：完整\n"
        + "\n".join("## %s、" % x for x in ("一", "二", "三", "四", "五", "六", "七", "八", "九"))
        + "\n失效条件：无。\n## 明天就能改的五条\n第1章\n\n（第1章｜“原来是你”）\n")
    # A report explicitly passed to verify must contain at least one detectable source citation.
    no_cite_report = os.path.join(TMP, "no_cite_report.md")
    open(no_cite_report, "w", encoding="utf-8").write("覆盖范围：第1–24章\n没有任何引用。")
    run("verify", "--out", B, "--analysis", "--report", no_cite_report, expect=1)
    run("verify", "--out", B, "--analysis", "--report", os.path.join(B, "拆文报告.md"), expect=0)
    run("gate", "--out", B, expect=1)   # 冲突未并列

    # 把冲突并列进报告 → 通过
    open(os.path.join(B, "拆文报告.md"), "a", encoding="utf-8").write(
        "\nC-1：一方认为是旧识（第1章｜“原来是你”），另一方认为是初见。\n")
    run("gate", "--out", B, expect=1)  # 报告修改后，旧 verify 必须失效
    run("verify", "--out", B, "--analysis", "--report", report)
    run("gate", "--out", B, expect=0)

    stale_analysis = os.path.join(TMP, "stale_analysis")
    shutil.copytree(B, stale_analysis)
    p = os.path.join(stale_analysis, "analysis", "0001.json")
    d = json.load(open(p, encoding="utf-8"))
    d["chapter_outline"] = "验证后被修改的逐章结论，但仍保持字段结构完整。"
    json.dump(d, open(p, "w", encoding="utf-8"), ensure_ascii=False)
    stale_gate = run("gate", "--out", stale_analysis, expect=1)
    stale_gate_json = json.load(open(os.path.join(stale_analysis, "gate_report.json"), encoding="utf-8"))
    assert any("L1 文件发生变化" in x for x in stale_gate_json["blocks"]), "未识别 verify 后的 L1 改动"

    stale_corpus = os.path.join(TMP, "stale_corpus")
    shutil.copytree(B, stale_corpus)
    with open(os.path.join(stale_corpus, "chapters", "0001.txt"), "a", encoding="utf-8") as f:
        f.write("篡改切章副本")
    run("gate", "--out", stale_corpus, expect=1)
    orphan_corpus = os.path.join(TMP, "orphan_corpus")
    shutil.copytree(B, orphan_corpus)
    open(os.path.join(orphan_corpus, "chapters", "9999.txt"), "w", encoding="utf-8").write("孤儿章节")
    orphan_gate = run("gate", "--out", orphan_corpus, expect=1)
    orphan_report = json.load(open(os.path.join(orphan_corpus, "gate_report.json"), encoding="utf-8"))
    assert any("孤儿章节" in x for x in orphan_report["blocks"]), "gate 未发现额外孤儿章节"

    # Claims are a real ledger, not a loose list of quotes. Long/near/out-of-scope
    # references must fail, and report citations longer than 40 chars must not evade parsing.
    bad_claims = os.path.join(TMP, "bad_claims.json")
    def claim(evidence, scope=(1, 24), confidence="F"):
        return {"id": "claim-test", "scope": list(scope), "kind": "fact",
                "statement": "测试命题", "confidence": confidence, "evidence": evidence,
                "counterevidence": [], "alternative_explanations": [],
                "falsifier": "若原文出现相反陈述则撤回", "source": "novel_text",
                "external_evidence": []}
    json.dump({"claims": [claim([
        {"chapter": 1, "quote": "这是一段超过二十五个非空白字符的长引文，用来验证长度门禁一定会阻断"}
    ])]}, open(bad_claims, "w", encoding="utf-8"), ensure_ascii=False)
    run("verify", "--out", B, "--claims", bad_claims, expect=1)
    json.dump({"claims": [claim([
        {"chapter": 1, "quote": "血还在流但是"}
    ])]}, open(bad_claims, "w", encoding="utf-8"), ensure_ascii=False)
    run("verify", "--out", B, "--claims", bad_claims, expect=1)
    json.dump({"claims": [claim([
        {"chapter": 1, "quote": "原来，是你"}
    ])]}, open(bad_claims, "w", encoding="utf-8"), ensure_ascii=False)
    run("verify", "--out", B, "--claims", bad_claims, expect=1)  # 标点不容被忽略
    duplicated = claim([
        {"chapter": 1, "quote": "血还在流"},
        {"chapter": 1, "quote": "血还在流"}
    ], confidence="I2")
    json.dump({"claims": [duplicated]}, open(bad_claims, "w", encoding="utf-8"), ensure_ascii=False)
    run("verify", "--out", B, "--claims", bad_claims, expect=2)
    json.dump({"claims": [claim([
        {"chapter": 11, "quote": "血还在流"}
    ], scope=(1, 10))]}, open(bad_claims, "w", encoding="utf-8"), ensure_ascii=False)
    run("verify", "--out", B, "--claims", bad_claims, "--scope", "1-10", expect=1)
    market_claim = {
        "id": "market-test", "scope": [1, 24], "kind": "market_external",
        "statement": "外部市场命题样例", "confidence": "F", "evidence": [],
        "counterevidence": [], "alternative_explanations": [],
        "falsifier": "新数据推翻该事实时撤回", "source": "external",
        "external_evidence": [{"url": "https://example.invalid/report", "publisher": "Example", "accessed_at": "2026-11-26"}]
    }
    json.dump({"claims": [market_claim]}, open(bad_claims, "w", encoding="utf-8"), ensure_ascii=False)
    run("verify", "--out", B, "--claims", bad_claims, "--analysis", expect=0)
    duplicate_id = {"claims": [claim([{"chapter": 1, "quote": "血还在流"}]),
                               claim([{"chapter": 2, "quote": "血还在流"}])]}
    json.dump(duplicate_id, open(bad_claims, "w", encoding="utf-8"), ensure_ascii=False)
    run("verify", "--out", B, "--claims", bad_claims, expect=2)
    bad_external = dict(market_claim)
    bad_external["external_evidence"] = [{"url": "not-a-url", "publisher": "Example", "accessed_at": "2026-11-26"}]
    json.dump({"claims": [bad_external]}, open(bad_claims, "w", encoding="utf-8"), ensure_ascii=False)
    run("verify", "--out", B, "--claims", bad_claims, expect=2)
    oversized_report = os.path.join(TMP, "oversized_report.md")
    with open(report, encoding="utf-8") as f:
        oversized_text = f.read() + "\n第1章｜“" + "连续超长引文" * 9 + "”\n"
    open(oversized_report, "w", encoding="utf-8").write(oversized_text)
    run("verify", "--out", B, "--analysis", "--report", oversized_report, expect=1)
    run("verify", "--out", B, "--analysis", "--report", report)

    # If the original source changes after prepare, the audit gate must stop.
    with open(book, "a", encoding="utf-8") as f:
        f.write("源文件发生了变化")
    run("gate", "--out", B, expect=1)
    make_book(book)
    run("gate", "--out", B, expect=0)

    # Missing conflict register must block, even when the report itself looks complete.
    no_conflicts = os.path.join(TMP, "no_conflicts")
    shutil.copytree(B, no_conflicts)
    os.remove(os.path.join(no_conflicts, "conflicts.json"))
    run("gate", "--out", no_conflicts, expect=1)

    # Invalid hard-field ratio cannot be downgraded to a warning.
    bad_ratio = os.path.join(TMP, "bad_ratio")
    shutil.copytree(B, bad_ratio)
    p = os.path.join(bad_ratio, "analysis", "0001.json")
    d = json.load(open(p, encoding="utf-8"))
    d["functions"][0]["ratio"] = 0.9
    json.dump(d, open(p, "w", encoding="utf-8"), ensure_ascii=False)
    run("gate", "--out", bad_ratio, expect=1)

    # 引文造假 → 证据门阻断
    bad = os.path.join(TMP, "bad")
    shutil.copytree(B, bad)
    make_l1(bad, 24, good=False)
    run("verify", "--out", bad, "--analysis", expect=1)
    run("gate", "--out", bad, expect=1)

    # 速拆：范围 1-10 应可 PASS
    quick = os.path.join(TMP, "quick")
    shutil.copytree(B, quick)
    shutil.rmtree(os.path.join(quick, "analysis"))
    make_l1(quick, 10)
    quick_report = os.path.join(quick, "拆文报告.md")
    qtxt = open(quick_report, encoding="utf-8").read().replace("第1–24章", "第1–10章")
    open(quick_report, "w", encoding="utf-8").write(qtxt)
    run("verify", "--out", quick, "--analysis", "--report",
        quick_report, "--scope", "1-10", expect=0)
    run("gate", "--out", quick, "--scope", "1-10", expect=0)
    run("profile", "--out", B, "--scope", "0-99", expect=2)

    # 泄漏检测
    a = os.path.join(TMP, "A.md")
    b = os.path.join(TMP, "B.md")
    open(a, "w", encoding="utf-8").write("本章以连续短句推进，主角先认出对方，用一句称呼换取生机。")
    open(b, "w", encoding="utf-8").write("完全不同的另一种说法：场景靠听觉建立，情绪由外部脚步声触发。")
    run("xcheck", "--files", a, b, expect=0)
    open(b, "w", encoding="utf-8").write("本章以连续短句推进，主角先认出对方，用一句称呼换取生机。")
    run("xcheck", "--files", a, b, expect=1)
    run("xcheck", "--files", a, b, "--threshold", "1.1", expect=2)
    en_a, en_b = os.path.join(TMP, "en_A.md"), os.path.join(TMP, "en_B.md")
    english = "independent analysis channel should preserve its own evidence and avoid borrowing conclusions " * 8
    open(en_a, "w", encoding="utf-8").write(english)
    open(en_b, "w", encoding="utf-8").write(english)
    run("xcheck", "--files", en_a, en_b, expect=1)
    open(en_a, "w", encoding="utf-8").write("ABC")
    open(en_b, "w", encoding="utf-8").write("abc")
    run("xcheck", "--files", en_a, en_b, expect=1)  # 短文本与大小写差异不能绕过

    # Sample-plan completeness: a partial second read must not receive a pass.
    sample_lib = os.path.join(TMP, "sample_lib")
    shutil.copytree(B, sample_lib)
    run("sample", "--out", sample_lib)
    plan = json.load(open(os.path.join(sample_lib, "recheck_plan.json"), encoding="utf-8"))
    second_partial = os.path.join(TMP, "second_partial")
    os.makedirs(second_partial)
    selected = plan["selected_chapters"]
    for i in selected[:-1]:
        shutil.copy(os.path.join(sample_lib, "analysis", "%04d.json" % i),
                    os.path.join(second_partial, "%04d.json" % i))
    run("recheck", "--out", sample_lib, "--second", second_partial, expect=1)
    second_full = os.path.join(TMP, "second_full")
    shutil.copytree(os.path.join(sample_lib, "analysis"), second_full)
    run("recheck", "--out", sample_lib, "--second", second_full, expect=0)
    rr = json.load(open(os.path.join(sample_lib, "recheck.json"), encoding="utf-8"))
    assert rr.get("first_pass_sha256") and rr.get("second_pass_sha256"), "复读结果没有绑定输入版本"
    assert all("events_sim" in row and "character_delta_sim" in row and "clues_sim" in row
               for row in rr.get("rows", [])), "复读没有比较事件/人物/伏笔维度"
    second_divergent = os.path.join(TMP, "second_divergent")
    shutil.copytree(second_full, second_divergent)
    divergent_path = os.path.join(second_divergent, "%04d.json" % selected[0])
    divergent_doc = json.load(open(divergent_path, encoding="utf-8"))
    divergent_doc["conflict"]["want"] = "完全不同的诉求"
    divergent_doc["events"][0].update({"what": "完全不同的事件", "choice": "完全不同的选择",
                                      "result": "完全不同的结果", "state": "完全不同的状态",
                                      "next": "完全不同的后续"})
    divergent_doc["character_delta"][0].update({"before": "完全不同的过去", "after": "完全不同的现在"})
    divergent_doc["clues"][0]["state"] = "揭晓"
    json.dump(divergent_doc, open(divergent_path, "w", encoding="utf-8"), ensure_ascii=False)
    run("recheck", "--out", sample_lib, "--second", second_divergent, expect=1)
    divergent_result = json.load(open(os.path.join(sample_lib, "recheck.json"), encoding="utf-8"))
    assert divergent_result["verdict"] == "系统性偏差", "关键事件/人物/伏笔变化未被复读发现"
    run("recheck", "--out", sample_lib, "--second", second_full, expect=0)
    changed_second = os.path.join(second_full, "%04d.json" % selected[0])
    second_doc = json.load(open(changed_second, encoding="utf-8"))
    second_doc["chapter_outline"] = "复读结束后又被修改"
    json.dump(second_doc, open(changed_second, "w", encoding="utf-8"), ensure_ascii=False)
    run("gate", "--out", sample_lib, expect=1)  # gate 必须发现第二轮文件变化
    sample_gate = json.load(open(os.path.join(sample_lib, "gate_report.json"), encoding="utf-8"))
    assert any("第二轮 L1 在 recheck 后发生变化" in x for x in sample_gate["blocks"]), "未识别复读后文件改动"

    drift_lib = os.path.join(TMP, "drift_lib")
    shutil.copytree(B, drift_lib)
    run("sample", "--out", drift_lib, "--rate", "0.25")
    drift_plan = json.load(open(os.path.join(drift_lib, "recheck_plan.json"), encoding="utf-8"))
    drift_second = os.path.join(TMP, "drift_second")
    os.makedirs(drift_second)
    for ch in drift_plan["selected_chapters"]:
        shutil.copy(os.path.join(drift_lib, "analysis", "%04d.json" % ch),
                    os.path.join(drift_second, "%04d.json" % ch))
    drift_path = os.path.join(drift_second, "%04d.json" % drift_plan["selected_chapters"][0])
    drift_doc = json.load(open(drift_path, encoding="utf-8"))
    drift_doc["conflict"]["want"] = "完全不同的诉求"
    drift_doc["events"][0].update({"what": "完全不同的事件", "choice": "完全不同的选择",
                                  "result": "完全不同的结果", "state": "完全不同的状态",
                                  "next": "完全不同的后续"})
    drift_doc["character_delta"][0].update({"before": "完全不同的过去", "after": "完全不同的现在"})
    drift_doc["clues"][0]["state"] = "揭晓"
    json.dump(drift_doc, open(drift_path, "w", encoding="utf-8"), ensure_ascii=False)
    run("recheck", "--out", drift_lib, "--second", drift_second)
    drift_result = json.load(open(os.path.join(drift_lib, "recheck.json"), encoding="utf-8"))
    assert drift_result["verdict"] == "局部漂移", "测试样本未构成局部漂移"
    drift_report = os.path.join(drift_lib, "拆文报告.md")
    run("verify", "--out", drift_lib, "--analysis", "--report", drift_report)
    run("gate", "--out", drift_lib, expect=1)
    drift_gate = json.load(open(os.path.join(drift_lib, "gate_report.json"), encoding="utf-8"))
    assert any("报告未披露复读不稳定章节" in x for x in drift_gate["blocks"]), "局部漂移未强制报告披露"
    with open(drift_report, "a", encoding="utf-8") as f:
        f.write("\n复读局部漂移：第%d章复读与首轮在事件结果上不一致，相关结论暂不用于宏观归因。\n" % drift_plan["selected_chapters"][0])
    run("verify", "--out", drift_lib, "--analysis", "--report", drift_report)
    run("gate", "--out", drift_lib, expect=0)

    # A short but non-empty chapter must never be silently merged or dropped.
    micro = os.path.join(TMP, "micro.txt")
    open(micro, "w", encoding="utf-8").write(
        "第1章 长章\n" + "林昭看向远处，场景仍在继续。" * 20 + "\n"
        "第2章 微章\n一声。\n"
        "第3章 后续\n" + "他继续向前，第三段叙述仍在继续。" * 20 + "\n")
    micro_lib = os.path.join(TMP, "micro_lib")
    run("prepare", "--src", micro, "--out", micro_lib)
    micro_meta = json.load(open(os.path.join(micro_lib, "meta.json"), encoding="utf-8"))
    assert micro_meta["chapter_count"] == 3, "短章被解析器误删"

    # An orphaned/partial output directory must not retain stale higher-numbered chapters.
    orphan = os.path.join(TMP, "orphan_lib")
    os.makedirs(os.path.join(orphan, "chapters"))
    open(os.path.join(orphan, "chapters", "0099.txt"), "w", encoding="utf-8").write("旧书残留")
    run("prepare", "--src", micro, "--out", orphan, expect=2)
    run("prepare", "--src", micro, "--out", orphan, "--force")
    assert not os.path.exists(os.path.join(orphan, "chapters", "0099.txt")), "孤儿旧章节混入新库"
    assert os.path.isdir(os.path.join(orphan, "_archive")), "孤儿产物未归档"

    # 复读一致率
    sec = os.path.join(TMP, "second")
    shutil.copytree(os.path.join(B, "analysis"), sec)
    run("recheck", "--out", B, "--second", sec, expect=0)

    # 示例产物必须自洽：assets/chapter.example.json 的每条引文都能在 assets/示例原文.txt 找到
    ex = os.path.join(TMP, "example")
    run("prepare", "--src", os.path.join(HERE, "..", "assets", "示例原文.txt"), "--out", ex)
    os.makedirs(os.path.join(ex, "analysis"))
    shutil.copy(os.path.join(HERE, "..", "assets", "chapter.example.json"),
                os.path.join(ex, "analysis", "0001.json"))
    json.dump({"unresolved": [], "resolved": []}, open(os.path.join(ex, "conflicts.json"), "w"))
    open(os.path.join(ex, "拆文报告.md"), "w", encoding="utf-8").write(
        "# 拆文报告\n覆盖范围：第1–1章\n素材完整度：完整\n\n"
        + "\n".join("## %s、" % x for x in ("一", "二", "三", "四", "五", "六", "七", "八", "九"))
        + "\n失效条件：单章样本不足以归纳循环。\n\n## 明天就能改的五条\n1. 开篇先给动作。\n\n（第1章｜“原来是你”）\n")
    good_claims = os.path.join(HERE, "..", "assets", "claims.example.json")
    for label, mutate in (
        ("float-chapter", lambda claim: claim["evidence"][0].update(chapter=1.0)),
        ("bool-scope", lambda claim: claim.update(scope=[True, 1])),
    ):
        bad_claims = os.path.join(TMP, label + ".json")
        bad_data = json.load(open(good_claims, encoding="utf-8"))
        mutate(bad_data["claims"][0])
        json.dump(bad_data, open(bad_claims, "w", encoding="utf-8"), ensure_ascii=False)
        run("verify", "--out", ex, "--analysis", "--report", os.path.join(ex, "拆文报告.md"),
            "--claims", bad_claims, expect=2)
    run("verify", "--out", ex, "--analysis", "--report", os.path.join(ex, "拆文报告.md"),
        "--claims", good_claims)
    run("gate", "--out", ex)

    limited_ex = os.path.join(TMP, "limited_ex")
    shutil.copytree(ex, limited_ex)
    run("sample", "--out", limited_ex)
    limited_plan = json.load(open(os.path.join(limited_ex, "recheck_plan.json"), encoding="utf-8"))
    limited_second = os.path.join(TMP, "limited_second")
    os.makedirs(limited_second)
    for ch in limited_plan["selected_chapters"]:
        shutil.copy(os.path.join(limited_ex, "analysis", "%04d.json" % ch),
                    os.path.join(limited_second, "%04d.json" % ch))
    run("recheck", "--out", limited_ex, "--second", limited_second)
    limited_result = json.load(open(os.path.join(limited_ex, "recheck.json"), encoding="utf-8"))
    assert limited_result["verdict"] == "LIMITED_SAMPLE", "单章复读应标 LIMITED_SAMPLE"
    limited_report = os.path.join(limited_ex, "拆文报告.md")
    run("gate", "--out", limited_ex, expect=1)
    with open(limited_report, "a", encoding="utf-8") as f:
        f.write("\n复读样本不足3章，仅作描述性提示，不代表稳定性已充分验证。\n")
    run("verify", "--out", limited_ex, "--analysis", "--report", limited_report,
        "--claims", os.path.join(HERE, "..", "assets", "claims.example.json"))
    run("gate", "--out", limited_ex, expect=0)

    print("\n%d 通过 / %d 失败" % (PASS, FAIL))
    return 1 if FAIL else 0


if __name__ == "__main__":
    exit_code = main()
    if exit_code:
        raise SystemExit(exit_code)
