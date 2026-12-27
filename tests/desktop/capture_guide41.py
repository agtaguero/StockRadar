"""Print illustrations with an isolated desktop, offline demo and synthetic archives."""

import json
import os
from unittest.mock import patch

from radar.ai import audit as audit50
from radar.ai import transport as transport29
from radar.app import manual as manual41
from radar.app.core import Core
from radar.market import data_center as center17
from radar.market import quotes as feeds
from tests.support.desktop_kit import run
from tests.support.sample44 import END, prepare
from tests.unit.test_repeat50 import simulate

STEPS = r"""
const page=async(k,params={})=>{
 RadarUI.navigate(k,params);await delay(380);
 if(q('main .studio'))await ready(k);
 await until(()=>visible().trim().length>4,'read '+k);
};
const seen=new Set(), capture=async(title,anchor=null)=>{
 const i=titles.indexOf(title)+1;
 check(i>0,'unknown chapter '+title);
 check(!seen.has(i),'duplicate shot '+i);seen.add(i);
 if(anchor)anchor.scrollIntoView({block:'start'});else q('main').scrollTop=0;
 await delay(150);await shot(String(i).padStart(2,'0'));
};
const screen=async(i,k,p={})=>{await page(k,p);await capture(i)};
await until(()=>!RadarUI.state().jobs.length);
await until(()=>visible().includes('上证指数'));
await capture('第一次打开');
await click('[data-a=finder35]');await until(()=>q('#find35'));await capture('查找功能与定制工作台');RadarUI.closeModal();
await click('[data-a=mode]');await capture('第一次使用联网行情');
await click('[data-a=switch][data-v=live]');
await until(()=>RadarUI.live()&&!q('#shell').inert);
await capture('周末和节假日查看上次收盘');await until(()=>!RadarUI.state().jobs.length);
await page('cloud50');await act('study');
await until(()=>visible().includes('同组 4 轮'));
await capture('同方案对照与复用参数',q('#c50-body'));
await screen('单股断报和送达记录','focus34',{tab:'delivery'});await screen('阅读 20 日质量报告','focus34',{tab:'quality'});
await click('[data-a=mode]');await click('[data-a=switch][data-v=demo]');
await until(()=>!RadarUI.live()&&!q('#shell').inert);
await page('coverage52');enter('warmup',10);await submit('check');
await until(()=>visible().includes('末日可用'));await capture('历史数据体检');
await page('factor53');await submit('scan53');
await until(()=>q('[data-do=why53]'));await capture('多因子策略库');
await screen('我的策略和专业设置','strategy54');
await page('lab55');await act('kind55','sample');await submit('prepare55');
await until(()=>q('[data-submit=start55]'));await capture('AI 历史操盘');
await submit('start55');await until(()=>q('[data-do=audit55]'));
await screen('同场对照','arena56');await screen('机器学习与组合','learn57');
await screen('沪深行情与自选跟踪','market50');
await screen('个股资料与分项更新','profile50',{code:'600519',kind:'trend'});
await screen('收盘复盘与自动更新','review50');
await page('ideas50');await until(()=>all('.ideas65 .w50-pick').length===15);await capture('每日推荐与不同持有周期');
await act('open64','short');await until(()=>q('form[data-submit=start64]'));
await submit('start64');await until(()=>q('.reading64')&&!q('[data-do=stop64]'),'offline result');
check(visible().includes('示例数据')&&q('.results64').innerText.includes('历史表现'),'demo only');
await capture('怎样读推荐成绩单');
await act('return64');
await screen('云端 AI 操盘与五日报告','cloud50');
const opts=q('main [name="batch"]').closest('details');
opts.open=true;
await capture('初选范围、复查频率与模型费用',opts);
await act('example');
await until(()=>q('.c50-example-day')&&visible().includes('人工预设'));
await act('exampleDay','4');
const scene=q('.c50-example-day');scene.querySelector('details').open=true;
await capture('核对模型理由与模拟成交',scene);
await capture('如何评价五日盈亏和最大回撤',q('[data-path50]').closest('section'));
await act('leaveExample');
await screen('交易驾驶舱与每天的顺序','cockpit35',{tab:'before'});
await screen('用户手册与快捷键','manual41',{chapter:0});
await page('market');await click('main [data-code]');await until(()=>q('#chart canvas'));
await delay(250);await capture('行情中心和个股图表');RadarUI.closeModal();
await screen('市场情绪和情绪周期','mood');await screen('板块与资金流向','funds28');await screen('基本面分析与历史档案','finance28');
await screen('证券沿革与历史成分','facts41');
await page('calendar38');await act('example');await act('tab','month');await capture('公告、新闻和风险日历');
await screen('ETF 与北交所','assets25');
await screen('经典选股、多策略选股','multi');await screen('条件选股与自然语言选股','rules21');await screen('策略工坊、参数优化与策略提醒','formula26');
await screen('盘后扫描和信号档案','sweep');await screen('自选、监测雷达和盘中异动','radar');await screen('重点监测与手机推送','focus34',{tab:'config'});
await screen('如何区分各类账户','wallet');await screen('计划与风控','plan19');
await page('account37');await act('sample');await capture('导入券商交割单');
enter('confirm',true);await submit('confirm');
await screen('净值与交易画像','profile40');
await page('habits59');await submit('calc59');await capture('交易行为复盘');
await page('challenge59');await submit('prepare59');
await until(()=>q('[data-submit=advance59]'));await capture('实验对照练习');
await page('replay23');await click('[data-rp23=source][data-val=random]');
await click('#rpSetup .primary');await until(()=>q('#rpChart'));await capture('模拟交易与盲盘训练');
await click('[data-rp23=hold]');await click('[data-rp23=finish]');await click('[data-rp23=confirm]');
await page('quant47');await submit('preview');await act('start');
await until(()=>q('#quant47View .q47-hero'));await delay(330);await capture('AI 自动交易与五日复盘');
await screen('压力测试','stress24');await screen('复盘助手和交易日志','review20');
await page('forward36');await until(()=>visible().includes('正收益占比'));await capture('推荐复盘与推荐跟踪');
await screen('信号检验与策略研究','study22');await screen('策略回测、方案对比与样本外验证','lab16');await screen('联合回测','joint30');
await page('replay32');await until(()=>q('[data-r32=run]'));await click('[data-r32=run]');
await until(()=>q('#r32Detail'));await capture('历史池回测与逐日依据');
await page('rights33');await act('show',0);await capture('分红、送转和复权');
await page('lab39');enter('period','5');await submit('run');
await until(()=>visible().includes('日末权益'));await capture('分钟回测');
await screen('AI 报告与证据核查','ai29');await screen('本地与云端模型','model29');
await click('[data-m29=provider][data-id=chatgpt]');
await until(()=>q('[data-m29=plan-login]'));
await capture('连接 ChatGPT 订阅');
await page('home');
RadarUI.Guide51.research();
await until(()=>q('#r662question')?.offsetHeight);
await click('[data-r662=exercise]');await until(()=>q('[data-r662=start]'));
await click('[data-r662=start]');await until(()=>q('#r662summary .r662-cite'));
await capture('让模型自主研究');
await click('[data-r662=clear]');
await click('[data-g51=min]');
await screen('日常与偏好设置','settings');
await screen('数据中心和行情增强','center17');await screen('数据状态和覆盖日历','quality30');await screen('股票池与日线版本','ledger32');
await screen('自动更新与后台记录','schedule31');await screen('数据管理、本机备份和恢复','tools');
await screen('运行与换机','runtime60');await act('tab60','sync');await capture('两台电脑间选择性同步');
await screen('密码、锁定与加密','vault41');
await screen('跨电脑迁移和自定义备份目录','vault41',{tab:'backup'});await page('vault41',{tab:'check'});
q('#vault41View details').open=true;
q('#vault41View [data-do="update41"]').closest('section').scrollIntoView({block:'start'});
await click('#openUpdate46');
await until(()=>q('#update46[open] [data-update46=check]'));
await capture('版本更新、升级与诊断',q('#update46'));
await click('#update46 [data-update46=close]');
await click('[data-a=finder35]');await until(()=>q('#find35'));field('#find35','提醒');
await until(()=>q('#results35').innerText.includes('自定义策略提醒')&&!q('#results35').innerText.includes('我的自选'));
await delay(420);await capture('找不到页面、没有候选或没有提醒');
check(seen.size===titles.length,'missing illustration '+seen.size);
"""


