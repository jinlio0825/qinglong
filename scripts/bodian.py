#!/usr/bin/env python3
# cron "17 8 * * *" bodian.py
# new Env('波点音乐签到和金币活动');
"""BD_ACCOUNTS 每行一个 JSON 对象，字段为 uid、token、payload、kwflag。"""

import time

from _daily_activity import ActivityError, count, json_account, request, run


BASE = "https://bd-api.kuwo.cn/api/advert/earning/h5/"


class Bodian:
    def __init__(self, session, account):
        self.session = session
        self.session.headers["payload"] = account["payload"]
        self.uid = account["uid"]
        self.token = account["token"]
        self.kwflag = account["kwflag"]
        self.next_claim = 0

    def api(self, path, *, task=None, body=None):
        now = int(time.time() * 1000)
        params = {"uid": self.uid, "token": self.token, "timestamp": now}
        if body is None:
            params.update(platform="ip", _t=now)
            if task:
                params["taskType"] = task
            else:
                params["refresh"] = "1"
            response = request(self.session, "GET", BASE + path, params=params)
        else:
            body.update(uid=self.uid, kwflag=self.kwflag, platform="ip", _t=now)
            response = request(self.session, "POST", BASE + path, params=params, json=body)
        if str(response.get("code")) != "200":
            if body and body["taskType"] == "floatBox" and "冷却" in str(response.get("msg")):
                return {"cooling": True}
            raise ActivityError("活动接口未确认请求，请检查登录状态或活动有效期")
        if not isinstance(response.get("data"), dict):
            raise ActivityError("活动响应缺少数据")
        return response["data"]

    def balance(self):
        user = self.api("home").get("userInfo")
        if not isinstance(user, dict):
            raise ActivityError("缺少账户信息")
        print(f"金币余额 {count(user.get('balance'))}")

    def claim(self, task, item_id, **extra):
        # 延续上游普通奖励之间的间隔。每次写请求只提交一次。
        wait = self.next_claim - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        body = {"taskType": task, "id": item_id, "rewardType": 0, "isTest": False, **extra}
        result = self.api("doTask", body=body)
        self.next_claim = time.monotonic() + 16
        return result

    def today(self):
        info = self.api("task/info", task="sign")
        items = info.get("list")
        day = count(info.get("todayOfCycle"))
        if isinstance(items, list) and day != "未知":
            for item in items:
                if isinstance(item, dict) and str(item.get("stage")) == day:
                    if count(item.get("id")) != "未知" and count(item.get("status")) != "未知":
                        return item
        raise ActivityError("未找到有效的当日签到档位")

    def sign(self):
        item = self.today()
        if str(item["status"]) == "4":
            print("今日已签到")
            return
        result = self.claim("sign", item["id"], isExt=False, mergedAward=False, token="")
        after = self.today()
        if str(after["id"]) != str(item["id"]) or str(after["status"]) != "4":
            raise ActivityError("提交后尚未确认签到，请稍后查询")
        print(f"签到已确认，连签 {count(result.get('conDay'))} 天")

    def lottery(self):
        info = self.api("task/info", task="dailyLottery")
        chances = count(info.get("ulotterynums"))
        if info.get("code") != "free" or chances in ("未知", "0"):
            print("未发现可用免费次数")
            return
        result = self.claim("dailyLottery", 0, type="free", token="", isExt=False)
        print(f"免费抽奖一次，返回金币 {count(result.get('gold'))}")

    def box(self):
        result = self.claim("floatBox", 0)
        if result.get("cooling"):
            print("宝箱冷却中")
            return
        print(f"宝箱返回金币 {count(result.get('gold'))}，冷却 {count(result.get('countDown'))} 秒")


def checkin(session, line):
    account = json_account(line, ("uid", "token", "payload", "kwflag"))
    client = Bodian(session, account)
    client.balance()
    try:
        client.sign()
        client.lottery()
        client.box()
    except ActivityError:
        print("本轮已停止，请核对金币余额和任务状态")
        raise
    client.balance()


if __name__ == "__main__":
    raise SystemExit(run("BD_ACCOUNTS", checkin))
