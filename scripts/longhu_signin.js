/* -------------------------------------------------------------------------
 *  项目名称：龙湖天街（每日签到 + token 续期）
 *  脚本文件：longhu_signin.js
 *  更新说明：
 *    2026-11-09  Mist  仓库首发：双入口签到、token 滑动续期、顶象指纹、紧凑推送
 *    2026-12-01  Mist  v1.1 风控滑块改为自动识别与求解（8040012 / 8040016），无需再去 App 手动拖
 * -------------------------------------------------------------------------
 *  Author : Mist
 *  声明   : 仅供个人学习与技术研究，仅用于自己有权操作的账号，风险自负
 * -------------------------------------------------------------------------
 *  cron "10 8 * * *" longhu_signin.js
 *  new Env('龙湖天街（签到）');
 */

'use strict';

const fs = require('fs');
const path = require('path');
const https = require('https');
const http = require('http');
const zlib = require('zlib');
const crypto = require('crypto');

// ============================================================================
// 一、环境变量名
// ============================================================================

const ENV_TOKEN = 'longhu_token';
const ENV_DX = 'longhu_dx';
const ENV_DX_PROFILE = 'longhu_dx_profile';
const ENV_DX_FRESH = 'longhu_dx_fresh';
const ENV_APP = 'longhu_app';
const ENV_PUSH = 'longhu_push';
const ENV_PUSH_STYLE = 'longhu_push_style'; // simple(默认紧凑) / full(明细)
const ENV_TY_PUSH = 'TYpush';
const ENV_DELAY = 'longhu_delay';
const ENV_DEBUG = 'longhu_debug';

// ============================================================================
// 二、常量（全部来自逆向，见文件头）
// ============================================================================

const BASE = 'https://gw2c-hw-open.longfor.com';

/** 客户端签名密钥：签到链路用 microApp 这套 */
const SIGN_SECRET_MICRO_APP = 'Q74eKtH5LePYfSjIiflUbCL2gxjTa7rF';
/** App 端短信登录用这套（本脚本不登录，留作备忘） */
const SIGN_SECRET_APP = '20jtGtg5TQ9V1A3Q4RsxBzJqb@^WUS%m';

const API_KEY_MAIN = 'c06753f1-3e68-437d-b592-b94656ea5517';
const API_KEY_MEMBER = '98717e7a-a039-46af-8143-be7558a089c0';
const API_KEY_WALLET = 'f4a2290e-c382-45b7-949c-3253d07e9b5b';

/** 两个签到入口：同一天各签一次，成长值叠加 */
const ACT_MINI = '11111111111686241863606037740000';
const ACT_APP = '11111111111736501868255956070000';

const BU_CODE = 'C20400';
const CHANNEL = 'C2';
const API_VERSION = 'v2_6_0';
const APP_VERSION = '2.6.0';
const THIRTY_DAYS = 30;

/** 小程序 WebView 的默认 UA：UA 突变会被风控，别改 */
const DEFAULT_UA =
    'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) ' +
    'Chrome/144.0.0.0 Safari/537.36 MicroMessenger/7.0.20.1781(0x6700143B) NetType/WIFI ' +
    'MiniProgramEnv/Mac MacWechat/WMPF MacWechat/3.8.7(0x13080712) ' +
    'UnifiedPCMacWechat(0xf2641d55) XWEB/25561';

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const rand = (a, b) => a + Math.random() * (b - a);

const DEBUG = /^(1|on|true|yes|y)$/i.test(String(process.env[ENV_DEBUG] || '').trim());
const flag = (name, dft) =>
    /^(1|on|true|yes|y)$/i.test(String(process.env[name] === undefined ? (dft || 'on') : process.env[name]).trim());

// ============================================================================
// 三、终端排版
// ============================================================================

function strWidth(s) {
    let w = 0;
    for (const ch of String(s)) {
        const c = ch.codePointAt(0);
        if (
            (c >= 0x1100 && c <= 0x115f) ||
            (c >= 0x2e80 && c <= 0xa4cf) ||
            (c >= 0xac00 && c <= 0xd7a3) ||
            (c >= 0xf900 && c <= 0xfaff) ||
            (c >= 0xfe30 && c <= 0xfe6f) ||
            (c >= 0xff00 && c <= 0xff60) ||
            (c >= 0xffe0 && c <= 0xffe6) ||
            (c >= 0x1f300 && c <= 0x1f9ff)
        ) {
            w += 2;
        } else {
            w += 1;
        }
    }
    return w;
}

const padR = (s, n) => {
    const str = String(s);
    const w = strWidth(str);
    return w >= n ? str : str + ' '.repeat(n - w);
};

const line = (w) => '─'.repeat(w || 58);

function section(t, w) {
    console.log('');
    console.log('  ' + line(w || 58));
    console.log('   ' + t);
    console.log('  ' + line(w || 58));
}

// ============================================================================
// 四、签名
// ============================================================================

/** md5 小写十六进制 */
const md5 = (s) => crypto.createHash('md5').update(String(s), 'utf8').digest('hex');

const jsStr = (v) => {
    if (v === null || v === undefined) return 'null';
    if (v === true) return 'true';
    if (v === false) return 'false';
    return String(v);
};

/**
 * 拼签名串：按键名排序，k=v 用 | 连接，跳过空值 / null / 对象
 * 对应前端 getSignHeader 里的归一化函数
 */
function signSource(body) {
    const parts = [];
    const keys = Object.keys(body || {}).sort();
    for (const k of keys) {
        const v = body[k];
        if (v !== null && typeof v === 'object') continue; // 对象 / 数组不参与签名
        const text = jsStr(v);
        if (String(text).trim() && text !== 'null') parts.push(k + '=' + text);
    }
    return parts.join('|');
}

/**
 * 生成 X-LONGZHU-* 签名头
 * @param {object} body    请求体（必须与实际发送的 body 完全一致）
 * @param {string} client  microApp（签到）/ app（短信登录）
 */
function signHeaders(body, client) {
    const secret = client === 'app' ? SIGN_SECRET_APP : SIGN_SECRET_MICRO_APP;
    const joined = signSource(body);
    const ts = String(Date.now());
    const raw = (joined ? joined + '&' : '') + ts + '&' + secret;
    return {
        'X-LONGZHU-TimeStamp': ts,
        'X-Client-Type': client === 'app' ? 'app' : 'microApp',
        'X-LONGZHU-Sign': md5(raw),
    };
}

// ============================================================================
// 五、HTTP
// ============================================================================

function request(opts) {
    return new Promise((resolve, reject) => {
        const u = new URL(opts.url);
        const lib = u.protocol === 'https:' ? https : http;
        const headers = Object.assign({}, opts.headers || {});
        let body = null;
        if (opts.data !== undefined && opts.data !== null) {
            body = Buffer.from(typeof opts.data === 'string' ? opts.data : JSON.stringify(opts.data), 'utf8');
            headers['Content-Length'] = body.length;
        }
        const req = lib.request(
            {
                protocol: u.protocol,
                hostname: u.hostname,
                port: u.port || (u.protocol === 'https:' ? 443 : 80),
                path: u.pathname + u.search,
                method: opts.method || 'POST',
                headers: headers,
                timeout: opts.timeout || 20000,
            },
            (res) => {
                const cs = [];
                res.on('data', (c) => cs.push(c));
                res.on('end', () => {
                    let buf = Buffer.concat(cs);
                    const enc = String(res.headers['content-encoding'] || '').toLowerCase();
                    try {
                        if (enc.indexOf('gzip') >= 0) buf = zlib.gunzipSync(buf);
                        else if (enc.indexOf('br') >= 0) buf = zlib.brotliDecompressSync(buf);
                        else if (enc.indexOf('deflate') >= 0) buf = zlib.inflateSync(buf);
                    } catch (e) {
                        /* 解不开就用原文 */
                    }
                    resolve({ status: res.statusCode, headers: res.headers, text: buf.toString('utf8') });
                });
            }
        );
        req.on('timeout', () => req.destroy(new Error('请求超时')));
        req.on('error', reject);
        if (body) req.write(body);
        req.end();
    });
}

/** 接口有时回裸 JSON，有时回 base64 包裹的 JSON，两种都吃 */
function decode(text) {
    const s = String(text || '').trim();
    try {
        return JSON.parse(s);
    } catch (e) {
        /* 继续试 base64 */
    }
    try {
        return JSON.parse(Buffer.from(s, 'base64').toString('utf8'));
    } catch (e) {
        return { code: 'BADJSON', message: s.slice(0, 160) };
    }
}

async function post(pathname, headers, body, tries) {
    const n = tries || 3;
    let lastErr = null;
    for (let i = 0; i < n; i++) {
        try {
            const r = await request({
                url: BASE + pathname,
                method: 'POST',
                headers: Object.assign({ 'Content-Type': 'application/json' }, headers),
                data: body === undefined ? {} : body,
            });
            const j = decode(r.text);
            if (DEBUG) console.log('      > POST ' + pathname + ' [' + r.status + '] ' + JSON.stringify(j).slice(0, 300));
            return j;
        } catch (e) {
            lastErr = e;
            if (i < n - 1) await sleep(rand(800, 1800));
        }
    }
    return { code: 'NETERR', message: '网络异常：' + (lastErr ? lastErr.message : '未知') };
}

async function get(pathname, headers, tries) {
    const n = tries || 3;
    let lastErr = null;
    for (let i = 0; i < n; i++) {
        try {
            const r = await request({ url: BASE + pathname, method: 'GET', headers: headers });
            const j = decode(r.text);
            if (DEBUG) console.log('      > GET ' + pathname + ' [' + r.status + '] ' + JSON.stringify(j).slice(0, 300));
            return j;
        } catch (e) {
            lastErr = e;
            if (i < n - 1) await sleep(rand(800, 1800));
        }
    }
    return { code: 'NETERR', message: '网络异常：' + (lastErr ? lastErr.message : '未知') };
}

// ============================================================================
// 六、文件定位与缓存
// ============================================================================

/** 多候选找同目录文件：本地分层（主脚本/）与青龙扁平（/ql/data/scripts/）都能跑 */
function resolveFile(name) {
    const cands = [
        path.join(__dirname, name),
        path.join(__dirname, '主脚本', name),
        path.join(__dirname, 'depends', name),
        process.env.QL_DIR ? path.join(process.env.QL_DIR, 'data', 'scripts', name) : '',
        path.join('/ql/data/scripts', name),
        path.join('/ql/scripts', name),
        path.join(process.cwd(), name),
    ].filter(Boolean);
    for (const p of cands) {
        try {
            if (fs.existsSync(p)) return p;
        } catch (e) {
            /* 忽略 */
        }
    }
    return cands[0];
}

const DX_CACHE_FILE = resolveFile('longhu_dx_cache.json');

function loadDxCache() {
    try {
        const j = JSON.parse(fs.readFileSync(DX_CACHE_FILE, 'utf8'));
        return j && typeof j === 'object' ? j : {};
    } catch (e) {
        return {};
    }
}

function saveDxCache(cache) {
    try {
        fs.writeFileSync(DX_CACHE_FILE, JSON.stringify(cache, null, 2), 'utf8');
    } catch (e) {
        console.log('   ⚠️  指纹缓存写入失败（' + e.message + '），下次会重新签发');
    }
}

// ============================================================================
// 七、业务接口
// ============================================================================

/** token2key / key2token 用的头（含签名） */
function mineHeaders(token) {
    const s = signHeaders({}, 'microApp');
    return {
        lmToken: token,
        'X-LF-Bucode': BU_CODE,
        'X-LF-Api-Version': API_VERSION,
        'X-LF-Channel': CHANNEL,
        'X-LF-App-Version': APP_VERSION,
        'User-Agent': DEFAULT_UA,
        Origin: 'https://longzhu.longfor.com',
        Referer: 'https://longzhu.longfor.com/',
        'X-LONGZHU-TimeStamp': s['X-LONGZHU-TimeStamp'],
        'X-Client-Type': s['X-Client-Type'],
        'X-LONGZHU-Sign': s['X-LONGZHU-Sign'],
    };
}

/**
 * 滚动续期：token2key -> key2token，把有效期重新起算 30 天
 * @returns {Promise<object>} { ok, token, code, msg, changed }
 */
