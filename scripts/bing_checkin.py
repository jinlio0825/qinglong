
# -*- coding: utf-8 -*-
"""
必应积分助手（国内版)
====================================
作者:By_cyt
功能：
  1. 每日搜索（国内版每天 1 次即可）
  2. 每日集活动（自动提取活动 URL，访问页面 + 调用 reportActivity API 触发积分）
  3. 问答 Quiz（自动提取正确答案，调用 quiz/record API 判分，逐题完成）
  4. 积分状态查询（容错，rewards.bing.com 不通时跳过）

已验证：
  - 国内版 Rewards 每日任务：搜索 1 次/天 + 每日集 3 活动/天
  - 每日集活动通过 POST /rewardsapp/reportActivity 触发积分
  - Quiz 正确答案藏在选项链接的 q 参数里，判分 API: POST /funapi/api/quiz/record
  - Cookie 含 _U 和 _RwBf 字段即可正常工作

不支持（需真实浏览器）：
  - Edge 浏览 30 分钟/天（需真实 Edge 浏览器保持活动）
  - 拼图任务（需页面拖拽交互）
  - 等级专属福利（带锁，需等级达标）

环境变量：
  BING_COOKIE    【必填】登录必应后的完整 Cookie
  BING_DELAY     搜索/活动间隔秒数，格式 "3-8"（默认 "3-8"）

依赖：requests
cron: 20 8 * * *
new Env('必应积分助手_国内版')
"""
import os
import re
import time
import random
import requests
from urllib.parse import unquote_plus

# ========== 配置 ==========
BASE = "https://cn.bing.com"
REWARDS_PANEL = "https://cn.bing.com/rewards/panelflyout?channel=bingflyout&partnerId=BingRewards"
REWARDS_API = "https://rewards.bing.com/api/getuserinfo?type=1"

PC_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
         "(KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36 Edg/128.0.0.0")
MOBILE_UA = ("Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 "
             "(KHTML, like Gecko) Chrome/128.0.0.0 Mobile Safari/537.36")

# 搜索词 API
SEARCH_APIS = [
    {"url": "https://v1.hitokoto.cn/?encode=json",
     "parse": lambda d: d.get("hitokoto", "") if isinstance(d, dict) else ""},
    {"url": "https://api.oick.cn/yiyan/api.php",
     "parse": lambda d: d.strip() if isinstance(d, str) else ""},
]
BACKUP_WORDS = ["天气", "新闻", "科技", "电脑", "手机", "游戏", "音乐", "电影",
                "python", "weather", "news", "tech"]

used_terms = set()


# ========== 工具 ==========
def log(msg):
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def parse_cookie(s):
    c = {}
    for part in s.split(";"):
        part = part.strip()
        if "=" in part:
            k, v = part.split("=", 1)
            c[k.strip()] = v.strip()
    return c


def get_search_term():
    api = random.choice(SEARCH_APIS)
    try:
        r = requests.get(api["url"], timeout=5)
        if r.status_code == 200:
            try:
                data = r.json()
            except Exception:
                data = r.text
            term = api["parse"](data)
            if term and 0 < len(term) <= 30 and term not in used_terms:
                return term
    except Exception:
        pass
    for _ in range(10):
        term = f"{random.choice(BACKUP_WORDS)} {int(time.time()) % 10000}"
        if term not in used_terms:
            return term
    return f"random {int(time.time())}"


def make_session(cookie_str):
    session = requests.Session()
    session.cookies.update(parse_cookie(cookie_str))
    return session


def get_headers(ua, referer=None):
    h = {
        "User-Agent": ua,
        "Accept": ("text/html,application/xhtml+xml,application/xml;q=0.9,"
                   "image/avif,image/webp,*/*;q=0.8"),
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
    }
    if referer:
        h["Referer"] = referer
    return h


# ========== 核心功能 ==========
def do_search(session, term, ua=PC_UA):
    """执行一次搜索"""
    try:
        r = session.get(f"{BASE}/search", params={"q": term, "form": "QBRE"},
                        headers=get_headers(ua, f"{BASE}/"), timeout=15)
        return r.status_code == 200
    except Exception as e:
        log(f"  搜索异常: {e}")
        return False


