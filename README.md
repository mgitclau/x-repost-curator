# X Repost Curator · 转帖视觉灵感库

把 X（Twitter）转帖里的设计作品、组件库、动效和提示词，整理成能离线浏览的 HTML。适合持续更新同一份收藏。

**一条命令交代需求**

> 用 $x-repost-curator 接着整理我上个月转发的视觉设计作品。优先看动效、组件和设计 Skill。一帖多个链接请分开分析，视频在页内播放。列出还没查到的部分。

## 为什么能省时间

- **先查列表，再查细节**　记录明确的转帖标记和原帖编号。按批保存，页面中断后从重叠记录接着找。
- **链接与作品分开去重**　两个作品共用一个网址时，只需核对一次页面。相同作品出现在多篇合集时，只补来源。
- **只处理入选素材**　先看五张关键帧，再核对具体动作。重复的视频和已生成的封面可以复用。
- **检查实际播放**　断网打开画廊，检查桌面和手机布局、图片、视频时间点与互动演示。缺页和未知日期保留说明。

## 在 Codex 中使用

将 [skills/x-repost-curator](skills/x-repost-curator) 这个文件夹安装到本机技能目录。可以直接请 Codex 安装。

> 从 GitHub 仓库 mgitclau/x-repost-curator 的 skills/x-repost-curator 目录安装这个 Skill。检查本地依赖，再用仓库中的虚构样例试运行。

也可以在已克隆的仓库根目录执行。以下命令适用于 macOS 或 Linux，已有同名安装时不会覆盖。

```sh
base="${CODEX_HOME:-$HOME/.codex}/skills"
mkdir -p "$base"
test ! -e "$base/x-repost-curator" && git archive HEAD skills/x-repost-curator | tar -x -C "$base" --strip-components=1
```

在能识别新技能的会话中输入 `$x-repost-curator` 调用。[入口说明](skills/x-repost-curator/SKILL.md) 也可供支持 Markdown 技能的其他工具参考。

## 各环节需要什么

| 环节 | 所需条件 |
| --- | --- |
| [查找和补漏](skills/x-repost-curator/references/collection.md) | 经授权的导出、能打开的浏览器页面或可验证的公开转帖记录 |
| [分批整理和生成画廊](skills/x-repost-curator/references/batches.md) | Python 3.9+，系统时区数据或 tzdata |
| [读取旧收藏](skills/x-repost-curator/references/legacy.md) | 支持以数字下标关联 posts 和 items 的旧索引 |
| [本地视频取样与压缩](skills/x-repost-curator/references/media.md) | FFmpeg 和 ffprobe |
| [自动检查离线页面](skills/x-repost-curator/references/offline.md) | Node.js、Playwright、Chromium |

检索由具备相应访问条件的助手完成。脚本接收本地数据，不读取浏览器凭据。公开页面可能不完整，无法确定转帖时间时不会用原帖发布日期代替。原始素材、证据、个人收藏和输出的 HTML 都应保存在自己的工作目录。发布前单独核对隐私、授权与来源。

## 用虚构数据试跑

在仓库根目录运行。样例会创建一个临时目录，两条转帖共用一个网址，同时保留两件不同作品。检测到 FFmpeg 与 ffprobe 时会一起生成两秒测试片。

```sh
python3 -m unittest discover -s tests -v
out="$(mktemp -d)"
python3 tests/example.py "$out"
echo "$out/example.html"
```

若已准备好浏览器依赖，再运行下列检查。

```sh
node skills/x-repost-curator/scripts/check_offline.cjs "$out/example.html"
```