async function refreshToken(account) {
    const token = account.token;
    const j1 = await post('/supera/mine/' + API_VERSION + '/token/token2key', mineHeaders(token), {});
    const key = j1 && j1.data && j1.data.key ? String(j1.data.key) : '';
    if (!key) {
        return {
            ok: false,
            code: String(j1.code),
            msg: j1.message || j1.extraMessage || 'token2key 未返回 key',
        };
    }

    const walletHeaders = {
        'X-Gaia-Api-Key': API_KEY_WALLET,
        systype: 'WALLET',
        'User-Agent': DEFAULT_UA,
        Origin: 'https://longball.longhu.net',
        Referer: 'https://longball.longhu.net/',
    };
    const j2 = await post(
        '/lmember-lpns-api-prod/api/lpns/auth/v1/key2token',
        walletHeaders,
        { key: key, buCode: BU_CODE, channel: CHANNEL }
    );
    const data = (j2 && j2.data) || {};
    const newToken = data.token ? String(data.token) : '';
    if (String(j2.code) === '0000' && newToken) {
        return { ok: true, code: '0000', token: newToken, changed: newToken !== token };
    }
    return {
        ok: false,
        code: String(j2.code),
        msg: j2.message || j2.extraMessage || 'key2token 未返回 token',
    };
}

/** 活动接口（page-info / clock）共用头 */
function taskHeaders(account, dx) {
    const h = {
        'User-Agent': DEFAULT_UA,
        Origin: 'https://longzhu.longfor.com',
        Referer: 'https://longzhu.longfor.com/',
        'X-LF-DXRisk-Source': '5',
        'X-LF-Bu-Code': BU_CODE,
        // 必须用签到专用 key：沿用抓包里的会员接口 key 会 401
        'X-GAIA-API-KEY': API_KEY_MAIN,
        'X-LF-UserToken': account.token,
        'X-LF-Channel': CHANNEL,
        // 未过滑块时前端就是原样发字符串 undefined（抓包可见）
        'X-LF-DXRisk-Captcha-Token': 'undefined',
        token: account.token,
    };
    if (dx) h['X-LF-DXRisk-Token'] = dx;
    return h;
}

/** 与 taskHeaders 相同，额外带上滑块通过的凭证 */
function taskHeadersAt(account, dx, captchaToken) {
    const h = taskHeaders(account, dx);
    if (captchaToken) h['X-LF-DXRisk-Captcha-Token'] = captchaToken;
    return h;
}

/** 用户信息：成长值 / 等级 / 昵称 / 脱敏手机号 */
async function userInfo(account) {
    const h = {
        'User-Agent': DEFAULT_UA,
        lmToken: account.token,
        'X-Gaia-Api-Key': API_KEY_MEMBER,
        'X-LF-Bucode': BU_CODE,
        'X-LF-Channel': CHANNEL,
        'X-LF-Api-Version': API_VERSION,
        'Content-Type': 'application/json',
    };
    const j = await get('/supera/member/api/bff/pages/' + API_VERSION + '/v1/user-info', h);
    if (String(j.code) !== '0000') {
        return { ok: false, code: String(j.code), msg: j.message || j.extraMessage || '用户信息查询失败' };
    }
    const d = j.data || {};
    return {
        ok: true,
        growth: Number(d.growthValue || 0),
        level: d.levelName || '',
        nick: d.nickName || d.nickname || '',
        phone: d.desensitizePhone || '',
    };
}

/** 珑珠余额 */
async function lzBalance(account) {
    const h = {
        'User-Agent': DEFAULT_UA,
        lmToken: account.token,
        'X-Gaia-Api-Key': API_KEY_MEMBER,
        'X-LF-Bucode': BU_CODE,
        'X-LF-Channel': CHANNEL,
        'X-LF-Api-Version': API_VERSION,
        'Content-Type': 'application/json',
    };
    const j = await get('/supera/member/api/bff/pages/' + API_VERSION + '/v2/user-lz-balance', h);
    if (String(j.code) !== '0000') return null;
    const d = j.data || {};
    return { balance: Number(d.balance || 0), expiring: Number(d.expiringLz || 0) };
}

/**
 * 查签到日历：今天签没签
 * @returns {Promise<object>} { state: true/false/null, days, code }
 */
async function signState(account, dx, activityNo) {
    const j = await post(
        '/lmarketing-task-api-mvc-prod/openapi/task/v1/signature/page-info',
        Object.assign({ 'Content-Type': 'application/json;charset=UTF-8' }, taskHeaders(account, dx)),
        { activity_no: activityNo }
    );
    if (String(j.code) !== '0000') {
        return { state: null, msg: j.message || 'code=' + j.code, code: String(j.code) };
    }
    const d = j.data || {};
    // 用服务端时间判断「今天」，避免容器时区与龙湖不一致
    let today = new Date();
    if (d.current_date_time) {
        const t = new Date(Number(d.current_date_time));
        if (!isNaN(t.getTime())) today = t;
    }
    const y = today.getFullYear();
    const m = today.getMonth() + 1;
    const day = today.getDate();
    const signs = d.seven_days_signs || [];
    for (const item of signs) {
        if (Number(item.sign_year) === y && Number(item.sign_month) === m && Number(item.sign_day) === day) {
            // 20 = 已签到，10 = 未签到
            return { state: Number(item.sign_status) === 20, days: signs.length };
        }
    }
    return { state: null, days: signs.length };
}

const RISK_CODES = ['801810', '801811', '801812', '8040012', '8040016'];
/** 这两个码明确表示「要滑块」，可以自动解 */
const CAPTCHA_CODES = ['8040012', '8040016'];
const DEAD_CODES = ['801001', '801007', '900006', '401', '406'];

function isDeadCode(code, message) {
    if (DEAD_CODES.indexOf(String(code)) >= 0) return true;
    return /登录已过期|用户未登录|请重新登录|token验证出错/i.test(String(message || ''));
}

/**
 * 执行签到（严格三态：以日历为准，不轻信回包文案）
 * @returns {Promise<object>} { status: ok/already/risk/fail/dead, msg, reward, code }
 */
async function checkin(account, dx, activityNo, label) {
    const before = await signState(account, dx, activityNo);
    if (before.state === true) return { status: 'already', msg: label + '今日已签到' };

    const j = await post(
        '/lmarketing-task-api-mvc-prod/openapi/task/v1/signature/clock',
        Object.assign({ 'Content-Type': 'application/json;charset=UTF-8' }, taskHeaders(account, dx)),
        { activity_no: activityNo }
    );
    const code = String(j.code);
    const data = j.data || {};
    const message = j.message || j.extraMessage || '';

    if (code === '0000') {
        if (Number(data.is_popup) === 1) {
            let reward = 0;
            for (const it of data.reward_info || []) reward += Number(it.reward_num || 0);
            return {
                status: 'ok',
                msg: label + '签到成功' + (reward > 0 ? '，+' + reward + ' 成长值' : ''),
                reward: reward,
            };
        }
        // is_popup=0：可能本来已签，也可能接口假成功 -> 用日历复核
        const after = await signState(account, dx, activityNo);
        if (after.state === false) {
            return { status: 'fail', msg: label + '接口回成功但日历仍未签，稍后重试', code: code };
        }
        return { status: 'already', msg: label + '今日已签到' };
    }

    // 兜底：接口报错但可能已经签上（历史上出现过报错但状态已更新）
    const verify = await signState(account, dx, activityNo);
    if (verify.state === true) {
        return { status: 'ok', msg: label + '签到成功（接口回 ' + code + '，已按日历确认）', reward: 0 };
    }

    if (isDeadCode(code, message)) return { status: 'dead', msg: explain(code, message), code: code };

    // 需要人机验证：解一次滑块，拿到 captchaToken 后重发
    if (CAPTCHA_CODES.indexOf(code) >= 0) {
        console.log('   🧩 ' + label + '要求人机验证（' + code + '），正在解滑块…');
        const ct = await solveCaptcha(label || activityNo);
        if (ct) {
            const j2 = await post(
                '/lmarketing-task-api-mvc-prod/openapi/task/v1/signature/clock',
                Object.assign({ 'Content-Type': 'application/json;charset=UTF-8' },
                    taskHeadersAt(account, dx, ct)),
                { activity_no: activityNo }
            );
            const code2 = String(j2.code);
            const data2 = j2.data || {};
            if (code2 === '0000' && Number(data2.is_popup) === 1) {
                let reward = 0;
                for (const it of data2.reward_info || []) reward += Number(it.reward_num || 0);
                return {
                    status: 'ok',
                    msg: label + '签到成功（滑块通过）' + (reward > 0 ? '，+' + reward + ' 成长值' : ''),
                    reward: reward,
                    captcha: true,
                };
            }
            // 复核日历
            const after2 = await signState(account, dx, activityNo);
            if (after2.state === true) {
                return { status: 'ok', msg: label + '签到成功（滑块通过，日历确认）', reward: 0, captcha: true };
            }
            return { status: 'risk', msg: label + '滑块已通过但签到仍被拦（' + code2 + '）', code: code2 };
        }
        return { status: 'risk', msg: label + '需要人机验证，本轮解滑块未成功', code: code };
    }

    if (RISK_CODES.indexOf(code) >= 0) {
        return { status: 'risk', msg: label + '被风控：' + explain(code, message), code: code };
    }
    return { status: 'fail', msg: label + '签到失败：' + explain(code, message), code: code };
}


// ============================================================================
// 七点五、滑块求解（调用附带脚本里的 Python 实现）
// ============================================================================

const ENV_CAPTCHA = 'longhu_captcha';          // on(默认)/off，开关
const ENV_PYTHON = 'longhu_python';            // python 可执行文件路径
let _captchaWarned = false;

/** 找一个能用的 python */
function findPython() {
    const fromEnv = String(process.env[ENV_PYTHON] || '').trim();
    if (fromEnv) return fromEnv;
    // 优先本机已知位置，再退回 PATH
    const known = ['/usr/bin/python3', '/usr/local/bin/python3', '/opt/homebrew/bin/python3'];
    for (const c of known) {
        try { if (fs.existsSync(c)) return c; } catch (e) {}
    }
    return 'python3';
}

/**
 * 解一次滑块，拿到 captchaToken。
 * 失败返回 ''（不抛异常，避免打断整个账号流程）。
 */
async function solveCaptcha(ctx) {
    if (!flag(ENV_CAPTCHA, 'on')) return '';
    // 依次找：主脚本同目录 → 项目根的 附带脚本/ → 青龙脚本目录
    const cands = [
        path.join(__dirname, 'lhbili', 'solve_once.py'),
        path.join(__dirname, '..', '附带脚本', 'lhbili', 'solve_once.py'),
        process.env.QL_DIR ? path.join(process.env.QL_DIR, 'data', 'scripts', 'lhbili', 'solve_once.py') : '',
        '/ql/data/scripts/lhbili/solve_once.py',
    ].filter(Boolean);
    const script = cands.find((c) => { try { return fs.existsSync(c); } catch (e) { return false; } }) || cands[0];
    if (!fs.existsSync(script)) {
        if (!_captchaWarned) {
            _captchaWarned = true;
            console.log('   ⚠️  滑块模块缺失：' + script);
        }
        return '';
    }
    const py = findPython();
    const args = [script, String(ctx || '')];
    return await new Promise((resolve) => {
        let done = false;
        const finish = (v) => { if (!done) { done = true; resolve(v); } };
        let child;
        try {
            child = require('child_process').spawn(py, args, { windowsHide: true });
        } catch (e) {
            finish('');
            return;
        }
        let out = '';
        let err = '';
        child.stdout.on('data', (d) => { out += d.toString(); });
        child.stderr.on('data', (d) => { err += d.toString(); });
        const timer = setTimeout(() => { try { child.kill(); } catch (e) {} finish(''); }, 90000);
        child.on('error', () => { clearTimeout(timer); finish(''); });
        child.on('close', () => {
            clearTimeout(timer);
            const m = out.match(/CAPTCHA_TOKEN=([^\s]+)/);
            if (m && m[1] && m[1] !== 'NONE') {
                if (DEBUG) console.log('      > 滑块通过：' + m[1].slice(0, 12) + '…');
                finish(m[1]);
            } else {
                if (DEBUG && err) console.log('      > 滑块失败：' + err.trim().split('\n').slice(-3).join(' | '));
                finish('');
            }
        });
    });
}

// ============================================================================
// 八、脱敏 / 错误码翻译
// ============================================================================

