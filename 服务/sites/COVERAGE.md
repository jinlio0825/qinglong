# 脚本接口台账（事实核对表）

> 用途：核对每个站点的脚本**实际调用了哪些接口**，
> 避免用「活动词」粗匹配造成的误判。
> 生成：`python _cover.py`

| 站点 | 声明活动数 | 脚本实际调用的接口 |
|---|---:|---|
| Epic免费游戏 | 1 | `/home`<br>`/freeGamesPromotions`<br>`/zh-CN/p` |
| WPS任务中心 | 4 | `/sign_in/v1/encrypt/key`<br>`/sign_in/v1/sign_in`<br>`/activity-rubik/activity/component_action`<br>`/rubik2/portal` |
| WPS天天领福利 | 5 | `/dce/exec/api/market/activity`<br>`/activity-rubik/activity/page_info`<br>`/activity-rubik/activity/component_action` |
| vx健达福利社 | 4 | `/kinder/interaction/signin/record/create`<br>`/lottery/v1/record/create`<br>`/scrm/member/point/get`<br>`/boss/boss` |
| vx日清体验馆 | 4 | `/store-cart/add`<br>`/activity-center/luck-draw/initiate`<br>`/gw-shop/app/v1` |
| vx海天美味馆 | 5 | `/sign/activity/sign`<br>`/lucky/task/getLoginOpporturnity`<br>`/members/points/current`<br>`/buyer-api` |
| 七彩虹 | 6 | `/api/User/DecryptPhoneNumber`<br>`/api/User/RefreshLoginTime`<br>`/api/User/GetUserInfo`<br>`/api/User/IsSign`<br>`/api/User/Sign`<br>`/api/User/SignDays` |
| 中国电信 | 10 | `/vapi/vue_stat/sendMessage`<br>`/hapi/en/api`<br>`/jt-sign/ssoHomLogin`<br>`/jt-sign/paradise/getParadiseInfo`<br>`/jt-sign/webSign/sign`<br>`/jt-sign/api/home/userCoinInfo`<br>`/jt-sign/webSign/continueSignDays`<br>`/jt-sign/webSign/homepage`<br>`/jt-sign/webSign/polymerize`<br>`/jt-sign/paradise/openMsg`<br>`/jt-sign/paradise/food`<br>`/gateway/golden/api/queryInfo`<br>`/gateway/golden/api/queryTurnTable`<br>`/gateway/golden/api/lottery` |
| 中国联通 | 14 | `/9j/4AAQSkZJRgABAQEAYABgAAD/2wBDAP`<br>`////////////////////////////////////////////////////wgALCAABAAEBAREA/8QA`<br>`/mobile/show/queryUserTotalScore/v1`<br>`/mobile/availableIntegral/queryUserEarnedToday/v1`<br>`/mobile/show/bj2205/v2/Y`<br>`/bill/date/queryIntegral/v1`<br>`/mobile/exchange/exchangeNew/v2`<br>`/mobile/availableIntegral/availablePointsDoTask/v1`<br>`/mobile/show/bj3034/v1`<br>`/myOrder/api/queryCouponsNum/v1`<br>`/activity/checkActivityStatus`<br>`/activity/user/levelProgress`<br>`/activity/poster/list`<br>`/wohome/open/v1/ai/moveFile2Person` |
| 九号出行 | 2 | `/portal/api/user-sign/v2/sign`<br>`/portal/api/user-sign/v2/status` |
| 什么值得买 | 9 | `/user`<br>`/user/exp/ajax_log`<br>`/user/exp`<br>`/robot/token`<br>`/checkin`<br>`/checkin/all_reward` |
| 华润通999答题 | 2 | `/base-data/v1/api/gadgets` |
| 华润通Ole | 2 | `/vgdt-fea-app-member/front_api/member_sign`<br>`/vgdt_app_api/v1`<br>`/wx6c61aaeba1551439/93/page-frame` |
| 华润通微信版 | 2 | `/api/points/saveQuestionSignin` |
| 南方航空 | 3 | `/marketing-tools/sign/getSignCalendar` |
| 同程旅行 | 8 | `/index/signIndex`<br>`/task/start`<br>`/task/finish`<br>`/task/receive`<br>`/welfarecenter` |
| 名创优品 | 5 | `/wxapp/getCode`<br>`/wx/code`<br>`/api/activity/signInTask/award/receive`<br>`/wechat/login`<br>`/task-manage-platform` |
| 吾爱破解 | 5 | `/api/52pojie` |
| 嘉立创 | 5 | `/api/appPlatform/center/setting/selectPersonalInfo`<br>`/api/activity/sign/getCurrentUserSignInConfig`<br>`/api/activity/sign/receiveVoucher` |
| 夸克网盘 | 4 | `/currency/v1/queryBalance`<br>`/lottery/v1/batchDraw`<br>`/1/clouddrive/act/growth/reward`<br>`/Cp0204/quark-auto-save`<br>`/1/clouddrive/capacity/growth/info`<br>`/1/clouddrive/capacity/growth/sign` |
| 奈雪的茶 | 2 | `/user/base-userinfo`<br>`/user/sign/records`<br>`/user/sign/save` |
| 小牛电动 | 3 | `/community/api/posts/comments`<br>`/community/api/group/city/recommend_list`<br>`/community/api/posts/shares`<br>`/community/api/user/follow/create`<br>`/community/api/user/profile`<br>`/v5/points/index`<br>`/v3/api/oauth2/token` |
| 小黑盒 | 4 | `/task/sign_v3/sign`<br>`/task/list_v2`<br>`/hkey` |
| 得物森林 | 4 | `/hacking-tree/v1/user/target/info`<br>`/hacking-tree/v1/user/bubble/list`<br>`/hacking-tree/v1/user/bubble/receive`<br>`/hacking-tree/v1/task/list`<br>`/hacking-tree/v1/task/finish`<br>`/hacking-tree/v1/user/water` |
| 微信读书 | 6 | `/weekly/exchange` |
| 极氪 | 5 | `/zeekrlife-mp-val/toc/v1/zgreen/center`<br>`/zeekrlife-mp-val/v1/walkData/initDayWalkData`<br>`/zeekrlife-mp-val/v1/carEnergy/getUncollectedBallsPageNew`<br>`/zeekrlife-mp-val/v1/carEnergy/collectedAllEnergy`<br>`/zeekrlife-mp-val/v1/carEnergy/collectIntegralZeekrBalls` |
| 林里 | 2 | `/account-center/oauth/mini-app-login`<br>`/cmk-center/sign`<br>`/wxapp/getCode`<br>`/wx/code`<br>`/userSignStatistics`<br>`/takePartInSign`<br>`/web` |
| 森空岛 | 3 | `/user/oauth2/v2/grant`<br>`/web/v1/user/auth/generate_cred_by_code`<br>`/api/v1/game/player/binding`<br>`/api/v1/game/attendance`<br>`/web/v1/game/endfield/attendance` |
| 海澜之家 | 6 | `/server/api/authorized-login`<br>`/server/api/day-list`<br>`/server/api/day-sign`<br>`/server/api/user/get-today-water`<br>`/server/api/task/receive-task-water` |
| 滴滴 | 10 | `/ut/welfare/api/action/dailySign`<br>`/ut/welfare/api/home/getBubble`<br>`/ut/welfare/api/action/clickBubble`<br>`/ut/welfare/api/home/getTaskList/v3`<br>`/ut/welfare/api/action/receiveTask/v2`<br>`/ut/welfare/api/action/taskReward`<br>`/ut/welfare/api/action/taskProgressReward`<br>`/ut/welfare/api/action/coupon/bind`<br>`/ut/welfare/api/home/divideData`<br>`/ut/welfare/api/action/joinDivide`<br>`/ut/welfare/api/action/divideReward`<br>`/ut/janitor/api/action/sign/do`<br>`/ut/janitor/api/action/coupon/bind`<br>`/ut/janitor/api/action/coupon/skyfall` |
| 爱奇艺 | 4 | `/vipgrowth/query`<br>`/shake-api/lottery`<br>`/level-right/receive`<br>`/aggregate/3`<br>`/lotto/giveTimes`<br>`/lotto/lottery` |
| 移动云盘 | 11 | `/jsp/cn/garden`<br>`/jsp/cn/garden/wap/index`<br>`/user/auth/refreshToken`<br>`/market/msgPushOn/task/status`<br>`/shareweb`<br>`/hcy/file/create`<br>`/hcy/file/list`<br>`/hcy/recyclebin/batchTrash`<br>`/orchestration/personalCloud-rebuild/outlink/v1`<br>`/aiTools`<br>`/api/image/aiRecognize`<br>`/api/outer/assistant/chat/v2/add`<br>`/advertapi/adv-config/adv-config/AdInfoFilter/getAdInfos`<br>`/orchestration/auth-rebuild/token/v1` |
| 统一茄皇的家-第五期 | 4 | `/api/web/open/tomato/login`<br>`/api/web/member/tomato/home`<br>`/api/web/member/tomato/tasks`<br>`/api/web/member/tomato/tasks/complete`<br>`/api/web/member/tomato/friends`<br>`/api/web/member/tomato/friends/steal`<br>`/api/web/member/tomato/energy/use` |
| 美团 | 5 | `/gundam/sign`<br>`/gundam/gundamGrabV3`<br>`/weapp/v1/wlwc/dinnersignin/sign`<br>`/invite/getsharecard`<br>`/invite/fetchcoupon`<br>`/cfeplay/playcenter/batchgrabred/drawlottery` |
| 美的会员 | 4 | `/next/mucuserinfo/getmucuserinfo`<br>`/my/score/create_daily_score`<br>`/my/muc/get_growth_status` |
| 联想 | 2 | `/member-hp-task-center/v1/task/getUserTaskList`<br>`/member-hp-task-center/v1/task/checkIn`<br>`/app` |
| 金典 | 2 | `/gateway/api/member/sign/status`<br>`/gateway/api/member/daily/sign`<br>`/gateway/api/auth/account/user/info` |
| 雀巢 | 5 | `/openapi/member/api/User/GetUserInfo`<br>`/openapi/activityservice/api/task/getlist`<br>`/openapi/activityservice/api/task/add`<br>`/openapi/pointsservice/api/Points/getuserbalance` |
| 霸王茶姬 | 3 | `/web/catering/integral/sign/detail`<br>`/web/catering/integral/sign/signIn` |
| 顺丰速运 | 9 | `/up-member/newPoints`<br>`/wechat-act/weixin/activity/sfnewactivity`<br>`/mcs-mimp/share/app/shareRedirect`<br>`/mcs-mimp/share/app/activityRedirect`<br>`/cx-app-member/member/app/user/universalSign`<br>`/mcs-mimp`<br>`/mcs-mimp/commonPost`<br>`/mcs-mimp/commonRoutePost/memberEs/taskRecord/finishTask` |
| 顾家家居 | 6 | `/club-server/api/user/info`<br>`/integral-server/scenePoint/scene/point`<br>`/club-server/applet/waterfall/newWaterfall`<br>`/club-server/front/postOrder/like`<br>`/club-server/front/postOrder/collect`<br>`/club-server/front/postOrder/share`<br>`/club-server/front/member/likeSendPoint` |
| 香蕉视频 | 5 | `/login`<br>`/ucp/index`<br>`/ucp/task/sign` |
| 鸿星尔克 | 3 | `/gic-wx-app` |
| 麦当劳 | 4 | `/mcp-servers/mcd-mcp` |
| 龙湖天街 | 7 | `/lmarketing-task-api-mvc-prod/openapi/task/v1/signature/clock`<br>`/lmarketing-task-api-mvc-prod/openapi/task/v1/lottery/sign`<br>`/lmarketing-task-api-mvc-prod/openapi/task/v1/lottery/luck`<br>`/riyuehu-miniapp-prod/service/ryh/user/info` |