def setup(folder):
    prepare(folder)
    core = Core(folder)
    try:
        core.switch("live")
        db = core.db.connection
        center17.write(db, "review50", dict(enabled=False, network=False))
        audit50.setup(db)
        for day in ("02", "09", "16", "23"):
            audit50.save(db, simulate("2026-03-" + day, early=day == "16", wait=day == "09"))
        core.switch("demo")
    finally:
        core.db.close()


if __name__ == "__main__":
    if not os.environ.get("SR_SHOTS"):
        raise SystemExit("请指定用于保存截图的 SR_SHOTS 目录")
    with (
        patch("radar.base.timing.now", return_value=END),
        patch.object(feeds, "get_text", side_effect=AssertionError("network")) as feed,
        patch.object(transport29, "chat", side_effect=AssertionError("cloud")) as chat,
        patch.object(transport29, "request", side_effect=AssertionError("plan")) as plan,
        patch("urllib.request.urlopen", side_effect=AssertionError("network")) as request,
    ):
        titles = [chapter["title"] for chapter in manual41.guide()["chapters"]]
        run(
            "guide",
            f"const titles={json.dumps(titles)};" + STEPS,
            prepare=setup,
            configure=lambda win: win.updater.timer.stop(),
            timeout=240000,
        )
        assert not (feed.called or request.called or chat.called or plan.called), "guide must remain offline"