function explain(code, msg) {
    switch (String(code)) {
        case '0000':
            return '成功';
        case '801001':
            return 'token 已失效（801001 您的登录已过期），重新抓一次 longhu_token';
        case '801007':
            return '缺少登录态（801007 用户未登录），检查 longhu_token';
        case '900006':
            return '登录已过期（900006），重新抓一次 longhu_token';
        case '406':
            return 'token 验证出错（406 / 10006），token 已过期，重新抓一次';
        case '500':
            return '签名密钥失效（500 小湖忙晕了），龙湖改版了，需重新提取 sign 密钥';
        case '801810':
            return '频繁签到被限流（活动太火爆），等几小时或次日再试，不要反复重试';
        case '801811':
        case '801812':
            return '风控拦截，需在官方 H5/App 里完成一次人机验证';
        case '8040012':
        case '8040016':
            return '服务端要求人机验证（文案写网络故障，实为拦截），需在官方页面拖一次滑块换取 captchaToken';
        case '909001':
            return '需要图形验证（发短信场景），本脚本不涉及';
        case 'NETERR':
            return '网络异常，稍后重试即可';
        default:
            return (msg || '未知错误') + (code && String(code) !== 'undefined' ? '（code=' + code + '）' : '');
    }
}

function maskToken(t) {
    const s = String(t || '');
    if (s.length <= 10) return s ? s.slice(0, 2) + '****' : '(空)';
    return s.slice(0, 6) + '****' + s.slice(-4);
}

/** 推送前兜底：11 位手机号打码 */
function scrubPhones(s) {
    return String(s).replace(/(^|[^\d])(1[3-9]\d)\d{4}(\d{4})(?!\d)/g, '$1$2****$3');
}

function accountLabel(r) {
    const parts = [];
    if (r.nick) parts.push(r.nick);
    if (r.name && parts.indexOf(r.name) < 0) parts.push(r.name);
    if (!parts.length) parts.push(maskToken(r.token));
    return parts.join(' ');
}

// ============================================================================
// 九、参数解析
// ============================================================================

/**
 * 解析 longhu_token：多行，每行 备注#token / 备注#token#机型 / token
 */
function parseAccounts() {
    const raw = String(process.env[ENV_TOKEN] || '').trim();
    const out = [];
    if (!raw) return out;
    for (const ln of raw.split(/[\n\r]+/)) {
        const s = ln.trim();
        if (!s || s.charAt(0) === '#') continue;
        for (const seg of s.split(/\|\|/)) {
            const item = seg.trim();
            if (!item) continue;
            const parts = item.split('#').map((x) => x.trim());
            let profile = '';
            if (parts.length > 1 && DX_PROFILE_KEYS.indexOf(parts[parts.length - 1].toLowerCase()) >= 0) {
                profile = parts.pop().toLowerCase();
            }
            let name = '';
            let token = '';
            if (parts.length >= 2) {
                name = parts[0];
                token = parts[1];
            } else {
                token = parts[0] || '';
            }
            if (!token) continue;
            out.push({ name: name || '', token: token, profile: profile });
        }
    }
    return out;
}

/** longhu_dx：按行对齐，或写 备注#指纹 */
function parseDxEnv() {
    const raw = String(process.env[ENV_DX] || '').trim();
    const map = { byName: {}, byIndex: [] };
    if (!raw) return map;
    for (const ln of raw.split(/[\n\r]+/)) {
        const s = ln.trim();
        if (!s || s.charAt(0) === '#') continue;
        const i = s.indexOf('#');
        if (i > 0) map.byName[s.slice(0, i).trim()] = s.slice(i + 1).trim();
        else map.byIndex.push(s);
    }
    return map;
}

// ============================================================================
// 十、设备指纹
// ============================================================================

let DX_PROFILE_KEYS = ['pixel7'];

