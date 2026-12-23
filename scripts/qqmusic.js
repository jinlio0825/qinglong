// cron "13 8 * * *" qqmusic.js
// new Env('QQ音乐签到及金币领取');
// Node.js 18+；QQMUSIC_ACCOUNTS 每行 JSON：uin、qm_keyst。
// 协议及任务结构：TomCatXue/MyCookieCenter@f8054ce scripts/tools/qqmusic/qqmusic.js
// 原始来源 ZenmoFeiShi/Qx。只处理签到和已可领任务，不抽奖或提现。
'use strict';
const APP = 'https://u6.y.qq.com/cgi-bin/musics.fcg';
const sha1Hex = value => require('node:crypto').createHash('sha1').update(value).digest('hex');
const bytesToBase64 = bytes => Buffer.from(bytes).toString('base64');
const wait = () => new Promise(resolve => setTimeout(resolve, 2000));
function guard(data) {
    if (data.day !== businessDay()) throw problem('已跨日，停止处理', 'stop');
}
async function fetchJSON(url, body, cookie) {
    const res = await fetch(url, {method:'POST', body, redirect:'error', signal:AbortSignal.timeout(20000),
        headers:{'Content-Type':'application/x-www-form-urlencoded', Accept:'application/json', Cookie:cookie}});
    if (!res.ok) throw problem('请求未确认，请检查登录状态', 'stop');
    return res.json();
}

function businessDay() {
    return new Date(Date.now() + 28800000).toISOString().slice(0, 10);
}

function number(x) {
    if (typeof x === 'number' && Number.isFinite(x)) return x;
    return typeof x === 'string' && /^-?\d+$/.test(x) && Number.isFinite(Number(x)) ? Number(x) : null;
}

function problem(message, kind) {
    const e = new Error(message);
    e.qq = true;
    e.kind = kind || 'failed';
    return e;
}

function decode(response, business) {
    const req = response && response.req_0;
    const value = req && req.data;
    const top = number(response && response.code), code = number(req && req.code);
    const raw = value?.retCode ?? value?.RetCode ?? value?.ret;
    if (top !== 0 || code !== 0 || !value || typeof value !== 'object' ||
        ((business || raw !== undefined) && number(raw) !== 0)) {
        throw problem('接口未确认成功，请检查活动状态与会话');
    }
    return value;
}

function hash33(text) {
    let hash = 5381;
    for (let i = 0; i < text.length; i++) hash = (hash + (hash << 5) + text.charCodeAt(i)) & 0x7fffffff;
    return hash;
}

function zzcSign(payload) {
    const hash = sha1Hex(payload).toUpperCase();
    const one = [23, 14, 6, 36, 16, 7, 19].map(i => hash[i]).join("");
    const two = [16, 1, 32, 12, 19, 27, 8, 5].map(i => hash[i]).join("");
    const scramble = [89, 39, 179, 150, 218, 82, 58, 252, 177, 52, 186, 123, 120, 64, 242, 133, 143, 161, 121, 179];
    const bytes = scramble.map((value, i) => value ^ parseInt(hash.slice(i * 2, i * 2 + 2), 16));
    return ("zzc" + one + bytesToBase64(bytes).replace(/[\\/+=]/g, "") + two).toLowerCase();
}

function appComm(data, ct, cv, mesh) {
    return {
        g_tk: hash33(data.authst),
        uin: Number(data.uin),
        format: "json",
        inCharset: "utf-8",
        outCharset: "utf-8",
        notice: 0,
        platform: "h5",
        needNewCode: 1,
        ct: ct === undefined ? 23 : ct,
        cv: cv === undefined ? 0 : cv,
        mesh_devops: mesh || "DevopsBase"
    };
}

async function appPost(data, method, requests, options) {
    if (['SignIn','AwardPrize'].includes(method)) await wait();
    guard(data);
    const list = Array.isArray(requests) ? requests : [requests];
    const opts = options || {};
    const payload = { comm: appComm(data, opts.ct, opts.cv, opts.mesh) };
    list.forEach((req, index) => payload["req_" + index] = req);
    const body = JSON.stringify(payload);
    const url = APP + "?_webcgikey=" + encodeURIComponent(method) + "&_=" + Date.now() + "&sign=" + zzcSign(body);
    return fetchJSON(url, body, "uin=o" + data.uin + "; qm_keyst=" + data.authst);
}

