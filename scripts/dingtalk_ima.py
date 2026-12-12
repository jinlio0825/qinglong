
# -*- coding: utf-8 -*-
"""
name: 腾讯 ima 每日签到
IMA Copilot 每日自动签到多账号版
完全适配青龙 config.sh 钉钉配置（DD_BOT_TOKEN + DD_BOT_SECRET）
功能：环境变量控制随机延时 + 多账号批量签到 + Cookie失效检测 + 剩余算力查询 + 钉钉汇总推送

变量名	作用	配置规则
IMA_TIME	随机延时上限（单位：分钟）	不填或填 0：立即执行
填 180：在 0~180 分钟内随机延时后执行

变量名	     变量值
IMA_BKN	    单账号 x-ima-bkn 值
IMA_COOKIE	单账号 x-ima-cookie 完整值

变量名	         配置规则	                                   示例
IMA_BKNS	    多个 BKN，英文逗号分隔，顺序与 Cookie 对应	    123456789,987654321
IMA_COOKIES 	多个 Cookie，英文逗号分隔，顺序与 BKN 对应	    cookie1内容,cookie2内容

"""
import os
import requests
import sys
import uuid
import json
import time
import hmac
import hashlib
import base64
import urllib.parse
import random

def generate_traceparent():
    """生成标准链路追踪ID"""
    trace_id = uuid.uuid4().hex
    parent_id = uuid.uuid4().hex[:16]
    return f"00-{trace_id}-{parent_id}-01"

def send_dingtalk(content):
    """
    钉钉机器人推送（完全适配青龙config.sh配置）
    支持：DD_BOT_TOKEN + DD_BOT_SECRET（青龙标准格式）
    兼容：完整webhook地址格式
    """
    # 1. 优先读取青龙标准的 DD_BOT_TOKEN（access_token）
    bot_token = os.getenv("DD_BOT_TOKEN", "").strip()
    secret = os.getenv("DD_BOT_SECRET", "").strip()
    
    webhook_url = ""
    
    if bot_token:
        # 自动拼接成完整的钉钉webhook地址
        webhook_url = f"https://oapi.dingtalk.com/robot/send?access_token={bot_token}"
        print(f"🔔 读取到青龙钉钉配置：DD_BOT_TOKEN")
    else:
        # 兼容完整webhook地址格式
        for var_name in ["DD_WEBHOOK", "DINGTALK_WEBHOOK", "DINGTALK"]:
            val = os.getenv(var_name, "").strip()
            if val:
                webhook_url = val
                print(f"🔔 读取到钉钉Webhook配置：{var_name}")
                break
    
    if not webhook_url:
        print("ℹ️ 未读取到任何钉钉配置，跳过推送")
        print(f"   已尝试：DD_BOT_TOKEN / DD_WEBHOOK / DINGTALK_WEBHOOK")
        return

    # 2. 加签模式（配置了 DD_BOT_SECRET 时自动启用）
    if secret:
        timestamp = str(round(time.time() * 1000))
        secret_enc = secret.encode("utf-8")
        string_to_sign = f"{timestamp}\n{secret}"
        string_to_sign_enc = string_to_sign.encode("utf-8")
        hmac_code = hmac.new(secret_enc, string_to_sign_enc, digestmod=hashlib.sha256).digest()
        sign = urllib.parse.quote_plus(base64.b64encode(hmac_code))
        webhook_url = f"{webhook_url}&timestamp={timestamp}&sign={sign}"
        print("   已启用加签模式")
    else:
        print("   未配置密钥，使用普通模式")

    # 3. 发送消息
    headers = {"Content-Type": "application/json"}
    data = {
        "msgtype": "text",
        "text": {"content": content}
    }

    try:
        res = requests.post(webhook_url, headers=headers, json=data, timeout=10)
        resp_json = res.json()
        if res.status_code == 200 and resp_json.get("errcode") == 0:
            print("✅ 钉钉推送成功")
        else:
            print(f"❌ 钉钉推送失败")
            print(f"   错误码：{resp_json.get('errcode')}")
            print(f"   错误信息：{resp_json.get('errmsg')}")
    except Exception as e:
        print(f"❌ 钉钉推送异常：{str(e)}")

def get_activity_info(headers):
    """查询签到活动详情"""
    url = "https://ima.qq.com/cgi-bin/daily_login_activity/get_activity_info"
    try:
        response = requests.post(url, headers=headers, json={}, timeout=15)
        if response.status_code != 200:
            return None, f"查询失败，状态码{response.status_code}"
        return response.json(), None
    except Exception as e:
        return None, f"查询异常：{str(e)}"