// === 内联设备指纹模块 longhu_dxrisk.js（原 depends/，已合并为自包含）===
const __DXModule = (function () {
/* -------------------------------------------------------------------------
 *  项目名称：龙湖天街（顶象设备指纹模块）
 *  脚本文件：longhu_dxrisk.js
 *  更新说明：
 *    2026-11-09  Mist  仓库首发：XXTEA 指纹签发，供 longhu_signin.js require
 * -------------------------------------------------------------------------
 *  new Env('龙湖天街（指纹模块）');   // 辅助模块，不建定时任务
 */
/**
 * ============================================================================
 *  龙湖天街 · 顶象设备指纹签发模块（longhu_dxrisk.js）
 * ============================================================================
 *
 *  作    者：Mist
 *  版    本：v1.0
 *  归    属：龙湖天街签到项目 主脚本/core 模块（被 longhu_signin.js require）
 *
 * ----------------------------------------------------------------------------
 *  【这个文件是干什么的】
 * ----------------------------------------------------------------------------
 *  龙湖签到接口要求带 X-LF-DXRisk-Token —— 顶象（dingxiang-inc）设备指纹。
 *  以前只能从 App 里手工抠（localStorage 的 _dx_app_<appId>），一个账号一份，
 *  换账号就要重装 App 重建容器，非常难用。
 *
 *  本文件把 SDK 的签发链路整条搬到了 Node：
 *
 *      seed   = protobuf {1: 设备消息, 2: 1002, 3: map{K451:ms, K452:ms, ...164 项}}
 *      sign   = md5(appKey + seed + appKey)
 *      body   = XXTEA( zip{entry "data" -> seed} , key = "ea8a55a43621eacd" )
 *      POST   = https://ly-sta.longhu.net/udid/m1?sign=..&appKey=..&app=..&version=..
 *      resp   = XXTEA( zip{entry "data" -> {1:1002, 2:{1:token}, 3:code}} )
 *
 *  算法逐行对照 app/dxrisk.py（ken861222/longhu-checkin 的脱敏实现）移植，
 *  164 项设备字段表原样保留，只做了三件事：
 *
 *    1. 语言换掉：Python struct/hashlib/zipfile → Node Buffer/crypto/zlib；
 *    2. 自建了一个最小 ZIP 读写器（Node 没有内置 zip，只用到 deflate-raw 和
 *       local header + central directory，够服务端 ZipInputStream 用）；
 *    3. 一账号一指纹的派生盐从「龙湖 token」变成了调用方传进来的 salt。
 *
 * ----------------------------------------------------------------------------
 *  【为什么一个账号必须一份指纹】
 * ----------------------------------------------------------------------------
 *  实测（原项目 README 2026-11-03）：同一个指纹被多个账号使用，会被判
 *  「同一设备多账号」，直接触发风控。所以指纹不是设备级资产，是账号级资产。
 *
 *  本模块按 salt（调用方传账号 token）做 sha256 派生出 UUID / HEX 类设备标识：
 *
 *      seed_bytes = sha256("dx-device:" + salt)     ← 只在本机算，不入网
 *      take(n)    = sha256(seed_bytes + [计数器]) 拼接后切片
 *
 *  同一 token → 同一台「设备」（跨机器、跨容器都稳定）；
 *  不同 token → 不同设备。龙湖 token 不会出现在任何请求里，只当盐用。
 *
 *  注意：设备标识类字段（UUID、≥8 位 HEX）才派生，纯数字和结构性字段原样保留——
 *  和原版 _derive_value 的规则完全一致，改多了服务端会判 -10005。
 *
 * ----------------------------------------------------------------------------
 *  【机型预设】
 * ----------------------------------------------------------------------------
 *  /udid/m1 会校验 品牌 / 机型 / 代号 / build fingerprint / UA 之间的自洽性，
 *  只改其中一项直接 -10005（实测）。所以这里不出字段编辑，只给 5 套成套预设：
 *
 *      pixel7（默认，= 表内原始脱敏值） / xiaomi14 / oneplus12 / vivo_x100 / samsung_s24
 *
 *  通过环境变量 longhu_dx_profile 选，或按账号在 longhu_token 里写「备注#token#机型」。
 *
 * ----------------------------------------------------------------------------
 *  【返回码】
 * ----------------------------------------------------------------------------
 *      code 0   拿到 token（40 位左右，形如 6aexxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx）
 *      code -10004  上一枚令牌字段（DEVICE_MSG[7]）不被接受
 *      code -10005  设备字段不自洽（机型/品牌/fingerprint/UA 对不上）
 *      code 其它    上游限流或 SDK 版本过期
 *
 *  token 有效性与「设备是否被信任」是两件事：签发出来的指纹本身有效，但首次
 *  拿它去签到可能被 8040012 要求过滑块——那是风控的入网动作，不是本模块的问题。
 * ============================================================================
 */

'use strict';

const crypto = require('crypto');
const zlib = require('zlib');
const https = require('https');

// ============================================================================
// 一、常量（全部来自 libDXRiskComm-situation_v7_6_4_oaid_a327f13d.so）
// ============================================================================

const APPKEY = '6341e15e0d8bdb6b3d20a51fb2b7c171';
const APP = 'com.longfor.supera';
const VER = 'situation_v7_6_4_oaid_a327f13d';
/** XXTEA 密钥 = keymgr 40 位 hex 串的前 16 字符 */
const XKEY = 'ea8a55a43621eacd';
const ENDPOINT = 'https://ly-sta.longhu.net/udid/m1';

const M32 = 0xFFFFFFFF;
const DELTA = 0x9E3779B9;

// ============================================================================
// 二、设备字段表（164 项，脱敏值，与 python 版逐项一致）
// ============================================================================

const MAP_ITEMS = [
    ["K0000", "32768"],
    ["K1", "[]"],
    ["K100", "Dalvik/2.1.0 (Linux; U; Android 14; panther Build/UQ1A.240205.002)"],
    ["K1046", "Android"],
    ["K1060", "16"],
    ["K1061", "2026-06-01"],
    ["K1062", "google/panther/panther:14/UQ1A.240205.002/11224170:user/release-keys"],
    ["K1063", "pangu-build-component-system-647115-ltbdv-ll7d6-v7v6m"],
    ["K1064", "1779973142"],
    ["K1065", "BP2A.250605.031.A3"],
    ["K1066", "BP2A.250605.031.A3"],
    ["K1067", "release-keys"],
    ["K1068", "builder"],
    ["K1069", "missi-user 16 BP2A.250605.031.A3 16OS3.1.260528.205044822.QCPECN.S release-keys"],
    ["K1072", "1779973142"],
    ["K1073", "user"],
    ["K1074", "36"],
    ["K1077", "Thu May 28 20:59:02 CST 2026"],
    ["K1078", "nosdcard"],
    ["K1083", "REL"],
    ["K1084", "Android 14"],
    ["K1085", "0"],
    ["K1086", "36"],
    ["K11", "16"],
    ["K111", "1440x3200"],
    ["K1110", "panther"],
    ["K1111", "Pixel 7"],
    ["K1112", "google"],
    ["K1113", "panther"],
    ["K1114", "arm64-v8a"],
    ["K1116", "arm64-v8a"],
    ["K1117", "google"],
    ["K1118", "sun"],
    ["K112", "1440 x 3200"],
    ["K1130", "qcom"],
    ["K1135", "unknown"],
    ["K1136", "sun"],
    ["K1138", "196610"],
    ["K114", "3"],
    ["K1142", "android-google"],
    ["K1143", "1"],
    ["K1145", "I2C"],
    ["K115", "true"],
    ["K1193", "LOADED,LOADED"],
    ["K1197", "1,1"],
    ["K1199", "NR_SA,NR_SA"],
    ["K12", "2026-06-01"],
    ["K1201", "false,false"],
    ["K1203", "46011,46000"],
    ["K1220", "NV,RUIM"],
    ["K1272", "Asia/Shanghai"],
    ["K13", "google/panther/panther:14/UQ1A.240205.002/11224170:user/release-keys"],
    ["K1310", "running"],
    ["K1314", "0"],
    ["K1315", "unknown"],
    ["K138", "MPSS.DE.7.0-CN-3f86abc7ae,MPSS.DE.7.0-CN-3f86abc7ae"],
    ["K14", "qcom"],
    ["K15", "pangu-build-component-system-647115-ltbdv-ll7d6-v7v6m"],
    ["K16", "1779973142000"],
    ["K17", "panther"],
    ["K18", "Pixel 7"],
    ["K19", "google"],
    ["K2", "google"],
    ["K20", "panther"],
    ["K200", "1794150005956"],
    ["K201", "1794043797795"],
    ["K203", "106208161"],
    ["K204", "8"],
    ["K21", "arm64-v8a"],
    ["K21-1", "arm64-v8a"],
    ["K22", "BP2A.250605.031.A3"],
    ["K23", "BP2A.250605.031.A3"],
    ["K24", "google"],
    ["K2400", "u10318"],
    ["K2402", "false"],
    ["K25", "sun"],
    ["K251", "5"],
    ["K252", "1"],
    ["K26", "unknown"],
    ["K27", "MPSS.DE.7.0-CN-3f86abc7ae,MPSS.DE.7.0-CN-3f86abc7ae"],
    ["K28", "release-keys"],
    ["K281", "Snapdragon\n"],
    ["K29", "builder"],
    ["K290", "f1da0e45-0f65-4503-a904-febdc6eb07c7\n"],
    ["K291", "99eec5bf-dd65-48b5-a658-70b80c9e08de\n"],
    ["K292", "6.6.77-android15-8-gca30f3b4bef6-abogki440974771-4k"],
    ["K293", "#1 SMP PREEMPT Mon Sep  1 06:06:55 UTC 2025"],
    ["K3", "龙湖"],
    ["K30", "8"],
    ["K300", "161"],
    ["K301", "qcom"],
    ["K302", "missi-user"],
    ["K303", "Pixel 7"],
    ["K304", "google"],
    ["K305", "sun"],
    ["K306", "sun"],
    ["K307", "MPSS.DE.7.0-CN-3f86abc7ae,MPSS.DE.7.0-CN-3f86abc7ae"],
    ["K308", "4:memory:/mimd/uid_10318\n3:cpuset:/top-app\n2:cpu:/top-app\n1:blkio:/\n0::/apps/uid_10318/pid_640\n"],
    ["K309", "-1"],
    ["K31", "fp asimd evtstrm aes pmull sha1 sha2 crc32 atomics fphp asimdhp cpuid asimdrdm jscvt fcma lrcpc dcpop sha3 sm3 sm4 asimddp sha512 asimdfhm dit uscat ilrcpc flagm ssbs sb paca pacg dcpodp flagm2 frint i8mm bf16 rng bti ecv afp rpres\n"],
    ["K310", "true"],
    ["K311", "true"],
    ["K312", "true"],
    ["K313", "true"],
    ["K320", "true"],
    ["K327", "true"],
    ["K327-s", "baidu_1"],
    ["K329", "false"],
    ["K331", "google"],
    ["K332", "[{capabilities=33, packageNames=null, flags=82, description=🌈🌈🌈️\n--------------\n我的作用：旨在帮助用户跳过那些被工信部提名的，影响用户体验的开屏广告和弹窗。\n--------------\n用户须知：李跳跳是一个不联网的单机应用凑字数，不会也没办法泄露你的任何隐私。\n--------------\n\n\n🐟🐠🐟, Id=hello.litiaotiao.app/.LttService, eventTypes=4194305}]"],
    ["K333", "[{\"deviceSources\":769,\"isExternal\":false,\"keyboardType\":2,\"isEnabled\":true,\"isVirtual\":true,\"deviceName\":\"Virtual\"},{\"deviceSources\":257,\"isExternal\":false,\"keyboardType\":1,\"isEnabled\":true,\"isVirtual\":false,\"deviceName\":\"gpio-keys\"},{\"deviceSources\":1281,\"isExternal\":false,\"keyboardType\":1,\"isEnabled\":true,\"isVirtual\":false,\"deviceName\":\"uinput-google\"},{\"deviceSources\":257,\"isExternal\":false,\"keyboardType\":1,\"isEnabled\":true,\"isVirtual\":false,\"deviceName\":\"pmic_pwrkey\"},{\"deviceSources\":257,\"isExternal\":false,\"keyboardType\":1,\"isEnabled\":true,\"isVirtual\":false,\"deviceName\":\"pmic_resin\"},{\"deviceSources\":257,\"isExternal\":false,\"keyboardType\":1,\"isEnabled\":true,\"isVirtual\":false,\"deviceName\":\"pmic_pwrkey_bark\"},{\"deviceSources\":257,\"isExternal\":false,\"keyboardType\":1,\"isEnabled\":true,\"isVirtual\":false,\"deviceName\":\"pmic_pwrkey_resin_bark\"},{\"deviceSources\":4355,\"isExternal\":false,\"keyboardType\":1,\"isEnabled\":true,\"isVirtual\":false,\"deviceName\":\"google_Touch_Input_0\"},{\"deviceSources\":-2147483391,\"isExternal\":false,\"keyboardType\":1,\"isEnabled\":true,\"isVirtual\":false,\"deviceName\":\"sun-mtp-snd-card Headset Jack\"}]"],
    ["K34", "3532800\n"],
    ["K35", "384000\n"],
    ["K39", "1996800\n"],
    ["K4", "1.30.2"],
    ["K40", "54200\n"],
    ["K41", "0-7\n"],
    ["K451", "__TS__"],
    ["K452", "__TS__"],
    ["K46", "Wi-Fi"],
    ["K47", "Wi-Fi"],
    ["K500", "cn"],
    ["K501", "46011"],
    ["K502", "中国电信"],
    ["K503", "cn"],
    ["K504", "46002"],
    ["K505", "中国电信"],
    ["K58", "a6119290-0000-4000-8000-00160c5f6505"],
    ["K6", "google"],
    ["K60", "141000367"],
    ["K61", "3.2"],
    ["K65", "11662073856-240924995584"],
    ["K66", "11662073856,20119552"],
    ["K666", "91875735"],
    ["K667", "龙湖"],
    ["K67", "67167473664,240924995584"],
    ["K69", "[{\"dev\": \"/dev/block/dm-9\", \"free\": \"0K\", \"fs\": \"/\", \"size\": \"853M\", \"type\": \"erofs\", \"used\": \"853M\"}, {\"dev\": \"/dev/block/dm-10\", \"free\": \"0K\", \"fs\": \"/system_ext\", \"size\": \"664M\", \"type\": \"erofs\", \"used\": \"664M\"}, {\"dev\": \"/dev/block/dm-11\", \"free\": \"0K\", \"fs\": \"/product\", \"size\": \"3G\", \"type\": \"erofs\", \"used\": \"3G\"}, {\"dev\": \"/dev/block/dm-13\", \"free\": \"0K\", \"fs\": \"/vendor\", \"size\": \"743M\", \"type\": \"erofs\", \"used\": \"743M\"}, {\"dev\": \"/dev/block/dm-55\", \"free\": \"62G\", \"fs\": \"/data\", \"size\": \"224G\", \"type\": \"f2fs\", \"used\": \"161G\"}]"],
    ["K7", "470ac8003684594a0702f762bdd25d29"],
    ["K8", "situation_v7_6_4_oaid_a327f13d"],
    ["K800", "15"],
    ["K801", "2"],
    ["K802", "11"],
    ["K803", "15"],
    ["K804", "20"],
    ["K805", "15"],
    ["K850", "321028183"],
    ["K851", "1793774040782"],
    ["K852", "1793774040782"],
    ["K853", "821575236"],
    ["K854", "0"],
    ["K855", "google"],
    ["K90", "3"],
    ["K902", "arm64-v8a"],
    ["K903", "user"],
    ["K904", "MPSS.DE.7.0-CN-3f86abc7ae,MPSS.DE.7.0-CN-3f86abc7ae"],
    ["K906", "36"],
    ["K907", "REL"],
    ["K908", "Android 14"],
    ["K91", "2"],
    ["K92", "true"],
    ["K93", "27"],
    ["K94", "100"],
    ["K95", "0"],
    ["K96", "3685"],
    ["K97", "358"],
    ["K98", "Li-poly"],
    ["user_K443", "5cd6e7a161e146bd"],
    ["user_K443-reas", "oaid_debug: init=ok; detail=initOAIDSDKCert: ok; certPath=com.longfor.supera.cert.pem"],
    ["user_K444", "3f970c12be062f69"],
    ["user_K445", "037b0d6a-0000-4000-8000-00817a57cad2"],
    ["user_K446", "true"],
];

// 机型预设覆盖表用到的字段分组
const BRAND_KEYS = ['K2', 'K6', 'K19', 'K24', 'K331', 'K855', 'K1112', 'K1117', 'K304'];
const MODEL_KEYS = ['K18', 'K1111', 'K303'];
const DEVICE_KEYS = ['K17', 'K20', 'K1110', 'K1113'];
const FP_KEYS = ['K13', 'K1062'];

function profileFields(brand, model, device, build, incremental, brandTag) {
    const f = {};
    for (const k of BRAND_KEYS) f[k] = brand;
    for (const k of MODEL_KEYS) f[k] = model;
    for (const k of DEVICE_KEYS) f[k] = device;
    const fp = brand + '/' + device + '/' + device + ':14/' + build + '/' + incremental + ':user/release-keys';
    for (const k of FP_KEYS) f[k] = fp;
    f.K100 = 'Dalvik/2.1.0 (Linux; U; Android 14; ' + device + ' Build/' + build + ')';
    f.K1142 = 'android-' + brandTag;
    return f;
}

const DEVICE_PROFILES = {
    pixel7: { name: 'Google Pixel 7', brand: 'google', model: 'Pixel 7', fields: {} },
    xiaomi14: {
        name: 'Xiaomi 14',
        brand: 'Xiaomi',
        model: 'Xiaomi 14',
        fields: profileFields('Xiaomi', 'Xiaomi 14', 'houji', 'UKQ1.230804.001', 'V816.0.1.0.UNCCNXM', 'xiaomi'),
    },
    oneplus12: {
        name: 'OnePlus 12',
        brand: 'OnePlus',
        model: 'OnePlus 12',
        fields: profileFields('OnePlus', 'OnePlus 12', 'waffle', 'UKQ1.230716.001', '2412291200', 'oneplus'),
    },
    vivo_x100: {
        name: 'vivo X100',
        brand: 'vivo',
        model: 'vivo X100',
        fields: profileFields('vivo', 'vivo X100', 'V2309A', 'UP1A.231005.007', 'compiler07022220', 'vivo'),
    },
    samsung_s24: {
        name: 'Samsung Galaxy S24',
        brand: 'samsung',
        model: 'SM-S9210',
        fields: profileFields('samsung', 'SM-S9210', 'e1q', 'UP1A.231005.007', 'S9210XXU1AWM9', 'samsung'),
    },
};

const DEFAULT_PROFILE = 'pixel7';
const PROFILE_KEYS = Object.keys(DEVICE_PROFILES);

// 设备消息：1=SDK 版本串 2=顶象版本 3=App 版本号(整数) 4=appKey 5=常量
// 6=常量 7=上一枚令牌 8=常量 9=包名 10=常量
// [字段号, 值, 是否 varint]
const DEVICE_MSG = [
    [1, VER, false],
    [2, '1.30.2', false],
    [3, 321028183, true],
    [4, APPKEY, false],
    [5, 0, true],
    [6, '36', false],
    [7, '6aec8780Zq4dNGOFcPVdCh4moOzSwyE9LZVGC9m3', false], // 协议要求携带上一枚令牌，清空会被判 -10004
    [8, 1, true],
    [9, APP, false],
    [10, 3, true],
];

// ============================================================================
// 三、protobuf wire 编解码
// ============================================================================

function varint(n) {
    const out = [];
    let v = n;
    if (v < 0) v += Math.pow(2, 63);
    while (true) {
        const b = v % 128;
        v = Math.floor(v / 128);
        if (v) out.push(b | 0x80);
        else {
            out.push(b);
            return Buffer.from(out);
        }
    }
}

/** 读 varint：返回 [值, 新下标] */
function readVarint(buf, i) {
    let r = 0;
    let sh = 0;
    while (true) {
        const x = buf[i++];
        r += (x & 0x7f) * Math.pow(2, sh);
        if (!(x & 0x80)) return [r, i];
        sh += 7;
    }
}

const pbStr = (field, value) => {
    const body = Buffer.isBuffer(value) ? value : Buffer.from(String(value), 'utf8');
    return Buffer.concat([varint(field * 8 + 2), varint(body.length), body]);
};

const pbVi = (field, value) => Buffer.concat([varint(field * 8), varint(value)]);

function pbFields(buf) {
    const out = [];
    let i = 0;
    while (i < buf.length) {
        let t;
        [t, i] = readVarint(buf, i);
        const field = Math.floor(t / 8);
        const wt = t & 7;
        let v;
        if (wt === 0) {
            [v, i] = readVarint(buf, i);
            out.push([field, 0, v]);
        } else if (wt === 2) {
            let len;
            [len, i] = readVarint(buf, i);
            out.push([field, 2, buf.slice(i, i + len)]);
            i += len;
        } else if (wt === 5) {
            out.push([field, 5, buf.slice(i, i + 4)]);
            i += 4;
        } else if (wt === 1) {
            out.push([field, 1, buf.slice(i, i + 8)]);
            i += 8;
        } else {
            throw new Error('protobuf wiretype 异常: ' + wt);
        }
    }
    return out;
}

// ============================================================================
// 四、XXTEA（SDK 变体：末尾追加明文长度字）
// ============================================================================

function keyWords(key) {
    const b = Buffer.alloc(16);
    Buffer.from(key, 'utf8').copy(b, 0, 0, 16);
    return [b.readUInt32LE(0), b.readUInt32LE(4), b.readUInt32LE(8), b.readUInt32LE(12)];
}

function encWords(v, k) {
    const n = v.length - 1;
    if (n < 1) return v;
    let rounds = 6 + Math.floor(52 / (n + 1));
    let s = 0;
    let z = v[n];
    while (rounds--) {
        s = (s + DELTA) >>> 0;
        const e = (s >>> 2) & 3;
        for (let p = 0; p < n; p++) {
            const y = v[p + 1];
            let mx = ((((z >>> 5) ^ ((y << 2) >>> 0)) >>> 0) + (((y >>> 3) ^ ((z << 4) >>> 0)) >>> 0)) >>> 0;
            mx = (mx ^ ((((s ^ y) >>> 0) + ((k[(p & 3) ^ e] ^ z) >>> 0)) >>> 0)) >>> 0;
            v[p] = (v[p] + mx) >>> 0;
            z = v[p];
        }
        const y2 = v[0];
        let mx2 = ((((z >>> 5) ^ ((y2 << 2) >>> 0)) >>> 0) + (((y2 >>> 3) ^ ((z << 4) >>> 0)) >>> 0)) >>> 0;
        mx2 = (mx2 ^ ((((s ^ y2) >>> 0) + ((k[(n & 3) ^ e] ^ z) >>> 0)) >>> 0)) >>> 0;
        v[n] = (v[n] + mx2) >>> 0;
        z = v[n];
    }
    return v;
}

function decWords(v, k) {
    const n = v.length - 1;
    if (n < 1) return v;
    const rounds = 6 + Math.floor(52 / (n + 1));
    let s = (rounds * DELTA) >>> 0;
    let y = v[0];
    while (s) {
        const e = (s >>> 2) & 3;
        for (let p = n; p > 0; p--) {
            const z = v[p - 1];
            let mx = ((((z >>> 5) ^ ((y << 2) >>> 0)) >>> 0) + (((y >>> 3) ^ ((z << 4) >>> 0)) >>> 0)) >>> 0;
            mx = (mx ^ ((((s ^ y) >>> 0) + ((k[(p & 3) ^ e] ^ z) >>> 0)) >>> 0)) >>> 0;
            v[p] = (v[p] - mx) >>> 0;
            y = v[p];
        }
        const z2 = v[n];
        let mx2 = ((((z2 >>> 5) ^ ((y << 2) >>> 0)) >>> 0) + (((y >>> 3) ^ ((z2 << 4) >>> 0)) >>> 0)) >>> 0;
        mx2 = (mx2 ^ ((((s ^ y) >>> 0) + ((k[e] ^ z2) >>> 0)) >>> 0)) >>> 0;
        v[0] = (v[0] - mx2) >>> 0;
        y = v[0];
        s = (s - DELTA) >>> 0;
    }
    return v;
}

function wordsFromBuf(buf) {
    const out = [];
    for (let i = 0; i < buf.length; i += 4) out.push(buf.readUInt32LE(i));
    return out;
}

function bufFromWords(words) {
    const b = Buffer.alloc(words.length * 4);
    for (let i = 0; i < words.length; i++) b.writeUInt32LE(words[i], i * 4);
    return b;
}

/** 加密：4 字节对齐补零 + 末尾一个长度字 */
function xxteaEnc(data, key = XKEY) {
    const pad = (4 - (data.length % 4)) % 4;
    const v = wordsFromBuf(Buffer.concat([data, Buffer.alloc(pad)]));
    v.push(data.length);
    encWords(v, keyWords(key));
    return bufFromWords(v);
}

/** 解密：返回 [明文 Buffer, 明文长度] */
function xxteaDec(ct, key = XKEY) {
    const v = wordsFromBuf(ct);
    decWords(v, keyWords(key));
    return [bufFromWords(v), v[v.length - 1]];
}

// ============================================================================
// 五、最小 ZIP 读写（只服务这一个接口）
// ============================================================================

let CRC_TABLE = null;
function crc32(buf) {
    if (!CRC_TABLE) {
        CRC_TABLE = new Int32Array(256);
        for (let n = 0; n < 256; n++) {
            let c = n;
            for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
            CRC_TABLE[n] = c;
        }
    }
    let c = -1;
    for (let i = 0; i < buf.length; i++) c = CRC_TABLE[(c ^ buf[i]) & 0xff] ^ (c >>> 8);
    return (c ^ -1) >>> 0;
}

/** 打一个单文件 zip（deflate），结构与 python zipfile.ZIP_DEFLATED 等价 */
function zipOne(name, data) {
    const nameBuf = Buffer.from(name, 'utf8');
    const comp = zlib.deflateRawSync(data);
    const crc = crc32(data);
    const local = Buffer.alloc(30);
    local.writeUInt32LE(0x04034b50, 0);
    local.writeUInt16LE(20, 4); // 解压所需版本
    local.writeUInt16LE(0, 6); // 无 flag（尺寸直接写头里，服务端 ZipInputStream 读得动）
    local.writeUInt16LE(8, 8); // deflate
    local.writeUInt16LE(0, 10); // 时间
    local.writeUInt16LE(0x21, 12); // 日期（1980-01-01，固定值）
    local.writeUInt32LE(crc, 14);
    local.writeUInt32LE(comp.length, 18);
    local.writeUInt32LE(data.length, 22);
    local.writeUInt16LE(nameBuf.length, 26);
    local.writeUInt16LE(0, 28);

    const central = Buffer.alloc(46);
    central.writeUInt32LE(0x02014b50, 0);
    central.writeUInt16LE(20, 4);
    central.writeUInt16LE(20, 6);
    central.writeUInt16LE(0, 8);
    central.writeUInt16LE(8, 10);
    central.writeUInt16LE(0, 12);
    central.writeUInt16LE(0x21, 14);
    central.writeUInt32LE(crc, 16);
    central.writeUInt32LE(comp.length, 20);
    central.writeUInt32LE(data.length, 24);
    central.writeUInt16LE(nameBuf.length, 28);
    central.writeUInt32LE(0, 30); // extra+comment len 都在 32/34，这里 0
    central.writeUInt32LE(0, 38); // 外部属性
    central.writeUInt32LE(0, 42); // local header 偏移

    const cdBuf = Buffer.concat([central, nameBuf]);
    const eocd = Buffer.alloc(22);
    eocd.writeUInt32LE(0x06054b50, 0);
    eocd.writeUInt16LE(1, 8);
    eocd.writeUInt16LE(1, 10);
    eocd.writeUInt32LE(cdBuf.length, 12);
    eocd.writeUInt32LE(30 + nameBuf.length + comp.length, 16);

    return Buffer.concat([local, nameBuf, comp, cdBuf, eocd]);
}

/** 解一个单文件 zip：走中央目录拿尺寸，不依赖 flag bit3 的 data descriptor */
function unzipOne(payload) {
    let eocd = -1;
    for (let i = payload.length - 22; i >= Math.max(0, payload.length - 65557); i--) {
        if (payload.readUInt32LE(i) === 0x06054b50) {
            eocd = i;
            break;
        }
    }
    if (eocd < 0) throw new Error('zip 响应里找不到中央目录');
    const cdOff = payload.readUInt32LE(eocd + 16);
    if (payload.readUInt32LE(cdOff) !== 0x02014b50) throw new Error('zip 中央目录损坏');
    const method = payload.readUInt16LE(cdOff + 10);
    const compSize = payload.readUInt32LE(cdOff + 20);
    const nameLen = payload.readUInt16LE(cdOff + 28);
    const extraLen = payload.readUInt16LE(cdOff + 30);
    const commentLen = payload.readUInt16LE(cdOff + 32);
    const lho = payload.readUInt32LE(cdOff + 42);
    const lNameLen = payload.readUInt16LE(lho + 26);
    const lExtraLen = payload.readUInt16LE(lho + 28);
    const start = lho + 30 + lNameLen + lExtraLen;
    const body = payload.slice(start, start + compSize);
    void nameLen;
    void extraLen;
    void commentLen;
    return method === 8 ? zlib.inflateRawSync(body) : body;
}

// ============================================================================
// 六、按 salt 派生设备标识（一账号一份指纹的根）
// ============================================================================

function makeStream(saltText) {
    const seed = crypto.createHash('sha256').update('dx-device:' + String(saltText), 'utf8').digest();
    let buf = Buffer.alloc(0);
    let n = 0;
    const take = (len) => {
        while (buf.length < len) {
            const counter = Buffer.from([n & 0xff]);
            buf = Buffer.concat([buf, crypto.createHash('sha256').update(Buffer.concat([seed, counter])).digest()]);
            n++;
        }
        const out = buf.slice(0, len);
        buf = buf.slice(len);
        return out;
    };
    return {
        hexstr: (len) => take(Math.ceil(len / 2)).toString('hex').slice(0, len),
        uuid: () => {
            const b = Buffer.from(take(16));
            b[6] = (b[6] & 0x0f) | 0x40;
            b[8] = (b[8] & 0x3f) | 0x80;
            const h = b.toString('hex');
            return h.slice(0, 8) + '-' + h.slice(8, 12) + '-' + h.slice(12, 16) + '-' + h.slice(16, 20) + '-' + h.slice(20);
        },
    };
}

const UUID_RE = /^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$/;
const HEX_RE = /^[0-9a-fA-F]{8,}$/;

/** 只重写设备标识类字段（UUID / ≥8 位 HEX），数字和结构性字段原样保留 */
function deriveValue(value, stream) {
    if (!stream || !value) return value;
    if (UUID_RE.test(value)) return stream.uuid();
    if (/^[0-9]+$/.test(value)) return value;
    if (HEX_RE.test(value)) return stream.hexstr(value.length);
    return value;
}

// ============================================================================
// 七、拼 seed / 发请求
// ============================================================================

function buildSeed(salt, overrides, ts) {
    const now = ts || Date.now();
    const stream = salt ? makeStream(salt) : null;
    const chunks = [];
    for (const [key, raw] of MAP_ITEMS) {
        let text = key === 'K451' || key === 'K452' ? String(now) : deriveValue(raw, stream);
        if (overrides && Object.prototype.hasOwnProperty.call(overrides, key)) text = overrides[key];
        chunks.push(pbStr(1, Buffer.concat([pbStr(1, key), pbStr(2, String(text))])));
    }
    const devChunks = DEVICE_MSG.map(([f, v, isVarint]) => (isVarint ? pbVi(f, v) : pbStr(f, v)));
    return Buffer.concat([
        pbStr(1, Buffer.concat(devChunks)),
        pbVi(2, 1002),
        pbStr(3, Buffer.concat(chunks)),
    ]);
}

function httpPostBinary(url, body, timeout = 20000) {
    return new Promise((resolve, reject) => {
        const u = new URL(url);
        const req = https.request(
            {
                hostname: u.hostname,
                path: u.pathname + u.search,
                method: 'POST',
                timeout,
                headers: {
                    accept: '*/*',
                    connection: 'keep-alive',
                    'User-Agent': 'Risk-' + VER,
                    'Content-type': 'application/octet-stream',
                    'Content-Length': body.length,
                    'Accept-Encoding': 'gzip',
                },
            },
            (res) => {
                const cs = [];
                res.on('data', (c) => cs.push(c));
                res.on('end', () => {
                    let buf = Buffer.concat(cs);
                    if (String(res.headers['content-encoding'] || '').includes('gzip')) {
                        try {
                            buf = zlib.gunzipSync(buf);
                        } catch (e) {
                            /* 原样 */
                        }
                    }
                    resolve({ status: res.statusCode, buf });
                });
            }
        );
        req.on('timeout', () => req.destroy(new Error('指纹服务请求超时')));
        req.on('error', reject);
        req.write(body);
        req.end();
    });
}

/**
 * 签发一枚设备指纹。
 * @param {object} opt
 * @param {string} opt.salt    派生盐（一般传账号 token，决定「哪台设备」）
 * @param {string} [opt.profile] 机型预设，默认 pixel7
 * @returns {Promise<{ok:boolean, token?:string, code?:number, msg?:string, ms?:number, profile?:string}>}
 */
async function issueDxToken(opt) {
    const o = opt || {};
    const key = String(o.profile || DEFAULT_PROFILE).trim().toLowerCase();
    const preset = DEVICE_PROFILES[key] || DEVICE_PROFILES[DEFAULT_PROFILE];
    const seed = buildSeed(o.salt || '', preset.fields, o.ts);
    const sign = crypto
        .createHash('md5')
        .update(Buffer.concat([Buffer.from(APPKEY, 'utf8'), seed, Buffer.from(APPKEY, 'utf8')]))
        .digest('hex');
    const url = ENDPOINT + '?sign=' + sign + '&appKey=' + APPKEY + '&app=' + encodeURIComponent(APP) + '&version=' + VER;
    const t0 = Date.now();

    let res;
    try {
        res = await httpPostBinary(url, xxteaEnc(zipOne('data', seed)));
    } catch (e) {
        return { ok: false, msg: '网络异常：' + (e && e.message ? e.message : e) };
    }

    let fields;
    try {
        const [plain, len] = xxteaDec(res.buf);
        fields = pbFields(unzipOne(plain.slice(0, len)));
    } catch (e) {
        return {
            ok: false,
            msg: '响应解析失败（HTTP ' + res.status + '，' + res.buf.length + ' 字节）：' + (e && e.message ? e.message : e),
        };
    }

    let code = fields.find((f) => f[0] === 3);
    code = code ? code[2] : null;
    if (code !== null && code >= Math.pow(2, 63)) code -= Math.pow(2, 64);
    const payload = fields.find((f) => f[0] === 2);
    let token = null;
    if (payload && payload[2] && payload[2].length) {
        const inner = pbFields(payload[2]).find((f) => f[0] === 1);
        token = inner ? inner[2].toString('utf8') : null;
    }
    return {
        ok: !!token,
        token: token || '',
        code,
        msg: token ? '' : 'code=' + code,
        ms: Date.now() - t0,
        profile: key in DEVICE_PROFILES ? key : DEFAULT_PROFILE,
    };
}

return {
    issueDxToken,
    PROFILE_KEYS,
    DEVICE_PROFILES,
    DEFAULT_PROFILE,
    // 导出给自检脚本用
    _internals: { buildSeed, xxteaEnc, xxteaDec, zipOne, unzipOne, pbStr, pbVi, pbFields, crc32 },
}

})();
// === 内联模块结束 ===