def extract_daily_set_activities(html):
    """从 Rewards 面板 JSON 提取每日集活动 URL（不依赖字段顺序）"""
    activities = []
    # 提取所有 destinationUrl，过滤出每日集活动（含 rnoreward/DailySet/ML2X/tgrew）
    urls = re.findall(r'"destinationUrl"\s*:\s*"(https?://[^"]*bing\.com/search\?[^"]*)"', html)
    seen = set()
    for url in urls:
        url = url.replace("\\u0026", "&").replace("&amp;", "&")
        if any(k in url for k in ["rnoreward", "DailySet", "ML2X9E", "ML2X9F", "tgrew4", "ML2G76"]):
            if url not in seen:
                seen.add(url)
                activities.append({"url": url, "complete": False})
    return activities


def get_daily_set_status(html):
    """获取每日集完成状态，如 '1/3'"""
    m = re.search(r'partner_dset_titleArg0"\s*:\s*"(\d+)"', html)
    m2 = re.search(r'partner_dset_titleArg1"\s*:\s*"(\d+)"', html)
    if m and m2:
        return int(m.group(1)), int(m2.group(1))
    # 备用：从文本匹配
    m = re.search(r'每日集\((\d+)/(\d+)\s*活动\)', html)
    if m:
        return int(m.group(1)), int(m.group(2))
    return None, None


def extract_ig_iid(html):
    """从搜索页面 HTML 提取 IG 和 IID"""
    ig = ""
    iid = "SERP.5057"
    m = re.search(r'IG["\s:=]+([A-Fa-f0-9]{32})', html)
    if m:
        ig = m.group(1)
    m = re.search(r'IID["\s:=]+(SERP\.\d+)', html)
    if m:
        iid = m.group(1)
    return ig, iid


def report_activity(session, activity_url, page_html, ig, iid):
    """调用 reportActivity API 触发积分"""
    from urllib.parse import urlparse, parse_qs, urlencode
    parsed = urlparse(activity_url.replace("www.bing.com", "cn.bing.com"))
    params = parse_qs(parsed.query)
    report_params = {
        "IG": ig,
        "IID": iid,
        "q": params.get("q", [""])[0],
    }
    for k in ["form", "FORM", "OCID", "PUBL", "CREA", "filters"]:
        if k in params:
            report_params[k] = params[k][0]
    report_params["rnoreward"] = "1"
    report_params["ajaxreq"] = "1"

    report_url = "https://cn.bing.com/rewardsapp/reportActivity?" + urlencode(report_params)
    try:
        r = session.post(report_url, headers={
            "User-Agent": PC_UA,
            "Referer": activity_url.replace("www.bing.com", "cn.bing.com"),
            "X-Requested-With": "XMLHttpRequest",
            "Accept": "application/json, text/javascript, */*; q=0.01",
        }, timeout=15)
        return r.status_code == 200
    except Exception:
        return False


def complete_daily_set(session, delay_min, delay_max):
    """完成每日集活动"""
    log("=== 每日集活动 ===")
    try:
        r = session.get(REWARDS_PANEL, headers=get_headers(PC_UA), timeout=15)
        if r.status_code != 200:
            log(f"  面板访问失败: {r.status_code}")
            return 0
    except Exception as e:
        log(f"  面板访问异常: {e}")
        return 0

    done, total = get_daily_set_status(r.text)
    if done is not None:
        log(f"  当前进度: {done}/{total}")
        if done >= total:
            log("  ✅ 每日集已全部完成")
            return total

    activities = extract_daily_set_activities(r.text)
    log(f"  提取到 {len(activities)} 个活动")

    # 只处理未完成的
    pending = [a for a in activities if not a["complete"]]
    log(f"  未完成: {len(pending)} 个")

    for i, act in enumerate(pending):
        url = act["url"]
        log(f"  活动[{i+1}]: {url[:60]}...")
        try:
            # 1. 访问活动页面
            r = session.get(url, headers=get_headers(PC_UA, REWARDS_PANEL), timeout=15)
            if r.status_code != 200:
                log(f"    ❌ 页面 status={r.status_code}")
                continue
            # 2. 提取 IG/IID
            ig, iid = extract_ig_iid(r.text)
            log(f"    IG={ig[:8]}... IID={iid}")
            # 3. 调用 reportActivity 触发积分
            ok = report_activity(session, url, r.text, ig, iid)
            log(f"    {'✅ 积分已触发' if ok else '❌ 积分触发失败'}")
        except Exception as e:
            log(f"    ❌ 异常: {e}")
        time.sleep(random.randint(delay_min, delay_max))

    # 重新查状态
    try:
        r = session.get(REWARDS_PANEL, headers=get_headers(PC_UA), timeout=15)
        done2, total2 = get_daily_set_status(r.text)
        if done2 is not None:
            log(f"  最终进度: {done2}/{total2}")
            return done2
    except Exception:
        pass
    return done or 0


