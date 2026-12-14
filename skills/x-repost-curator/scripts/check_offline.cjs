#!/usr/bin/env node
'use strict';
const { realpathSync, statSync } = require('node:fs');
const { pathToFileURL } = require('node:url');
const assert = require('node:assert/strict');
const sizes = [{width:1360, height:880}, {width:375, height:780}];

// Runs inside the browser. No media bytes cross the Playwright connection.
async function inspectMedia({kind, index, card, tab}) {
  const check = (ok, msg) => { if (!ok) throw Error(msg); };
  const until = async (predicate, message) => {
    const end = performance.now() + 10000;
    while (!predicate()) {
      check(performance.now() < end, message);
      await new Promise(r => setTimeout(r, 30));
    }
  };
  const item = data.items[index], root = card
    ? document.querySelectorAll('article')[index] : document.querySelector('.stage');
  const target = root?.querySelector({video:'video', image:'img', demo:'iframe'}[kind]);
  check(target && target.src.startsWith('blob:'), '未显示本地媒体');
  const expected = card ? item.media.find(m=>m.kind==='video')?.src : item.media[tab]?.src || item.cover;
  check(target.src===mediaURL(expected), '未切换到指定资源');
  check(target.clientWidth && target.clientHeight, '媒体尺寸为空');
  if (kind === 'image') {
    await target.decode();
    check(target.naturalWidth, '图片解码失败');
    return 0;
  }
  if (kind === 'demo') {
    check(target.sandbox.contains('allow-scripts') && !target.sandbox.contains('allow-same-origin'), '演示隔离设置不符');
    return 0;
  }
  const v = target;
  check(v.controls && v.playsInline, '播放器缺少原生控制或行内播放');
  v.muted = true;
  const play = () => v.play().catch(() => {});
  play();
  await until(() => v.error || (v.videoWidth && v.currentTime > 0), '视频未实际开始播放');
  check(!v.error && Number.isFinite(v.duration), '视频无法解码');
  v.pause();
  if (card) return 0;
  const entries = item.media[tab].chapters || [];
  const buttons = document.querySelectorAll('.view .pills:last-child button');
  check(buttons.length === entries.length, '时间点数量不符');
  for (const [i,[seconds]] of entries.entries()) {
    check(seconds >= 0 && seconds < v.duration, '时间点超出片长');
    buttons[i].click();
    await until(() => v.error || (!v.seeking && v.readyState >= 2), '时间点跳转超时');
    check(!v.error && Math.abs(v.currentTime-seconds) < .5, '跳转位置不符');
    v.pause();
  }
  return entries.length;
}

async function checkWidth(page, scope) {
  const bad = await page.evaluate(async sel => {
    await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
    const root = document.querySelector(sel);
    if (!root || root.scrollWidth > root.clientWidth+2) return sel;
    for (const el of root.querySelectorAll('article,button,select,input,.stage,.notes,iframe,video,pre')) {
      const r = el.getBoundingClientRect();
      if (r.left < -2 || r.right > innerWidth+2) return el.tagName+' '+Math.round(r.left)+'…'+Math.round(r.right)+' / '+innerWidth;
    }
    return '';
  }, scope);
  assert(!bad, '横向溢出或元素缺失 '+bad);
}