function loadDxModule() {
    return __DXModule;
}

try {
    const m = loadDxModule();
    DX_PROFILE_KEYS = m.PROFILE_KEYS || DX_PROFILE_KEYS;
} catch (e) {
    if (DEBUG) console.log('      > longhu_dxrisk.js 未加载：' + e.message);
}

/**
 * 取该账号的设备指纹，优先级：环境变量 > 本地缓存 > 现场签发
 * @returns {Promise<object>} { dx, src, msg, fresh }
 */
async function resolveDx(acc, label, dxEnv, dxCache, fresh) {
    if (dxEnv.byName[label]) return { dx: dxEnv.byName[label], src: '环境变量（备注）' };
    if (dxEnv.byIndex[acc._index]) return { dx: dxEnv.byIndex[acc._index], src: '环境变量（按行）' };

    const key = label || maskToken(acc.token);
    const cached = dxCache[key];
    if (cached && cached.dx && !fresh) return { dx: cached.dx, src: '本地缓存 ' + (cached.at || '?') };

    const profile = acc.profile || String(process.env[ENV_DX_PROFILE] || '').trim().toLowerCase() || 'pixel7';
    let mod;
    try {
        mod = loadDxModule();
    } catch (e) {
        return { dx: '', src: '不可用', msg: '找不到 longhu_dxrisk.js（要和主脚本放同一目录）' };
    }
    const r = await mod.issueDxToken({ salt: acc.token, profile: profile });
    if (!r.ok) return { dx: '', src: '签发失败', msg: r.msg || '未知' };

    dxCache[key] = { dx: r.token, profile: r.profile, at: new Date().toISOString().slice(0, 10) };
    return { dx: r.token, src: '现场签发 ' + r.profile, fresh: true };
}

