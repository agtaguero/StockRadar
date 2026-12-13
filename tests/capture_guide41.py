"""Optional print illustrations. Only isolated demo data and a fresh, offline live library."""

import os

from desktop_kit import offline_libraries, run

STEPS = r"""
const page=async(k,params={})=>{
 RadarUI.navigate(k,params);await delay(380);
 if(q('main .studio'))await ready(k);
 await until(()=>visible().trim().length>4,'read '+k);
};
const capture=async i=>{q('main').scrollTop=0;await shot(String(i).padStart(2,'0'))};
const screen=async(i,k,p={})=>{await page(k,p);await capture(i)};
await until(()=>!RadarUI.state().jobs.length);
await capture(1);
await click('[data-a=mode]');await capture(2);
await click('[data-a=switch][data-v=live]');
await until(()=>RadarUI.live()&&!q('#shell').inert);
await capture(3);await until(()=>!RadarUI.state().jobs.length);
await click('[data-a=mode]');await click('[data-a=switch][data-v=demo]');
await until(()=>!RadarUI.live()&&!q('#shell').inert);
await screen(4,'cockpit35',{tab:'before'});
await screen(5,'manual41',{chapter:0});
await page('market');await click('main [data-code]');await until(()=>q('#chart canvas'));
await delay(250);await capture(6);RadarUI.closeModal();
await screen(7,'mood');await screen(8,'funds28');await screen(9,'finance28');
await screen(10,'facts41');
await page('calendar38');await act('example');await act('tab','month');await capture(11);
await screen(12,'assets25');
await screen(13,'multi');await screen(14,'rules21');await screen(15,'formula26');
await screen(16,'sweep');await screen(17,'radar');await screen(18,'focus34',{tab:'config'});
await screen(19,'wallet');await screen(20,'plan19');
await page('account37');await act('sample');await capture(21);
enter('confirm',true);await submit('confirm');
await screen(22,'profile40');
await screen(23,'paper16');await screen(24,'stress24');await screen(25,'review20');
await page('forward36');await until(()=>visible().includes('正收益占比'));await capture(26);
await screen(27,'study22');await screen(28,'lab16');await screen(29,'joint30');
await page('replay32');await until(()=>q('[data-r32=run]'));await click('[data-r32=run]');
await until(()=>q('#r32Detail'));await capture(30);
await page('rights33');await act('show',0);await capture(31);
await page('lab39');enter('period','5');await submit('run');
await until(()=>visible().includes('日末权益'));await capture(32);
await screen(33,'ai29');await screen(34,'model29');
await screen(35,'center17');await screen(36,'quality30');await screen(37,'ledger32');
await screen(38,'collector41');await screen(39,'tools');await screen(40,'vault41');
await screen(41,'vault41',{tab:'backup'});await screen(42,'vault41',{tab:'check'});
await click('[data-a=finder35]');await until(()=>q('#find35'));field('#find35','提醒');await capture(43);
"""

if __name__ == "__main__":
    if not os.environ.get("SR_SHOTS"):
        raise SystemExit("请指定用于保存截图的 SR_SHOTS 目录")
    run("guide", STEPS, prepare=offline_libraries, timeout=220000)