async function audit(page) {
  const items = await page.evaluate(() => data.items.map(item => ({
    id:item.id, title:item.title, kinds:item.media.length ? item.media.map(m=>m.kind) : item.cover ? ['image'] : []
  })));
  assert(items.length, '画廊为空');
  const search = page.locator('#search'), cards = page.locator('article');
  for (const size of sizes) {
    await page.setViewportSize(size);
    assert.equal(await cards.count(), items.length, '首页条目数不符');
    await checkWidth(page, 'html');
    await search.fill('xrc-no-match-'+Date.now());
    assert.equal(await cards.count(), 0, '搜索未排除无关条目');
    await search.fill(items[0].title);
    assert(await cards.count() > 0, '搜索未找到已有作品');
    await search.fill('');
  }
  // The packer deduplicates blobs. Revoke each video after its last use, including aliases.
  const release = await page.evaluate(()=>{
    if (typeof files==='undefined' || typeof decoded==='undefined') return [];
    const last = new Map(), result = data.items.map(()=>[]);
    data.items.forEach((item,index)=>{
      for (const m of item.media) if(m.kind==='video' && files[m.src]) last.set(files[m.src][0],index);
    });
    last.forEach((index,id)=>result[index].push(id));
    return result;
  });
  let chapters = 0, photos = 0, videos = 0, demos = 0;
  for (const [index,item] of items.entries()) {
    try {
      const card = cards.nth(index);
      const button = card.locator('[data-open]');
      assert.equal(await button.getAttribute('data-open'), item.id, '卡片条目不符');
      await card.scrollIntoViewIfNeeded();
      await page.evaluate(async i => {
        const item = data.items[i];
        for (const path of new Set([item.cover, ...item.media.map(m => m.poster)].filter(Boolean))) {
          const img = new Image();
          const src = mediaURL(path);
          if (!src.startsWith('blob:')) throw Error('封面不是本地资源');
          img.src = src;
          await img.decode();
        }
      },index);
      if (item.kinds.includes('video')) {
        await card.locator('.thumb button').click();
        await page.evaluate(inspectMedia, {kind:'video',index,card:true});
        // Detach the checked player in the isolated browser so paused decoders don't accumulate.
        await card.locator('video').evaluate(v=>{v.removeAttribute('src');v.load();});
      }
      await button.click();
      assert.equal(await page.locator('dialog[open] #work').textContent(), item.title, '弹窗条目不符');
      for (const [tab,kind] of item.kinds.entries()) {
        if (item.kinds.length > 1) await page.locator('.view .pills').first().locator('button').nth(tab).click();
        chapters += await page.evaluate(inspectMedia, {kind,index,tab});
        if (kind === 'video') videos++;
        else if (kind === 'image') photos++;
        else if (kind === 'demo') demos++;
        for (const size of sizes) {
          await page.setViewportSize(size);
          await checkWidth(page,'#detail');
          if (kind === 'demo') {
            const demo = page.frameLocator('.stage iframe');
            await demo.locator('body > *').first().waitFor({state:'attached'});
            const [width,available] = await demo.locator('body').evaluate(async el => {
              await document.fonts.ready;
              await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
              return [document.documentElement.scrollWidth, innerWidth];
            });
            assert(width<=available+2, '演示横向溢出 '+width+' / '+available);
          }
        }
      }
      if (!item.kinds.length) {
        for (const size of sizes) {
          await page.setViewportSize(size);
          await checkWidth(page,'#detail');
        }
      }
      await page.locator('#close').click();
      assert.equal(await page.locator('dialog[open]').count(), 0, '详情未关闭');
      if (release[index]?.length) await page.evaluate(ids=>{
        for (const id of ids) if(decoded.has(id)) URL.revokeObjectURL(decoded.get(id));
      }, release[index]);
    } catch (e) {
      throw Error('第 '+(index+1)+' 项 '+item.title+' · '+e.message);
    }
  }
  return items.length+' 项，图片 '+photos+'，视频 '+videos+'，时间点 '+chapters+'，互动演示 '+demos;
}

async function run() {
  const path = process.argv[2];
  assert(path && process.argv.length===3 && !/^(?:[\\/]{2}|[a-z]+:\/{2})/i.test(path),
    '用法 node scripts/check_offline.cjs PATH.html');
  const file = realpathSync(path);
  assert(statSync(file).isFile() && /\.html?$/i.test(file), '请输入本机 HTML 文件');
  const url = pathToFileURL(file).href;
  const {chromium} = require('playwright');
  const browser = await chromium.launch({executablePath:process.env.CHROMIUM_PATH || undefined});
  try {
    const context = await browser.newContext({offline:true, serviceWorkers:'block', acceptDownloads:false});
    const errors = new Set();
    await context.route('**/*', route => {
      const src = route.request().url();
      if (src===url || /^(blob|data):/.test(src)) return route.continue();
      errors.add('已阻止外部请求');
      return route.abort();
    });
    const page = await context.newPage();
    page.setDefaultTimeout(10000);
    page.on('pageerror',e=>errors.add(e.message.slice(0,200)));
    page.on('popup',popup=>{errors.add('出现额外窗口'); popup.close().catch(()=>{});});
    await page.goto(url,{waitUntil:'domcontentloaded',timeout:180000});
    const result = await audit(page);
    assert(!errors.size,[...errors].join(' / '));
    console.log('离线检查通过，桌面和手机两种宽度，'+result);
  } finally {
    await browser.close();
  }
}
run().catch(e=>{console.error('离线检查失败，'+e.message.slice(0,1200));process.exitCode=1;});
