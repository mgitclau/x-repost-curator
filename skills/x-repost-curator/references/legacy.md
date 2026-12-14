# 接续已有 posts / items 灵感库

保留已有网页的自定义交互时，继续使用其原构建器。下面的工具用于读取旧索引，先比较已有来源，再决定是否需要生成通用画廊。

适用结构为顶层 posts 与 items 数组。前者每条有 post 永久地址、可选 date 本地日期与 archive 证据。后者的 posts 是前者的零起点下标，id 是作品的独立稳定编号，可以是 0。仅在确认来源可信时导入。尤其检查旧演示文件的代码和媒体路径。

先按当前项目的版本约定复制工作版本。让 LIB 指向这份新工作副本，库文件与素材目录保持原有相对位置。在 Skill 目录执行以下命令。

```sh
python3 scripts/legacy.py "$LIB/items.json" "$LIB/import.json"
python3 scripts/curator.py ingest "$LIB/library.json" "$LIB/import.json" --timezone Asia/Tokyo --basis published
python3 scripts/curator.py status "$LIB/library.json" --probe
```

将时区与旧数据的日期口径对齐。旧库 date 视为原帖当地日期。如实际含义不同，导入前先校对。旧作品编号映射为 legacy- 加原编号，帖子通过永久地址重新关联。相同网址保留独立实例。没有证据的旧条目标明未复查。工具不会把全部旧链接标记为已核实，需根据旧记录补 checks。请勿对已导入的同一批次换 key 重复转换。

保留视频、引用片段、原图、图集、独立互动与说明。转换时会给旧互动演示留出 540 像素布局宽度，按需调整 minWidth。旧库的专用色卡、交互按钮、收藏和排序规则可能无法逐项迁移，色号会并入文字说明。原网页保持不变。旧数据包含非本格式字段时先在副本上对照数量与抽样内容，另作适配。