def do_checkin(headers):
    """执行每日签到"""
    url = "https://ima.qq.com/cgi-bin/daily_login_activity/check_in"
    body = {"type": 1}
    try:
        response = requests.post(url, headers=headers, json=body, timeout=15)
        if response.status_code != 200:
            return None, f"签到请求失败，状态码{response.status_code}"
        return response.json(), None
    except Exception as e:
        return None, f"签到执行异常：{str(e)}"

def get_balance(headers):
    """查询剩余可用算力余额"""
    url = "https://ima.qq.com/cgi-bin/token_manager/get_balance"
    try:
        response = requests.post(url, headers=headers, json={}, timeout=15)
        if response.status_code != 200:
            return None, f"余额查询失败，状态码{response.status_code}"
        return response.json(), None
    except Exception as e:
        return None, f"余额查询异常：{str(e)}"

def process_single_account(bkn, ima_cookie):
    """处理单个账号的完整签到流程，返回结果字典"""
    result = {
        "bkn_tail": bkn[-4:] if len(bkn) >= 4 else bkn,
        "checkin_days": "-",
        "total_reward": "-",
        "balance": "-",
        "today_status": "-",
        "today_reward": "-",
        "checkin_msg": "",
        "cookie_expired": False,
        "has_error": False
    }

    # 构造单账号请求头
    headers = {
        "Host": "ima.qq.com",
        "x-ima-bkn": bkn,
        "x-ima-cookie": ima_cookie,
        "from_browser_ima": "1",
        "traceparent": generate_traceparent(),
        "content-type": "application/json",
        "accept": "application/json",
        "origin": "https://ima.qq.com",
        "referer": "https://ima.qq.com/copilot-token-manager-mobile",
        "user-agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) ImaCopilot/2.6.9.1443 ima.copilot-IOS Light/2.6.9.1443 Mobile/15E148",
        "accept-language": "zh-CN,zh-Hans;q=0.9",
        "accept-encoding": "gzip, deflate",
        "sec-fetch-site": "same-origin",
        "sec-fetch-mode": "cors",
        "sec-fetch-dest": "empty"
    }

    # 1. 查询签到状态，同时检测Cookie有效性
    info, err = get_activity_info(headers)
    if err:
        result["has_error"] = True
        result["checkin_msg"] = f"❌ {err}"
        return result

    code = info.get("code")
    # Cookie失效判定（code=41 对应登录失败）
    if code == 41:
        result["cookie_expired"] = True
        result["checkin_msg"] = "❌ 当前Cookie已失效，请手动登录Ima获取算力，并尽快提供新Cookie"
        return result
    if code != 0:
        result["has_error"] = True
        result["checkin_msg"] = f"❌ 状态查询失败：{info.get('msg', '未知错误')}"
        return result

    # 填充基础信息
    result["checkin_days"] = info.get("checkin_days", 0)
    result["total_reward"] = info.get("total_reward_points", 0)
    infos = info.get("infos", [])
    today_info = next((x for x in infos if x.get("top") == "今日"), None)
    result["today_status"] = today_info.get("button", "未知") if today_info else "未知"
    result["today_reward"] = today_info.get("reward", "未知") if today_info else "未知"

    # 2. 判断并执行签到
    today_status = result["today_status"]
    if today_status in ["立即领取", "签到", "去领取", "待领取"]:
        res, err = do_checkin(headers)
        if err:
            result["checkin_msg"] = f"❌ 签到失败：{err}"
        elif res.get("code") == 0:
            reward_get = res.get("reward_received", 0)
            result["checkin_msg"] = f"🎉 签到成功！本次获得 {reward_get} 算力"
            # 签到成功后刷新状态
            info_new, _ = get_activity_info(headers)
            if info_new and info_new.get("code") == 0:
                result["checkin_days"] = info_new.get("checkin_days", result["checkin_days"])
                result["total_reward"] = info_new.get("total_reward_points", result["total_reward"])
                today_info_new = next((x for x in info_new.get("infos", []) if x.get("top") == "今日"), None)
                result["today_status"] = today_info_new.get("button", "已领取") if today_info_new else "已领取"
        else:
            # 再次校验Cookie失效
            if res.get("code") == 41:
                result["cookie_expired"] = True
                result["checkin_msg"] = "❌ 当前Cookie已失效，请手动登录Ima获取算力，并尽快提供新Cookie"
            else:
                result["checkin_msg"] = f"❌ 签到失败：{res.get('msg', '未知错误')}"
    elif today_status in ["已领取", "已签到", "已完成"]:
        result["checkin_msg"] = "ℹ️ 今日已签到，无需重复执行"
    else:
        result["checkin_msg"] = f"⚠️ 今日状态异常：{today_status}"

    # 3. 查询剩余算力
    balance_data, balance_err = get_balance(headers)
    if balance_err:
        result["balance"] = "查询失败"
    elif balance_data.get("code") == 0:
        result["balance"] = balance_data.get("display_amount", balance_data.get("balance", "0"))
    else:
        if balance_data.get("code") == 41:
            result["cookie_expired"] = True
            result["checkin_msg"] = "❌ 当前Cookie已失效，请手动登录Ima获取算力，并尽快提供新Cookie"
        else:
            result["balance"] = "查询异常"

    return result