// ============================================================================
// 十一、单账号流程
// ============================================================================

function appMode() {
    const m = String(process.env[ENV_APP] || 'auto').trim().toLowerCase();
    return ['auto', 'manual', 'off'].indexOf(m) >= 0 ? m : 'auto';
}

function statusIcon(s) {
    if (s === 'ok') return '✅';
    if (s === 'already') return '💤';
    if (s === 'risk') return '🛡️';
    if (s === 'dead') return '🔑';
    if (s === 'todo') return '📌';
    if (s === 'skipped') return '⏭';
    return '❌';
}

async function runAccount(acc, i, total, ctx) {
    const label = acc.name || maskToken(acc.token);
    console.log('');
    console.log('  [' + i + '/' + total + '] ' + label + '   token=' + maskToken(acc.token));

    const res = {
        name: acc.name,
        nick: '',
        token: acc.token,
        status: 'fail',
        msg: '',
        refreshed: false,
        expireDays: null,
        growth: null,
        level: '',
        lz: null,
        mini: null,
        app: null,
        dx: '',
        refreshMsg: '',
    };

    // ---- 1. 续期（把有效期滚动重置为 30 天） ----
    const rf = await refreshToken(acc);
    if (rf.ok) {
        res.refreshed = true;
        res.expireDays = THIRTY_DAYS;
        if (rf.changed) {
            console.log('   🔄 续期成功（token 有更新，已换成新值继续跑）');
            console.log('      ⚠️  token 变了，请把 longhu_token 里这一行更新为 ' + rf.token);
            acc.token = rf.token;
            res.token = rf.token;
            res.tokenChanged = true;
        } else {
            console.log('   🔄 续期成功，有效期重置为 ' + THIRTY_DAYS + ' 天（token 未变）');
        }
    } else {
        res.refreshMsg = explain(rf.code, rf.msg);
        console.log('   ⚠️  续期失败：' + res.refreshMsg);
    }

    // ---- 2. 设备指纹 ----
    const dxRes = await resolveDx(acc, label, ctx.dxEnv, ctx.dxCache, ctx.dxFresh);
    res.dx = dxRes.dx;
    if (dxRes.dx) {
        if (dxRes.fresh) ctx.dxDirty = true;
        console.log('   🧩 设备指纹 ' + maskToken(dxRes.dx) + '   来源 ' + dxRes.src);
    } else {
        console.log('   ⚠️  设备指纹缺失：' + (dxRes.msg || '未知原因') + '（签到很可能被风控）');
    }

    // ---- 3. 用户信息（顺便验证 token 是否还活着） ----
    const info = await userInfo(acc);
    if (!info.ok) {
        res.status = 'dead';
        res.msg = explain(info.code, info.msg);
        console.log('   ❌ token 不可用：' + res.msg);
        return res;
    }
    res.nick = info.nick === '珑珠用户' ? '' : info.nick;
    res.growth = info.growth;
    res.level = info.level;
    if (info.phone) res.name = info.phone;
    console.log(
        '   👤 ' + (res.nick || '珑珠用户') + '  ' + (info.phone || '') +
        '   成长值 ' + info.growth + (info.level ? '   等级 ' + info.level : '')
    );

    const bal = await lzBalance(acc);
    if (bal) {
        res.lz = bal.balance;
        console.log('   💰 珑珠 ' + bal.balance + (bal.expiring > 0 ? '（' + bal.expiring + ' 近期过期）' : ''));
    }

    // ---- 4. 小程序入口签到 ----
    const mini = await checkin(acc, res.dx, ACT_MINI, '');
    res.mini = mini;
    res.status = mini.status === 'dead' ? 'dead' : mini.status;
    res.msg = mini.msg;
    if (mini.code) res.code = String(mini.code);
    console.log('   ' + statusIcon(mini.status) + ' 小程序入口：' + mini.msg);

    // ---- 5. APP 入口签到 ----
    if (ctx.appMode === 'off') {
        res.app = { status: 'skipped', msg: 'APP 入口已关闭（longhu_app=off）' };
        console.log('   ⏭  APP 入口：已关闭');
    } else if (mini.status === 'risk') {
        // 第一个入口就被拦，第二个入口打过去只会再加一次风控命中，没有任何收益
        res.app = { status: 'skipped', msg: '前一入口已被拦，跳过以减少风控命中' };
        console.log('   ⏭  APP 入口：前一入口已被拦，跳过（不再加风控分）');
    } else if (ctx.appMode === 'manual') {
        const st = await signState(acc, res.dx, ACT_APP);
        if (st.state === true) {
            res.app = { status: 'already', msg: 'APP 入口今日已签到' };
            console.log('   💤 APP 入口：今日已签到（manual 模式）');
        } else if (st.state === false) {
            res.app = { status: 'todo', msg: 'APP 入口未签到，需在 App 内手动点一下' };
            console.log('   📌 APP 入口：未签到（manual 模式，需手动）');
        } else {
            res.app = { status: 'todo', msg: 'APP 入口状态未知，需在 App 内确认' };
            console.log('   📌 APP 入口：状态查不到（manual 模式）');
        }
    } else if (!res.dx) {
        res.app = { status: 'todo', msg: 'APP 入口缺设备指纹，已跳过' };
        console.log('   ⏭  APP 入口：缺指纹，跳过');
    } else {
        const app = await checkin(acc, res.dx, ACT_APP, 'APP ');
        res.app = app;
        console.log('   ' + statusIcon(app.status) + ' APP 入口：' + app.msg);
        if (app.status === 'dead' && res.status !== 'dead') res.status = 'dead';
    }

    // 主入口失败但 APP 入口成功时，整体按成功算（成长值确实到账了）
    if (res.status !== 'ok' && res.status !== 'already' && res.app && res.app.status === 'ok') {
        res.status = 'ok';
        res.msg = res.app.msg;
    }

    return res;
}

// ============================================================================
// 十二、推送
// ============================================================================

function detectPushChannels() {
    const e = process.env;
    const found = [];
    if (e.QYWX_AM) found.push('企业微信应用');
    if (e.QYWX_KEY || e.QYWX_BOT_KEY) found.push('企业微信机器人');
    if (e.PUSH_PLUS_TOKEN) found.push('PushPlus');
    if (e.BARK || e.BARK_PUSH) found.push('Bark');
    if (e.SCKEY || e.SERVERCHAN_SENDKEY) found.push('Server酱');
    if (e.DD_BOT_TOKEN) found.push('钉钉机器人');
    if (e.TG_BOT_TOKEN && e.TG_CHAT_ID) found.push('Telegram');
    return found;
}

// ---- 推送排版用的小件（跟联通脚本保持同一套观感）----

const NUM_CIRCLE = ['①', '②', '③', '④', '⑤', '⑥', '⑦', '⑧', '⑨', '⑩'];
const PUSH_BADGE = { ok: '✅', already: '💤', risk: '🛡', dead: '🔑', fail: '❌', skipped: '⏭' };
const ENTRY_BADGE = { ok: '✅', already: '💤', risk: '🛡', dead: '🔑', fail: '❌', skipped: '⏭', unknown: '·' };

/** 一行最多这么宽（半角计），超过手机（企业微信/微信）就会自己乱折，所以要主动折 */
const PUSH_W = 42;
/** 汇总那行用更窄的宽度，保证断在语义边界上 */
const PUSH_W_SUM = 40;

const pad2 = (n) => String(n).length < 2 ? '0' + n : String(n);
const stampOf = (d) => pad2(d.getMonth() + 1) + '-' + pad2(d.getDate()) + ' ' + pad2(d.getHours()) + ':' + pad2(d.getMinutes());

/** 按显示宽度截断（中文算 2），尾部加省略号 */
function ellip(s, width) {
    const t = String(s === null || s === undefined ? '' : s).replace(/\s+/g, ' ').trim();
    if (strWidth(t) <= width) return t;
    let out = '';
    let w = 0;
    for (const ch of t) {
        const cw = strWidth(ch);
        if (w + cw > width - 2) break;
        out += ch;
        w += cw;
    }
    return out.replace(/[\s·,，、:：+\-]+$/, '') + '…';
}

/**
 * 按段折行：段与段之间用 " · " 连，一行放不下就在段的边界断，续行缩进。
 * 只按段断，不切字，所以绝不会把「成长值10」劈成两半。
 */
function wrapSegs(segs, width, indent) {
    const pad = new Array((indent || 0) + 1).join(' ');
    const limit = (width || PUSH_W) - (indent || 0); // 缩进占的宽度要算进去
    const list = segs.filter((x) => x);
    const out = [];
    let cur = '';
    for (const seg of list) {
        const join = cur ? ' · ' + seg : seg;
        if (cur && strWidth(cur + join) > limit) {
            out.push(cur);
            cur = seg;
        } else {
            cur += join;
        }
    }
    if (cur) out.push(cur);
    if (!out.length) return [];
    // 续行缩进
    return out.map((ln, i) => (i === 0 ? pad : pad) + ln);
}