def extract_quiz_from_html(html):
    """从页面 HTML 提取 quiz 问题和选项，返回 (question, options, user_id)"""
    # 提取选项：支持单引号和双引号属性
    opt_pattern = (r'''class=["'][^"']*btq_opt[^"']*["'][\s\S]*?'''
                   r'''href=["']([^"']+)["'][\s\S]*?'''
                   r'''acf-button-standard__label["'][^>]*>([^<]+)</div>''')
    options = []
    for m in re.finditer(opt_pattern, html):
        href = m.group(1).replace("&amp;", "&")
        text = m.group(2).strip()
        q_match = re.search(r'[?&]q=([^&]+)', href)
        correct = unquote_plus(q_match[1]) if q_match else ""
        options.append({"text": text, "href": href, "correct": correct})

    if not options:
        return None, None, ""

    # 提取问题文本（btq_opts 之前的最后一段文本）
    question = ""
    q_match = re.search(r'([^<>]{10,200})</div>\s*</div>\s*<div class=["\']btq_opts', html)
    if q_match:
        question = q_match.group(1).strip()
    if not question:
        # 备用：找 btq_title 之后的文本
        q_match = re.search(r'btq_title["\'][^>]*>([\s\S]{0,300})', html)
        if q_match:
            t = re.sub(r'<[^>]+>', '', q_match.group(1)).strip()
            question = t[:100]

    # 提取 UserId
    uid_match = re.search(r'"UserId"\s*:\s*"([^"]+)"', html)
    user_id = uid_match.group(1) if uid_match else ""

    return question, options, user_id


def complete_quiz(session, quiz_url, delay_min, delay_max):
    """完成一个 Quiz 的所有题目（自动提取正确答案）"""
    log(f"=== Quiz: {quiz_url[:60]}... ===")
    quiz_url = quiz_url.replace("www.bing.com", "cn.bing.com")
    current_url = quiz_url
    completed = 0

    for round_num in range(5):  # 最多 5 题，防止死循环
        try:
            r = session.get(current_url, headers=get_headers(PC_UA), timeout=15)
            if r.status_code != 200:
                log(f"  第{round_num+1}题页面访问失败: {r.status_code}")
                break

            question, options, user_id = extract_quiz_from_html(r.text)
            if not options:
                log(f"  第{round_num+1}题未找到 quiz 卡片，可能已完成")
                break

            # 正确答案 = 所有选项的 q 参数（都一样）
            correct_answer = options[0]["correct"]
            # 找到显示文本匹配正确答案的选项
            correct_opt = None
            for opt in options:
                if correct_answer in opt["text"]:
                    correct_opt = opt
                    break
            if not correct_opt:
                # 兜底：选最后一个
                correct_opt = options[-1]

            log(f"  第{round_num+1}题: {question[:40]}")
            log(f"    正确答案: {correct_opt['text']} (q={correct_answer})")

            # 1. POST quiz/record 记录答案
            try:
                record_body = {
                    "PartnerId": "BingQAUX",
                    "QuestionText": question,
                    "OptionText": correct_opt["text"],
                    "UserId": user_id,
                }
                session.post("https://www.bing.com/funapi/api/quiz/record?ajaxreq=1",
                             json=record_body,
                             headers={
                                 "User-Agent": PC_UA,
                                 "Content-Type": "application/json",
                                 "Referer": current_url,
                                 "X-Requested-With": "XMLHttpRequest",
                             }, timeout=10)
            except Exception as e:
                log(f"    quiz/record 异常: {e}")

            # 2. 提取 IG/IID，调用 reportActivity 触发积分
            ig, iid = extract_ig_iid(r.text)
            opt_full_url = correct_opt["href"]
            if opt_full_url.startswith("/"):
                opt_full_url = "https://cn.bing.com" + opt_full_url
            report_activity(session, opt_full_url, r.text, ig, iid)

            completed += 1

            # 3. 访问正确选项链接，获取下一题
            current_url = opt_full_url
            time.sleep(random.randint(delay_min, delay_max))

        except Exception as e:
            log(f"  第{round_num+1}题异常: {e}")
            break

    log(f"  ✅ 完成 {completed} 题")
    return completed