def main():
    # ========== 第一步：读取延时配置，执行随机延时 ==========
    time_config = os.getenv("IMA_TIME", "0").strip()
    
    try:
        max_delay = int(time_config)
    except ValueError:
        max_delay = 0

    if max_delay > 0:
        delay_min = random.randint(0, max_delay)
        print(f"⏳ 已配置最大延时 {max_delay} 分钟，生成随机延时：{delay_min} 分钟")
        print(f"   将在 {delay_min} 分钟后开始执行签到任务...")
        time.sleep(delay_min * 60)
        print("\n✅ 延时结束，正式开始执行")
    else:
        print("⏳ 未配置延时或延时为0，立即执行签到任务")
    
    print("=" * 55)

    # ========== 第二步：读取账号配置（兼容单/多账号） ==========
    bkn_list_str = os.getenv("IMA_BKNS", "").strip()
    cookie_list_str = os.getenv("IMA_COOKIES", "").strip()

    # 优先读取多账号配置；没有则兼容旧版单账号变量
    if not bkn_list_str or not cookie_list_str:
        bkn_single = os.getenv("IMA_BKN", "").strip()
        cookie_single = os.getenv("IMA_COOKIE", "").strip()
        if bkn_single and cookie_single:
            bkn_list = [bkn_single]
            cookie_list = [cookie_single]
        else:
            print("❌ 缺少账号配置")
            print("   多账号请配置：IMA_BKNS、IMA_COOKIES")
            print("   单账号请配置：IMA_BKN、IMA_COOKIE")
            sys.exit(1)
    else:
        # 多账号用英文逗号分隔，顺序一一对应
        bkn_list = [x.strip() for x in bkn_list_str.split(",") if x.strip()]
        cookie_list = [x.strip() for x in cookie_list_str.split(",") if x.strip()]

    if len(bkn_list) != len(cookie_list):
        print(f"❌ 账号数量不匹配：BKN共 {len(bkn_list)} 个，Cookie共 {len(cookie_list)} 个")
        sys.exit(1)

    account_total = len(bkn_list)
    print(f"📋 共加载 {account_total} 个账号，开始逐个处理\n")

    # ========== 第三步：逐个处理账号 ==========
    all_results = []
    for idx, (bkn, cookie) in enumerate(zip(bkn_list, cookie_list), 1):
        account_tag = f"第 {idx}/{account_total} 号（尾号 {bkn[-4:] if len(bkn)>=4 else bkn}）"
        print(f"━━━ {account_tag} ━━━")

        account_result = process_single_account(bkn, cookie)
        all_results.append(account_result)

        # 打印单账号结果
        if account_result["cookie_expired"] or account_result["has_error"]:
            print(account_result["checkin_msg"])
        else:
            print(f"📅 连续签到：{account_result['checkin_days']} 天")
            print(f"⚡ 累计获得：{account_result['total_reward']}")
            print(f"💰 剩余算力：{account_result['balance']}")
            print(f"📌 {account_result['checkin_msg']}")
        print()

    print("=" * 55)

    # ========== 第四步：汇总所有账号结果，统一推送 ==========
    msg_lines = ["【IMA Copilot 每日签到汇总】", f"共 {account_total} 个账号", ""]

    for idx, res in enumerate(all_results, 1):
        msg_lines.append(f"▶ 账号 {idx}（尾号 {res['bkn_tail']}）")
        if res["cookie_expired"] or res["has_error"]:
            msg_lines.append(res["checkin_msg"])
        else:
            msg_lines.append(f"  连续签到：{res['checkin_days']} 天")
            msg_lines.append(f"  累计算力：{res['total_reward']}")
            msg_lines.append(f"  剩余可用：{res['balance']}")
            msg_lines.append(f"  今日状态：{res['checkin_msg']}")
        msg_lines.append("")

    # 去掉末尾空行
    if msg_lines and msg_lines[-1] == "":
        msg_lines.pop()

    final_msg = "\n".join(msg_lines)

    # 统一推送一次钉钉消息
    send_dingtalk(final_msg)

    print("\n🏁 全部账号处理完成，任务结束")

if __name__ == "__main__":
    main()


