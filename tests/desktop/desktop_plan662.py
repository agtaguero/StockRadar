"""Subscription settings and separate consents using a loopback and synthetic OAuth server."""

from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from radar.ai import chatgpt_account as access662
from radar.ai import chatgpt_proxy as route662
from radar.ai import chatgpt_responses as responses662
from tests.support.desktop_kit import offline_libraries, run
from tests.support.planfixture662 import CATALOG, Issuer, Routes, callback, http, stream, tokens

SCRIPT = r"""
check(RadarUI.live(),'live library');
const m=k=>click('[data-m29="'+k+'"]');
const plan=()=>click('[data-m29=provider][data-id=chatgpt]');
RadarUI.navigate('model29');
await until(()=>q('#m29-model'));
await plan();
const secure=()=>{
  check(!q('#m29-key')&&!q('#m29-auth'),'API credentials visible');
  check(!/fixture-|client_test_662|urn:uuid:|invalid.test/.test(document.body.innerHTML),'private information in page');
  for(const el of all('.m29-columns,.m29-settings,.plan662-box,.m29-side,.m29-test')){
    check(el.scrollWidth<=el.clientWidth+2,'model overflow '+el.className);
  }
};
await until(()=>q('[data-m29=plan-login]'));
secure();
await shot('signin');
check(!q('#m29-network').open&&!q('#m29-network-proxy').checked,'proxy enabled without choice');
await click('#m29-network summary');
await click('#m29-network-proxy');
check(q('#m29-network-name').innerText==='系统代理','wrong route label');
await m('plan-check');
await until(()=>q('#m29-network-note')?.innerText.includes('未配置'),'missing proxy');
check(q('#m29-network-proxy').checked&&!q('#m29-model'),'proxy failure fell back');
await click('#m29-network-proxy');
check(!q('#m29-network-note'),'old network failure');
await m('plan-check');
await until(()=>q('.plan662-box').innerText.includes('直连可读取'),'public network check');
check(!q('#m29-model')&&q('#m29-network').open,'public check granted capability');
secure();
await shot('network');
await click('#m29-network summary');
await m('plan-login');
await until(()=>q('.plan662-dialog[open]'),'welcome');
await shot('welcome');
await click('.plan662-dialog .primary');
await until(()=>q('#m29-model')?.options.length===2);
secure();
check(!q('#m29-enabled').checked,'sign-in alone must not infer');
await click('#m29-enabled');await m('save');
await until(()=>q('[data-m29=preview]')&&!q('[data-m29=preview]').disabled);
await m('preview');await until(()=>q('[data-m29=confirm]'),'preview ready');
check(visible().includes('v1/responses'),'wrong connection target');
await m('confirm');
await until(()=>q('#m29-status')?.innerText.includes('收到文本回答'),'connection reply');
secure();await shot('enabled');
await m('research');await until(()=>q('#r662question')?.offsetHeight&&q('#r662model').innerText.includes('ChatGPT'));
check(!(await RadarUI.call('agent662')).task,'model activation started research');
await click('[data-g51=min]');
await click('[data-plan-usage]');
await open('lab55',{kind:'cloud'});
enter('provider','chatgpt');
await until(()=>q('[data-submit=profile55] select[name=model]'));
check(!q('input[type=password]'),'history shows key');
enter('consent',true);
await submit('profile55');
await until(()=>q('[data-do=forget55]'));
check(!q('[name=rateIn]')&&!q('[name=rateOut]'),'rate required');
await shot('history');
await open('arena56');
check(q('[name=chooseA]')&&!q('[name=inA]'),'shared history seat');
await act('p56','models');await act('slot55','B');
enter('provider','chatgpt');
enter('model','other-sample');
enter('consent',true);await submit('profile55');
check(visible().includes('other-sample'),'seat B');
const cloud=await RadarUI.call('model29',{purpose:'cloud50'});
check(!cloud.enabled&&!cloud.ready,'cloud inherited authority');
RadarUI.navigate('model29',{from:'cloud50',provider:'chatgpt'});
await until(()=>q('#m29-model')?.options?.length===2);
secure();await click('#m29-enabled');await m('save');
await until(()=>q('#m29-check [data-m29=back]'));
await m('back');await ready('cloud50');
check(visible().includes('ChatGPT')&&!q('main [name=outputLimit]'),'plan settings');
check(!q('[data-submit=consent]'),'auto-started cloud');
await shot('paper');
await submit('preview');
await until(()=>q('[data-submit=consent]'),'paper preview');
check(!q('.c50-cost')&&visible().includes('套餐'),'price display');
await shot('paper-preview');
await act('cancel');
RadarUI.navigate('model29');
await until(()=>q('[data-m29=plan-logout]'));
await m('plan-logout');await click('.plan662-dialog .danger');
await until(()=>q('[data-m29=plan-login]')&&visible().includes('已断开'),'disconnect');
secure();
const paper=await RadarUI.call('model29',{purpose:'cloud50'}),lab=await RadarUI.call('experiment55');
check(!paper.enabled&&!paper.ready&&!Object.keys(lab.profiles).length,'incomplete revocation');
check(!(await RadarUI.call('model29')).enabled,'research still enabled');
await shot('disconnected');
"""


def prepare(home):
    offline_libraries(home)
    (home / "mode").write_text("live")


if __name__ == "__main__":
    issuer = Issuer()
    routes = Routes()
    seen, callbacks = [], []
    routes.replies.append(http(issuer.keys))

    def browser(url):
        if url == responses662.USAGE:
            seen.append("usage")
            return
        assert url.startswith(responses662.AUTHORIZE + "?")
        nonce = parse_qs(urlsplit(url).query)["nonce"][0]
        routes.replies.extend(
            [
                http(tokens(id_token=issuer.sign(nonce))),
                http(issuer.keys),
                http(CATALOG),
                http(stream()),
                http(b""),
            ]
        )
        callbacks.append(pool.submit(callback, url))

    with (
        ThreadPoolExecutor() as pool,
        routes.stub(),
        patch.object(route662, "getproxies", return_value={}),
        patch.object(access662, "_open", side_effect=browser),
        patch("radar.market.quotes.urlopen", side_effect=AssertionError("network")),
        patch("radar.ai.transport.chat", side_effect=AssertionError("API call")) as api,
    ):
        run("plan662", SCRIPT, prepare)
        assert len(callbacks) == 1 and callbacks[0].result()
        assert seen == ["usage"]
        assert len(routes.sent) == 6 and not routes.replies
        assert routes.packet(0)[1][0] == "GET /.well-known/jwks.json HTTP/1.1"
        api.assert_not_called()
