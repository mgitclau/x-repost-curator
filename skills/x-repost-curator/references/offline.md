# 验收离线画廊

在 Skill 根目录运行。检查对象应为自己生成且信任的本机 HTML 文件。先准备好 Node.js、Playwright 和 Chromium。缺少依赖时，可在联网环境完成一次安装。下面的命令保留其他版本的浏览器缓存。

```sh
npm install --no-save --ignore-scripts playwright
PLAYWRIGHT_SKIP_BROWSER_GC=1 npx playwright install chromium --only-shell
```

已有浏览器时，可将环境变量 `CHROMIUM_PATH` 指向本机 Chrome 或 Chromium 可执行文件。未设置时使用 Playwright 配套的 Chromium。

```sh
node scripts/check_offline.cjs "PATH.html"
```

将 PATH.html 换成实际文件路径。脚本在独立的断网浏览器中检查桌面和手机宽度、搜索、卡片与详情、横向溢出、媒体切换、图片解码和演示加载。它会静音播放视频，逐个跳转时间点。视频在浏览器内逐项处理，原文件保持不变。

成功时输出各类媒体数量。失败时显示问题并返回非零退出码。若视频无法解码，可用支持该编码的本机 Chrome 复测。检查不访问来源链接，也不判断画面美感、提示词质量或出处是否准确。