def extract_quiz_urls(html):
    """从 Rewards 面板提取所有 Quiz URL（排除每日集活动）"""
    urls = []
    for m in re.finditer(r'"destinationUrl"\s*:\s*"(https?://[^"]*bing\.com/search\?[^"]*)"', html, re.I):
        url = m.group(1).replace("\\u0026", "&")
        low = url.lower()
        # 只取 quiz / quote 类型，排除每日集（含 DailySet）
        if ("quiz" in low or "quote" in low) and "dailyset" not in low and "rnoreward" not in low:
            if url not in urls:
                urls.append(url)
    return urls


def check_points(session):
    """查询积分（容错）"""
    try:
        r = session.get(REWARDS_API, timeout=10, headers={
            "Accept": "application/json",
            "Referer": "https://rewards.bing.com/",
            "User-Agent": PC_UA,
        })
        if r.status_code == 200:
            data = r.json()
            pts = data.get("dashboard", {}).get("userStatus", {}).get("availablePoints", 0)
            return pts
    except Exception:
        pass
    return None


# ========== 主流程 ==========
def main():
    cookie_str = os.getenv("BING_COOKIE", "").strip()
    if not cookie_str:
        log("❌ 未设置环境变量 BING_COOKIE")
        return

    delay_cfg = os.getenv("BING_DELAY", "3-8")
    try:
        d_min, d_max = map(int, delay_cfg.split("-"))
        if d_min > d_max:
            d_min, d_max = d_max, d_min
    except Exception:
        d_min, d_max = 3, 8

    session = make_session(cookie_str)

    # 初始积分
    pts = check_points(session)
    if pts is not None:
        log(f"💰 当前积分: {pts}")
    else:
        log("💰 积分查询失败（rewards.bing.com 可能不通，不影响任务执行）")

    # 1. 每日搜索（国内版每天 1 次）
    log("\n=== 每日搜索 ===")
    term = get_search_term()
    used_terms.add(term)
    ok = do_search(session, term)
    log(f"  搜索 '{term[:25]}': {'✅' if ok else '❌'}")
    time.sleep(random.randint(d_min, d_max))

    # 2. 每日集活动
    complete_daily_set(session, d_min, d_max)

    # 3. 问答 Quiz（自动答题）
    log("\n=== 问答 Quiz ===")
    try:
        r = session.get(REWARDS_PANEL, headers=get_headers(PC_UA), timeout=15)
        quiz_urls = extract_quiz_urls(r.text)
        log(f"  发现 {len(quiz_urls)} 个 Quiz")
        for qurl in quiz_urls:
            complete_quiz(session, qurl, d_min, d_max)
            time.sleep(random.randint(d_min, d_max))
    except Exception as e:
        log(f"  Quiz 处理异常: {e}")

    # 最终积分
    pts2 = check_points(session)
    if pts is not None and pts2 is not None:
        log(f"\n✅ 完成！积分: {pts} → {pts2} (+{pts2 - pts})")
    elif pts2 is not None:
        log(f"\n✅ 完成！当前积分: {pts2}")
    else:
        log("\n✅ 任务执行完成（积分查询不可用）")

    log("\n⚠️ 说明：")
    log("  - Edge 浏览 30 分钟：需要真实 Edge 浏览器保持活动，本脚本无法模拟")
    log("  - 拼图任务：需要页面拖拽交互，本脚本不处理")
    log("  - 等级专属福利（带锁）：需等级达标后解锁")
    log("  - 以上三项请在浏览器中手动完成")


if __name__ == "__main__":
    main()