async function signState(data, actID) {
    const activity = actID || data.act_id || "Z25hHGi";
    const response = await appPost(data, "GetSignInSummary_GetSignInTaskList", [{
        module: "music.actCenter.ActCenterSignNewSvr",
        method: "GetSignInSummary",
        param: { ActID: activity }
    }, {
        module: "music.actCenter.ActCenterSignNewSvr",
        method: "GetSignInTaskList",
        param: { ActID: activity, ScenesID: data.scene_id || "2" }
    }]);
    const summary = response.req_0;
    const tasks = response.req_1;
    if (response.code !== 0 || !summary || summary.code !== 0 || !tasks || tasks.code !== 0) throw problem('签到查询失败：' + [number(response.code),number(summary && summary.code),number(tasks && tasks.code)].join('/'));
    const summaryData = summary.data || {};
    const taskData = tasks.data || {};
    if (summaryData.retCode !== 0 || taskData.retCode !== 0) throw problem('签到状态异常：' + number(summaryData.retCode || taskData.retCode));
    const list = (taskData.TaskListInfo || {}).TaskList || {};
    return {
        info: taskData.Info || summaryData.Info || {},
        tasks: ['Continue', 'Month', 'Week', 'Year', 'Acc', 'ByDay']
            .flatMap(group => Object.values(list[group + 'TaskList'] || {}))
    };
}

async function dailySign(data, actID) {
    const activity = actID || data.act_id || 'Z25hHGi';
    let state = await signState(data, activity), signed = false, count = 0;
    const signedFlag = state.info.IsSignIn;
    if (![true,false,0,1,'0','1'].includes(signedFlag)) throw problem('签到状态不明，未提交');
    if (!Number(signedFlag)) {
        const response = await appPost(data, 'SignIn', {
            module:'music.actCenter.ActCenterSignNewSvr', method:'SignIn',
            param:{ActID:activity, ScenesID:data.scene_id || '2'}
        });
        const result = decode(response, true);
        if (!result.Info || Number(result.Info.IsSignIn) !== 1) throw problem('签到回执未确认');
        signed = true;
        state = await signState(data, activity);
        if (Number(state.info.IsSignIn) !== 1) throw problem('签到复查未确认');
    }
    const seen = new Set();
    for (const task of state.tasks) {
        if (!ready(task) || !task.ID || seen.has(String(task.ID))) continue;
        seen.add(String(task.ID));
        const response = await appPost(data, 'AwardPrize', {
            module:'music.actCenter.ActCenterSignNewSvr', method:'AwardPrize',
            param:{ActID:activity,TaskID:task.ID}
        });
        const item = response && response.req_0;
        if (item && item.data && number(item.data.retCode) === 100004) {
            const fresh = await signState(data,activity);
            const same = fresh.tasks.find(x => x && String(x.ID) === String(task.ID));
            if (!same || number(same.State) !== 1) throw problem('签到奖励状态待核对（100004）');
            continue;
        }
        decode(response, true);
        count++;
    }
    return (signed ? '签到成功' : '今日已签到') + (count ? '，领取签到奖励 ' + count + ' 次' : '');
}

function excludedTask(task) {
    const text = (task.Name || "") + " " + (task.TaskActTypID || "");
    return /红包雨|集卡|RedPacket/i.test(text);
}

function sources() {
    const list = [];
    function add(label, act, module, method, param, options) {
        list.push({label,act,request:{module,method,param},options});
    }
    const floorIds = [193,71,161,123,144,104,347,77];
    for (const id of floorIds) {
        add(id === 193 ? '日常任务' : id === 71 ? '视频进度' : '任务列表' + id, 'Z1NRf2o', 'music.activeCenter.FloorManagerSvr', 'GetFloors', {
            Release:1, PageID:'18NtBy', PersonalityMode:1, FloorIDs:[id]
        },{ct:1,cv:200305,mesh:'DevopsCoinCenter3'});
    }
    const modules = [['定时宝箱','Z1NRf2o','ZGp4ja'],['音响力','1nsAQf','Z1jtHy7']];
    modules.forEach(([label,act,id]) => add(label, act, 'music.activeCenter.ActTaskNewSvr', 'GetTaskModules', {actID:act,taskModuleIDs:[id]}));
    for (const method of ['EatMainPage','SleepMainPage']) add(method === 'EatMainPage' ? '吃饭页' : '睡觉页','GHs5y','music.actCenter.CoinsActiveSvr',method,{PageID:''});
    return list;
}

function taskKey(t) { return String(t._actID) + ':' + String(t.ID); }

function video(t) {
    if ([1003,1004].includes(number(t.Type)) || /视频|看广告|翻倍广告/.test(t.Name || '')) return true;
    try {
        let ext = t.Ext && t.Ext.ActExt;
        if (typeof ext === 'string') ext = JSON.parse(ext);
        return !!(ext && ext.adPos && ext.adPos.ios);
    } catch (_) { return false; }
}

