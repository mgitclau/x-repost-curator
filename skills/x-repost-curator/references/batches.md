# 批次、续查与离线构建

从 Skill 文件夹运行。Python 3.9+，时区使用系统 IANA 数据。所有文件写在独立工作目录，示例用环境变量 `LIB` 表示这个目录。脚本不会登录、抓取或向外发送数据。原始材料与入选库分开保存。

## 建第一批

将下面的虚构数据保存为工作目录内的 `page-01.json`。帖子编号必须用字符串。简短的证据应能指出在哪个账号的哪一屏或哪一份导出确认转帖。来源不确定的候选留在待查清单，先不要导入。

```json
{
  "key": "page-01",
  "next": "续查第二页，从末条 101 往前对齐",
  "gaps": ["第二页中段未加载"],
  "posts": [{
    "url": "https://x.com/fictional_ui/status/101",
    "published": "2025-02-28T19:30:00Z",
    "reposted": "2025-03-04",
    "evidence": "虚构导出中第 3 行明确标记为转帖",
    "links": ["https://example.org/button"],
    "expected": 1
  }],
  "items": [{
    "id": "paper-key",
    "posts": ["101"],
    "category": "组件",
    "title": "纸面按键",
    "effect": "按下时影子缩短",
    "why": "键面移动，底座固定，二者之间的距离显示按压深度。",
    "how": ["先分出键面和底座。", "缩短按下时的底影，保持热区固定。"],
    "prompt": "做一颗纸面按钮，按下时顶面下移两个像素，底座和文字基线关系保持稳定。",
    "link": "https://example.org/button"
  }],
  "checks": [{"url":"https://example.org/button","status":"ok","note":"示例中假定已查看项目演示。"}]
}
```

```sh
python3 scripts/curator.py ingest "$LIB/library.json" "$LIB/page-01.json" --timezone Asia/Tokyo --basis published --title "视觉灵感库"
python3 scripts/curator.py status "$LIB/library.json"
```

新建库时把时区换成任务所用时区。未指定时按 UTC 和原帖发布日期归档。仅日期视为已换算的本地日，时刻应带 Z 或明确偏移量。`published` 缺失且 ID 适用时会根据原帖编号估算，`reposted` 只接受明确证据。此处时区换算会将 2 月 28 日的原帖归入日本时间 3 月 1 日。脚本做日期归类，不替你判断日期范围或证据真伪。

## 分开做列表、详情和复查

- `key` 是一次提交的唯一名称。相同批次重放不增加条目，修改内容后另取新名。可以先只传 posts，随后再用新批次补 items、checks 和 next。已补的缺口在 `resolved` 数组中逐字列出，缺口与断点不能含会话信息。
- 帖子可带可选 `text` 辅助提取网址，正文不保存。必须对照原帖展开链接，尤其是中文标点、短链和截断网址。用 `links` 显式补全。每条收录记录应至少有一个关联作品。用 `expected` 记录预计最少条目数，合并后再按项目名核对清单。
- `pending` 按去跟踪参数的地址去重，GitHub 仓库根链接还会合并大小写和 .git 后缀。`queue` 给出每个待查网址对应的原帖编号，可按域名分批分工。只查一次页面，再分别记下它展示的不同项目。核实后用 checks 记录 ok、blocked、missing 或 excluded 和理由。短链用原址做 url，落点放 final，条目用正式地址。必要时同时核查落点。只在发现新版本或旧记录失效时复查已核链接。未取回的内容写到条目的 caveat。
- 同一作品沿用固定 id，再提交 `{"id":"paper-key","posts":["202"]}` 可增加来源。posts 与 sources 自动合并。同 URL 的不同作品必须用不同 id。普通导入拒绝有冲突的内容，确认后用 `--update` 替换指定字段。how 和 media 是整体替换。不要让多个任务同时写一个库。
- 一条作品可有 `sources` 网址列表、`caveat` 使用限制、`command` 仅展示命令、`original` 有依据且允许使用的原文、`prompt` 本次独立编写的提示词。标题、分类和关联原帖必填。没有媒体时用排版封面，不能用代找的图片冒充原作。

## 媒体与打包

`cover`、`poster`、`src` 都是相对于库文件所在目录的路径，不能指向目录外或远程地址。仅打包经人工确认的可信本地文件。演示只使用自己制作并审核过的自包含内容，禁止将第三方网站直接塞入。固定宽度的旧演示可指定 `minWidth`（240–1600 像素），窄屏会等比例缩放。把下列字段放入对应条目，省略不存在的素材。

```json
{
  "cover":"media/cover.jpg",
  "media":[
    {"kind":"video","src":"media/demo.mp4","poster":"media/cover.jpg","label":"原帖视频","chapters":[[0.4,"抬起"],[1.2,"落下"]]},
    {"kind":"image","src":"media/picture.png","label":"项目示例"},
    {"kind":"demo","src":"media/local.fragment","label":"独立原理示意"}
  ]
}
```

```sh
python3 scripts/curator.py status "$LIB/library.json" --probe
python3 scripts/curator.py build "$LIB/library.json" "$LIB/gallery.html" --probe
```

`--probe` 用 ffprobe 读取实际视频时长。缺失文件会阻止构建，补齐或清除无效引用后再试。需要无缺口交付时加 `--strict`，否则可输出明确列出剩余问题的部分结果。仅在确认要替换已有输出时使用 `--replace`。默认保留原文件。库中包含敏感的个人记录，单文件同样只交给用户。

已有定制画廊优先保留原布局和功能，按它原来的构建方式更新。含 posts、items、数字索引的旧库可用 [旧库转换说明](legacy.md) 构造第一份批次。不要直接用通用模板覆盖原版。