/** 账号级状态词（手机上一眼能读懂的那种） */
function statusWord(r) {
    if (r.status === 'ok') return '签到成功';
    if (r.status === 'already') return '今日已签';
    if (r.status === 'risk') return '被风控';
    if (r.status === 'dead') return '登录失效';
    return '执行异常';
}

/** 单入口的短标记：小程序+5 / APP✓ / 小程序💤 / APP🛡 */
function entryBit(name, entry) {
    if (!entry) return '';
    if (entry.status === 'ok') {
        const gain = Number(entry.reward || 0) > 0 ? '+' + entry.reward : '';
        return name + gain + (gain ? '' : '✓');
    }
    return name + (ENTRY_BADGE[entry.status] || ENTRY_BADGE.unknown);
}

/** 失败原因压成一句短的（详细建议交给「要处理的」区块） */
function shortReason(r) {
    if (r.status === 'dead') return 'token 过期，需重新取';
    if (r.status === 'risk') return '被风控（缺人机验证）';
    const t = String(r.msg || '未知原因').replace(/^[^：:]*[：:]/, '');
    const cut = t.split(/[，,。；;]/)[0];
    return ellip(cut || t, 22);
}

/** 被拦时到底该干什么：两个码是两回事 */
function riskHintOf(r) {
    const codes = [];
    if (r.mini && r.mini.code) codes.push(String(r.mini.code));
    if (r.app && r.app.code) codes.push(String(r.app.code));
    if (r.code) codes.push(String(r.code));
    if (codes.indexOf('801810') >= 0 && codes.every((c) => c === '801810')) return '限流，等几小时再跑';
    return '官方页手动签一次（要滑块）';
}

/** 本次实际跑到的入口数（一个号两个入口，这是龙湖的特点） */
function entryStats(results) {
    let done = 0;
    let total = 0;
    for (const r of results) {
        for (const e of [r.mini, r.app]) {
            if (!e || e.status === 'skipped') continue;
            total += 1;
            if (e.status === 'ok' || e.status === 'already') done += 1;
        }
    }
    return { done: done, total: total };
}

/** 一个账号的一行摘要（紧凑版用） */
function accountBits(r) {
    const bits = [];
    const mini = entryBit('小程序', r.mini);
    const app = entryBit('APP', r.app);
    if (mini) bits.push(mini);
    if (app) bits.push(app);
    if (r.status === 'ok' || r.status === 'already') {
        if (r.growth !== null && r.growth !== undefined) bits.push('成长值' + r.growth);
        if (r.level) bits.push(r.level);
        if (r.lz !== null && r.lz !== undefined && Number(r.lz) > 0) bits.push('珑珠' + r.lz);
        if (r.refreshed) bits.push('🔄' + (r.expireDays || 30) + '天');
        else if (r.refreshMsg) bits.push('⚠️续期失败');
    } else {
        bits.push(shortReason(r));
    }
    return bits.join(' · ');
}

function countBy(results) {
    const c = { ok: 0, already: 0, risk: 0, dead: 0, fail: 0 };
    for (const r of results) if (c[r.status] !== undefined) c[r.status] += 1;
    return c;
}

function pushTotals(results) {
    let grow = 0;
    let tasks = 0;
    let lz = 0;
    for (const r of results) {
        if (r.mini) grow += Number(r.mini.reward || 0);
        if (r.app) grow += Number(r.app.reward || 0);
        if (r.status === 'ok') tasks += 1;
        if (r.lz !== null && r.lz !== undefined) lz += Number(r.lz) || 0;
    }
    return { grow: grow, tasks: tasks, lz: lz };
}

/** 需要人处理时的建议：一行一个动作，手机上不折行 */
function actionLines(results) {
    const out = [];
    const add = (icon, who, hint) => {
        const one = '   ' + icon + ' ' + who + ' → ' + hint;
        if (strWidth(one) <= PUSH_W) {
            out.push(one);
        } else {
            out.push('   ' + icon + ' ' + who);
            out.push('      → ' + hint);
        }
    };
    for (const r of results) {
        const who = r.name || maskToken(r.token);
        if (r.status === 'dead') add('🔑', who, '重取 token（exe）');
        else if (r.status === 'risk') add('🛡', who, riskHintOf(r));
        else if ((r.mini && r.mini.status === 'risk') || (r.app && r.app.status === 'risk')) add('🛡', who, riskHintOf(r));
        else if (r.status === 'fail') add('❌', who, ellip(r.msg || '未知原因', 20));
    }
    return out;
}

// ---- 紧凑版（默认）：一条消息看完今天的结果 ----

function buildPushTextSimple(results, meta) {
    meta = meta || {};
    const c = countBy(results);
    const t = pushTotals(results);
    const es = entryStats(results);
    const normal = c.ok + c.already;

    const L = [];
    L.push('🏬 龙湖天街签到 · ' + stampOf(new Date()));

    // 汇总：本次收益 / 入口 / 正常数 / 耗时（太长就折成两排）
    const sumSegs = [];
    if (t.grow > 0) sumSegs.push('本次 +' + t.grow + ' 成长值');
    if (es.total) sumSegs.push('入口 ' + es.done + '/' + es.total);
    sumSegs.push('正常 ' + normal + '/' + results.length);
    if (t.lz > 0) sumSegs.push('珑珠 ' + t.lz);
    if (meta.secs) sumSegs.push('耗时 ' + Math.round(meta.secs) + 's');
    wrapSegs(sumSegs, PUSH_W_SUM, 3).forEach((ln, i) => {
        L.push(i === 0 ? '🎁 ' + ln.trim() : ln.trim().length ? '   ' + ln.trim() : '');
    });

    // 每个号两排：第一排「谁 + 什么状态」，第二排「两个入口 + 资产 + 续期」
    if (results.length) {
        L.push('');
        results.forEach((r, i) => {
            const num = NUM_CIRCLE[i] || i + 1 + '.';
            const who = r.name || maskToken(r.token);
            L.push(num + ' ' + who + ' ' + statusWord(r) + ' ' + (PUSH_BADGE[r.status] || ''));

            const segs = [];
            const entries = [];
            if (r.mini) entries.push(entryBit('小程序', r.mini));
            if (r.app) entries.push(entryBit('APP', r.app));
            if (entries.length) segs.push(entries.join(' '));

            if (r.status === 'ok' || r.status === 'already' || r.status === 'risk') {
                const asset = [];
                if (r.growth !== null && r.growth !== undefined) asset.push('成长值' + r.growth);
                if (r.level) asset.push(r.level);
                if (asset.length) segs.push(asset.join(' '));
                if (r.lz !== null && r.lz !== undefined && Number(r.lz) > 0) segs.push('珑珠' + r.lz);
                if (r.refreshed) segs.push('🔄' + (r.expireDays || 30) + '天');
                else if (r.refreshMsg) segs.push('⚠️续期失败');
            } else {
                segs.push(shortReason(r));
            }
            for (const ln of wrapSegs(segs, PUSH_W, 3)) L.push(ln);
        });
    }

    // 要处理的：放在状态数之前，让人先看到动作
    const acts = actionLines(results);
    if (acts.length) {
        L.push('');
        L.push('💡 要处理的：');
        for (const ln of acts) L.push(ln);
    }

    // 状态数固定压在最底下
    L.push('');
    const cntSegs = [
        '✅' + c.ok + ' 成功',
        '💤' + c.already + ' 已签',
        '🛡' + c.risk + ' 风控',
        '🔑' + c.dead + ' 失效',
        '❌' + c.fail + ' 异常',
    ];
    L.push(cntSegs.slice(0, 3).join(' · '));
    L.push(cntSegs.slice(3).join(' · '));
    return L.join('\n');
}

// ---- 明细版（longhu_push_style=full）：每号一段，排错用 ----

function buildPushTextFull(results, meta) {
    meta = meta || {};
    const c = countBy(results);
    const t = pushTotals(results);
    const normal = c.ok + c.already;
    const sep = '────────────────────';
    const d = new Date();

    const L = [];
    L.push('🏬 龙湖天街 · 每日签到 + token 续期');
    L.push(
        d.getFullYear() + '-' + pad2(d.getMonth() + 1) + '-' + pad2(d.getDate()) + ' ' +
        pad2(d.getHours()) + ':' + pad2(d.getMinutes()) + ':' + pad2(d.getSeconds()) +
        (meta.secs ? ' · 耗时 ' + Math.round(meta.secs) + 's' : '')
    );
    L.push(sep);

    results.forEach((r, i) => {
        const stat =
            r.status === 'ok' ? '签到成功' :
            r.status === 'already' ? '今日已签' :
            r.status === 'risk' ? '被风控' :
            r.status === 'dead' ? '登录失效' : '执行异常';
        L.push('【' + (i + 1) + '】' + (r.name || maskToken(r.token)) + '  ' + stat + '  ' + (PUSH_BADGE[r.status] || ''));

        const l1 = [];
        if (r.mini) l1.push(entryBit('小程序', r.mini));
        if (r.app) l1.push(entryBit('APP', r.app));
        if (l1.length) L.push('    入口 ' + l1.join(' · '));

        const l2 = [];
        if (r.growth !== null && r.growth !== undefined) l2.push('成长值 ' + r.growth);
        if (r.level) l2.push(r.level);
        if (r.lz !== null && r.lz !== undefined) l2.push('珑珠 ' + r.lz);
        if (r.refreshed) l2.push('续期 ' + (r.expireDays || 30) + ' 天');
        else if (r.refreshMsg) l2.push('续期失败：' + ellip(r.refreshMsg, 26));
        if (l2.length) L.push('    ' + l2.join(' · '));

        const l3 = [];
        if (r.dx) l3.push('指纹 ' + maskToken(r.dx));
        if (r.nick) l3.push('昵称 ' + r.nick);
        if (l3.length) L.push('    ' + l3.join(' · '));

        if (r.status !== 'ok' && r.status !== 'already' && r.msg) L.push('    原因：' + ellip(r.msg, 60));
        if (i < results.length - 1) L.push('');
    });

    L.push(sep);
    // 明细版也把「状态数」压到最底下，跟紧凑版保持一致
    const tail = [];
    const esFull = entryStats(results);
    if (t.grow > 0) tail.push('合计 +' + t.grow + ' 成长值');
    if (esFull.total) tail.push('入口 ' + esFull.done + '/' + esFull.total);
    if (t.lz > 0) tail.push('珑珠 ' + t.lz);
    tail.push('正常 ' + normal + '/' + results.length);
    wrapSegs(tail, PUSH_W, 0).forEach((ln) => L.push(ln.trim()));

    const acts = actionLines(results);
    if (acts.length) {
        L.push('');
        L.push('💡 要处理的：');
        for (const ln of acts) L.push(ln);
    }

    L.push('');
    const cntFull = [
        '✅' + c.ok + ' 成功',
        '💤' + c.already + ' 已签',
        '🛡' + c.risk + ' 风控',
        '🔑' + c.dead + ' 失效',
        '❌' + c.fail + ' 异常',
    ];
    L.push(cntFull.slice(0, 3).join(' · '));
    L.push(cntFull.slice(3).join(' · '));
    L.push('');
    L.push('— 由 longhu_signin.js 生成');
    return L.join('\n');
}

// ---- 主入口：按 longhu_push_style 选版式 ----

function buildPushText(results, meta) {
    const style = String(process.env[ENV_PUSH_STYLE] || 'simple').trim().toLowerCase();
    if (style === 'full' || style === 'verbose' || style === 'detail') return buildPushTextFull(results, meta);
    return buildPushTextSimple(results, meta);
}

/** 通知标题：一眼看到「几个号正常 / 拿了多少」 */
function buildPushTitle(results, meta) {
    meta = meta || {};
    const c = countBy(results);
    const t = pushTotals(results);
    const normal = c.ok + c.already;
    const style = String(process.env[ENV_PUSH_STYLE] || 'simple').trim().toLowerCase();
    const isFull = style === 'full' || style === 'verbose' || style === 'detail';

    const parts = [normal + '/' + results.length];
    if (t.grow > 0) parts.push('+' + t.grow + '成长值');
    else if (c.already === results.length) parts.push('今日已签');
    if (c.dead + c.fail > 0) parts.push(normal === 0 ? '❌需处理' : '⚠️');
    else if (c.risk > 0) parts.push('🛡风控');
    return '龙湖天街' + (isFull ? '签到 ' : ' ') + parts.join(' · ');
}