function collect(root,source) {
    const map = new Map();
    let nodes = 0;
    function visit(v,act,depth) {
        if (depth > 30 || ++nodes > 80000) throw problem('任务数据过大，已跳过该组');
        if (typeof v === 'string') {
            if (!/^\s*[\[{]/.test(v)) return;
            try { v = JSON.parse(v); } catch (_) { return; }
        }
        if (!v || typeof v !== 'object') return;
        if (Array.isArray(v)) { for (const x of v) visit(x,act,depth+1); return; }
        const current = v.ActID || v.actID || act;
        if (v.ID && current && v.Type !== undefined && v.State !== undefined && Array.isArray(v.PrizeList)) {
            const task = Object.assign({}, v, {_actID:current,_src:source});
            const k = taskKey(task);
            if (!map.has(k) || number(task.State) === 3 || (number(task.State) === 2 && number(map.get(k).State) !== 3)) map.set(k,task);
        }
        for (const k of Object.keys(v)) if (typeof v[k] === 'object' || typeof v[k] === 'string') visit(v[k], current, depth+1);
    }
    visit(root,source.act,0);
    return map;
}

async function coinBalance(data) {
    const result = decode(await appPost(data,'QueryWithdrawTierInfo',{
        module:'music.adsEarning.PointWithdrawSvr',method:'QueryWithdrawTierInfo',param:{placeholder:''}
    }), false);
    const balance = number(result.pointBalance);
    if (balance === null || balance < 0) throw problem('余额字段缺失');
    return balance;
}

function ready(task) {
    return task && number(task.State) === 2 && !video(task) && !excludedTask(task) &&
        !/邀请|助力|抽奖|购买|充值|开通|付费|兑换|广告|提现/.test(task.Name || '');
}

async function claimTasks(data) {
    const tried = new Set();
    let paid = 0, failed = 0;
    for (const src of sources()) {
        async function scan() {
            const response = await appPost(data, src.request.method, src.request, src.options);
            return collect(decode(response, false), src);
        }
        let tasks;
        try { tasks = await scan(); }
        catch (e) {
            if (!e.qq || e.kind === 'stop') throw e;
            failed++;
            continue;
        }
        for (const [key, task] of tasks) {
            if (!ready(task) || tried.has(key)) continue;
            await wait();
            const latest = (await scan()).get(key);
            if (!ready(latest)) continue;
            tried.add(key);
            const receipt = decode(await appPost(data, 'AwardTaskPrize', {
                module:'music.activeCenter.ActTaskNewSvr', method:'AwardTaskPrize',
                param:{actID:latest._actID, TaskID:latest.ID}
            }), true);
            if (!(number(receipt.awardValue) > 0 || receipt.bAwardPrize === true ||
                  number(receipt.taskStatusInfo?.State) === 3)) throw problem('领奖回执未确认，本轮不重试');
            paid++;
        }
    }
    console.log(`普通任务已确认领取 ${paid} 次`);
    if (failed) throw problem(`${failed} 组任务查询失败`);
}

async function checkin(account) {
    const {uin, qm_keyst} = account || {};
    if (!/^[1-9]\d{0,15}$/.test(uin) || !Number.isSafeInteger(Number(uin)) ||
        typeof qm_keyst !== 'string' || !/^[!-~]+$/.test(qm_keyst) || qm_keyst.includes(';')) {
        throw problem('请检查 uin 和 qm_keyst');
    }
    const data = {uin:String(uin), authst:qm_keyst, day:businessDay()};
    console.log(await dailySign(data));
    let issue;
    try { await claimTasks(data); }
    catch (error) { issue = error; }
    if (issue && (!issue.qq || issue.kind === 'stop')) throw issue;
    console.log('金币余额', await coinBalance(data));
    if (issue) throw issue;
}

async function main() {
    const lines = (process.env.QQMUSIC_ACCOUNTS || '').split(/\r?\n/).map(x => x.trim()).filter(Boolean);
    if (!lines.length) { console.error('请配置 QQMUSIC_ACCOUNTS'); return 1; }
    let failed = false;
    const seen = new Set();
    for (const [i, line] of lines.entries()) {
        try {
            const account = JSON.parse(line);
            if (seen.has(String(account.uin))) continue;
            seen.add(String(account.uin));
            console.log('账号', i+1);
            await checkin(account);
        } catch (e) {
            failed = true;
            console.error(e?.qq ? e.message : '账号配置或请求异常，请检查状态，本轮不重试');
        }
    }
    return Number(failed);
}
if (require.main === module) main().then(code => { process.exitCode = code; });
module.exports = {checkin, main};