async function push(results, meta) {
    meta = meta || {};
    const mode = String(process.env[ENV_PUSH] === undefined ? 'on' : process.env[ENV_PUSH]).trim().toLowerCase();
    const title = buildPushTitle(results, meta);
    const text = scrubPhones(buildPushText(results, meta));

    if (mode === 'dry' || mode === 'print') {
        console.log('');
        console.log('📮 推送内容预览（dry，未发送）：');
        console.log('');
        console.log('【标题】' + scrubPhones(title));
        console.log('【正文】');
        console.log(text);
        console.log('');
        return;
    }
    if (!flag(ENV_PUSH, 'on') || !flag(ENV_TY_PUSH, 'on')) return;

    // 优先用青龙自带 sendNotify.js
    const notifyPath = resolveFile('sendNotify.js');
    if (fs.existsSync(notifyPath)) {
        try {
            const mod = require(notifyPath);
            const sendNotify = mod.sendNotify || mod.default || mod;
            if (typeof sendNotify === 'function') {
                await sendNotify(title, text);
                console.log('');
                console.log('📮 推送完成：sendNotify.js（' + notifyPath + '）');
                return;
            }
        } catch (e) {
            if (DEBUG) console.log('      > sendNotify.js 不可用：' + e.message);
        }
    }

    // 兜底：内置渠道
    const clip = (s, max) => {
        const m = max || 2000;
        if (Buffer.byteLength(s, 'utf8') <= m) return s;
        let out = '';
        for (const ch of s) {
            if (Buffer.byteLength(out + ch, 'utf8') > m - 20) break;
            out += ch;
        }
        return out + '\n…（内容过长已截断）';
    };
    const e = process.env;
    const done = [];
    const errors = [];

    if (e.QYWX_AM) {
        try {
            const seg = String(e.QYWX_AM).split(',');
            const corpId = seg[0];
            const secret = seg[1];
            const touser = seg[2] || '@all';
            const agentId = seg[3];
            const tk = JSON.parse(
                (await request({
                    url: 'https://qyapi.weixin.qq.com/cgi-bin/gettoken?corpid=' + corpId + '&corpsecret=' + secret,
                })).text
            );
            if (!tk.access_token) throw new Error(tk.errmsg || '取 token 失败');
            const j = JSON.parse(
                (await request({
                    url: 'https://qyapi.weixin.qq.com/cgi-bin/message/send?access_token=' + tk.access_token,
                    data: { touser: touser, msgtype: 'text', agentid: agentId, text: { content: clip(text) } },
                })).text
            );
            if (j.errcode === 0) done.push('企业微信应用');
            else throw new Error(j.errmsg || '错误码 ' + j.errcode);
        } catch (err) {
            errors.push('企业微信应用 -> ' + err.message);
        }
    }

    if (e.QYWX_KEY || e.QYWX_BOT_KEY) {
        try {
            const key = e.QYWX_KEY || e.QYWX_BOT_KEY;
            const j = JSON.parse(
                (await request({
                    url: 'https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=' + key,
                    data: { msgtype: 'text', text: { content: clip(text) } },
                })).text
            );
            if (j.errcode === 0) done.push('企业微信机器人');
            else throw new Error(j.errmsg || '错误码 ' + j.errcode);
        } catch (err) {
            errors.push('企业微信机器人 -> ' + err.message);
        }
    }

    if (e.PUSH_PLUS_TOKEN) {
        try {
            const j = JSON.parse(
                (await request({
                    url: 'https://www.pushplus.plus/send',
                    data: { token: e.PUSH_PLUS_TOKEN, title: title, content: clip(text), template: 'txt' },
                })).text
            );
            if (j.code === 200) done.push('PushPlus');
            else throw new Error(j.msg || '错误码 ' + j.code);
        } catch (err) {
            errors.push('PushPlus -> ' + err.message);
        }
    }

    if (e.BARK || e.BARK_PUSH) {
        try {
            const bark = String(e.BARK || e.BARK_PUSH).replace(/\/+$/, '');
            const url =
                bark.indexOf('://') >= 0
                    ? bark + '/' + encodeURIComponent(title) + '/' + encodeURIComponent(clip(text, 400))
                    : bark;
            const j = JSON.parse((await request({ url: url })).text);
            if (j.code === 200) done.push('Bark');
            else throw new Error(j.message || '错误码 ' + j.code);
        } catch (err) {
            errors.push('Bark -> ' + err.message);
        }
    }

    if (e.SCKEY || e.SERVERCHAN_SENDKEY) {
        try {
            const key = e.SCKEY || e.SERVERCHAN_SENDKEY;
            const j = JSON.parse(
                (await request({
                    url: 'https://sctapi.ftqq.com/' + key + '.send',
                    data: { title: title, desp: clip(text) },
                })).text
            );
            if (j.code === 0) done.push('Server酱');
            else throw new Error(j.message || '错误码 ' + j.code);
        } catch (err) {
            errors.push('Server酱 -> ' + err.message);
        }
    }

    if (e.DD_BOT_TOKEN) {
        try {
            const url =
                String(e.DD_BOT_TOKEN).indexOf('http') === 0
                    ? e.DD_BOT_TOKEN
                    : 'https://oapi.dingtalk.com/robot/send?access_token=' + e.DD_BOT_TOKEN;
            const j = JSON.parse(
                (await request({ url: url, data: { msgtype: 'text', text: { content: clip(text) } } })).text
            );
            if (j.errcode === 0) done.push('钉钉机器人');
            else throw new Error(j.errmsg || '错误码 ' + j.errcode);
        } catch (err) {
            errors.push('钉钉机器人 -> ' + err.message);
        }
    }

    if (e.TG_BOT_TOKEN && e.TG_CHAT_ID) {
        try {
            const j = JSON.parse(
                (await request({
                    url: 'https://api.telegram.org/bot' + e.TG_BOT_TOKEN + '/sendMessage',
                    data: { chat_id: e.TG_CHAT_ID, text: clip(text), disable_web_page_preview: true },
                })).text
            );
            if (j.ok) done.push('Telegram');
            else throw new Error(j.description || '发送失败');
        } catch (err) {
            errors.push('Telegram -> ' + err.message);
        }
    }

    if (done.length) console.log('\n📮 推送完成：' + done.join('、'));
    if (errors.length) {
        console.log('');
        for (const x of errors) console.log('   ⚠️  ' + x);
    }
    if (!done.length && !errors.length) console.log('\n📮 未配置推送渠道，跳过');
}

// ============================================================================
// 十三、主流程
// ============================================================================

function printConfigGuide() {
    section('❌ 未配置账号');
    console.log('   青龙 → 环境变量 → 新建：');
    console.log('');
    console.log('     名称：' + ENV_TOKEN);
    console.log('     值  ：a1b2c3d4e5f6a7b8c9d0e1f2a3b4c5d6');
    console.log('');
    console.log('   多个账号换行写，可以带备注和机型：');
    console.log('');
    console.log('     主号#a1b2c3d4e5f6a7b8c9d0e1f2a3b4c5d6#pixel7');
    console.log('     小号#b1c2d3e4f5a6b7c8d9e0f1a2b3c4d5e6#xiaomi14');
    console.log('');
    console.log('   机型可选：' + DX_PROFILE_KEYS.join(' / '));
    console.log('');
    console.log('   这个 token 怎么拿：');
    console.log('     手机 App / 微信小程序进龙湖会员中心，抓一个发往');
    console.log('     gw2c-hw-open.longfor.com 的请求，取请求头里的');
    console.log('     X-LF-UserToken（或 lmToken / token），32 位十六进制。');
    console.log('');
    console.log('   抓到填一次就行，之后脚本每天自动续期 30 天，不用再抓。');
    console.log('');
}

async function main() {
    const t0 = Date.now();
    const accounts = parseAccounts();
    const dxEnv = parseDxEnv();
    const dxCache = loadDxCache();
    const dxFresh = flag(ENV_DX_FRESH, 'off');
    const mode = appMode();

    console.log('');
    console.log('  ' + line(54));
    console.log('    🏬 龙湖天街 · 每日签到 + token 续期   v1.0');
    console.log('  ' + line(54));

    if (!accounts.length) {
        printConfigGuide();
        return;
    }

    const delayCfg = String(process.env[ENV_DELAY] || '5-15');
    const dp = delayCfg.split('-').map(Number);
    const dMin = isFinite(dp[0]) ? dp[0] : 5;
    const dMax = isFinite(dp[1]) ? dp[1] : dMin + 10;

    const channels = detectPushChannels();
    const dxEnvCount = Object.keys(dxEnv.byName).length + dxEnv.byIndex.length;

    console.log('');
    console.log('   📋 账号 ' + accounts.length + ' 个 · 间隔 ' + dMin + '-' + dMax + ' 秒');
    console.log('   📮 推送 ' + (channels.length ? channels.join('、') : '未配置（静默）'));
    console.log(
        '   🧩 指纹 ' + (dxEnvCount ? '环境变量优先' : '自动签发（缓存 ' + Object.keys(dxCache).length + ' 份）') +
        (dxFresh ? ' · 强制重签' : '')
    );
    console.log('   📱 APP 入口 ' + mode);
    console.log('   📝 推送版式 ' + String(process.env[ENV_PUSH_STYLE] || 'simple') + (String(process.env[ENV_PUSH_STYLE] || '').toLowerCase() === 'full' ? '（明细）' : '（紧凑）'));

    accounts.forEach((a, i) => {
        a._index = i;
    });

    const ctx = { dxEnv: dxEnv, dxCache: dxCache, dxFresh: dxFresh, appMode: mode, dxDirty: false };
    const results = [];
    for (let i = 0; i < accounts.length; i++) {
        try {
            results.push(await runAccount(accounts[i], i + 1, accounts.length, ctx));
        } catch (e) {
            const acc = accounts[i];
            console.log('   ❌ 异常：' + (e && e.message ? e.message : e));
            results.push({
                name: acc.name,
                nick: '',
                token: acc.token,
                status: 'fail',
                msg: '异常：' + (e && e.message ? e.message : e),
                growth: null,
                level: '',
                lz: null,
                mini: null,
                app: null,
            });
        }
        if (i < accounts.length - 1) await sleep(rand(dMin * 1000, dMax * 1000));
    }

    if (ctx.dxDirty) saveDxCache(dxCache);

    const ok = results.filter((r) => r.status === 'ok').length;
    const already = results.filter((r) => r.status === 'already').length;
    const dead = results.filter((r) => r.status === 'dead').length;
    const risk = results.filter((r) => r.status === 'risk').length;
    const fail = results.filter((r) => r.status === 'fail').length;

    console.log('');
    console.log('  ' + line(54));
    console.log('    📊 ✅ ' + ok + ' 成功 · 💤 ' + already + ' 已签 · 🛡️ ' + risk + ' 风控 · 🔑 ' + dead + ' 失效 · ❌ ' + fail + ' 失败');
    console.log('  ' + line(54));

    if (dead) {
        console.log('');
        console.log('   🔑 有账号 token 失效，处理办法：');
        console.log('      1. 手机 App / 小程序重新进一次会员中心，抓 X-LF-UserToken；');
        console.log('      2. 更新青龙变量 ' + ENV_TOKEN + ' 里对应的那一行；');
        console.log('      3. token 有效期 30 天且滑动续期，连续停机超 30 天才会过期。');
    }
    if (risk) {
        console.log('');
        console.log('   🛡️ 签到被拦（文案会骗成「网络故障」，实际是要求人机验证）：');
        console.log('      801810  = 限流，等几个小时再来，重试无用；');
        console.log('      8040012 / 8040016 = 要滑块。本脚本拿不到 captchaToken，');
        console.log('      需在官方页面手动签一次，把当天签上（之后当天脚本会判「已签」）。');
        console.log('      反复换指纹无效 —— 已实测：换指纹、换机型、去头都不改变错误码。');
    }

    const changed = results.filter((r) => r.tokenChanged);
    if (changed.length) {
        console.log('');
        console.log('   🔄 以下账号续期后 token 变了，请更新 ' + ENV_TOKEN + '：');
        for (const r of changed) console.log('      ' + accountLabel(r) + ' -> ' + r.token);
    }

    await push(results, { startedAt: t0, secs: (Date.now() - t0) / 1000 });
    console.log('');
}

main().catch((e) => {
    console.log('脚本异常：' + (e && e.stack ? e.stack : e));
    process.exit(1);
});
